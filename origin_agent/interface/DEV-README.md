# interface/ — System、事件与端点组件契约

本包定义公开接口和公共能力基类，不实现业务服务，不创建 Application、连接或后台任务。System 查询、依赖与装配使用 `I...` 槽位，具体资源仍归业务实现；当前装配为 22 个 System，APIComponent 和能力基类不另占槽位。

## 脚本执行接口

`ISessionManager.scripts` 是会话脚本服务的唯一入口。工具写前 reserve，提交时 submit，未交接的预留由 abandon 释放。`IShellManager.reserve_command/release_command/execute_reserved` 以单次命令租约协调独占提交；write_shell 用 input_mode 区分命令和 stdin。`ISandbox.run_bounded` 接受逻辑脚本与目录及审批绑定，校验后把绝对目录交给 `ISubprocessRunner.run_bounded`。BoundedProcessResult 只表达已创建进程的退出或超时；绑定变化由 ScriptBindingChangedError 表达。

## 继承与生命周期

`IAgentInteraction` 是审批与提问的独立异步请求-响应边界（`ask_question`、`request_approval`）：主会话由 FrontendSink 提供，子会话由父 Agent 代理提供；等待结果不经过输入事件队列或输出订阅回调。`IAgentInputTerminal` 是 Loop 的公开输入边界：消息类事件（`QueuedMessageInput`、`InboxMessageInput`，定义在 `entity.puretype_after.input_events`）进入输入投递缓冲并保留原 payload 与 sequence，控制事件（`ResumeInput`、`RegenerateInput`、`ContinuationInput`、`InterruptInput`、`CancelInput`、`DisgustInput`）由终端派发；回执与准入由接受请求的 Gateway/输入链路直接返回。`IAgentOutputTerminal` 提供每 Loop 有序、逐个 await 的正式输出事件订阅，`IAgentOutputSubscriber`/`IAgentOutputSubscription` 分别表示订阅者和可取消订阅句柄；`AgentOutputEvent` 模型位于 `entity.puretype.output_events`（不依赖正式消息类），覆盖工具调用/结果/丢弃、History 失效、用户/助手消息、流式增量/完成、用量快照、进度、子会话更新、系统消息、主身份、审批模式及子会话审批/等待状态。

`StreamDeltaOutput` 的 `reply_part` 传递某个输出位置的正文或思考增量，`reply_parts` 传递正式终态的公开展示投影。完整 Provider 输出信息由 History 持有，本地函数沿 tool_call 与 tool_call_delta 传输。

`StreamDoneOutput.discard` 表示该流结束后移除临时 Agent 行。已另行提交的正式系统状态通过既有消息路径展示。输出订阅按注册顺序交付并在关闭后拒绝新订阅、释放全部登记；单个订阅者失败在隔离其他订阅者后按原错误传播。

| 契约 | 基类与用途 |
|---|---|
| `IFileSystem` / `IRuntimeSystem` | 直接继承 framework `AsyncSystem`；FileSystem 无 System 依赖，Runtime 依赖 FileSystem |
| `IDPRuntimeSystem` | 继承 `AsyncSystem`，自动声明 Runtime 依赖，通过只读 runtime 属性查询；不是槽位 |
| 其余 20 个业务接口 | 继承 IDPRuntimeSystem；IFrontendSink 另继承 IAgentInteraction 与 IAgentOutputSubscriber |

`IHistoryPersistenceSystem` 声明唯一全局 30 秒脏 History 计时器与持久化暂停门禁：`register_history`/`rebind_history`/`unregister_history` 管理 Loop 与 History 绑定（最终注销时存在未刷脏数据视为生命周期失败），`mark_history_dirty` 记录内存修改，`flush_history`/`flush_history_snapshot`/`persist_explicit` 执行立即边界刷盘，`wait_if_paused` 在磁盘 I/O 暂停期间阻挡新模型请求、工具批次、级联与子会话启动，`flush_all_for_shutdown` 在关闭时逐个尝试全量刷盘并聚合失败。调用方持乐观 History 引用，不自行写盘。

具体 System 不缓存 Runtime 或覆写公共查询属性。关闭准备和失败启动清理任务由 IDPRuntimeSystem 持有，在架构绑定期间完成真实工作与必要交接；解绑后的生命周期钩子只核对结果。详细时序见 [system](../system/DEV-README.md)。

运行期使用的接口在职责模块顶层显式导入；仅注解需要的实现类放 TYPE_CHECKING。接口包入口显式再导出，不执行发现；导入任一子模块仍会执行包入口，不能忽视其依赖。

