"""随意聊聊会话和历史压缩限制常量。"""

# ============================================================================
# 固定内置会话（随意聊聊）
# ============================================================================

# 随意聊聊会话的固定 session ID
COLLOQUY_SESSION_ID: str = "____buildin_colloquy__"

# 随意聊聊会话创建时写入并锁定的初始 loaded_toolsets。
# sandbox 管理工具集有意排除：随意聊聊会话可使用已有动态空间，但不可修改全局配置。
COLLOQUY_INITIAL_LOADED_TOOLSETS: tuple[str, ...] = (
    "archive", "code", "core", "cron", "dynamic", "extools",
    "filesystem", "frontend", "lsp", "progress", "shell",
)

# 压缩工具默认保留最近轮次数
COMPRESS_HISTORY_DEFAULT_KEEP_ROUNDS: int = 3

# 压缩工具保留轮次的最小值
COMPRESS_HISTORY_MIN_KEEP_ROUNDS: int = 1

# 压缩工具保留轮次的最大值
COMPRESS_HISTORY_MAX_KEEP_ROUNDS: int = 10

# 压缩工具要求的最小历史消息数
COMPRESS_HISTORY_MIN_MESSAGES: int = 10

# 工具链压缩：被压缩工具链重打包后的伪造工具调用名（不可调用，仅承载摘要配对）
COMPRESSED_TOOL_CHAIN_CALL_NAME: str = "CompressedToolChain"

# 工具链压缩：低于该文本体积（字符）的完整工具链不参与压缩，避免无收益的摘要调用
TOOL_CHAIN_COMPRESS_MIN_CHARS: int = 4000
