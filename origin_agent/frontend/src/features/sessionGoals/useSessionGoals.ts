import { useCallback, useEffect, useRef, useState } from "react";
import { SESSION_GOALS } from "../../constants/sessionGoals";
import { RequestTimeoutError } from "../../services/fetchWithTimeout";
import { HttpResponseError } from "../../services/httpErrors";
import { cancelGoal, fetchGoalDetail, fetchGoalHistory, fetchGoalSummary, fetchGoalTodos, fetchJournal, fetchTodos } from "./api";
import { formatCancelNotice, goalLabels } from "./labels";
import { mergeGoalHistory, mergeGoalJournal, mergeGoalTodoPage, mergeTodoPage } from "./pagination";
import type {
  GoalJournalMode, GoalReadChannel, GoalReadStatus, GoalRequestOwner, SessionGoalsSummary, UseSessionGoalsState,
} from "./types";
export type { UseSessionGoalsState } from "./types";

type Data = Omit<UseSessionGoalsState, "sessionId" | "loading" | "error" | "canCancel" | "selectGoal" | "setJournalMode"
  | "loadMoreTodos" | "loadMoreGoals" | "loadMoreGoalTodos" | "loadOlderJournal" | "loadNewJournal" | "refresh" | "cancelActiveGoal"> & {
  sessionId: string; summaryLoading: boolean; summaryError: string | null;
};
interface Channel {
  epoch: number;
  flight: object | null;
  controller: AbortController | null;
  pendingRevision: number | null;
  handledRevision: number;
  blockedRevision: number | null;
}
interface JournalCursor {
  loaded: boolean;
  coveredThrough: number;
  before: number | null;
  after: number | null;
  through: number | null;
}
const channelNames: readonly GoalReadChannel[] = ["todos", "history", "detail", "goalTodos", "journal"];
function status(): GoalReadStatus { return { loading: false, error: null, stale: false }; }
function statuses(): Record<GoalReadChannel, GoalReadStatus> {
  return { todos: status(), history: status(), detail: status(), goalTodos: status(), journal: status() };
}
function channel(): Channel {
  return { epoch: 0, flight: null, controller: null, pendingRevision: null, handledRevision: -1, blockedRevision: null };
}
function channels(): Record<GoalReadChannel, Channel> {
  return { todos: channel(), history: channel(), detail: channel(), goalTodos: channel(), journal: channel() };
}
function cursor(): JournalCursor { return { loaded: false, coveredThrough: 0, before: null, after: null, through: null }; }
function emptyData(sessionId: string): Data {
  return { sessionId, summary: null, todos: null, history: null, selectedGoal: null, selectedGoalTodos: null,
    journal: [], journalBefore: null, journalHasMore: false, journalHasUnread: false, journalMode: "session",
    readStatus: statuses(), summaryLoading: false, summaryError: null, cancelling: false, cancelNotice: null, selectedGoalId: null };
}
function isConflict(error: unknown): boolean {
  return error instanceof HttpResponseError && error.status === 409 && error.code === "goal_revision_conflict";
}
function isAbort(error: unknown): boolean { return error instanceof DOMException && error.name === "AbortError"; }

