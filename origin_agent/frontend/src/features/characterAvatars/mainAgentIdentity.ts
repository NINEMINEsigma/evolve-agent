import type { AgentspaceEvent, CharacterAvatarEntryDto, CharacterAvatarsResponseDto, MainAgentIdentityDto } from "../../types";

function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

export function isMainAgentIdentity(value: unknown): value is MainAgentIdentityDto {
  return object(value)
    && typeof value.character_name === "string" && value.character_name.length > 0
    && typeof value.soul_file === "string" && value.soul_file.length > 0
    && typeof value.soul_meta_file === "string" && value.soul_meta_file.length > 0
    && (value.meta_logical_path === null || (typeof value.meta_logical_path === "string" && value.meta_logical_path.startsWith("ws:")))
    && typeof value.owner_id === "string" && value.owner_id.length > 0
    && typeof value.revision === "number" && Number.isSafeInteger(value.revision) && value.revision > 0;
}

function isAvatarEntry(value: unknown): value is CharacterAvatarEntryDto {
  return object(value) && typeof value.name === "string" && typeof value.avatar_path === "string"
    && (value.avatar_url === null || typeof value.avatar_url === "string")
    && (value.error === null || typeof value.error === "string");
}

export function isCharacterAvatarsResponse(value: unknown): value is CharacterAvatarsResponseDto {
  return object(value) && typeof value.session_id === "string" && isMainAgentIdentity(value.identity)
    && isAvatarEntry(value.main) && value.main.name === value.identity.character_name
    && Array.isArray(value.characters) && value.characters.every(isAvatarEntry);
}

export function avatarRelevantEvent(
  event: AgentspaceEvent, identity: MainAgentIdentityDto | null, avatarPaths: readonly string[],
): boolean {
  if (event.kind === "resync") return true;
  const targets = [identity?.meta_logical_path, ...avatarPaths]
    .filter((path): path is string => typeof path === "string" && path.startsWith("ws:"))
    .map((path) => path.slice(3));
  return [event.path, event.new_path].some((path) => {
    if (!path) return false;
    const normalized = path.replace(/\/$/, "");
    return normalized === "characters" || normalized.startsWith("characters/")
      || targets.some((target) => normalized === target || target.startsWith(`${normalized}/`));
  });
}
