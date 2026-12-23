# gateway/ — 网络边界与主会话管理

本包提供 HTTP、WebSocket、会话索引与运行中 Loop 管理。GatewaySystem 和 SessionManager 分别注册在 IGatewaySystem/ISessionManager；chat.py 的同名 SessionManager 只管理磁盘元数据，不是第二个 System。

## 模块职责

| 模块 | 职责 |
|---|---|
| system.py | 唯一 FastAPI/uvicorn/socket、路由 TaskOwner、API组件、导出和互联MCP叶服务 |
| interagent/、dynamic_input.py | 互联MCP工具发现与协议边界、动态端点输入准备 |
| lifecycle.py | GatewayAdmission、真实启动 ready 跟踪 |
| server.py | build_router_app 工厂，无全局 router、端点或通知兼容导出 |
| apis/ | 按类型发现的 APIComponent，每个端点类独立文件 |
| api_routes.py、http_boundary.py | 重复路由检查、业务准入、标准校验和业务错误 |
| api_support/、notifications.py、frontend_assets.py | 共享前置条件/投影、通知、静态产物路径/hash；MIME 统一使用 `util.media_files.guess_file_media_type` |
| message_router.py | 聊天WS分发、同步输入登记与后台准备 |
| session_manager.py | 已加载/退役主Loop、队列交接、删除标记、目标服务 |
| session_lifecycle.py | HTTP/MCP/内置工具共用的无状态主会话创建、归档继承和终结编排，真实请求归各自入口 Owner |
| session_queries.py | 互联 MCP 与同实例通信共享主会话用量及 Profile 名称查询 |
| chat.py、session_projection.py | 主索引、严格提交/恢复、parents关系视图 |

API实例无运行时构造副作用，启动按确定性顺序发现、绑定、展示，再校验路由。SPA最后，重复装配失败，不热加载。具体约束与扩展步骤见 [端点文档](apis/DEV-README.md)。

## 准入、错误与生命周期

新 /api、/dynamic、/mcp 完整首段请求在正文读取前经原生ASGI中间件要求 RUNNING，包括只读查询和新SSE。前置503含 request_accepted=false；在途停止503不提供未提交保证。public文件、health和WS采用各自规则，业务路径不能落入SPA返回200 HTML。

JSON语法/编码、字段、StrictBool、Path/Query范围错误统一标准422。导出 resource/verify 先有界读正文，超量413、超时408，再安全转换校验错误；不暴露原 body/bytes/input/ctx/url。明确业务拒绝返回非2xx和 detail:{code,message,...}，保留锁、版本、路径、导出proof等专属字段。未知异常交框架，不伪空、不按错误文字猜测、不转通用成功。HTTP异常回调先显式收窄 StarletteHTTPException，不注册通用 Exception 捕获器。

普通返回值保留嵌套 BaseModel；WS/SSE在实际发送边界序列化。文件/二进制保持原响应。空资源、选择器取消、Shell pending、垃圾桶/上传部分失败、元数据或广播 warnings 是正常结果，不统一变异常。

Gateway在自身awake内创建 FastAPI、socket 和唯一 serve task，禁用uvicorn信号安装，竞争真实ready、serve提前结束与30秒超时。纯端口占用为普通拒绝，混合清理失败不能报正常退出。System继承动态 runtime 查询，不缓存 Runtime。

Gateway 显式使用 `websocket_protocol.SerializedDrainWebSocketProtocol`，在 Uvicorn 的 `websockets` 传输协议上按物理连接串行化 `drain()`。业务帧与底层走 `drain()` 的关闭帧、心跳帧共享同一写缓冲等待，不按会话 ID 建锁；旋转改挂不改变锁的归属。锁覆盖实际等待直至返回、失败或取消，不改帧顺序、回执语义、消息大小限制或关闭码，不新增发送队列；底层异常原样传播。

关闭先 stop_accepting，保留旧输出；取消路由后台准备；History与反馈刷新后关闭连接，再停止服务。`connection_errors` 共享明确对端断连分类与可选WebSocket关闭：后台驱逐关闭和通知发送只处理连接类错误，未知异常/生命周期失败及混合异常组的未知成员继续传播，不把普通RuntimeError当断线。virtual_prepare_shutdown 在架构仍绑定时等待 Owner idle、真实 serve 终结和导出线程池close，真正framework钩子只核对准备结果。软窗口超时保留真实任务/句柄，不伪完成；必要准备失败保留依赖直至应用硬截止。失败awake也独立清理叶服务、socket、serve和Owner，原错误与清理错误并组。