## FileSystem 与 Sandbox

`IFileSystem` 提供同步物理路径、元信息、流/fd、普通/原子 I/O、带 EasySaveConfig 的类型保留存取。目录项为 `IFileSystemEntry`，返回资源由调用方关闭。load 区分缺文件/缺 key，模型保存直接接收 BaseModel；业务版本由调用方负责。`open_text(..., buffering=-1)` 透传标准库，MCP 可显式请求行缓冲。

System 显式声明依赖并查询服务；非 System 运行期入口内部查询 Application，不传递或缓存 FileSystem。文件工具使用 `ISandbox.bind_read/stat/read_bytes/open_read`。跨动作保留同一 `ISandboxReadAccess`，避免动态映射重解析；目录项只有元信息，没有正文或写入能力。公开 real 路径不授权绕过 Sandbox。详见 [FileSystem](../system/filesystem/DEV-README.md)。

`ISandbox.write_bytes_atomic(logical, content: bytes, *, overwrite=False)` 提供同步二进制发布：先解析写权限，再创建父目录和唯一同级临时文件，完整写入、flush/fsync、关闭句柄后发布。默认通过 FileSystem 的无覆盖发布拒绝既有目标；显式 overwrite 才替换。失败清理本次临时文件，不回滚已创建父目录；不提供跨操作事务或 OS 级沙盒隔离。调用方负责内存预算、中断检查和工作空间接触登记。

## 主会话与 Profile

`IMainSessionLoop` 定义在 `entry/base_agent_loop.py`，由统一 `entry/agent_loop.py::AgentLoop` 实现，提供活动快照、请求准备、身份、回复生命周期、读取会话字段与公开运行时投影契约。查询方按显式字段判断，不猜 Loop 模式。

`ISessionManager.query_sessions(SessionQueryRequest) -> SessionQueryPage` 是所属 Runtime loop 上的同步只读捕获：默认含归档与随意聊聊，支持状态/loaded_only，按 last_activity_at 降序、ID 升序，默认 20/最多 100 条；不创建 Loop、不读 History。未加载时 processing=false、phase=null；loaded 包含空闲实例，processing 包含已登记活动。分页不是固定快照，也不限制全索引扫描成本。

`get_session_views(include_fixed_builtin=True)` 由子会话 parents 构造调用局部 continuations，复制可变列表，按创建时间/ID排序；会话查询返回这两组关系，不把反向投影存入索引。`ensure_session_loop(session_id, *, writable=False)` 在 Runtime 所属循环恢复已有主会话；writable 拒绝归档，`get_loop` 只观察。缺失、归档写入和旋转拒绝使用 SessionAccessError。

`archive(session_id, *, strict=False, successor_session_id=None)` 统一严格提交索引，再调用 `bind_endpoint_archiver(callback)` 所绑定的端点清理或迁移协作者；strict保留既有目标处理语义，关闭由端点服务解除绑定。create/create_with_context/remove 的 strict 提供目标延续所需严格索引提交。

`ISessionManager.get_context_limit_state(session_id) -> SessionContextLimitState`读取主会话权威选择，不恢复Loop、不写默认文件；`set_context_limit_mode(session_id, mode: ContextLimitMode, *, expected_revision: int) -> SessionContextLimitState`在所属Runtime循环无await比较revision并严格保存。状态含session_id/mode/revision/editable；活动会话允许修改，归档只读，`fixed_builtin` 固定compress/0且拒绝PUT。缺失/删除中明确拒绝；修订冲突为CONTEXT_LIMIT_REVISION_CONFLICT。新会话不继承。

archive 对 `fixed_builtin`（索引字段或当前 Loop 状态）返回 SessionAccessError（COLLOQUY_OPERATION_FORBIDDEN），在目标/索引/端点效果前拒绝；rotate_session 对来源和目的实行同一保护，拒绝先于 Loop/ID/Cron 等交接。签名不变，不为旧错误归档或随机后继执行自动恢复。`update_loaded_toolsets`/`copy_loaded_toolsets` 经会话索引持久化/复制 `loaded_toolsets` 字段，`loaded_toolsets_locked` 会话拒绝修改。

create/create_with_context新增keyword-only `approval_mode: ApprovalMode=ApprovalMode.MANUAL`，入口在创建索引前校验实际枚举类型，直接保存该模式。MCP使用YOLO，人工默认保持手动；strict失败仍由创建接口处理本次未完成会话。HTTP/MCP共享gateway.session_lifecycle的无状态函数，沿现有Gateway请求Owner管理，不新增System槽位或反向依赖。

