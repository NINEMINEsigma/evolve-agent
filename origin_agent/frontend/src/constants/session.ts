/** 固定内置会话（随意聊聊）的固定 ID；保护策略按会话 fixed_builtin 字段判断，不由此 ID 推断。 */
export const COLLOQUY_SID = "____buildin_colloquy__";

/** 会话 ID 截断长度 */
export const SID_SHORT_LEN = 8;    // 用于标题回退显示
export const SID_DISPLAY_LEN = 12;  // 用于完整显示回退
export const CONTENT_PREVIEW_LEN = 80; // 用于内容预览截断
