import type { AgentspaceMediaType } from "../types";

// 扩展名只决定展示入口，实际媒体编码是否可用由浏览器判断。
export const AGENTSPACE_MEDIA_EXTENSIONS: Readonly<Record<string, AgentspaceMediaType>> = {
  png: "image", jpg: "image", jpeg: "image", gif: "image", webp: "image",
  avif: "image", bmp: "image", ico: "image", svg: "image",
  mp3: "audio", wav: "audio", ogg: "audio", oga: "audio", flac: "audio",
  aac: "audio", m4a: "audio", opus: "audio", weba: "audio",
  mp4: "video", m4v: "video", webm: "video", ogv: "video", mov: "video",
};

// 仅限制媒体元信息HEAD等待，单位毫秒；不是下载或解码总期限。
export const AGENTSPACE_MEDIA_HEAD_TIMEOUT_MS = 15000;
export const AGENTSPACE_MEDIA_FILE_PREFIX = "/files/ws/";
export const AGENTSPACE_MEDIA_RAW_PARAM = "visual_raw";
export const AGENTSPACE_MEDIA_RAW_VALUE = "1";
export const AGENTSPACE_MEDIA_CACHE_PARAM = "preview_revision";
