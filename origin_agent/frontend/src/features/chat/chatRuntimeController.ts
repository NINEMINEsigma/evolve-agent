import { HISTORY_PAGE_OVERSCAN_ROWS, HISTORY_PAGE_SIZE } from "../../constants/history";
import { historyContentRowToChatMessage } from "./historyProjection";
import { ChatHistoryRequestError, fetchHistoryPage, fetchHistoryResources, fetchHistorySkeleton } from "./historyApi";
import { selectChatRenderRows, useChatRuntimeStore } from "./chatRuntimeStore";
import type { ClientDiagnostic } from "../../types";
import { RequestTimeoutError } from "../../services/fetchWithTimeout";
import type { HistorySkeletonResponseDto, RegenerateTrimPayload } from "./types";

interface HistoryRequest {
  sessionId: string;
  generation: number;
  promise: Promise<void>;
}

interface HistorySyncHint {
  count: number | null;
  readSuffix: boolean;
}

function combineSyncHints(previous: HistorySyncHint | null, next: HistorySyncHint): HistorySyncHint {
  return {
    count: next.count ?? previous?.count ?? null,
    readSuffix: Boolean(previous?.readSuffix || next.readSuffix),
  };
}

class ChatRuntimeController {
  private baseline: HistoryRequest | null = null;
  private historySync: HistoryRequest | null = null;
  private pendingSync: HistorySyncHint | null = null;
  private resourceRequest: { sessionId: string; generation: number } | null = null;
  private controllers = new Set<AbortController>();
  private pageRequests = new Map<string, { promise: Promise<void> }>();
  private diagnosticReporter: ((diagnostic: ClientDiagnostic) => void) | null = null;

  setDiagnosticReporter(reporter: ((diagnostic: ClientDiagnostic) => void) | null): void {
    this.diagnosticReporter = reporter;
  }

  private reportTimeout(error: unknown, sessionId: string, generation: number): void {
    if (!(error instanceof RequestTimeoutError) || !this.isCurrent(sessionId, generation)) return;
    if (error.phase !== "history_skeleton" && error.phase !== "history_page") return;
    this.diagnosticReporter?.({
      kind: "critical_request_timeout",
      phase: error.phase,
      duration_ms: Math.max(0, Math.round(error.elapsedMs)),
      websocket_state: "unknown",
    });
  }

  beginSession(sessionId: string): void {
    this.abortAll();
    useChatRuntimeStore.getState().beginSession(sessionId);
  }

  resetSession(): void {
    this.abortAll();
    useChatRuntimeStore.getState().resetSession();
  }

  reloadHistory(sessionId: string, liveCutoffVersion?: number): Promise<void> {
    const state = useChatRuntimeStore.getState();
    if (!sessionId || state.sessionId !== sessionId) return Promise.resolve();
    this.abortAll();
    state.invalidateHistory(sessionId, liveCutoffVersion);
    return this.initialize(sessionId);
  }

  initialize(sessionId: string): Promise<void> {
    const state = useChatRuntimeStore.getState();
    if (!sessionId || state.sessionId !== sessionId || !state.historyReloadRequired) return Promise.resolve();
    if (this.baseline?.sessionId === sessionId
      && this.baseline.generation === state.generation) return this.baseline.promise;
    const request: HistoryRequest = {
      sessionId,
      generation: state.generation,
      promise: Promise.resolve(),
    };
    this.baseline = request;
    request.promise = this.readBaseline(request);
    return request.promise;
  }