主会话终结通过entry.session_manager.assert_termination_target复核公开get_session_export_guard及message_queue.is_idle_for_background_input；无跨类protected访问。保存配置恢复只对不存在名称返回None，真正文件损坏传播。互联ReadSession的role可为system、character_name可null，分页包含已保存系统状态，模型系统提示词仍不公开。

`ILLMProfileStore.list_soul_files()` 无缓存扫描工作空间根目录，返回可选完整文件名，默认 SOUL.md 存在时排首位；创建及更新 Profile 在保存前复用此检查，旧引用不自动迁移。`ILLMProfileStore.snapshot_profile` 校验根身份并复制完整图。主会话 `capture_active_llm_profile()` 返回请求快照，set_profile 不创建 SDK。`replace_loops_using_profile` 同步更新所有主选择，switched/pending 表达当前请求状态，不中途改变在途快照。`IRuntimeSystem.llm_cleanup_producer` 提供唯一 LLM 清理预约者；`BaseLLMClient.aclose` 是插件必需契约。

`IModalityCapabilitySystem.modality_blocks()` 返回 `list[FormalBlock]`，供用户消息和工具结果的模态探针直接构造正式正文。

## 会话身份与内部 Loop 接续

主Loop提供get_usage_snapshot() -> TokenUsageRecord，AgentLoop按角色登记最近完整请求，快照含version=2/revision/token_usage/agents；get_context_tokens(character_name=None)保留数字兼容，未知返回0，正式快照以null区分未知。adopt_token_usage(record: TokenUsageRecord)仅接收来源完整结算后的深复制，不再次累计或写盘。`UsageUpdateOutput` 携带 `TokenUsageRecord` 并由 FrontendSink 在网络边界序列化；子会话用量保持原子会话 ID，不改写为父会话 ID。统计归属为会话+实际角色，查询不改缓存/文件，不提供新公开HTTP接口。

身份归各主会话 Loop，包含所选 SOUL/meta 来源、owner 和 revision；Runtime 不提供全局主角色名。`MainAgentIdentityOutput(session_id, identity, *, agents=None)` 经输出订阅沿已有 SYSTEM 消息发布；头像响应必需 session_id 和身份快照。

`identity_refresh_pending` 只读，写入使用 `request_identity_refresh`。`replace_loop` 在发布和队列 handoff 前将旧刷新意图 OR 交给新 Loop，不读 meta、不继承旧 owner/revision，下一请求按最新已提交 Profile 准备。参与 Agent 名单纯运行时投影（`get_agents()`），不再有持久名单或写入接口。

`replace_loop(..., continue_reply=False)` 仅保留为内部 Loop 交接基础设施（无工具或 API 入口），可为内部交接请求一次 History 接续。主 Loop 提供输入终端与控制输入事件派发、当前实例判断、轮次回调存取/通知，以及供输入队列消费者使用的 `consume_pending_round(reservation_id=...)`；`adopt_token_usage` 接收来源完整收尾后的累计与全部角色测量及修订号。`LoopContinuationState` 仅 phase/activity_id、非持久化。队列 finish/abort 的 bool 表示领取最终结算，只有领取者在当前实例且 Runtime 运行时通知。`fixed_builtin` 会话不允许替换 Loop。

## 输入、工具结果与时间

`ISubAgentOrchestrator.user_direct_unavailable_reason(parent_session_id, session_id)` 同步检查现有上下文，不创建上下文/History；None 是当前资格，不是接收承诺。普通子Agent须未完成、未终止且 Inbox 未冻结，临时Agent拒绝用户交互。真实 `chat_user_direct` 接收有序 `list[FormalBlock]`，在注入前复检且中间无 await；普通父 Agent 的 `chat` 仍为文本入口。

输入投递回执在 `entity/puretype/ws.py`，按 client_message_id 和目标报告接收，不进入 History/typeref/输入输出事件；accepted 不承诺模型响应或持久化。主接收和主消费是独立事实。

`ToolResultOutput` 传 `MessageContent` 正文，调用元信息、嵌入消息和消费回执独立。FrontendSink 与子会话输出订阅转发共用同一输出事件模型，媒体不降为占位文字；错误状态不得从块数组猜测。Registry 经公共执行对象调度，具体状态由 `TypedToolExecution[S]` 独占。输入预订返回正式嵌入消息，不修改工具业务字典。

