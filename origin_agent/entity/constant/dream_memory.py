"""Bounds and paths for automatic Dream Memory review."""

# 共享记忆在工作空间中的相对目录及五个固定摘要。
DREAM_MEMORY_DIRECTORY = "dream-memory"
DREAM_MEMORY_SUMMARY_FILE = "MEMORY.md"
DREAM_MEMORY_REGIONS = ("profile", "people", "topics", "lessons", "events")
DREAM_MEMORY_MOD_PATH = "custom_mods:DreamMemory/MOD.md"
# 素材总字符数、单条文字字符数、单个摘要文件 UTF-8 字节数。
DREAM_MEMORY_TRANSCRIPT_LIMIT = 12_000
DREAM_MEMORY_MESSAGE_LIMIT = 2_000
DREAM_MEMORY_SUMMARY_MAX_BYTES = 8_192
# 单条提醒正文字符数、一次合并可替换的旧条目数、模型调用等待上限（秒）。
DREAM_MEMORY_NOTE_LIMIT = 160
DREAM_MEMORY_REPLACE_LIMIT = 8
DREAM_MEMORY_REVIEW_TIMEOUT = 30
# 审查期间允许暴露的文件系统工具；实际路径仍由文件工具白名单复核。
DREAM_MEMORY_REVIEW_TOOL_NAMES = frozenset({"Read", "Write", "PatchEdit", "Delete"})
DREAM_MEMORY_LOGICAL_PREFIX = "ws:dream-memory/"
