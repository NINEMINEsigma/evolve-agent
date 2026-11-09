import { useEffect, useLayoutEffect, useRef } from "react";
import type { AgentspaceEvent } from "../../types";
import { fetchWithTimeout } from "../../services/fetchWithTimeout";
import { subscribeChatAgentspaceEvents } from "../../services/chatAgentspaceEventBus";
import { TIMING } from "../../constants/timing";
import { useCharacterAvatarStore } from "./characterAvatarStore";
import { avatarRelevantEvent, isCharacterAvatarsResponse } from "./mainAgentIdentity";

/** 拉取头像映射并写入 store；失败静默保留旧映射（下次事件/重连重试）。 */
async function refreshAvatarEntries(
  sessionId: string, generation: number, refreshVersion: number, signal: AbortSignal,
): Promise<void> {
  try {
    const response = await fetchWithTimeout(
      `/api/characters/avatars?session_id=${encodeURIComponent(sessionId)}`,
      { signal },
      { timeoutMs: TIMING.CRITICAL_REQUEST_TIMEOUT, phase: "character-avatars" },
    );
    if (!response.ok) return;
    const payload: unknown = await response.json();
    if (signal.aborted || !isCharacterAvatarsResponse(payload) || payload.session_id !== sessionId) return;
    useCharacterAvatarStore.getState().setAvatars(payload, generation, refreshVersion);
  } catch {
    // 静默失败：不弹通知，事件/重连 resync 时重试。
  }
}

/** 挂载拉取一次 + 订阅聊天页 Agentspace 事件，命中后去抖重拉。 */
export function useCharacterAvatarSync(sessionId: string): void {
  const timerRef = useRef<number | null>(null);
  const generation = useCharacterAvatarStore((state) => state.generation);
  const refreshVersion = useCharacterAvatarStore((state) => state.refreshVersion);

  useLayoutEffect(() => {
    useCharacterAvatarStore.getState().setScope(sessionId);
  }, [sessionId]);

  useEffect(() => {
    const state = useCharacterAvatarStore.getState();
    if (!sessionId || state.sessionId !== sessionId || state.generation !== generation
      || state.refreshVersion !== refreshVersion) return;
    const controller = new AbortController();
    void refreshAvatarEntries(sessionId, generation, refreshVersion, controller.signal);
    return () => controller.abort();
  }, [sessionId, generation, refreshVersion]);

  useEffect(() => {
    const handle = (event: AgentspaceEvent) => {
      const state = useCharacterAvatarStore.getState();
      if (!sessionId || state.sessionId !== sessionId
        || !avatarRelevantEvent(event, state.identity, state.avatarPaths)) return;
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
      if (event.kind === "resync") {
        timerRef.current = null;
        state.invalidate();
        return;
      }
      timerRef.current = window.setTimeout(() => {
        timerRef.current = null;
        const latest = useCharacterAvatarStore.getState();
        if (latest.sessionId === sessionId) latest.refresh();
      }, TIMING.CHARACTER_AVATAR_REFRESH_DEBOUNCE);
    };
    const unsubscribe = subscribeChatAgentspaceEvents(handle);
    return () => {
      unsubscribe();
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [sessionId]);
}
