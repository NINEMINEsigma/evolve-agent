import type { AgentspaceMediaSourceLease } from "../types";
import { AGENTSPACE_MEDIA_HEAD_TIMEOUT_MS } from "../constants/agentspaceMedia";
import labels from "../components/agentspace/mediaLabels.json";
import { buildAgentspaceMediaUrl } from "../utils/agentspaceMedia";
import { AgentspaceApiError } from "./agentspaceApi";
import { fetchWithTimeout } from "./fetchWithTimeout";
import { decodeHttpErrorBody } from "./httpErrors";

export async function acquireAgentspaceMediaSource(
  path: string,
  cacheKey: string,
  signal: AbortSignal,
): Promise<AgentspaceMediaSourceLease> {
  const url = buildAgentspaceMediaUrl(path, cacheKey);
  const response = await fetchWithTimeout(url, { method: "HEAD", cache: "no-store", signal }, {
    timeoutMs: AGENTSPACE_MEDIA_HEAD_TIMEOUT_MS,
    phase: "Agentspace media preview",
  });
  signal.throwIfAborted();
  if (!response.ok) throw new AgentspaceApiError(decodeHttpErrorBody(response.status, ""));
  const length = response.headers.get("Content-Length");
  const size = length === null ? null : Number(length);
  if (length !== null && (!/^\d+$/.test(length) || !Number.isSafeInteger(size) || size! < 0)) {
    throw new Error(labels.invalidSize);
  }
  return {
    url,
    mimeType: response.headers.get("Content-Type") ?? "",
    size,
    // 正式预览直接使用同源文件URL，不持有Blob或完整媒体字节。
    release() {},
  };
}
