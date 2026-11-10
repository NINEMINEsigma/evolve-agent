"""Agent context usage JSON storage constants."""

# 会话用量文件名；保留现有 JSON 存储位置。
TOKEN_USAGE_JSON_FILENAME: str = "token_usage.json"
# 按角色保存最近请求快照的 JSON 格式版本，不是 easysave key。
TOKEN_USAGE_JSON_VERSION: int = 2
# token 计数和修订号的上限，保证 JavaScript 安全整数精度。
TOKEN_USAGE_MAX_COUNTER: int = 9_007_199_254_740_991
