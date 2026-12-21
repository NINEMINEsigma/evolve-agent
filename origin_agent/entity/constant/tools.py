"""Tool registration protocol and built-in discovery scope."""

# 按原发现顺序扫描的 buildin_tools 子包；顺序用于保持工具覆盖语义。
BUILTIN_TOOL_PACKAGES: tuple[str, ...] = (
    "buildin_tools.tools",
    "buildin_tools.extools",
    "buildin_tools.multiagenttools",
    "buildin_tools.automation",
    "buildin_tools.browser",
)

# MCP 管理工具单独显式注册，远程工具由 MCPSystem 初始化。
MCP_TOOL_MODULE: str = "component.mcp_tools"

# 工具模块的唯一对象声明名称。
TOOLSET_DECLARATION_NAME: str = "TOOLSET"

# 新会话默认加载的工具集名称；会话记录持久化完整的 loaded_toolsets 字段。
DEFAULT_LOADED_TOOLSET_NAME: str = "core"

# 包入口与注册表实现不作为工具模块扫描。
TOOL_DISCOVERY_EXCLUDED_FILENAMES: frozenset[str] = frozenset({"__init__.py", "registry.py"})

# 工具执行链路注入 args 的内部键（分发层注入 _session_id，审批执行器注入
# _pre_approved / _approval_action）。下发给外部 MCP server 前必须剥离
# （严格 schema 的服务端会拒收未知属性）；内置工具 handler 依赖主动读取
# 这些键，禁止在公共分发层移除。
TOOL_INTERNAL_ARG_KEYS: frozenset[str] = frozenset({
    "_session_id",
    "_pre_approved",
    "_approval_action",
})