## 输入登记与回执

MessageRouter.route 同步验证会话可写、字段、Profile及全部显式子目标，保序去重；可同步识别的非法目标整条拒绝，不能先登记主输入。主目标通过 `input_terminal.publish(event, ready=False)` 登记 sequence，再由 Gateway.spawn_work 执行配置准备、首条自动标题、客户端信息、子会话转发与回调安装。

含子目标的输入在登记前用 `parse_content_blocks` 解码为有序正式块；不合法的传输块沿原投递回执拒绝，不回显原载荷。后台将正式块转发给子会话，主目标的队列仍使用原传输正文。后台逐目标检查 SubAgentChatResult 与目标ID。子目标正常拒绝不撤销已登记主输入；内部错误/取消走原失败边界，登记记录在关闭时只落History。主输入终端 mark_ready 后发严格 user_message_delivery，关联 session_id/client_message_id和全部目标 accepted/rejected。归档、Profile/字段/目标、关闭拒绝同样关联原ID；无ID旧客户端仍收到ERROR。

主 accepted 表示队列登记，子 accepted 表示Inbox注入，不表示模型回应或持久化。专用回执序列化错误真实失败；明确断线只结束发送，不撤销ready或误触发Runtime失败。输入消费与投递回执是独立事实，不能由一个推断另一个。

require_tool_call 为单次 StrictBool，省略false，忙碌时固定false，只传主目标。强制要求只作用初始逻辑请求，主会话初始响应者各一次；不写History/Profile，不用于resume/续轮。活动复检不构成所有编辑操作的强事务锁。

## 聊天 WebSocket

用量统一为usage正式快照（version=2、revision、token_usage、agents映射），HISTORY_SYNC直接携带，实时SYSTEM.content携带含usage的对象；不再发送旧token_usage/context_tokens标量。握手、轮次、恢复、重新生成、旋转及历史编辑/删除成功响应复用Loop.get_usage_snapshot，角色null必须保留。agents顶层数组是当前已加载运行时 Agent 名单投影，与usage.agents不同。前端依sid/revision拒绝迟到快照；后端/前端/预览必须成组升级。query_sessions不增加用量字段或磁盘扫描；互联MCP的GetSessionUsage单独按需加载，返回正式快照与当前配置投影。

`/ws/chat?resume=<sid>` 无resume创建新会话，有resume恢复已有会话；不存在/删除中拒绝，不创建随机替代。该resume不同于REST恢复工具链。握手本身不应用浏览器尚未提交的Profile选择。WS连接准入允许STARTING/RUNNING，STOPPING以1001拒绝；每条新输入复检。

连接登记后全部初始化包在统一try/finally：失败不继续不完整握手；订阅清理失败也释放交互Future与连接登记，旧连接不能清理已接管的新连接。明确断线正常收尾，通用RuntimeError不能当断线。

握手发送 build_hash、server_info、权威审批模式、已应用主身份及 history_sync，并附Agentspace初始resync/locks与必要watcher_error。占用检查在WS接受前执行，已确认的resume会话可在接受后立即发History REST请求。history_sync仍报告活动、计数、名单和用量。MessageRouter在receive前bind_round_done_callback，重连无需发新消息即可收到 Loop 接续完成通知。

身份使用 SYSTEM.content.main_agent_identity，带owner/revision、角色及SOUL来源；头像REST必需session_id，只读已加载Loop，归档可读，不隐式恢复。响应含session_id/identity/main/characters，no-store。线程只接收同步捕获的身份、Sandbox和ID，不回查Loop。

`agents` 是当前已加载 Loop 的只读运行时 Agent 名单投影（主会话为主 Agent + 全部有效角色档案，不含持久化名单字段），无当前Loop则省略。身份发送await后重新查询当前Loop，同步捕获名单、processing、History数和用量再序列化。轮次同步的 processing 也取当前注册Loop，History/用量材料仍归来源轮次；身份通知省略agents不清旧名单。

