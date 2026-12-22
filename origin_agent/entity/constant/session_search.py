"""会话读取与会话列表工具的分页限制。"""

# ReadSession 单次请求区间跨度硬上限（消息位置数，过滤空正文前）。
SESSION_READ_MAX_SPAN: int = 100

# ListSessions 每页默认返回的会话条数。
SESSION_QUERY_DEFAULT_LIMIT: int = 20

# ListSessions 每页允许返回的会话条数硬上限。
SESSION_QUERY_MAX_LIMIT: int = 100