  private async readBaseline(request: HistoryRequest): Promise<void> {
    const { sessionId, generation } = request;
    const state = useChatRuntimeStore.getState();
    state.setSkeletonLoading(true);
    state.setSkeletonError(null);
    try {
      const skeleton = await this.withController((signal) => fetchHistorySkeleton(sessionId, 0, signal));
      if (this.baseline !== request || !this.isCurrent(sessionId, generation)) return;
      this.installBaseline(skeleton, generation);
      const pending = this.pendingSync;
      // 同计数的在途握手已由刚安装的骨架和随后启动的尾页覆盖。
      if (pending && !pending.readSuffix && pending.count === skeleton.history_count) {
        this.pendingSync = null;
      }
    } catch (error) {
      if (this.baseline !== request || this.isAbort(error) || !this.isCurrent(sessionId, generation)) return;
      this.reportTimeout(error, sessionId, generation);
      useChatRuntimeStore.getState().setSkeletonError(this.errorMessage(error));
    } finally {
      if (this.baseline === request) {
        this.baseline = null;
        if (this.isCurrent(sessionId, generation)) {
          useChatRuntimeStore.getState().setSkeletonLoading(false);
          void this.startHistorySync();
        }
      }
    }
  }

  private installBaseline(snapshot: HistorySkeletonResponseDto, generation: number): void {
    const state = useChatRuntimeStore.getState();
    state.replaceSkeleton(snapshot);
    if (snapshot.history_count > 0) {
      void this.loadPage(snapshot.session_id, generation, this.tailStart(snapshot.history_count), HISTORY_PAGE_SIZE);
    } else {
      state.setInitialReady(true);
      if (state.followMode === "initializing") state.setFollowMode("following");
    }
  }

  async ensureVisibleRangeLoaded(startRow: number, endRow: number): Promise<void> {
    const state = useChatRuntimeStore.getState();
    if (state.historyReloadRequired || !state.sessionId || state.skeleton.length === 0) return;
    // Virtuoso 传入的是过滤后的展示行索引，不能直接索引完整骨架。
    const rows = selectChatRenderRows(state);
    const start = Math.max(0, startRow - HISTORY_PAGE_OVERSCAN_ROWS);
    const end = Math.min(rows.length - 1, endRow + HISTORY_PAGE_OVERSCAN_ROWS);
    const pages = new Set<number>();
    for (let index = start; index <= end; index += 1) {
      const historyIndex = rows[index].historyIndex;
      if (historyIndex !== null) pages.add(Math.floor(historyIndex / HISTORY_PAGE_SIZE) * HISTORY_PAGE_SIZE);
    }
    for (const pageStart of pages) {
      const pageEnd = Math.min(state.knownHistoryCount, pageStart + HISTORY_PAGE_SIZE);
      for (let index = pageStart; index < pageEnd; index += 1) {
        if (!state.loadedHistoryIndices.has(index)) {
          void this.loadPage(state.sessionId, state.generation, pageStart, HISTORY_PAGE_SIZE);
          break;
        }
      }
    }
  }

  async jumpToLogicalRow(rowIndex: number): Promise<void> {
    const state = useChatRuntimeStore.getState();
    if (state.historyReloadRequired) return;
    const row = selectChatRenderRows(state)[rowIndex];
    if (!row || row.historyIndex === null) return;
    const start = Math.max(0, row.historyIndex - Math.floor(HISTORY_PAGE_SIZE / 2));
    await this.loadPage(state.sessionId, state.generation, start, HISTORY_PAGE_SIZE);
  }

  syncCanonicalHistory(historyCount: number | null): Promise<void> {
    return this.queueHistorySync({ count: historyCount, readSuffix: historyCount === null });
  }

  refreshCommittedTail(sessionId: string): Promise<void> {
    if (!sessionId || useChatRuntimeStore.getState().sessionId !== sessionId) return Promise.resolve();
    return this.queueHistorySync({ count: null, readSuffix: true });
  }

  retryHistorySync(): void {
    void this.startHistorySync();
  }

  private queueHistorySync(hint: HistorySyncHint): Promise<void> {
    if (!useChatRuntimeStore.getState().sessionId) return Promise.resolve();
    this.pendingSync = combineSyncHints(this.pendingSync, hint);
    return this.startHistorySync();
  }

