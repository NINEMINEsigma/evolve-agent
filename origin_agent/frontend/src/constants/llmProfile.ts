import type { LlmProfile } from "../types";

export const DEFAULT_SOUL_FILE = "SOUL.md";
const SOUL_FILE_PREFIX = "SOUL_";
const SOUL_FILE_SUFFIX = ".md";

export function isSoulFileName(value: unknown): value is string {
  return typeof value === "string" && (value === DEFAULT_SOUL_FILE || (
    value.startsWith(SOUL_FILE_PREFIX) && value.endsWith(SOUL_FILE_SUFFIX)
    && value.length > SOUL_FILE_PREFIX.length + SOUL_FILE_SUFFIX.length
    && !/[\/\\:\x00-\x1f\x7f]/.test(value)
  ));
}

/** 新建 Profile 的默认值；每次编辑必须复制，不修改共享对象。 */
export const EMPTY_LLM_PROFILE: Readonly<LlmProfile> = {
  name: "", llm_client_name: "openai_client", base_url: "", model: "", api_key: "",
  temperature: 1, max_output_tokens: 65536, reasoning_effort: "low", max_context_tokens: 1024000,
  default_headers: {}, client_kwargs: {},
  force_read_media_as_user: false,
  vision_image_profile: null, audio_profile: null, vision_video_profile: null, soul_file: DEFAULT_SOUL_FILE,
};

/** Common provider-facing reasoning effort values; validation belongs to the provider or protocol. */
export const LLM_REASONING_EFFORT_OPTIONS = ["none", "minimal", "low", "medium", "high", "xhigh", "max"] as const;

/** 数字草稿字段，编辑期间保留原始字符串。 */
export const LLM_NUMERIC_FIELDS = ["temperature", "max_output_tokens", "max_context_tokens"] as const;
/** JSON fields remain text while editing. */
export const LLM_JSON_FIELDS = ["default_headers", "client_kwargs"] as const;
/** 完整字段清单，用于无密钥输出的内存比较。 */
export const LLM_PROFILE_FIELDS = Object.keys(EMPTY_LLM_PROFILE) as (keyof LlmProfile)[];
/** 顶部模型菜单尺寸，单位 px。 */
export const MODEL_MENU = { WIDTH: 360, MAX_HEIGHT: 420, VIEWPORT_MARGIN: 8, ANCHOR_GAP: 6, MIN_TARGET: 44 } as const;