| 上行类型 | 处理 |
|---|---|
| user_message | 登记与后台准备 |
| confirm_response、ask_response | 解析到FrontendSink交互Future |
| interrupt | 兼容入口，使用受Owner观察的输入终端 `InterruptInput` 派发；前端权威交互为HTTP |
| file_upload | 硬链接优先、copy2回退或Base64保存 |
| handsfree_mode、ping | 审批模式切换、心跳 |
| client_diagnostic | 脱敏传输诊断，只记warning，不调Loop或写History |

| 下行类型 | 契约 |
|---|---|
| system | 身份、状态、stream_meta和权威live→History行映射 |
| user_message、assistant_message | 回显或完整消息 |
| user_message_delivery | 逐目标投递回执 |
| stream_delta、stream_done | 正式类型化流；非空session_id/stream_id |
| tool_call、tool_result | 工具请求、正文、真实is_error、独立call_meta/embedded_messages |
| tool_calls_discarded | 按stream和调用ID移除执行前截断卡片 |
| history_sync | History数、processing、用量和名单，无正文 |
| history_updated | 非追加修改已保存，要求整体失效并重新加载 |
| subagent_update、task_progress | 独立子反馈与任务进度；子更新含发布序号、独立回复等待及正式用户行的上下文扩展 |
| agentspace_event | 聊天视觉文件事件 |
| llm_profile_changed、approval_profile_changed、metadata_profile_changed、modality_profile_changed | 配置权威更新 |
| confirm_request、ask_request、error、pong | 交互、错误、心跳 |

StreamDeltaEvent 的工具对象为顶层tool_call/tool_call_delta，参数增量不能提前当完整JSON。StreamDoneEvent缺content保留累计值，显式空串表示空正文；finish_reason开放。发送边界一次序列化，结束前刷新增量。工具结果媒体是块数组，不再次JSON编码；子更新外层result仍为JSON字符串，内部feedback.content可为块数组。

`subagent_update` 由编排器在父会话内按登记顺序发送；GET 子会话快照附同一次捕获的 `publication_sequence`，用于隔离已反映在快照中的实时更新。发送与超时关闭开始前分别核对原父会话仍登记所捕获的连接，不关闭已经改挂给延续会话的连接。明确断连沿可选通知边界处理，未知异步发送故障由通知 TaskOwner 观察；前端请求/连接代际与发布序号一起隔离迟到结果。正式前后端与预览需同步部署。

Agentspace聊天订阅复用唯一WS。订阅后先发送初始事件，再经Gateway TaskOwner创建并登记转发任务；初始发送失败或任务启动被拒绝时撤销本次订阅。事件拥塞可折叠resync，日志按窗口累计限流，取消由Owner登记。发送前检查连接的发送端和接收端状态；实际发送时只将明确的断连类型及经来源、操作、完整错误参数核对的Starlette/Uvicorn关闭异常归为连接结束。确认断连后转发任务正常结束，不再发事件或补发close；仅单事件发送期限到期时尝试以1011驱逐慢消费者。两种预期终止都在转发任务内处理。未知错误、混合异常组中的未知成员及生命周期故障继续上报。连接登记与订阅由端点收尾，自动旋转复用同一连接与订阅。这一约定覆盖工作空间事件转发，不为其他聊天输出和主动关闭建立统一顺序。

## 主会话索引与 Loop 交接

chat.SessionManager 保存 SessionInfo 和 parents唯一关系事实。load先构造完整局部表再替换；普通路径可备份恢复/目录重建，prepared目标恢复使用 strict_startup，仅读原主索引，恢复完成后才执行索引迁移写出并创建固定内置会话。严格索引检查ID唯一、status、parents、策略字段和类型，未知失败不伪空。

索引文件是版本化对象根（`SESSION_INDEX_VERSION=2`，`{version, sessions}`）。旧版裸数组索引在内存迁移：旧 `parent`/`multi` 映射为 `fixed_builtin=false`、`loaded_toolsets_locked=false`，`loaded_toolsets` 合并读取旧会话级 `loaded_toolsets.json`（缺失或空时默认 `core`），旧 `multi` 丢弃名单字段；旧 `colloquy` 映射为 `fixed_builtin=true`、`loaded_toolsets_locked=true`、固定初始工具集。迁移后重写 v2 索引并清理已迁移的旧 `loaded_toolsets.json`（strict_startup 下延迟到恢复完成后写出）。v2 条目缺策略字段或仍含 `loop_type`/`agents` 等退役字段时严格拒绝，不伪造默认。旧 `parent`/`continuation`/`continuations` 冗余键在写出时剔除。`loaded_toolsets` 字段随索引读写，不再有独立工具集状态文件。

