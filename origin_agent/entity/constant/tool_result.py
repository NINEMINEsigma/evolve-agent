"""Constants for typed tool content and its external protocol adapters."""

# 嵌入用户消息仅展开到承载工具结果，模板字段只替换来源元信息。
EMBEDDED_USER_MESSAGE_START = (
    "[Embedded user message]\n"
    "Sender: {character_name}\nSource: {source}\nTimestamp: {timestamp}\n"
    "Visible characters: {visible_characters}\nResponse characters: {response_characters}\n"
)
EMBEDDED_USER_MESSAGE_END = "[End embedded user message]"

# 调用元信息只在请求边界编码一次，不混入工具业务数据。
TOOL_CALL_META_PREFIX = "Tool call metadata: "

# MCP 二进制结果允许的 MIME；这表示可建模范围，实际发送仍由模态能力决定。
MCP_IMAGE_MIME_TYPES: frozenset[str] = frozenset({
    "image/png", "image/jpeg", "image/webp", "image/gif",
    "image/bmp", "image/tiff", "image/svg+xml",
})
MCP_AUDIO_MIME_FORMATS: dict[str, str] = {
    "audio/wav": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
}
MCP_VIDEO_MIME_TYPES: frozenset[str] = frozenset({"video/mp4"})

# 媒体纯文本投影只包含引用信息，不包含 URL 或 Base64 载荷。
TOOL_MEDIA_REFERENCE_TEMPLATE = "[{media_type} media: id={media_id}; source={source_path}]"

# MCP 元信息块的字段名，避免转换入口重复散落协议字符串。
MCP_CONTENT_INDEX_FIELD = "mcp_content_index"
MCP_RESULT_META_FIELD = "mcp_result_meta"