机器接口的会话/Shell/端点时间仍是 Unix 秒，Cron 仍提供原带时区 ISO；工具只在 ToolOutput 包装前转换展示副本。Sink 的调用元信息保留数值绝对毫秒与耗时，模型从正式 call_meta 生成可读时间副本，不回写机器接口或从正文提取元信息。

## 动态端点与目标服务

`IDynamicEndpointSystem.lookup_endpoint/unregister_endpoint` 接收 session_id、agent_name、name 三元归属；lookup 返回副本，注销只操作自身归属。注册/列表复用编码地址与作用域说明，持久化由唯一服务负责。

`list_session_endpoint_records(session_id, agent_name=None)` 返回记录副本，由调用者选择 URL origin。`ensure_main_endpoint(session_id)` 幂等取得当前主Agent端点，返回记录与 created。归档不能新增，查询为空。Cron 通过 `bind_main_session_loader(loader, *, is_main_session)` 绑定判定与恢复，`unbind_main_session_loader()` 配对解除；该回调在 Runtime 所属循环执行。

`IMainSessionLoop.get_tool_input_injector` 必需 character_name，`consume_pending_round` 必需 reservation_id 并返回 bool；`can_respond_as` 与 `report_unavailable_directed_target` 明确动态端点及同实例定向输入的目标失效。不扩大独立子Agent权限。

`ISessionManager.goals` 暴露唯一 SessionGoalService 叶对象，Application 通过 `close_active_goals_for_shutdown` 关闭目标。Cron 的无待通知检查与同步队列 action 在既定锁序内完成，不跨锁读取模板或执行 I/O。`ApprovalModeOutput` 复用 HANDSFREE_MODE 消息。

## MCP 客户端生命周期

`IMCPSystem.activate()` 在网关就绪且 Runtime 进入 RUNNING 后由 Application 调用一次。它调度配置中的首次连接，不等待传输或工具发现。`refresh(character_name=...)` 等待首次连接结算，串行应用共享配置并只返回调用角色范围内的报告；取消刷新不取消首次连接。内部 `status()` 保留完整状态。`close_admission()` / `stop_calls()` 封闭并等待相关任务与真实工作交接。

`IToolRegistry.get_tool_for_actor` 按公开工具名和实际角色解析到唯一注册对象，未知或范围外均返回 None。目录 `ToolsetCatalogEntry.name` 和 `tools` 为公开名称，`load_key` 仅用于会话加载；裸 `get_tool`、`is_tool_available` 按内部注册键查询。`get_definitions`、`get_definitions_for_loaded_toolsets`、`get_toolset_catalog` 以 `character_name` 限制范围，缺身份不包含 Agent 级 MCP。目录 `available_only=False` 只跳过运行时可用性检查，仍过滤角色。裸查询供内部注册与管理，不作为角色授权。

## APIComponent 与 Gateway 装配

`IGatewaySystem.interagent_mcp` 暴露 Gateway 持有的互联MCP叶服务，由 FastAPI lifespan 成对管理 SDK transport。主Loop的 `get_context_limits()` 提供每角色当前模型与上限的安全投影，独立于 `get_usage_snapshot()` 的最近请求测量。

`APIComponent(AsyncComponent, ABC)` 是非持久化组件。只读 gateway 经 framework parent_system 核对 IGatewaySystem，get_system 委托该父对象；不缓存 Application/Runtime。

- `priority: ClassVar[int]` 默认 0，数值小者先，同值保留确定性发现顺序；1000 保留给唯一末尾 SPA 声明，普通组件必须更小。
- `display(router)` 显式登记 URL、方法、name、响应模型；不从类名生成路径。
- handler 保持 FastAPI 可检查的真实同步/异步签名，不动态改写 `__signature__`。
- 模块级实例构造只建立协议元数据，单次 Request、WebSocket、sid、订阅、Future 和结果不能存入共享字段。

`IGatewaySystem.display_apis(router)` 同步一次性收集实例、按身份去重、稳定排序、全部绑定，再逐个 display 并检查重复路由。工厂使用已绑定 Gateway，不反查尚未 awake 的自身槽位。失败不复位重试，不 detach/clone/reload 模块缓存实例，不承诺同进程重新装配。具体实现与资源所有权见 [gateway/apis](../gateway/apis/DEV-README.md)。

## 开发要求

新接口与全部实现、调用方成组维护。纯类型按正式消息依赖分层，异常从 entity.error 导入；接口不能反向运行期导入具体业务实现。文档说明当前签名、状态和所有权，不追加迁移阶段、日期或“覆盖前文”。
