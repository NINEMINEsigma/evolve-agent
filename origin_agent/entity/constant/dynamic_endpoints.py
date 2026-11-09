"""Dynamic endpoint storage, delivery, and address constants."""

# 新格式独立文件名；旧dynamic_endpoints.json仅作为只读兼容来源。
DYNAMIC_ENDPOINTS_V2_STORE_FILENAME: str = "dynamic_endpoints.v2.json"
# JSON根对象的版本号；加载时还须检查原始值确为整数。
DYNAMIC_ENDPOINTS_SCHEMA_VERSION: int = 2
# 动态端点输入的固定来源标识，不改变既有消息协议。
DYNAMIC_ENDPOINT_SOURCE: str = "dynamic-endpoint"
# 回环地址只能供与Gateway位于同一机器的调用方使用。
DYNAMIC_ENDPOINT_LOCAL_URL_NOTE: str = (
    "This absolute URL is for callers on the Gateway machine only. "
    "Browser widgets should use the relative url. Remote callers must use "
    "the server's actual IP address or domain with that already-encoded path."
)
# 配置地址不代表已推断代理、HTTPS或外部可达性。
DYNAMIC_ENDPOINT_CONFIGURED_URL_NOTE: str = (
    "This absolute URL uses the configured Gateway host. Browser widgets "
    "should use the relative url. Remote or proxied deployments must use "
    "their actual public origin with that already-encoded path."
)
# 已接收输入的目标失效时，保存事实并明确没有启动替代响应者。
DYNAMIC_ENDPOINT_TARGET_UNAVAILABLE_STATUS: str = (
    "Dynamic endpoint input for Agent '{character_name}' was saved, but no "
    "response was started because that Agent is unavailable in this session."
)