project_session_views纯投影去重关系，延续按created_at/ID排序，顶层保留输入顺序。缺失父ID不补写，删除目标不抹除其他会话历史父ID。GET /api/sessions 投影必含 `continuations`、`fixed_builtin`、`loaded_toolsets_locked`、`loaded_toolsets`，包含固定内置会话（侧栏普通列表由前端按 `fixed_builtin` 字段过滤），不复用旧 `loop_type`/`agents` 字段。

System SessionManager持有当前/退役Loop和队列，并为每个已注册主 Loop 订阅 FrontendSink 输出订阅者；交接时先订阅新 Loop，旧 Loop 完成收尾后再解除订阅并关闭终端，轮次用量/审批模式/身份与聊天输出均经 Loop 输出事件送达 WS。关闭分freeze_inputs、stop_rounds、flush_inputs，不并发保存共享History。`replace_loop(continue_reply=True)` 仅作为内部 Loop 交接基础设施保留（无工具或 API 入口），要求活跃来源、共享History、空闲目标，拒绝 `fixed_builtin` 会话；发布前同步交接当前Profile、刷新意图OR和回调，目标队列封闭消费。真实协调task等旧回复/consumer/工具结果/用量结算，按原sequence交接输入，再release_handoff；不等待新LLM整段完成。取消保留真实输入，失败/关闭abort并明确拒绝，旧回调不能覆盖重连回调。详见 [entry](../entry/DEV-README.md)。

History 持久化边界：普通聊天输入、模型回复与编辑只进入内存 History 并登记脏，由 HistoryPersistenceSystem 每 30 秒周期刷盘，`PERSISTED`/回执不表示已落盘。会话生命周期立即边界通过 `IHistoryPersistenceSystem` 执行：新建带上下文会话与旋转后新会话 History 首次写入走 `persist_explicit`；合并/分支/旋转/终结前先刷盘已加载来源 Loop，再展开摘要/归档；删除先停止运行时并刷盘再移除索引/目录；内部 Loop 交接在旧 Loop 完全收尾后刷盘再注销。归档/终结始终按 guard 拒绝跨等待变化，不借立即刷盘放宽并发复核。详见 [system](../system/DEV-README.md)。

query_sessions 只读主索引投影和当前Loop映射，运行循环内无await捕获，排除删除中/孤立退役Loop与独立子Agent。按last_activity_at降序、ID升序，置顶不参与；默认20、最多100，total先于分页。未加载processing=false/phase=null，已加载用 is_active 与活动快照。无固定跨页快照，不隐式加载、不读History/写索引；分页不限制全索引扫描成本。

`ensure_session_loop` 在 Runtime 所属循环内同步恢复已索引主会话，统一使用正式会话目录、FrontendSink 与会话记录字段构造统一 `AgentLoop`，注入 FrontendSink 交互后台并登记输出订阅。WS连接、历史骨架/正文/资源索引及互联读取/端点工具显式加载；WS输入、动态投递、Cron、终结与运行期子Agent反馈要求可写。归档的冷加载不绑定Cron和goal，拒绝新输入；状态观察与其他既有已加载检查使用 `get_loop`。会话查询的 parents 和 continuations 来自同一索引投影。

HTTP与互联MCP通过 `session_lifecycle` 共用终结和继承函数，业务请求由Gateway TaskOwner管理，无需浏览器先加载Loop。终结先进入goal termination_scope，第一个业务await停止捕获父轮次，再复核Loop、停止子Agent、摘要/归档。主会话 Loop 在元数据等待前捕获公开History/活动guard，每次等待后及标签保存/归档前复核同一guard和队列空闲；新回复即使已结束、输入尚未ready或内部 Loop 交接未完也拒绝归档。仅辅助元数据失败可warnings，必要保存/生命周期失败传播。已归档终结直接确认，`fixed_builtin` 会话拒绝。

