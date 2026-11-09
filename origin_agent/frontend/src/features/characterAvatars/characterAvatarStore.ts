import { create } from "zustand";
import type { CharacterAvatarsResponseDto, MainAgentIdentityDto } from "../../types";
import { useChatRuntimeStore } from "../chat/chatRuntimeStore";

/** 角色名 → 头像 URL；null 表示该角色已确认无头像。 */
export type CharacterAvatarEntries = Record<string, string | null>;

interface CharacterAvatarState {
  sessionId: string;
  generation: number;
  refreshVersion: number;
  identity: MainAgentIdentityDto | null;
  retiredOwners: ReadonlySet<string>;
  avatarPaths: string[];
  entries: CharacterAvatarEntries;
  setScope: (sessionId: string) => void;
  setIdentity: (sessionId: string, identity: MainAgentIdentityDto) => void;
  refresh: () => void;
  invalidate: () => void;
  setAvatars: (response: CharacterAvatarsResponseDto, generation: number, refreshVersion: number) => void;
  reset: () => void;
}

export const useCharacterAvatarStore = create<CharacterAvatarState>((set) => ({
  sessionId: "", generation: 0, refreshVersion: 0, identity: null,
  retiredOwners: new Set<string>(), avatarPaths: [],
  entries: {},
  setScope: (sessionId) => set((state) => state.sessionId === sessionId ? state : {
    sessionId, generation: state.generation + 1, refreshVersion: state.refreshVersion + 1,
    identity: null, retiredOwners: new Set<string>(), avatarPaths: [], entries: {},
  }),
  setIdentity: (sessionId, identity) => set((state) => {
    if (state.sessionId !== sessionId || state.retiredOwners.has(identity.owner_id)) return state;
    const previous = state.identity;
    if (previous?.owner_id === identity.owner_id && previous.revision >= identity.revision) return state;
    const retiredOwners = new Set(state.retiredOwners);
    if (previous && previous.owner_id !== identity.owner_id) retiredOwners.add(previous.owner_id);
    return {
      identity, retiredOwners, generation: state.generation + 1,
      refreshVersion: state.refreshVersion + 1, entries: {}, avatarPaths: [],
    };
  }),
  refresh: () => set((state) => ({ refreshVersion: state.refreshVersion + 1 })),
  invalidate: () => set((state) => ({
    generation: state.generation + 1, refreshVersion: state.refreshVersion + 1,
    retiredOwners: new Set<string>(),
  })),
  setAvatars: (response, generation, refreshVersion) =>
    set((state) => {
      if (state.sessionId !== response.session_id || state.generation !== generation
        || state.refreshVersion !== refreshVersion) return state;
      if (state.identity && (state.identity.owner_id !== response.identity.owner_id
        || state.identity.revision !== response.identity.revision)) return state;
      const entries: CharacterAvatarEntries = {};
      const avatarPaths: string[] = [];
      const url = (value: string | null) => value
        ? `${value}${value.includes("?") ? "&" : "?"}avatar_revision=${generation}-${refreshVersion}` : null;
      // 主Agent条目优先写入，子Agent条目不覆盖同名 key（主Agent优先防同名覆盖）。
      const main = response.main;
      if (main) entries[main.name] = url(main.avatar_url);
      if (main.avatar_path) avatarPaths.push(main.avatar_path);
      for (const entry of response.characters) {
        if (!(entry.name in entries)) entries[entry.name] = url(entry.avatar_url);
        if (entry.avatar_path) avatarPaths.push(entry.avatar_path);
      }
      return { entries, avatarPaths, identity: response.identity };
    }),
  reset: () => set((state) => ({
    sessionId: "", identity: null, entries: {}, avatarPaths: [], retiredOwners: new Set<string>(),
    generation: state.generation + 1, refreshVersion: state.refreshVersion + 1,
  })),
}));

/** 按角色名取头像 URL；未命中或未提供名称返回 null。返回值保持 string/null 引用稳定。 */
export function useCharacterAvatarUrl(name: string | undefined): string | null {
  const sessionId = useChatRuntimeStore((state) => state.sessionId);
  return useCharacterAvatarStore((state) =>
    sessionId && state.sessionId === sessionId && name ? state.entries[name] ?? null : null,
  );
}