  private startHistorySync(): Promise<void> {
    const state = useChatRuntimeStore.getState();
    if (this.historySync) return this.historySync.promise;
    if (state.historyReloadRequired || this.baseline || !state.sessionId || !this.pendingSync) return Promise.resolve();
    const request: HistoryRequest = { sessionId: state.sessionId, generation: state.generation, promise: Promise.resolve() };
    this.historySync = request;
    state.setHistorySyncError(null);
    request.promise = this.readHistorySync(request);
    return request.promise;
  }

  private async readHistorySync(request: HistoryRequest): Promise<void> {
    const { sessionId, generation } = request;
    let hint: HistorySyncHint | null = null;
    try {
      while (this.ownsSync(request) && this.pendingSync) {
        hint = this.pendingSync;
        this.pendingSync = null;
        const start = useChatRuntimeStore.getState().knownHistoryCount;
        if (hint.count !== null && hint.count < start) {
          if (!await this.recheckHistoryRange(request)) return;
        } else if (hint.readSuffix || (hint.count !== null && hint.count > start)) {
          try {
            const suffix = await this.withController((signal) => fetchHistorySkeleton(sessionId, start, signal));
            if (!this.ownsSync(request)) return;
            useChatRuntimeStore.getState().appendSkeleton(suffix);
          } catch (error) {
            if (!(error instanceof ChatHistoryRequestError)
              || error.httpError?.code !== "history_index_out_of_range") throw error;
            if (!this.ownsSync(request) || !await this.recheckHistoryRange(request)) return;
          }
        }
        if (!this.ownsSync(request)) return;
        const count = useChatRuntimeStore.getState().knownHistoryCount;
        if (count > 0) {
          const startIndex = this.tailStart(count);
          const inFlight = this.pageRequests.get(this.pageKey(sessionId, generation, startIndex, HISTORY_PAGE_SIZE));
          if (inFlight) {
            await inFlight.promise;
            if (!this.ownsSync(request)) return;
          }
          await this.loadPage(sessionId, generation, startIndex, HISTORY_PAGE_SIZE);
        }
      }
    } catch (error) {
      if (!this.ownsSync(request) || this.isAbort(error)) return;
      this.reportTimeout(error, sessionId, generation);
      if (hint) this.pendingSync = this.pendingSync ? combineSyncHints(hint, this.pendingSync) : hint;
      useChatRuntimeStore.getState().setHistorySyncError(this.errorMessage(error));
    } finally {
      if (this.historySync === request) this.historySync = null;
    }
  }

  private async recheckHistoryRange(request: HistoryRequest): Promise<boolean> {
    const { sessionId } = request;
    const cutoff = useChatRuntimeStore.getState().liveVersion;
    const full = await this.withController((signal) => fetchHistorySkeleton(sessionId, 0, signal));
    if (!this.ownsSync(request)) return false;
    const state = useChatRuntimeStore.getState();
    if (full.history_count >= state.knownHistoryCount) {
      state.appendSkeleton(full);
      return true;
    }
    const nextHint = this.pendingSync;
    this.abortAll();
    const generation = state.invalidateHistory(sessionId, cutoff);
    this.installBaseline(full, generation);
    this.pendingSync = nextHint;
    void this.startHistorySync();
    return false;
  }

  applyRegenerateTrim(sessionId: string, trim: RegenerateTrimPayload): boolean {
    const state = useChatRuntimeStore.getState();
    if (!sessionId || state.sessionId !== sessionId) return false;
    this.abortAll();
    state.trimHistoryForRegeneration(trim);
    if (useChatRuntimeStore.getState().historyReloadRequired) void this.initialize(sessionId);
    return true;
  }

  invalidateAfterMutation(): Promise<void> {
    return this.reloadHistory(useChatRuntimeStore.getState().sessionId);
  }

