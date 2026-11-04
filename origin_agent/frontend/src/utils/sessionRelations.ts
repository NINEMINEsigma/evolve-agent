import type { SessionInfo } from "../types";

/** 解析响应中的关联 ID，保持顺序并过滤已删除目标。 */
export function getRelatedSessions(
  session: SessionInfo | undefined,
  sessions: readonly SessionInfo[],
): { parents: SessionInfo[]; continuations: SessionInfo[] } {
  if (!session) return { parents: [], continuations: [] };
  const byId = new Map(sessions.map((item) => [item.id, item]));
  const resolve = (ids: readonly string[]): SessionInfo[] => {
    const result: SessionInfo[] = [];
    const seen = new Set<string>();
    for (const id of ids) {
      const target = byId.get(id);
      if (!target || seen.has(id)) continue;
      seen.add(id);
      result.push(target);
    }
    return result;
  };
  return {
    parents: resolve(session.parents ?? []),
    continuations: resolve(session.continuations),
  };
}
