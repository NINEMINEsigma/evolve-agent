"""Private protocol constants for the DeepSeek custom tools."""

# DeepSeek API 的版本路径，基地址已有该后缀时不重复追加。
DEEPSEEK_API_VERSION_PATH: str = "/v1"

# DeepSeek 网页搜索端点后缀，拼接在含版本号的基路径之后。
DEEPSEEK_SEARCH_ENDPOINT_PATH: str = "/tools/search"

# DeepSeek 网页抓取端点后缀，拼接在含版本号的基路径之后。
DEEPSEEK_FETCH_ENDPOINT_PATH: str = "/tools/fetch"

# DeepSeek 搜索词与原始问题的长度上限，单位为 Unicode 码点。
DEEPSEEK_SEARCH_QUERY_MAX_CHARS: int = 128

# DeepSeek 搜索默认返回的结果条数。
DEEPSEEK_SEARCH_COUNT_DEFAULT: int = 10

# DeepSeek 搜索最多返回的结果条数，最少为 1 条。
DEEPSEEK_SEARCH_COUNT_MAX: int = 50

# DeepSeek 抓取目标 URL 的长度上限，单位为 Unicode 码点。
DEEPSEEK_FETCH_URL_MAX_CHARS: int = 8192

# DeepSeek HTTP 各 I/O 阶段空闲超时，以及搜索/抓取的总等待预算，单位为秒。
DEEPSEEK_HTTP_TIMEOUT_SECONDS: float = 60.0

# 多媒体工具端点后缀，继续复用 Profile 的基地址和 Bearer 鉴权。
DEEPSEEK_OCR_ENDPOINT_PATH: str = "/tools/ocr"
DEEPSEEK_ASR_ENDPOINT_PATH: str = "/tools/asr"
DEEPSEEK_TTS_ENDPOINT_PATH: str = "/tools/tts"

# 官方上传大小上限，单位为字节；文件实际格式由服务端判断。
DEEPSEEK_OCR_MAX_BYTES: int = 100 * 1024 * 1024
DEEPSEEK_ASR_MAX_BYTES: int = 8 * 1024 * 1024

# 客户端等待预算，单位为秒；OCR 的 180 秒服务期限另留 30 秒传输余量。
DEEPSEEK_OCR_TIMEOUT_SECONDS: float = 210.0
# ASR 的 600 秒上传期限另留 60 秒识别与返回余量，不代表服务端识别 SLA。
DEEPSEEK_ASR_TIMEOUT_SECONDS: float = 660.0
# TTS 客户端最多等待 30 分钟，独立于服务端生成音频的时长限制。
DEEPSEEK_TTS_TIMEOUT_SECONDS: float = 1800.0

# 官方支持的识别用途、音色和 HTTP 音频格式；首项为工具默认值。
DEEPSEEK_OCR_PURPOSES: tuple[str, ...] = ("text_recognition", "rich_layout_recognition")
DEEPSEEK_TTS_VOICES: tuple[str, ...] = ("stella", "tide")
DEEPSEEK_TTS_FORMATS: tuple[str, ...] = ("wav", "pcm")

# 官方 TTS 限制：UTF-8 JSON 请求体 64 KiB，计费字符 10000（汉字计 2）。
# Unicode 码点数只用作必要下界检查，精确计费字符判定交给服务端。
DEEPSEEK_TTS_MAX_CHARACTERS: int = 10000
DEEPSEEK_TTS_MAX_REQUEST_BYTES: int = 64 * 1024

# 工具侧音频接收上限为 128 MiB，不是服务端上限，不截断后伪报成功。
DEEPSEEK_TTS_MAX_RESPONSE_BYTES: int = 128 * 1024 * 1024
# 有界流式接收块，单位为字节。
DEEPSEEK_HTTP_CHUNK_BYTES: int = 64 * 1024
