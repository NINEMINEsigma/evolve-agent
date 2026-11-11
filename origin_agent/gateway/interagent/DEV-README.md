# 互联MCP

互联MCP供同一可信内网的 Agent 直接访问。客户端连接 `http://<接收方内网地址>:<网关端口>/mcp`，使用 Streamable HTTP。默认监听回环地址；需要远程访问时按部署环境设置 `gateway_host`，例如通配监听 `0.0.0.0`。客户端连接时填写实际可达地址。没有新增监听端口或令牌认证。

| 工具 | 参数 | 返回及作用 |
|---|---|---|
| `ListSessions` | `status` 可选（active/archived），`loaded_only=false`，`offset=0`，`limit=20`（1—100） | 主会话 ID、标题、状态、parents、continuations 和 Loop 状态；另有 total/next_offset。含普通、随意聊聊、多Agent模式主会话；不加载 Loop。 |
| `GetSessionUsage` | `session_id` | `usage` 是完整正式快照，保留各角色最近测量的请求时配置和会话累计；`contexts` 按当前参与者给出最近 prompt_tokens 和查询时 max_context_tokens/model。null 表示未知或无配置，测得0保持0，上限配置0表示未声明有效上限。 |
| `ListDynamicEndpoints` | `session_id`，可选 `agent_name` | 注册项含接收方 session_id/agent_name、name、created_at、相对 url 和 absolute_url。归档返回空列表，不为查询加载 Loop。 |
| `EnsureCommunicationEndpoint` | `session_id` | 取得当前主Agent的固定名 `interagent` 端点，缺失则注册；created 区分新建与复用。归档拒绝，按需恢复已有主Loop。 |
| `ReadSession` | `session_id`，`index=0`，`length=10`（1—100） | 顶层用户/助手消息及工具结果中的嵌入用户消息按 History 顺序展开；返回 index、history_index、embedded_message_index、role、character_name、content，以及 total_conversation_messages/next_index。支持归档、冷加载；序号可能与内置 ReadSession 不同。 |

每次查询读取当时状态，分页没有跨调用的固定快照。对话保留已保存的适用后缀，媒体用文本占位，不返回原始媒体载荷、工具正文、调用参数或思考。成功响应同时提供 JSON 文本和同内容 structuredContent，项目MCP客户端在转为正式工具结果时去除重复JSON文本，只保存一份结构化正文。预期工具失败使用 isError 和结构化错误文本；意外失败上报 Runtime 并返回通用错误，取消继续传播。

端点绝对地址取 MCP 请求的 origin，路径已编码，直接 POST。有效 `content` 优先于 `message`，空内容回退；无有效正文或媒体非法时返回422。互联发送 Agent 显式填写 `sender_character_name`、自身 `sender_session_id`、`sender_port`（服务端口，严格整数 1—65535）。接收端从连接观察 IP，生成 `角色名@IP:端口`（IPv6 加方括号）；不采用转发头或临时来源端口。角色名要求同时提供端口和对端地址；仅给会话ID仍保留来源说明；旧调用全部省略时沿用原格式。声明字段不是身份验证。输入沿目标队列进入顶层或嵌入 History，202仅确认入队。

扩展工具在 `tools/` 的独立模块中声明无连接的 `InteragentTool` 实例及输入/输出模型。输入拒绝额外字段；各工具的 typed handle 仅通过单次上下文访问服务。Gateway 启动时以 StrictDiscovery 收集，按名称排序，重复名称、错误声明或导入失败阻止启动；改动重启生效。

服务及目录归 GatewaySystem，SDK manager 的进入和退出由同一 FastAPI lifespan 任务负责。显式路由传递原始 ASGI 请求，SDK负责协议协商和传输响应。请求适配器仅对明确ClientDisconnect或实际receive/send观察到断线后的连接错误做局部结束处理，按异常组逐叶保留未知/生命周期失败，不把SDK内部流故障一律当断线。Gateway TaskOwner 管理工具业务任务，停机关闭准入并等待真实工作交接，再结束服务及其依赖。
