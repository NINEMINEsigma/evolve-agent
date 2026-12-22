"""Session context-limit settings and automatic compression constants."""

# 主会话超限处理设置的独立持久化文件名、key 与类型稳定名版本。
SESSION_CONTEXT_LIMIT_FILENAME: str = "context_limit.es"
SESSION_CONTEXT_LIMIT_ES_KEY: str = "v1"
SESSION_CONTEXT_LIMIT_TYPE_VERSION: str = "v1"

# 修订号上限：JavaScript 可精确表示的最大整数，避免传输后丢失版本精度。
MAX_CONTEXT_LIMIT_REVISION: int = 9007199254740991

# 主会话上下文预算：输出预留最多 200000 token，按有效输出上限的十分之一计算。
CONTEXT_OUTPUT_RESERVE_CAP: int = 200_000
CONTEXT_OUTPUT_RESERVE_DIVISOR: int = 10
# 每次预算判定额外保留的安全余量，单位为 token。
CONTEXT_BUDGET_MARGIN: int = 5_000

# 自动滑窗压缩以最早约 30% 的消息为目标，在完整轮次边界切分。
CONTEXT_COMPRESSION_RATIO: float = 0.3

# 自动压缩开始、成功及业务阻断的通用用户提示模板路径。
CONTEXT_COMPRESSION_STARTED_TEMPLATE: str = "messages/context_compression_started.txt"
CONTEXT_COMPRESSION_DONE_TEMPLATE: str = "messages/context_compression_done.txt"
CONTEXT_COMPRESSION_BLOCKED_TEMPLATE: str = "messages/context_compression_blocked.txt"

# 工具结果上下文占用提醒：最新完成请求测量越过这些整数百分比时，每个阈值触发一次内嵌提醒。
CONTEXT_USAGE_REMINDER_THRESHOLDS: tuple[int, ...] = (50, 75)
# 运行时自动提醒的来源标识，区别于真实用户、互联或子 Agent 输入。
CONTEXT_USAGE_REMINDER_SOURCE: str = "context_usage"
# 提醒正文模板路径；占位符由本次测量与触发阈值填充。
CONTEXT_USAGE_REMINDER_TEMPLATE: str = "messages/context_usage_reminder.txt"