终结不是普通输入排他事务。拒绝时摘要可能已经写入，已有ensure_summary会复用缓存；需要最新摘要时须显式重生成后再终结，不保证普通重试自动刷新。分支/合并备齐全部摘要、最近10轮文本和变量后，严格初始化新会话、按目标主身份限定摘要受众，再归档来源；不借用任意已加载Loop。人工合并/分支默认手动并取首来源配置，MCP创建固定YOLO且缺省统一取全局最近配置。自动旋转的严格目标转移见目标包。

永久删除先登记deleting，封闭文件统计写入，之后关闭WS、停止子/主Loop和队列、移除索引/目录，再清资源。文件记录封闭观察5秒，未成功前不拆连接；真实线程由Owner持有，取消等待不放弃。尚存会话解封，已删forget并保持封闭以防迟到写重建。前置失败停止后续，已提交部分不自动回滚；finally释放deleting。

## HTTP接口地图

精确签名与模型以对应apis组件为准；下表按业务定位，不固定组件数量。

| 路径组 | 内容 |
|---|---|
| `/api/sessions`、`/api/tags` | 列表、标签、标题、自动元数据、置顶、终结、分支、合并、永久删除 |
| `/api/sessions/{id}/status` | exists/occupied/processing/activity；不创建Loop，删除中exists=false。默认包含视觉资源，include_visual_resources=false跳过视觉读取 |
| `/api/sessions/{id}/history/{skeleton,page,resources}` | 全历史骨架/追加后缀、索引页、资源索引 |
| `/api/sessions/{id}/history/media...` | 媒体实例页、严格策略保存、按需原媒体 |
| `/api/sessions/{id}/messages...`、`/regenerate`、`/resume`、`/regenerate-summary` | 编辑/删除、重生成、从现有History续工具链、摘要 |
| `/api/sessions/{id}/variables`、`/tab-capabilities` | 变量池与轻量Tab能力 |
| `/api/sessions/{id}/file-changes...` | 文件修改摘要与分页 |
| `/api/sessions/{id}/tool-resources`、`/subagents` | 工具资源与子Agent状态 |
| `/api/sessions/{id}/shells...`、`/cron-tasks...` | 长期Shell/Cron列表、停止/触发/取消 |
| `/api/confirm/{request_id}`、`/api/ask/{request_id}`、`/api/interrupt/{session_id}` | 审批、按题回答、中断权威结果 |
| `/api/characters/{avatars,profiles}` | 会话头像与动态角色档案，无密钥 |
| `/api/llm/{profiles,clients,soul-files}`、`/api/sessions/{id}/llm-profile` | Profile CRUD、客户端、可选SOUL文件、持久化选择指针 |
| `/api/approval/profile`、`/api/metadata/profile`、`/api/modality/profiles` | 全局用途引用 |
| `/api/agent-loop/settings` | 全局max_tool_turns，null默认90，严格正安全整数 |
| `/api/mcp/config-location` | 定位工作空间内的 MCP 配置文件；返回相对路径，不读取正文或触发连接 |
| `/api/sessions/{id}/context-limit` | GET/PUT主会话超限处理方式，revision比较保存，回复中可修改 |
| `/api/agentspace/...` | 版本化编辑、垃圾桶、锁、独立编辑器SSE |
| `/api/skills/list`、`/api/file-picker` | 技能目录、宿主选择器 |
| `/dynamic/{session_id}/{agent_name}/{endpoint_name}` | 动态定向输入 |
| `/mcp` | [互联MCP Streamable HTTP](interagent/DEV-README.md)，复用网关端口 |

互联MCP的显式APIComponent将原始ASGI请求交给SDK，FastAPI lifespan持有SDK manager，工具请求由Gateway TaskOwner登记。HTTP适配在请求局部观察receive/send的断连证据，仅将ClientDisconnect或已证对端断连的连接异常限制在请求内；SDK内部内存流错误不能单独作为对端断线证据。未知错误与生命周期失败仍上报。uvicorn不采信转发来源头；动态投递使用连接对端IP和请求声明的服务端口，元数据随既有消息正文入队。

## History、媒体与变量视图

History REST是整体History的读取投影。完整骨架和追加后缀都带live_history_links，仅包含本次骨架中身份明确的行。assistant流身份随正式消息存在于进程内，重启后旧消息仍按History行ID读取。tool_call_id配对本地请求/结果，结果可从下一页更新上一页的锚点卡，正文页仅声明本页覆盖范围。assistant 行的 `reply_parts` 按顺序投影正文和思考。修改在活动时返回 409，保存后发送 `history_updated`，前端取消旧页并重取。媒体位置按正式正文、回复正文部件及嵌入正文依序编号，嵌入显示发送者，承载工具保留 Role 和调用 ID。

