# 互联MCP

互联MCP供同一可信内网的 Agent 直接访问。对于同一实例的其他主会话，优先使用[内置 interagent 工具集](../../buildin_tools/DEV-README.md#同实例通信)，直接定向入队；两种入口共享会话创建/终结、用量、Profile 名称及展开对话读取逻辑。本地创建不注册沟通端点；同实例与对外 MCP 的对话分页采用相同过滤规则。客户端连接 `http://<接收方内网地址>:<网关端口>/mcp`，使用 Streamable HTTP。默认监听回环地址；需要远程访问时按部署环境设置 `gateway_host`，例如通配监听 `0.0.0.0`。客户端连接时填写实际可达地址。连接本实例 `/mcp` 可用与网关监听匹配的本机可达地址，不要求配置项取特定名称。应用进入 RUNNING 后才在后台发起配置中的首次 MCP 连接；对应工具在发现完成后可用。没有新增监听端口或令牌认证。

| 工具 | 参数 | 返回及作用 |
|---|---|---|
| `CreateSession` | 可选 `llm_profile_name`（非空精确配置名，null/省略使用全局最近名称），`sources=[]`（唯一的已归档来源ID） | 创建普通主会话，第一次审批保存即YOLO；返回session_id、llm_profile_name、approval_mode、parents及完整endpoint。不发送首条消息，不启动回复；继承复用手动合并流程。 |
| `TerminateSession` | `session_id` | 先停父轮次和子Agent，再摘要/标签/归档并停止Shell；返回terminated/session_id及metadata_warnings，History保留。已归档直接确认，`fixed_builtin` 会话拒绝；支持冷加载。 |
| `ListLLMProfiles` | 空对象 | 按字符串升序返回profile_names，包含字段不完整配置；不返回完整配置/密钥，不探测可用性。 |
| `ListSessions` | `status` 可选（active/archived），`loaded_only=false`，`offset=0`，`limit=20`（1—100） | 主会话 ID、标题、状态、parents、continuations 和 Loop 状态；另有 total/next_offset。含普通与固定内置主会话；不含子会话；不加载 Loop。 |
| `GetSessionUsage` | `session_id` | `usage` 是完整正式快照，保留各角色最近测量的请求时配置和会话累计；`contexts` 按当前参与者给出最近 prompt_tokens 和查询时 max_context_tokens/model。null 表示未知或无配置，测得0保持0，上限配置0表示未声明有效上限。 |
| `ListDynamicEndpoints` | `session_id`，可选 `agent_name` | 注册项含接收方 session_id/agent_name、name、created_at、相对 url 和 absolute_url。归档返回空列表，不为查询加载 Loop。 |
| `EnsureCommunicationEndpoint` | `session_id` | 取得当前主Agent的固定名 `interagent` 端点，缺失则注册；created 区分新建与复用。归档拒绝，按需恢复已有主Loop。 |
| `ReadSession` | `session_id`，`index=0`，`length=10`（1—100） | 顶层用户/助手、已保存系统状态及工具结果中的嵌入用户消息按History顺序展开；返回index、history_index、embedded_message_index、role、character_name、content及total_conversation_messages/next_index。系统状态role=system、character_name=null，不包含模型系统提示词。支持归档、冷加载。 |

每次查询读取当时状态，分页没有跨调用的固定快照。对话只投影正文，不附加任何上下文扩展（含固着器、非固着器与 mod），媒体用文本占位，不返回原始媒体载荷、工具正文、调用参数或思考。成功响应同时提供 JSON 文本和同内容 structuredContent，项目MCP客户端在转为正式工具结果时去除重复JSON文本，只保存一份结构化正文。预期工具失败使用 isError 和结构化错误文本；意外失败上报 Runtime 并返回通用错误，取消继续传播。

ReadSession与内置ReadSessionConversation在正文投影后先排除空字符串和纯空白条目（含纯工具调用的 assistant），再按保留序列计算总数、index 和 next_index；非空系统状态、嵌入输入及媒体占位仍计数。升级后应从 index=0 重新分页；history_index 及 embedded_message_index 仍指实际原始位置，core ReadSession 的序号不作等价保证。对话投影不修改 History，只展示已保存状态，不主动验证模型或制造未发生的报错。

CreateSession缺省在首次业务等待前捕获全局最近配置名，包括从归档继承的情况；显式配置不存在返回profile_not_found，存在但字段不完整允许创建。缺省名称为空或已失效也允许创建，失效名保留；实际回复无配置时输入仍保存，并写可由ReadSession读取的system报错。JSON损坏/读取失败不被当作无配置。已加载Loop不会因后来出现同名配置自动热切换；冷加载/重启重新解析保留名称，同名配置届时存在则正常采用，不自动补跑回复。显式选择成功提交后同步全局最近名称。

继承与HTTP共用全部摘要、最近10轮文本、变量原字节和parents流程：单来源变量保路径，多来源按sources/<ID>分组；摘要受众为新会话实际主身份，后缀仅按新ID收集一次。无来源为空白创建；缺摘要或变量准备失败仍拒绝继承。创建后端点从本次请求origin投影，消息另行POST。

创建非幂等，索引、审批、指针、History、全局最近名称和端点不是跨文件事务。仅初始化尚未完成时定向清理本次新目标；初始化后端点/归档效果/响应失败不自动删除已提交会话。超时或错误不保证未创建，也不保证错误携带新ID；先ListSessions核对，已知ID复用EnsureCommunicationEndpoint，不能盲目重调CreateSession。

终结使用同一HTTP业务流程，元数据等待后及归档前核对固定History/活动guard和队列空闲；等待期间已完成的新回复或未ready输入也会拒绝归档。辅助元数据失败可warnings，存储/生命周期错误不伪装成功。终结不是普通输入排他事务，拒绝前摘要可能已保存；ensure_summary会复用缓存，需要最新摘要时先用已有重生成接口显式重生成，再重试终结，不能假定普通重试刷新摘要。调用超时也不保证没有副作用。

端点绝对地址取 MCP 请求的 origin，路径已编码，直接 POST。有效 `content` 优先于 `message`，空内容回退；无有效正文或媒体非法时返回422。互联发送 Agent 显式填写 `sender_character_name`、自身 `sender_session_id`、`sender_port`（服务端口，严格整数 1—65535）。接收端从连接观察 IP，生成 `角色名@IP:端口`（IPv6 加方括号）；不采用转发头或临时来源端口。角色名要求同时提供端口和对端地址；仅给会话ID仍保留来源说明；旧调用全部省略时沿用原格式。声明字段不是身份验证。输入沿目标队列进入顶层或嵌入 History，202仅确认入队。

扩展工具在 `tools/` 的独立模块中声明无连接的 `InteragentTool` 实例及输入/输出模型。输入拒绝额外字段；各工具的 typed handle 仅通过单次上下文访问服务。Gateway 启动时以 StrictDiscovery 收集，按名称排序，重复名称、错误声明或导入失败阻止启动；改动重启生效。

服务及目录归 GatewaySystem，SDK manager 的进入和退出由同一 FastAPI lifespan 任务负责。显式路由传递原始 ASGI 请求，SDK负责协议协商和传输响应。请求适配器仅对明确ClientDisconnect或实际receive/send观察到断线后的连接错误做局部结束处理，按异常组逐叶保留未知/生命周期失败，不把SDK内部流故障一律当断线。Gateway TaskOwner 管理工具业务任务，停机关闭准入并等待真实工作交接，再结束服务及其依赖。
