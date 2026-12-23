"""RunScript 工具、输入来源及单次调用预算。"""
from enum import StrEnum

# 工具注册名、定向输入来源、临时脚本逻辑目录（不自动删除）。
RUN_SCRIPT_NAME = "RunScript"
SCRIPT_RESULT_SOURCE = "script_result"
SCRIPT_TEMP_DIRECTORY = "ws:.temp/scripts/python"

# 脚本各版本的 UTF-8 字节上限、编辑条数和命令行参数条数及总字节上限。
SCRIPT_MAX_BYTES = 64 * 1024
SCRIPT_MAX_EDITS = 32
SCRIPT_MAX_ARGS = 64
SCRIPT_MAX_ARG_BYTES = 2048

# 工具等待、独立进程超时的默认值和两者共同的上限（毫秒）。
SCRIPT_WAIT_MS = 5000
SCRIPT_TIMEOUT_MS = 300000
SCRIPT_MAX_MS = 3600000

# 单会话在途数；独立进程每路字节数或 Shell 合并字符数；每次排空字节数。
SCRIPT_SESSION_LIMIT = 4
SCRIPT_OUTPUT_LIMIT = 32768
SCRIPT_READ_CHUNK_BYTES = 8192


class ScriptErrorCode(StrEnum):
    """脚本运行终态的机器可读错误码。"""

    TIMEOUT = "timeout"
    NONZERO_EXIT = "nonzero_exit"
    LAUNCH_FAILED = "launch_failed"
    BINDING_CHANGED = "binding_changed"
    PROTOCOL_LOST = "protocol_lost"
    CANCELLED = "cancelled"
    PARSE_FAILED = "parse_failed"
    COMMAND_FAILED = "command_failed"
