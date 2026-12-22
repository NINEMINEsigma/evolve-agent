"""Constants for the trusted-LAN interagent MCP boundary."""

from enum import Enum


# 互联MCP复用网关监听端口，路径不含结尾斜杠。
INTERAGENT_MCP_PATH: str = "/mcp"
# 对外MCP服务的稳定名称。
INTERAGENT_MCP_SERVER_NAME: str = "evolve-agent-interagent"
# 主Agent沟通端点在其会话和角色内使用的固定名称。
INTERAGENT_ENDPOINT_NAME: str = "interagent"
# 同实例通信工具集与定向输入来源，不依赖动态端点注册。
INTERAGENT_TOOLSET_NAME: str = "interagent"
INTERAGENT_MESSAGE_SOURCE: str = "interagent"
# 本地投递工具与完整对话读取工具的名称。
INTERAGENT_SEND_MESSAGE_TOOL: str = "SendSessionMessage"
INTERAGENT_READ_CONVERSATION_TOOL: str = "ReadSessionConversation"

# 对外工具的稳定协议名称集中定义，工具实例由启动发现。
INTERAGENT_LIST_SESSIONS_TOOL: str = "ListSessions"
INTERAGENT_SESSION_USAGE_TOOL: str = "GetSessionUsage"
INTERAGENT_LIST_ENDPOINTS_TOOL: str = "ListDynamicEndpoints"
INTERAGENT_ENSURE_ENDPOINT_TOOL: str = "EnsureCommunicationEndpoint"
INTERAGENT_READ_SESSION_TOOL: str = "ReadSession"
# 新建固定YOLO审批的普通主会话，可选择模型配置和归档来源。
INTERAGENT_CREATE_SESSION_TOOL: str = "CreateSession"
# 停止并终结主会话，保留归档History。
INTERAGENT_TERMINATE_SESSION_TOOL: str = "TerminateSession"
# 查询全部已登记模型配置名，不返回配置正文或密钥。
INTERAGENT_LIST_LLM_PROFILES_TOOL: str = "ListLLMProfiles"

# 历史每页默认条数与硬上限，单位为展开后的对话和系统状态条数。
INTERAGENT_HISTORY_DEFAULT_LENGTH: int = 10
INTERAGENT_HISTORY_MAX_LENGTH: int = 100
# 发送方声明的服务监听端口范围，不使用临时连接来源端口。
INTERAGENT_MIN_SERVICE_PORT: int = 1
INTERAGENT_MAX_SERVICE_PORT: int = 65535


class InteragentErrorCode(str, Enum):
    """MCP-specific errors; existing session errors retain GatewayErrorCode."""

    # 输入不符合工具参数或动态投递字段组合契约。
    INVALID_ARGUMENT = "invalid_argument"
    # 完整端点身份冲突；缺失端点复用网关既有错误码。
    ENDPOINT_CONFLICT = "endpoint_conflict"
    # 已上报Runtime的意外失败，对外不泄露异常详情。
    INTERNAL_ERROR = "internal_error"