媒体页默认 100、最多 500，不带 Base64 或描述正文。每项含 `media_policy`，`policy_totals` 对全部 History 返回 `auto`、`no_forward`、`fixed_forward` 的数量、内联字符数与未知载荷数。PUT 严格接受 `media_policy` 和 `expected_media_policy`，先比较期望策略再保存，提交后返回权威值；处理中允许改下一逻辑请求的策略。归档 PUT 403，无 Loop/旋转 409，缺失 404；GET 补旧身份可能写盘并传播失败。

媒体content仅解码一个块，HTTP(S)307由浏览器读取，服务端不抓URL；无临时文件/Range，nosniff，SVG加sandbox CSP。修改发送策略不减少磁盘体积。超时须GET确认，不自动重试PUT。清单不含独立子会话、Markdown或未提交上传。

变量REST复用AgentspaceService.session_variables，值/meta/issues与工具一致；无需Loop，归档/固定内置会话可读。tab-capabilities因媒体依赖已加载Loop，未就绪/旋转409，仅返回数量和可展示内容标志。变量有界线程读取，scan_complete=false明确不完整，错误保留path，不伪空。变量在ws:sessions资源目录，聊天永久删除不自动清理这些文件。

## 脚本执行与会话交接

SessionManager 通过 ISandbox 和 IShellManager 装配脚本服务，后台结果按可写主会话和原角色定向入队。源会话归档提交前暂停投递，提交前失败恢复原归属，成功后待 Shell 和新 Loop 就绪再按完成顺序排送。提交后交接失败封闭相关执行并上报。普通归档取消任务，终结和删除协调停止 Shell 与脚本；冻结后不再恢复会话或投递。任务仅在进程内持有，不提供崩溃重投。

文件修改统计在聊天存储目录file_changes.es（v2 接受 RunScript 的 create/modify，兼容 v1），非ws资源目录；缺文件空，损坏/缺key/残留备份失败。新增后删除隐藏、原有删除红色、删除重建modified，operation_count包含隐藏操作；前端合成父目录不计摘要。分页默认100、最多200，返回前再查存在性，归档/无Loop可读。

## Profile、审批与目标

会话超限设置独立于Profile和审批：GET/PUT context-limit返回SessionContextLimitState四字段session_id/mode/revision/editable，mode仅rotate/compress；PUT必须提交mode及严格非负安全整数expected_revision，禁止额外字段。两接口no-store，不恢复Loop。缺失/删除中404；归档写入和 `fixed_builtin` 写入403；修订冲突409；参数422；未知存储/生命周期错误传播。每次成功写入（含同值）revision递增。会话服务的同步准入/比较/写入无await，不因正在回复而拒绝，不改变History或活动guard。

缺文件默认rotate，`fixed_builtin` 固定compress且不可编辑；新建、继续/合并、MCP创建和自动后继不继承设置。动作在超限处理开始前固定，终结期间对来源保存新选择不能撤销本次旋转或带到后继。设置无WS广播，前端菜单打开/重连读取最新值，未知写入不自动重试，重读后依revision防止迟到写覆盖。持久化细则见[system](../system/DEV-README.md)。

Profile写v2.2。HTTP扁平DTO必含真实bool force_read_media_as_user、default_headers字符串字典和client_kwargs JSON对象。POST/PUT在Store写入前复核 JSON 结构及有限数字。ProfileConfigurationRoute 的 422 仅投影字段位置、类型和错误说明。Profile完整图、旧版本和客户端作用域见 [system](../system/DEV-README.md)。

USER_MESSAGE/重新生成只传llm_profile_name；空字符串明确无配置。持久指针GET的null表示无会话/全局指针，available只表示注册存在，不保证连接。浏览器待用选择仅发送主目标或重生成时提交，resume不更新选择。

删除先检查Profile及全局多模态引用，根提交后更新全部受影响主选择/指针；在途请求仍用固定副本。switched为空闲，pending为仍活动，并不表示选择尚未改。清空则下一请求停止生成，不自动选模型。根对象、指针、广播不是跨文件事务。

