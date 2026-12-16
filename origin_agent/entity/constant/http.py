"""HTTP 请求和网络内容限制常量。"""

from enum import Enum

from .interagent import INTERAGENT_MCP_PATH


class GatewayErrorCode(str, Enum):
    """网关明确业务拒绝的稳定机器码；不表示未知内部故障。"""

    APPLICATION_STOPPING = "application_stopping"
    SESSION_NOT_FOUND = "session_not_found"
    SESSION_NOT_READY = "session_not_ready"
    SESSION_ROTATING = "session_rotating"
    SESSION_ARCHIVED = "session_archived"
    SESSION_BUSY = "session_busy"
    COLLOQUY_OPERATION_FORBIDDEN = "colloquy_operation_forbidden"
    SESSION_DELETING = "session_deleting"
    SESSION_TERMINATING = "session_terminating"
    CONTEXT_LIMIT_REVISION_CONFLICT = "context_limit_revision_conflict"
    GOAL_NOT_FOUND = "goal_not_found"
    GOAL_NOT_RUNNING = "goal_not_running"
    GOAL_ALREADY_RUNNING = "goal_already_running"
    GOAL_REVISION_CONFLICT = "goal_revision_conflict"
    GOAL_INVALID_REQUEST = "goal_invalid_request"
    GOAL_ACTOR_FORBIDDEN = "goal_actor_forbidden"
    GOAL_STALE_OPERATION = "goal_stale_operation"
    GOAL_TODO_NOT_FOUND = "goal_todo_not_found"
    GOAL_TODO_ASSOCIATED = "goal_todo_associated"
    GOAL_APPROVAL_UNAVAILABLE = "goal_approval_unavailable"
    FILE_CHANGES_BUSY = "file_changes_busy"
    MESSAGE_EDIT_REJECTED = "message_edit_rejected"
    MESSAGES_DELETE_REJECTED = "messages_delete_rejected"
    MESSAGE_DELETE_REJECTED = "message_delete_rejected"
    REGENERATE_REJECTED = "regenerate_rejected"
    REGENERATION_FAILED = "regeneration_failed"
    REGENERATION_INTERRUPTED = "regeneration_interrupted"
    HISTORY_INDEX_OUT_OF_RANGE = "history_index_out_of_range"
    INVALID_TAGS = "invalid_tags"
    MERGE_SOURCE_NOT_ARCHIVED = "merge_source_not_archived"
    SESSION_MERGE_REJECTED = "session_merge_rejected"
    INTERACTION_NOT_FOUND = "interaction_not_found"
    INTERRUPT_TIMEOUT = "interrupt_timeout"
    INTERRUPT_FAILED = "interrupt_failed"
    SHELL_NOT_FOUND = "shell_not_found"
    CRON_TASK_NOT_FOUND = "cron_task_not_found"
    DYNAMIC_ENDPOINT_NOT_FOUND = "dynamic_endpoint_not_found"
    DYNAMIC_ENDPOINT_TARGET_UNAVAILABLE = "dynamic_endpoint_target_unavailable"
    PROFILE_NOT_FOUND = "profile_not_found"
    MCP_CONFIG_NOT_EDITABLE = "mcp_config_not_editable"
    PROFILE_CONFLICT = "profile_conflict"
    METADATA_PROFILE_UNAVAILABLE = "metadata_profile_unavailable"
    METADATA_GENERATION_FAILED = "metadata_generation_failed"
    SANDBOX_INPUT_INVALID = "sandbox_input_invalid"
    SANDBOX_SPACE_CONFLICT = "sandbox_space_conflict"
    SANDBOX_SPACE_NOT_FOUND = "sandbox_space_not_found"
    SANDBOX_ACCESS_DENIED = "sandbox_access_denied"
    SANDBOX_SPACE_NAME_MISMATCH = "sandbox_space_name_mismatch"
    MEDIA_NOT_FOUND = "media_not_found"
    MEDIA_CONFLICT = "media_conflict"
    MEDIA_PREVIEW_INVALID = "media_preview_invalid"
    MEDIA_PREVIEW_UNSUPPORTED = "media_preview_unsupported"
    EXPORT_LIMIT = "export_limit"
    EXPORT_TIMEOUT = "export_timeout"
    EXPORT_CANCELLED = "export_cancelled"
    EXPORT_VIEWER_NOT_FOUND = "export_viewer_not_found"
    EXPORT_VIEWER_NOT_BUILT = "export_viewer_not_built"
    EXPORT_VIEWER_LIMIT = "export_viewer_limit"
    FILE_PICKER_TIMEOUT = "file_picker_timeout"
    DIRECTORY_PICKER_TIMEOUT = "directory_picker_timeout"
    FILE_PICKER_FAILED = "file_picker_failed"
    DIRECTORY_PICKER_FAILED = "directory_picker_failed"
    ROUTE_NOT_FOUND = "route_not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    HTTP_ERROR = "http_error"


# API端点组件的默认登记优先级；数值越小越先display，普通组件共用此值。
GATEWAY_API_DEFAULT_PRIORITY: int = 0
# 唯一末尾SPA组件保留的优先级；普通组件必须小于此值。
GATEWAY_API_FALLBACK_PRIORITY: int = 1000

# 新业务HTTP路径首段；只匹配完整首段，不匹配相似名称。
GATEWAY_BUSINESS_HTTP_PREFIXES: tuple[str, ...] = ("/api", "/dynamic", INTERAGENT_MCP_PATH)
# 前端产物和文件服务的既有禁止缓存头；调用方不得原地修改。
HTTP_NO_CACHE_HEADERS: dict[str, str] = {
    "Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache",
}
# 文件扩展名 → MIME 类型的唯一映射；优先于操作系统注册表，未登记格式再由标准库推断。
HTTP_MIME_TYPES: dict[str, str] = {
    # 文本与网页
    ".html": "text/html",
    ".htm": "text/html",
    ".css": "text/css",
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".json": "application/json",
    ".map": "application/json",
    ".webmanifest": "application/manifest+json",
    ".xml": "application/xml",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".log": "text/plain",
    ".csv": "text/csv",
    ".yaml": "application/yaml",
    ".yml": "application/yaml",
    ".toml": "application/toml",
    ".ini": "text/plain",
    ".cfg": "text/plain",
    ".conf": "text/plain",
    ".py": "text/x-python",
    # 图片
    ".png": "image/png",
    ".apng": "image/apng",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".jpe": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".heic": "image/heic",
    ".heif": "image/heif",
    # 音频与视频
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/opus",
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".webm": "video/webm",
    ".ogv": "video/ogg",
    ".mov": "video/quicktime",
    # 字体
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".eot": "application/vnd.ms-fontobject",
    # 其他常见静态资源
    ".pdf": "application/pdf",
    ".zip": "application/zip",
    ".gz": "application/gzip",
    ".wasm": "application/wasm",
}
# 未登记且标准库无法推断时使用的通用二进制 MIME。
HTTP_DEFAULT_MIME_TYPE: str = "application/octet-stream"
# 非 text/ 但需要 UTF-8 charset 的 MIME；结构化后缀 +json/+xml 由推断函数统一识别。
HTTP_TEXT_MIME_TYPES: frozenset[str] = frozenset({
    "application/json", "application/xml", "application/javascript",
    "application/yaml", "application/toml", "image/svg+xml",
})
# 导出HTTP断开观察间隔，单位秒，不改变导出请求整体预算。
GATEWAY_EXPORT_DISCONNECT_POLL_SECONDS: float = 0.25
