/** 主会话的协议目标引用。 */
export const MAIN_INPUT_TARGET = "main";
/** 多Agent默认全体可见的协议引用。 */
export const ALL_INPUT_CHARACTERS = "all-agents";
/** 等待输入接收回执的毫秒数，不是等待模型回复的预算。 */
export const INPUT_DELIVERY_TIMEOUT_MS = 30_000;
/** 额外保留的终态失败/未知材料条数上限。 */
export const INPUT_DELIVERY_NOTICE_LIMIT = 10;
/** 终态材料UTF-16字符单元上限，按两字节估算为24MiB。 */
export const INPUT_DELIVERY_CHARACTER_LIMIT = 12_582_912;
/** 终态正文预览和原因摘要的字符单元上限。 */
export const INPUT_DELIVERY_PREVIEW_LIMIT = 4096;
