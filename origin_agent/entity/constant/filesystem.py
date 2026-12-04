"""物理文件系统与文件工具的 I/O 常量。"""

# 物理文件分页读取的默认行数；工具可另行限制展示行数。
FILESYSTEM_READ_DEFAULT_LINES: int = 100

# Windows 原子替换的总尝试次数，包含首次执行。
FILESYSTEM_ATOMIC_REPLACE_ATTEMPTS: int = 5

# Windows 原子替换指数退避的首次等待时长，单位为秒。
FILESYSTEM_ATOMIC_REPLACE_INITIAL_DELAY_SECONDS: float = 0.005

# 普通原子文本写入的默认同级临时文件后缀。
FILESYSTEM_ATOMIC_TMP_SUFFIX: str = ".tmp"

# 内部候选及嵌套产物的兼容标记；保留历史字面量，不表示逻辑命名空间或运行时配置。
FILESYSTEM_INTERNAL_ATOMIC_TMP_SUFFIX: str = ".agentspace.tmp"

# ============================================================================
# 文件系统 I/O 限制
# ============================================================================

# Write 工具内容上限（overwrite 和 append 共用）
WRITE_FILE_MAX_CHARS: int = 100000

# PatchEdit 工具内容上限
EDIT_FILE_MAX_CHARS: int = 100000

# Read 工具单次读取最大行数（硬上限）
READ_FILE_MAX_LINES: int = 2000

# Read 工具默认返回行数
READ_FILE_DEFAULT_LIMIT: int = 100

# Read 每行正文默认 Unicode 码点上限，不含行尾换行符和截断标识
READ_FILE_DEFAULT_MAX_LINE_CHARS: int = 1000

# 文本长行展示截断标识（含前导空格），不属于源行正文
TEXT_PREVIEW_LINE_TRUNCATION_MARKER: str = " ... [truncated]"

# Read 的既有截断标识名称，与其他文本预览共用同一字面量
READ_FILE_LINE_TRUNCATION_MARKER: str = TEXT_PREVIEW_LINE_TRUNCATION_MARKER

# Write 截断时返回的尾部字符数 — 用于作为 PatchEdit 的 old_string 或继续追加
WRITE_FILE_TRUNCATION_TAIL: int = 25

# 文件类型嗅探采样字节数 — 通过检查前 N 字节中是否含空字节判断是否为文本文件
FILE_SNIFF_BYTES: int = 4096

# Read 自动查找的同级元数据文件后缀
META_FILE_SUFFIX: str = ".meta"

# Read 与 ReadForward 共同支持的图片 MIME；按精确字符串匹配，不做额外归一化
READ_IMAGE_MIME_TYPES: frozenset[str] = frozenset({
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "image/bmp",
    "image/tiff",
    "image/svg+xml",
})

# Read 与 ReadForward 共同支持的音频 MIME；保持现有 wav/mp3 协议范围
READ_AUDIO_MIME_TYPES: frozenset[str] = frozenset({
    "audio/wav",
    "audio/mpeg",
    "audio/mp3",
})

# Read 与 ReadForward 共同支持的视频 MIME；保持现有 mp4 协议范围
READ_VIDEO_MIME_TYPES: frozenset[str] = frozenset({"video/mp4"})

# 单个图片文件读取上限，单位为字节（20 MiB）
READ_IMAGE_MAX_BYTES: int = 20 * 1024 * 1024

# 单个音频文件读取上限，单位为字节（25 MiB）
READ_AUDIO_MAX_BYTES: int = 25 * 1024 * 1024

# 单个视频文件读取上限，单位为字节（50 MiB）
READ_VIDEO_MAX_BYTES: int = 50 * 1024 * 1024

# 音频 MIME 到正式音频块 format 的映射；调用方只读使用
READ_AUDIO_FORMAT_BY_MIME: dict[str, str] = {
    "audio/wav": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
}