/** One session owner, one summary flight and one independent flight per reading channel. */
export function useSessionGoals(sessionId: string, active: boolean, enabled: boolean,
  archived: boolean, canCancel: boolean): UseSessionGoalsState {
  const [data, setData] = useState<Data>(() => emptyData(sessionId));
  const values = useRef(data);
  const scope = useRef({ sessionId, generation: 0 });
  const current = useRef({ sessionId, active, enabled, canCancel, archived });
  current.current = { sessionId, active, enabled, canCancel, archived };
  const reads = useRef(channels());
  const journalCursor = useRef(cursor());
  const headIds = useRef<string[]>([]);
  const manualSelection = useRef(false);
  const summaryFlight = useRef<{ token: object; controller: AbortController; promise: Promise<SessionGoalsSummary | null> } | null>(null);
  const cancelFlight = useRef<{ token: object; controller: AbortController } | null>(null);
  const pollTimer = useRef<number | null>(null);
  const pollNext = useRef<() => Promise<SessionGoalsSummary | null>>(async () => null);
  const refreshNext = useRef<(name: GoalReadChannel, force?: boolean) => Promise<void>>(async () => {});
  const publish = useCallback((patch: Partial<Data>) => {
    values.current = { ...values.current, ...patch };
    setData(values.current);
  }, []);
  const ownScope = useCallback((owner: { sessionId: string; generation: number }) =>
    owner.sessionId !== "" && current.current.enabled && current.current.sessionId === owner.sessionId
    && scope.current.sessionId === owner.sessionId && scope.current.generation === owner.generation, []);
  const journalTarget = useCallback(() => values.current.journalMode === "goal" ? values.current.selectedGoalId : null, []);
  const targetFor = useCallback((name: GoalReadChannel) => name === "journal" ? journalTarget()
    : name === "detail" || name === "goalTodos" ? values.current.selectedGoalId : null, [journalTarget]);
  const owns = useCallback((name: GoalReadChannel, owner: GoalRequestOwner) => ownScope(owner)
    && current.current.active && reads.current[name].epoch === owner.epoch && targetFor(name) === owner.targetId, [ownScope, targetFor]);
  const setStatus = useCallback((name: GoalReadChannel, patch: Partial<GoalReadStatus>) => {
    publish({ readStatus: { ...values.current.readStatus, [name]: { ...values.current.readStatus[name], ...patch } } });
  }, [publish]);
  const invalidate = useCallback((name: GoalReadChannel) => {
    const item = reads.current[name];
    item.controller?.abort();
    reads.current[name] = { ...channel(), epoch: item.epoch + 1 };
    setStatus(name, { loading: false, error: null });
  }, [setStatus]);
  const clearTimer = useCallback(() => {
    if (pollTimer.current !== null) window.clearTimeout(pollTimer.current);
    pollTimer.current = null;
  }, []);
  const chooseGoal = useCallback((id: string, manual: boolean) => {
    if (manual) manualSelection.current = true;
    if (values.current.selectedGoalId === id) return;
    invalidate("detail"); invalidate("goalTodos");
    const patch: Partial<Data> = { selectedGoalId: id, selectedGoal: null, selectedGoalTodos: null };
    if (values.current.journalMode === "goal") {
      invalidate("journal"); setStatus("journal", { stale: true }); journalCursor.current = cursor();
      Object.assign(patch, { journal: [], journalBefore: null, journalHasMore: false, journalHasUnread: false });
    }
    publish(patch);
  }, [invalidate, publish, setStatus]);
  const schedule = useCallback(() => {
    clearTimer();
    if (!ownScope(scope.current) || document.hidden) return;
    pollTimer.current = window.setTimeout(() => { pollTimer.current = null; void pollNext.current(); }, SESSION_GOALS.SUMMARY_POLL_INTERVAL_MS);
  }, [clearTimer, ownScope]);
  const poll = useCallback(async (): Promise<SessionGoalsSummary | null> => {
    if (!ownScope(scope.current) || document.hidden) return null;
    if (summaryFlight.current) return summaryFlight.current.promise;
    const owner = { ...scope.current }, controller = new AbortController(), token = {};
    const flight = { token, controller, promise: Promise.resolve<SessionGoalsSummary | null>(null) };
    summaryFlight.current = flight;
    clearTimer(); publish({ summaryLoading: true });
    flight.promise = (async () => {
      try {
        const next = await fetchGoalSummary(owner.sessionId, controller.signal);
        if (!ownScope(owner) || controller.signal.aborted) return null;
        const previous = values.current.summary;
        if (previous && next.revision < previous.revision) throw new Error("Goal summary revision moved backwards");
        publish({ summary: next, summaryError: null });
        if (next.active_goal && (!values.current.selectedGoalId || (!manualSelection.current
          && (!previous?.active_goal || previous.active_goal.id === values.current.selectedGoalId)))) chooseGoal(next.active_goal.id, false);
        return next;
      } catch (error) {
        if (ownScope(owner) && !controller.signal.aborted && !isAbort(error)) {
          publish({ summaryError: error instanceof Error ? error.message : goalLabels.readFailed });
        }
        return null;
      } finally {
        if (summaryFlight.current?.token === token) {
          summaryFlight.current = null;
          if (ownScope(owner)) { publish({ summaryLoading: false }); schedule(); }
        }
      }
    })();
    return flight.promise;
  }, [chooseGoal, clearTimer, ownScope, publish, schedule]);
  pollNext.current = poll;

  const read = useCallback(async <T,>(name: GoalReadChannel, owner: GoalRequestOwner, signal: AbortSignal,
    operation: () => Promise<T>): Promise<T> => {
    if (!owns(name, owner) || signal.aborted) throw new DOMException("Retired goal request", "AbortError");
    const result = await operation();
    if (!owns(name, owner) || signal.aborted) throw new DOMException("Retired goal request", "AbortError");
    return result;
  }, [owns]);
  const runPageAction = useCallback(async (name: GoalReadChannel,
    operation: (owner: GoalRequestOwner, signal: AbortSignal) => Promise<void>): Promise<void> => {
    if (!ownScope(scope.current) || !current.current.active || document.hidden || reads.current[name].flight) return;
    const slot = reads.current[name], token = {}, controller = new AbortController();
    const owner: GoalRequestOwner = { ...scope.current, epoch: slot.epoch, targetId: targetFor(name) };
    slot.flight = token; slot.controller = controller;
    setStatus(name, { loading: true, error: null });
    try {
      await operation(owner, controller.signal);
      if (owns(name, owner)) setStatus(name, { stale: false });
    } catch (error) {
      if (owns(name, owner) && !controller.signal.aborted && !isAbort(error)) {
        if (isConflict(error)) slot.blockedRevision = values.current.summary?.revision ?? 0;
        setStatus(name, { stale: true, error: isConflict(error) ? goalLabels.stalePage
          : error instanceof Error ? error.message : goalLabels.readFailed });
      }
    } finally {
      if (reads.current[name] === slot && slot.flight === token) {
        slot.flight = null; slot.controller = null;
        if (owns(name, owner)) {
          setStatus(name, { loading: false });
          const pending = slot.pendingRevision;
          slot.pendingRevision = null;
          if (pending !== null && pending > slot.handledRevision && pending !== slot.blockedRevision) void refreshNext.current(name);
        }
      }
    }
  }, [ownScope, owns, setStatus, targetFor]);

  const readTodos = useCallback(async (append: boolean) => runPageAction("todos", async (owner, signal) => {
    const old = values.current.todos, revision = values.current.summary?.revision;
    if (revision === undefined || (append && (!old || old.items.length >= old.total))) return;
    const slot = reads.current.todos;
    slot.handledRevision = revision;
    let page;
    try {
      page = await read("todos", owner, signal, () => fetchTodos(owner.sessionId, append && old ? old.items.length : 0,
        append && old ? old.revision : revision, signal));
    } catch (error) {
      if (!isConflict(error)) throw error;
      setStatus("todos", { stale: true });
      const fresh = await poll();
      if (!owns("todos", owner) || signal.aborted) return;
      if (!fresh) throw new Error(values.current.summaryError ?? goalLabels.readFailed);
      slot.handledRevision = fresh.revision;
      page = await read("todos", owner, signal, () => fetchTodos(owner.sessionId, 0, fresh.revision, signal));
    }
    publish({ todos: append && old && page.offset !== 0 ? mergeTodoPage(old, page) : page });
  }), [owns, poll, publish, read, runPageAction, setStatus]);

  const readHistory = useCallback(async (append: boolean) => runPageAction("history", async (owner, signal) => {
    const old = values.current.history;
    const before = append ? old?.next_before_sequence : null;
    if (append && (before === null || before === undefined)) return;
    reads.current.history.handledRevision = values.current.summary?.revision ?? 0;
    const next = await read("history", owner, signal, () => fetchGoalHistory(owner.sessionId, before ?? null, signal));
    let combined = old ? mergeGoalHistory(old, next, append ? "append" : "refresh") : next;
    if (!append) {
      const ids = next.items.map((item) => item.id);
      if (old && ids.length === headIds.current.length && ids.every((id, index) => id === headIds.current[index])) {
        combined = { ...combined, next_before_sequence: old.next_before_sequence };
      }
      headIds.current = ids;
    }
    publish({ history: combined });
    if (!values.current.selectedGoalId && next.items[0]) chooseGoal(next.items[0].id, false);
  }), [chooseGoal, publish, read, runPageAction]);

  const readDetail = useCallback(async () => runPageAction("detail", async (owner, signal) => {
    if (!owner.targetId) return;
    reads.current.detail.handledRevision = values.current.summary?.revision ?? 0;
    const detail = await read("detail", owner, signal, () => fetchGoalDetail(owner.sessionId, owner.targetId!, signal));
    publish({ selectedGoal: detail });
  }), [publish, read, runPageAction]);

  const readGoalTodos = useCallback(async (append: boolean) => runPageAction("goalTodos", async (owner, signal) => {
    if (!owner.targetId) return;
    const old = values.current.selectedGoalTodos, revision = values.current.summary?.revision;
    if (revision === undefined || (append && (!old || old.items.length >= old.total))) return;
    const slot = reads.current.goalTodos;
    slot.handledRevision = revision;
    if (!append && old?.immutable) return;
    let page;
    try {
      page = await read("goalTodos", owner, signal, () => fetchGoalTodos(owner.sessionId, owner.targetId!,
        append && old ? old.items.length : 0, old?.immutable ? null : append && old ? old.revision : revision, signal));
      if (append && old && page.immutable !== old.immutable) {
        page = await read("goalTodos", owner, signal, () => fetchGoalTodos(owner.sessionId, owner.targetId!, 0, null, signal));
      }
    } catch (error) {
      if (!isConflict(error)) throw error;
      setStatus("goalTodos", { stale: true });
      const fresh = await poll();
      if (!owns("goalTodos", owner) || signal.aborted) return;
      if (!fresh) throw new Error(values.current.summaryError ?? goalLabels.readFailed);
      slot.handledRevision = fresh.revision;
      page = await read("goalTodos", owner, signal, () => fetchGoalTodos(owner.sessionId, owner.targetId!, 0, fresh.revision, signal));
    }
    publish({ selectedGoalTodos: append && old && page.offset !== 0 ? mergeGoalTodoPage(old, page) : page });
  }), [owns, poll, publish, read, runPageAction, setStatus]);

  const readJournal = useCallback(async (older: boolean) => runPageAction("journal", async (owner, signal) => {
    const bound = values.current.summary?.latest_journal_sequence ?? 0;
    reads.current.journal.handledRevision = values.current.summary?.revision ?? 0;
    const position = journalCursor.current;
    if (!position.loaded) {
      if (bound === 0) {
        position.loaded = true;
        publish({ journal: [], journalBefore: null, journalHasMore: false, journalHasUnread: false });
        return;
      }
      const page = await read("journal", owner, signal, () => fetchJournal(owner.sessionId, owner.targetId, "before", bound + 1, null, signal));
      position.loaded = true; position.coveredThrough = bound; position.before = page.next_before_sequence;
      publish({ journal: mergeGoalJournal([], page.items), journalBefore: position.before,
        journalHasMore: page.has_more, journalHasUnread: false });
      return;
    }
    if (older) {
      if (position.before === null) return;
      const page = await read("journal", owner, signal, () => fetchJournal(owner.sessionId, owner.targetId, "before", position.before, null, signal));
      position.before = page.next_before_sequence;
      publish({ journal: mergeGoalJournal(values.current.journal, page.items), journalBefore: position.before, journalHasMore: page.has_more });
      return;
    }
    if (position.through === null && position.coveredThrough < bound) {
      position.after = position.coveredThrough; position.through = bound;
    }
    for (let count = 0; count < SESSION_GOALS.JOURNAL_MAX_AUTOMATIC_PAGES && position.through !== null; ++count) {
      const page = await read("journal", owner, signal, () => fetchJournal(owner.sessionId, owner.targetId, "after", position.after, position.through, signal));
      position.after = page.next_after_sequence;
      if (!page.has_more) {
        position.coveredThrough = position.through;
        position.after = null; position.through = null;
      }
      publish({ journal: mergeGoalJournal(values.current.journal, page.items),
        journalHasUnread: position.through !== null || position.coveredThrough < (values.current.summary?.latest_journal_sequence ?? 0) });
    }
  }), [publish, read, runPageAction]);

  const refreshChannel = useCallback(async (name: GoalReadChannel, force = false) => {
    const revision = values.current.summary?.revision;
    if (revision === undefined || !current.current.active || !ownScope(scope.current) || document.hidden) return;
    const slot = reads.current[name];
    if (slot.flight) { slot.pendingRevision = revision; return; }
    if (!force && (slot.handledRevision >= revision || slot.blockedRevision === revision)) return;
    if (force) slot.blockedRevision = null;
    if (name === "todos") await readTodos(false);
    else if (name === "history") await readHistory(false);
    else if (name === "detail") await readDetail();
    else if (name === "goalTodos") await readGoalTodos(false);
    else await readJournal(false);
  }, [ownScope, readDetail, readGoalTodos, readHistory, readJournal, readTodos]);
  refreshNext.current = refreshChannel;
  const refresh = useCallback(async () => {
    const owner = { ...scope.current };
    const next = await poll();
    if (next && ownScope(owner)) await Promise.all(channelNames.map((name) => refreshChannel(name, true)));
  }, [ownScope, poll, refreshChannel]);

  useEffect(() => {
    const changed = scope.current.sessionId !== sessionId;
    scope.current = { sessionId, generation: scope.current.generation + 1 };
    channelNames.forEach(invalidate);
    summaryFlight.current?.controller.abort(); summaryFlight.current = null;
    cancelFlight.current?.controller.abort(); cancelFlight.current = null;
    clearTimer();
    if (changed) {
      values.current = emptyData(sessionId); setData(values.current);
      journalCursor.current = cursor(); headIds.current = []; manualSelection.current = false;
    } else publish({ summaryLoading: false, cancelling: false });
    return () => {
      ++scope.current.generation;
      channelNames.forEach((name) => { reads.current[name].controller?.abort(); reads.current[name].epoch++; reads.current[name].flight = null; });
      summaryFlight.current?.controller.abort(); summaryFlight.current = null;
      cancelFlight.current?.controller.abort(); cancelFlight.current = null;
      clearTimer();
    };
  }, [clearTimer, enabled, invalidate, publish, sessionId]);
  useEffect(() => { void poll(); }, [enabled, poll, sessionId]);
  useEffect(() => {
    if (!active) { channelNames.forEach(invalidate); return; }
    channelNames.forEach((name) => { void refreshChannel(name); });
  }, [active, data.summary?.revision, enabled, invalidate, refreshChannel, sessionId]);
  useEffect(() => {
    void refreshChannel("detail"); void refreshChannel("goalTodos");
    void refreshChannel("journal");
  }, [data.selectedGoalId, data.journalMode, refreshChannel]);
  useEffect(() => {
    const visibility = () => {
      if (document.hidden) { clearTimer(); channelNames.forEach(invalidate); }
      else { void poll(); channelNames.forEach((name) => { void refreshChannel(name, true); }); }
    };
    document.addEventListener("visibilitychange", visibility);
    return () => document.removeEventListener("visibilitychange", visibility);
  }, [clearTimer, invalidate, poll, refreshChannel]);

  const selectGoal = useCallback((id: string) => {
    if (ownScope(scope.current) && current.current.active) chooseGoal(id, true);
  }, [chooseGoal, ownScope]);
  const setJournalMode = useCallback((mode: GoalJournalMode) => {
    if (!ownScope(scope.current) || !current.current.active || values.current.journalMode === mode
      || (mode === "goal" && !values.current.selectedGoalId)) return;
    invalidate("journal"); setStatus("journal", { stale: true }); journalCursor.current = cursor();
    publish({ journalMode: mode, journal: [], journalBefore: null, journalHasMore: false, journalHasUnread: false });
  }, [invalidate, ownScope, publish, setStatus]);
  const cancelActiveGoal = useCallback(async () => {
    const summary = values.current.summary;
    if (!ownScope(scope.current) || !current.current.active || !current.current.canCancel || current.current.archived
      || cancelFlight.current || !summary?.active_goal || summary.readonly || !window.confirm(goalLabels.cancelConfirm)) return;
    const owner = { ...scope.current }, id = summary.active_goal.id, token = {}, controller = new AbortController();
    cancelFlight.current = { token, controller };
    publish({ cancelling: true, cancelNotice: null });
    try {
      const result = await cancelGoal(owner.sessionId, id, controller.signal);
      if (!ownScope(owner) || controller.signal.aborted) return;
      publish({ cancelNotice: formatCancelNotice(result) });
      await refresh();
    } catch (error) {
      if (!ownScope(owner) || controller.signal.aborted || isAbort(error)) return;
      if (error instanceof RequestTimeoutError) {
        await poll();
        if (ownScope(owner)) publish({ cancelNotice: goalLabels.cancelUnconfirmed });
      } else publish({ cancelNotice: `${goalLabels.cancelFailed}: ${error instanceof Error ? error.message : goalLabels.readFailed}` });
    } finally {
      if (cancelFlight.current?.token === token) {
        cancelFlight.current = null;
        if (ownScope(owner)) publish({ cancelling: false });
      }
    }
  }, [ownScope, poll, publish, refresh]);
  const scoped = data.sessionId === sessionId && scope.current.sessionId === sessionId;
  const shown = scoped ? data : emptyData("");
  return { ...shown, sessionId: scoped ? sessionId : "", readStatus: shown.readStatus,
    loading: shown.summaryLoading || channelNames.some((name) => shown.readStatus[name].loading),
    error: shown.summaryError ?? channelNames.map((name) => shown.readStatus[name].error).find((item) => item !== null) ?? null,
    canCancel: scoped && canCancel && !archived && !shown.summary?.readonly,
    selectGoal, setJournalMode, refresh, cancelActiveGoal,
    loadMoreTodos: () => readTodos(true), loadMoreGoals: () => readHistory(true),
    loadMoreGoalTodos: () => readGoalTodos(true), loadOlderJournal: () => readJournal(true), loadNewJournal: () => readJournal(false) };
}
