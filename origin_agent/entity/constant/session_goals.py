"""Session TODO and goal storage, protocol and per-operation budgets."""

# 每个主会话的目标根文件及其首次格式版本；类型版本与存储key独立维护。
SESSION_GOALS_ES_FILENAME = "goals.es"
SESSION_GOALS_ES_KEY = "v1"
SESSION_GOALS_TYPE_VERSION = "v1"
# 自动延续提交记录保存在sessions根的独立目录，不属于会话索引。
SESSION_GOAL_TRANSFERS_DIR_NAME = "_goal_transfers"
SESSION_GOAL_TRANSFER_ES_KEY = "v1"
SESSION_GOAL_TRANSFER_TYPE_VERSION = "v1"
SESSION_GOAL_TRANSFER_SUFFIX = ".es"
# 目标、TODO及提交记录的服务端身份：32位小写十六进制UUID。
SESSION_GOAL_ID_PATTERN = r"[0-9a-f]{32}"
# 单字段字符数上限，不是目标执行预算；超限拒绝，不截断持久原文。
GOAL_TITLE_MAX_CHARS = 256
GOAL_CONTENT_MAX_CHARS = 8000
GOAL_NOTE_MAX_CHARS = 16000
GOAL_REPORT_MAX_CHARS = 128000
# 单次变更条数与读取页大小，不限制持久日志总条数。
GOAL_MUTATION_MAX_ITEMS = 100
GOAL_PAGE_DEFAULT_LIMIT = 50
GOAL_PAGE_MAX_LIMIT = 100
# 每请求状态提示的展示预算；超出部分由读取工具取得。
GOAL_PROMPT_MAX_ITEMS = 20
GOAL_PROMPT_MAX_CHARS = 8000
GOAL_PROMPT_TRUNCATION_MARKER = "[truncated; use ReadGoal or ReadTodos for full content]"
# 正式自动输入的来源与模板，角色名沿用SYSTEM_CHARACTER_NAME。
GOAL_MESSAGE_SOURCE = "goal"
GOAL_CONTINUE_TEMPLATE = "messages/goal_continue.txt"
GOAL_STATE_TEMPLATE = "messages/goal_state.txt"
GOAL_PROMPT_START = "<session_goal_state>"
GOAL_PROMPT_END = "</session_goal_state>"
# 系统关闭原因与失效输入说明，不伪造Agent报告。
GOAL_USER_CANCEL_REASON = "Cancelled by the user."
GOAL_SHUTDOWN_REASON = "Interrupted because the application is shutting down."
GOAL_RECOVERY_REASON = "Interrupted after the previous application instance exited."
GOAL_TERMINATION_REASON = "Cancelled because the session is being terminated."
GOAL_DELETION_REASON = "Cancelled because the session is being deleted."
GOAL_STALE_INPUT_MESSAGE = "This goal continuation is no longer valid. Do not resume the closed or transferred goal."
GOAL_TRANSFER_ABORT_REASON = "Interrupted because session continuation was not committed."
# 目标HTTP静态summary路径需排在动态goal_id路径之前。
GOAL_SUMMARY_API_PRIORITY = -10