  async loadResources(force = false): Promise<void> {
    const reload = this.baseline;
    if (reload) {
      await reload.promise;
      if (!this.isCurrent(reload.sessionId, reload.generation)) return;
    }
    const state = useChatRuntimeStore.getState();
    if (!state.sessionId || state.historyReloadRequired
      || this.resourceRequest || (state.resources && !force)) return;
    const { sessionId, generation } = state;
    const request = { sessionId, generation };
    const ownsResources = () => this.resourceRequest === request && this.isCurrent(sessionId, generation);
    this.resourceRequest = request;
    state.setResourcesLoading(true);
    state.setResourcesError(null);
    try {
      const resources = await this.withController((signal) => fetchHistoryResources(sessionId, signal));
      if (ownsResources()) useChatRuntimeStore.getState().setResources(resources);
    } catch (error) {
      if (ownsResources() && !this.isAbort(error)) {
        useChatRuntimeStore.getState().setResourcesError(this.errorMessage(error));
      }
    } finally {
      if (ownsResources()) useChatRuntimeStore.getState().setResourcesLoading(false);
      if (this.resourceRequest === request) this.resourceRequest = null;
    }
  }

  retryPage(startIndex: number, endIndex: number): void {
    const state = useChatRuntimeStore.getState();
    if (!state.sessionId || state.historyReloadRequired) return;
    void this.loadPage(state.sessionId, state.generation, startIndex, Math.max(1, endIndex - startIndex));
  }

  abortAll(): void {
    this.baseline = null;
    this.historySync = null;
    this.pendingSync = null;
    this.resourceRequest = null;
    for (const controller of this.controllers) controller.abort();
    this.controllers.clear();
    this.pageRequests.clear();
  }

  private tailStart(count: number): number {
    return Math.max(0, count - HISTORY_PAGE_SIZE);
  }

  private pageKey(sessionId: string, generation: number, startIndex: number, limit: number): string {
    return `${sessionId}:${generation}:${startIndex}:${limit}`;
  }

  private loadPage(sessionId: string, generation: number, startIndex: number, limit: number): Promise<void> {
    const key = this.pageKey(sessionId, generation, startIndex, limit);
    const existing = this.pageRequests.get(key);
    if (existing) return existing.promise;
    const request = { promise: Promise.resolve() };
    const ownsPage = () => this.pageRequests.get(key) === request && this.isCurrent(sessionId, generation);
    request.promise = this.withController((signal) => fetchHistoryPage(sessionId, startIndex, limit, signal))
      .then((page) => {
        if (!ownsPage()) return;
        useChatRuntimeStore.getState().mergeHistoryPage(
          page.rows.map(historyContentRowToChatMessage), page.start_index, page.end_index,
        );
      })
      .catch((error) => {
        if (!ownsPage() || this.isAbort(error)) return;
        this.reportTimeout(error, sessionId, generation);
        useChatRuntimeStore.getState().setPageError({
          key: `${startIndex}:${startIndex + limit}`,
          startIndex,
          endIndex: startIndex + limit,
          message: this.errorMessage(error),
          retryable: true,
        });
      })
      .finally(() => {
        if (this.pageRequests.get(key) === request) this.pageRequests.delete(key);
      });
    this.pageRequests.set(key, request);
    return request.promise;
  }

  private async withController<T>(operation: (signal: AbortSignal) => Promise<T>): Promise<T> {
    const controller = new AbortController();
    this.controllers.add(controller);
    try {
      return await operation(controller.signal);
    } finally {
      this.controllers.delete(controller);
    }
  }

  private ownsSync(request: HistoryRequest): boolean {
    return this.historySync === request && this.isCurrent(request.sessionId, request.generation);
  }

  private isCurrent(sessionId: string, generation: number): boolean {
    const state = useChatRuntimeStore.getState();
    return state.sessionId === sessionId && state.generation === generation;
  }

  private isAbort(error: unknown): boolean {
    return error instanceof DOMException && error.name === "AbortError";
  }

  private errorMessage(error: unknown): string {
    return error instanceof Error ? error.message : "Unknown error";
  }
}

export const chatRuntimeController = new ChatRuntimeController();