审批Profile变化只更新引用/后端，不重置会话手动/脱手/YOLO。缺审批后端时脱手仍保留模式并按失败路径拒绝；YOLO无依赖。disabled_sessions兼容为空。元数据全局未配置才回退会话Profile，明确失效不静默回退；多模态先活动显式引用，只有空才查全局，该路失败不改投另一模型。

目标API只查询/取消，不提供用户创建或编辑TODO接口。取消先提交指定goal终态再中断已捕获轮次，不能影响新goal。SessionManager.goals是唯一入口，严格恢复/转移/审批交接详见 [session_goals](../system/session_goals/DEV-README.md)。

## 文件、视觉与导出

文件/download/zip共享唯一Sandbox，先逻辑授权再由FileSystem执行自有I/O。ZIP保留逐文件权限、链接/reparse排除、累计大小和线程池；库内部读取归FileResponse/StaticFiles/zipfile。上传保留硬链接→copy2及原错误边界。运行helper/Store内部查询FS，不传播参数或缓存。

视觉HEAD支持visual_probe=entry与1，缺省/空/0为普通访问，其他400；visual_raw只接受1。源.meta单层redirect，307保留模式，最终200同时带X-Session-Visual-Probe和Version，版本不能跨模式比较。已识别且完成路径核对的可选视觉入口HEAD探测缺失时返回204，回显探测模式头，不带版本或正文，表示正常未部署；普通文件GET/HEAD及带探测参数的GET缺失仍为404。403拒绝、409来源变化、503签名不可用；目录503不等于入口失效，未知错误不伪成功。普通GET/HEAD不额外扫描。探测协议须与前端成组部署。

Agentspace写操作携operation_id，write携expected_version，rename只允许basename；冲突409、非UTF8 415、文件锁423，参数格式错误422。用户delete进垃圾桶，工具Delete仍永久删除。独立编辑器SSE先resync/locks，断线重取快照；聊天视觉复用WS，不另开SSE。

SessionExportService为Gateway叶服务，无History缓存，只读已恢复空闲主Loop及归档。公开隔离捕获/guard、线程投影、确定性digest与资源proof，不能读活动history.es、补身份、调模型或写会话。POST export/snapshot、resource、verify；快照增量编码上限96MiB，资源二进制含长度/digest/identity。缺失404、忙碌变化409、预算413、容量429、停止503；HTTP取消不提前释放真实线程容量。viewer仅viewer.js/css，缺失503、未知404，no-store/nosniff。在线字体允许白名单≤20MiB，导出额外拒绝reparse。

## 持久化与维护

默认聊天存储为workspace/sessions，与ws:sessions资源目录不同。主索引_index.json、history.es（A1V2）、summary.txt、token_usage.json、context_limit.es及工具/指针文件由SessionStore管理；approval_mode.es的v1由审批服务持有Store。context_limit.es使用独立v1 key，缺文件默认rotate/0，坏key/字段/备份失败，不复制到新会话。History含坏新key不得回退旧key，审批模式有自己明确的回退手动策略。

`fixed_builtin` 固定内置会话（索引字段或当前 Loop 状态）不能删除、归档、终结或参与自动旋转，`loaded_toolsets_locked` 拒绝修改会话工具集。SessionManager.archive/rotate_session 与 chat.SessionManager.archive/remove 在写入前拒绝；使用既有 COLLOQUY_OPERATION_FORBIDDEN/SessionAccessError，不新增协议。`ensure_colloquy_session` 以固定 ID 创建并写入 `fixed_builtin=true`、`loaded_toolsets_locked=true`、固定初始 `loaded_toolsets`、标题与置顶，不自动解归档、拼接历史或迁回资源；已错误归档的固定会话与随机后继须在另行核实后恢复，源码升级本身不代表已解锁。

自动延续继承审批模式，手工分支/合并默认手动；Shell断线不停止，旋转迁移，终结/删除/应用退出停止。全局循环配置保存后各Loop下一检查生效，不中断当前批次，不广播；超时不能证明PUT未提交。

新增/修改协议须同步DTO、组件、前端与预览，更新所属主题而非追加覆盖记录。合并复制保留目标独有文件，移动端点需用户保护进化内容后处理残留并完整重启。开发助手AI不操作运行时副本，不运行测试、校验、构建或应用。
