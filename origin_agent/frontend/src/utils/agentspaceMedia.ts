import type { AgentspaceMediaType } from "../types";
import {
  AGENTSPACE_MEDIA_CACHE_PARAM,
  AGENTSPACE_MEDIA_EXTENSIONS,
  AGENTSPACE_MEDIA_FILE_PREFIX,
  AGENTSPACE_MEDIA_RAW_PARAM,
  AGENTSPACE_MEDIA_RAW_VALUE,
} from "../constants/agentspaceMedia";
import labels from "../components/agentspace/mediaLabels.json";
import { baseName, normalizePath } from "./agentspacePath";

export function getAgentspaceMediaType(path: string): AgentspaceMediaType | null {
  const name = baseName(path);
  const separator = name.lastIndexOf(".");
  if (separator < 0) return null;
  const extension = name.slice(separator + 1).toLowerCase();
  return Object.prototype.hasOwnProperty.call(AGENTSPACE_MEDIA_EXTENSIONS, extension)
    ? AGENTSPACE_MEDIA_EXTENSIONS[extension] : null;
}

export function buildAgentspaceMediaUrl(path: string, cacheKey: string): string {
  if (!path || path.startsWith("/") || path.startsWith("\\") || path.includes(":")) {
    throw new Error(labels.invalidPath);
  }
  const normalized = normalizePath(path);
  if (!normalized) throw new Error(labels.invalidPath);
  const encoded = normalized.split("/").map((segment) => encodeURIComponent(segment)).join("/");
  const query = new URLSearchParams({
    [AGENTSPACE_MEDIA_RAW_PARAM]: AGENTSPACE_MEDIA_RAW_VALUE,
    [AGENTSPACE_MEDIA_CACHE_PARAM]: cacheKey,
  });
  return `${AGENTSPACE_MEDIA_FILE_PREFIX}${encoded}?${query.toString()}`;
}
