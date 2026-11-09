import type { acquireAgentspaceMediaSource as acquireOriginal } from "@preview-original/agentspace-media-api";
import { readFile } from "@origin/services/agentspaceApi";
import { baseName } from "@origin/utils/agentspacePath";
import labels from "@origin/components/agentspace/mediaLabels.json";

export const acquireAgentspaceMediaSource: typeof acquireOriginal = async (path, _cacheKey, signal) => {
  signal.throwIfAborted();
  if (!baseName(path).toLowerCase().endsWith(".svg")) throw new Error(labels.previewUnsupported);
  // 读取当前虚拟正文，重命名或修改后仍从唯一模拟Store取得资源。
  const snapshot = await readFile(path, signal);
  signal.throwIfAborted();
  const blob = new Blob([snapshot.content], { type: "image/svg+xml" });
  const url = URL.createObjectURL(blob);
  let released = false;
  return {
    url, mimeType: blob.type, size: blob.size,
    release() {
      if (released) return;
      released = true;
      URL.revokeObjectURL(url);
    },
  };
};
