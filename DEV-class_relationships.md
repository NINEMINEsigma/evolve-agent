# Agent Loop — 类关系与所有权

本文记录当前继承、组合、protected字段和跨模块契约。业务细节在包级DEV文档，术语在[术语表](DEV-glossary.md)。关系变化直接修改图/表，不保留被覆盖的字段快照或按日期追加设计记录。

## 架构能力与System槽位

```mermaid
classDiagram
    AsyncArchitecture <|-- Application
    AsyncSystem <|-- IFileSystem
    AsyncSystem <|-- IRuntimeSystem
    AsyncSystem <|-- IDPRuntimeSystem
    IFileSystem <|-- FileSystem
    IRuntimeSystem <|-- RuntimeSystem
    IDPRuntimeSystem <|-- IHistoryPersistenceSystem
    IHistoryPersistenceSystem <|-- HistoryPersistenceSystem
    IDPRuntimeSystem <|-- ISessionManager
    IDPRuntimeSystem <|-- IGatewaySystem
    IDPRuntimeSystem <|-- IToolRegistry
    IDPRuntimeSystem <|-- IFrontendSink
    IAgentInteraction <|-- IFrontendSink
    IAgentOutputSubscriber <|-- IFrontendSink
    ISessionManager <|-- SessionManager
    IGatewaySystem <|-- GatewaySystem
    IToolRegistry <|-- ToolRegistry
    IFrontendSink <|-- FrontendSink
    Application o-- AsyncSystem : interface slots
    IDPRuntimeSystem ..> IRuntimeSystem : dependency and lookup
    RuntimeSystem --> IFileSystem : dependency
```

图中仅展开代表性业务接口。当前清单由util.system_manifest.build_system_manifest(context)返回22组配对，次序如下；接口为唯一注册/依赖/查询槽位，具体类型只在装配入口构造。

| 槽位 | 实现位置 | 所有权 |
|---|---|---|
| IFileSystem | system/filesystem/::FileSystem | 同步物理I/O能力，无业务资源Owner |
| IRuntimeSystem | system/runtime.py::RuntimeSystem | 配置、状态、准入、关闭/失败、清理登记器、循环配置 |
| IHistoryPersistenceSystem | system/history_persistence.py::HistoryPersistenceSystem | 全局30秒脏History计时器、登记表与I/O暂停/重试门禁 |
| ISubprocessRunner | system/subprocess_utils.py::SubprocessRunner | 创建中/运行中子进程、消费者与退出交接 |
| ISandbox | system/sandbox.py::Sandbox | 静态/动态命名空间、权限和映射配置 |
| IShellManager | system/shell_manager.py::ShellManager | ConPTY、reader、输出与主会话/角色所有权 |
| IAgentspaceService | system/agentspace/service.py::AgentspaceService | 编辑/垃圾桶/锁/watcher/事件、变量/视觉/文件记录叶服务 |
| ILLMProfileStore | system/llm_profile_store.py::LLMProfileStore | 唯一Profile根图、引用和共享锁 |
| ISessionMetadataService | system/session_metadata.py::SessionMetadataService | 标题/标签/摘要/链摘要请求 |
| IApprovalSystem | system/approval/system.py::ApprovalSystem | 模式Store、审批后端和任务 |
| IFrontendSink | entry/agent_sink.py::FrontendSink | WS、交互Future、发送任务、主Loop输出订阅者 |
| IToolRegistry | abstract/tools/registry.py::ToolRegistry | 工具/工具集对象、异步task、真实同步Future和线程池 |
| ILSPManager | system/lsp.py::LSPManager | pyright进程/reader、启动替换与清理锁 |
| IBrowserSystem | buildin_tools/browser/system.py::BrowserSystem | CDP/Playwright连接、自有浏览器进程 |
| IModalityCapabilitySystem | system/modality_capability.py::ModalityCapabilitySystem | 六路探测、缓存、转发请求 |
| ICronRouter | component/cron_router.py::CronRouter | 持久任务、Timer、命令执行与通知 |
| ISessionManager | gateway/session_manager.py::SessionManager | 主索引管理器、当前/退役Loop、目标叶服务 |
| ISubAgentOrchestrator | subagent/orchestrator.py::SubAgentOrchestrator | 父会话上下文、子run/启动/waiter/反馈交接 |
| IDynamicEndpointSystem | component/dynamic_endpoints.py::DynamicEndpointSystem | 三元归属注册及持久化 |
| IMCPSystem | abstract/mcp/system.py::MCPSystem | 客户端、首次连接与刷新任务、动态工具 |
| IToolDiscoverySystem | abstract/tools/discover.py::ToolDiscoverySystem | AST发现、导入、显式注册与预热流程 |
| IGatewaySystem | gateway/system.py::GatewaySystem | APIComponent、FastAPI/socket/serve、路由Owner、导出叶服务 |

FileSystem 无 System 依赖，Runtime 依赖 FileSystem；其余20个接口继承IDPRuntimeSystem，自动获得Runtime依赖。IDPRuntimeSystem 不是槽位。清单顺序不作为拓扑约束，framework按依赖唤醒；Application只检查图完整性/重复/类型/环。

Application自身只保启动上下文、状态、唯一关闭task与失败集合，不保存服务镜像、Runtime缓存、注册类型副表。collect_failed_awake_systems(architecture, systems)位于util/system_lifecycle.py，只按原顺序筛IDPRuntimeSystem、同槽位实例、非空system_slot且未awake者，不注册/关闭或查询Application。

## Loop 统一执行与组合

```mermaid
classDiagram
    IMainSessionLoop <|-- AgentLoop
    AgentLoop *-- LoopSessionManager
    AgentLoop *-- SessionMessageQueue
    AgentLoop *-- History
    AgentLoop *-- Inbox
    AgentLoop *-- AgentInputTerminal
    AgentLoop *-- AgentOutputTerminal
    AgentLoop *-- ToolPostprocessor
    AgentLoop ..> ToolExecutor : per participant call
    AgentLoop ..> StreamConsumer : per request
    AgentLoop ..> SubRuntimeContext : sub-session config
    AgentLoop o-- IAgentInteraction : injected approval and question backend
    AgentOutputTerminal --> IAgentOutputSubscriber : ordered await publish
    IAgentInteraction <|-- ParentAgentInteraction
    IAgentOutputSubscriber <|-- _ChildOutputSubscriber
    _OrchestratorContext *-- ParentAgentInteraction : per child Loop
    _OrchestratorContext --> _ChildOutputSubscriber : per child output subscription
    Inbox *-- InputDeliveryBuffer
    SessionMessageQueue *-- InputDeliveryBuffer
```

`AgentLoop` 是唯一具体 Loop 实现，同时实现 `IMainSessionLoop`。主会话、固定内置会话、普通子会话与临时子会话都由它运行，差异由构造配置字段与注入协作者表达。主会话加载运行时主 Agent + 全部有效角色档案（不持久化名单），共享一份正典 History 串行级联；子会话/临时子会话只加载单个角色、持有独立 History/Inbox。`ToolExecutor`、`StreamConsumer`、`ToolPostprocessor`、`LLMClientScope` 与轮次计数在参与者执行期间局部创建，调用结束即释放。

`LoopSessionManager` 由每个主会话 `AgentLoop` 持有，负责初始化加载与终结/旋转高层编排；Gateway SessionManager 是全局 System，chat.SessionManager 是它持有的索引对象，entry.LoopSessionManager 是单主会话生命周期协作者，三者不得混称。

主会话共享两个独立入口：`is_session_context_over_limit` 通过 `IMainSessionLoop.iter_context_profiles` 和 `get_context_tokens` 同步检查当前参与者，亦可指定单个角色和请求固定配置；`compress_main_session_history` 执行原地压缩。两者不调度旋转。参与者真实文本响应的请求固定配置只随单次 `WorkerResult` 内部传回，不序列化；正式提交后才按当前有效测量判定，不跨等待传递先前算好的超限标记。

统一主会话的级联入口与参与者完整工具批次/纯文本提交后按当前会话处理方式检查超限；`_cascade` 返回 CONTINUE/ROTATE/STOP，ROTATE 在参与者 Scope/round 收尾后由外层一次执行（主会话经 `LoopSessionManager.rotate_session_for_continuation` 使用模块级 `terminate_and_rotate_session`）。`fixed_builtin` 由会话服务固定 compress 且设置不可编辑。队列不直接调用生命周期协作者旋转。entry/context_compression候选归单次调用，`AgentLoop.commit_prefix_compression` 同步保存并在原History容器发布，保留尾部消息身份，不新增共享候选字段或System。

`AgentLoop`在回复锁内按sequence把整批输入提交到内存History、登记脏并标PERSISTED，局部tuple保存投递/正式消息/索引；回显只发送已提交消息，取消后不退回已提交输入。主会话入轮取消与关闭交接、唯一完成通知由本次`consume_pending_round`局部状态负责。工具assistant保存后、下一await前立即交付计时；级联最终文本由正式保存后交付last_metrics，不保留延后索引列表。共享压缩重映射已存计时，再失效用量并通知历史重载。外部输入经 `AgentInputTerminal` 事件进入队列/Inbox，输出经 `AgentOutputTerminal` 按订阅顺序交付；FrontendSink 与子会话 `_ChildOutputSubscriber` 是两类订阅者，审批/提问经独立 `IAgentInteraction`。

参与者完整工具批次后经 `_check_worker_context_limit(character_name, profile)` 复核当前正式测量，沿该请求固定Profile判定；null/缺失不消费旧超限事实。真实文本先提交再处理；设置由SessionManager公开接口查询，SessionStore无缓存，按会话文件与修订号同步保存，不放Loop/Profile镜像。

## protected字段归属

以下列出影响跨类协作的当前字段，不把每个局部实现细节复制成接口。子类self._x是继承内访问；其他对象访问必须在后文说明。新增调用方优先公开方法，不能用反射或字典化绕过字段契约。

| 定义/持有类 | 字段 | 责任与约束 |
|---|---|---|
| Application | _startup_context、_state、_shutdown_task、_shutdown_failures | 装配输入与协调状态，无业务服务镜像 |
| RuntimeSystem | _context、_lock、_state、_loop、_shutdown_event、_shutdown_reason、_failures | 进程准入/生命周期，不持会话身份 |
| RuntimeSystem | _cleanup、_llm_cleanup_producer、_agent_loop_settings、_input_sequence、_shutdown_deadline | 清理登记、循环配置、全局输入序号、5秒watchdog |
| AgentLoop | _history、_session_store、_token_record、_token_record_loaded、_context_usage_reminder | 正典历史、会话累计与按角色最近请求快照、工具结果阈值提醒监听；明确加载状态不靠零值猜测，持久化脏登记归计时器系统 |
| CharacterConversationMessage | _display_stream_id | 当前进程正式assistant消息的流身份，通过公开绑定与读取接口访问。骨架按当前行索引投影关联，easysave不保存私有属性 |
| AgentLoop | _inbox、_cancel_event、_disgust_event | 输入与轮次信号，公开访问cancel/is_interrupted |
| AgentLoop | _active_llm_profile、_session_manager | 已提交根选择、主会话管理接口，非请求SDK |
| AgentLoop | _processing、_process_lock、_main_session_activity、_main_session_activity_revision | 串行回复及非持久活动，is_active包含准备/排队 |
| AgentLoop | _message_queue、_on_round_done | 主队列与当前轮次通知回调 |
| AgentLoop | _message_hooks_cache | MessageHookDefinition回调清单，不缓存说明文本/服务 |
| AgentLoop | _agentspace_round_ids、_loaded_toolsets、_loaded_toolsets_locked、_fixed_builtin | 按角色round锁、会话加载工具集与显式策略字段 |
| AgentLoop | _session_export_instance_id、_session_export_epoch | 导出捕获guard，变更/活动/切ID/重置时更新 |
| IMainSessionLoop公共实现 | _main_agent_identity、_identity_reload_requested、_identity_notified | Loop身份快照、下次重读意图与通知token |
| IMainSessionLoop公共实现 | _interrupt_lock、_active_round_task、_reply_tasks | 中断互斥、已取得处理锁的真实回复与等待请求集合 |
| AgentLoop | _lifecycle、_session_rotated_notify、_input_terminal、_output_terminal、_interaction | 主会话生命周期协作者、旋转通知、公开输入/输出终端与注入交互后台；无_llm字段 |
| AgentLoop | _participants、_agent_names、_main_agent_name | 只读运行时参与档案、主槽位与串行路由名单（不持久化） |
| AgentLoop | _ctx、_name、_parent_session_id、_parent_character_agent | 子会话完整实例配置、角色、资源父ID与构造字段 |
| AgentLoop | _prompt_mode、_max_tool_danger_level、_wait_for_input、_persist_history_on_stop、_interactive、_approval_required | 子会话显式行为字段：child/task模式、危险等级上限、等待与持久化策略、交互/审批开关 |
| AgentLoop | _feedback_records、_pending_approvals、_outbox_event、_last_message_from_parent | 反馈交接、审批等待、父消息来源与出站唤醒 |
| AgentLoop | _completed、_terminated、_round_active、_tool_postprocessor、_cancel_cleanup_tasks | 子生命周期/真实执行；无独立_llm/_llm_profile |
| AgentLoop | _reply_wait | 本实例非持久化的模型等待状态；编排器只读公开 `reply_wait` |
| StreamConsumer | _output_terminal、_cancel_event、_last_partial | 输出事件发布/取消/当前部分结果；客户端与角色是consume实参，流结束、用量有效性及包含工具调用生成的首末输出计时属于单次调用 |
| ToolExecutor | _loop、_tool_stats、_turn_counter、_cancel_cleanup_tasks、_runtime | 单Loop分发与清理等待；它非System，可持显式Runtime引用，无SDK字段 |
| SessionMessageQueue | _loop、_runtime、_event_loop、_input_buffer、_wakeup | 输入唯一登记与所属循环，不是旧_pending裸deque |
| SessionMessageQueue | _consumer_task、_round_tasks、_tool_reservations、_stop_task、_failures | consumer、真实child、预订与完整停止观察 |
| SessionMessageQueue | _handoff_pending、_handoff_ready、_incoming_continuation、_outgoing_continuation | 内部 Loop 交接门禁和共享非持久接续state |
| SubAgentOrchestrator | _publication_sequence | 同进程子会话展示发布序号，快照同步捕获水位，不参与输入投递 |
| _OrchestratorContext | _notifications、_pending_updates、_notification_drain | 所属父会话通知 TaskOwner、在途队列与唯一消费者；不延长真实子运行生命周期 |
| _OrchestratorContext | _active、_active_task、_starting、_startup_tasks、_output_subscriptions | 活跃/启动中的Loop、真实任务与子Loop输出订阅句柄；不承担数量限制，停止/清理/回滚解除订阅并关闭终端 |
| SessionManager System | _loops、_retiring_loops、_retirement_tasks、_discarded_loops、_stop_task | 当前/退役及失败清理对象，交接后才释放 |
| HistoryPersistenceSystem | _entries、_pending_explicit、_flush_lock、_resumed、_paused、_fatal_error、_shutting_down、_timer_task | 脏History登记表、唯一30秒计时器、立即边界刷盘与全局I/O暂停/重试状态 |
| SessionManager System | _goals、_client_infos、_deleting_sessions、_deleting_sessions_lock、_inputs_frozen | 目标叶服务、客户端信息、删除准入和关闭冻结 |
| ToolRegistry | _tools、_public_tools、_toolsets、_tool_names_by_toolset、_preheated_toolsets | BaseTool/BaseToolSet 本体、公开工具名及角色到注册键的索引、成员索引与预热弱引用 |
| ToolRegistry | _executor、_sync_calls、_task_owner、_executor_shutdown_task、_dispatch_closed | 真实同步Future/异步task/线程池，不因等待取消删登记 |
| TaskOwner | _records、_failures、_expected_error | 真实任务与结果交接；按Owner明确声明的预期类型逐叶分类，不豁免LifecycleFailure |
| ToolContext | _evolution_requested | 仅本次调用意图，结果保存后消费一次 |

字段表不授权新增外部protected访问；客户端请求、Profile副本、媒体TaskGroup、工具状态、请求/响应DTO必须按实际作用域保存，不因可访问而提升为全局字段。

## 跨类与跨模块访问清单

| 调用方 | 当前公开入口 | 被调用方责任 |
|---|---|---|
| ToolContext | get_resource_session_id、output_terminal、interaction、is_interrupted | AgentLoop提供资源父ID、输出终端、交互后台与取消状态，不读旧protected字段 |
| 工具/Loop/API | Application.current().get_system(I...) | framework注册表唯一实例，不用Application旧服务属性 |
| ToolExecutor/Registry/ShowTool | is_toolset_loaded、get_effective_visible_tool_names、loaded_toolsets_locked | Loop统一加载/可见性/锁定，可见性由已加载工具集与通用角色/危险等级规则决定 |
| ToolExecutor | collect_tool_result_reminders | 工具结果准备时由Loop监听器生成上下文占用内嵌提醒；触发状态归Loop，不写独立存储 |
| LoadToolset与prompt | load_toolsets、get_loaded_toolsets | Loop持久化会话级加载集合并动态计算目录 |
| 文件工具、RunScript、StartShell | ToolContext.agentspace_access、Sandbox文件接口（含write_bytes_atomic） | 明确目标参与梦境记忆接触判定；`lock_only_paths` 只登记回复轮次锁，同次提交给 AgentspaceService。二进制默认不覆盖、完整写入后发布，实际FS由业务层查询 |
| 参与者执行/ToolExecutor | IMainSessionLoop.loop的history/cancel_event/publish_output/persist_history等 | 使用公开Loop视图，不缓存History |
| LoopSessionManager | session_store、history/load_history/save_history、last_prompt_tokens、handoff_token_usage等 | 主会话公开生命周期/存储接口，不读旧_llm |
| 子会话输出订阅/ParentAgentInteraction/编排器 | 子Loop公开输出终端订阅、独立交互接口、反馈与history/load_history接口 | 子Loop拥有记录及一次性交接，编排器不清裸outbox；订阅随停止/清理/回滚解除 |
| MessageRouter | ensure_session_loop(writable=True)、get_loop、input_terminal.publish/mark_ready/dispatch/signal、bind_round_done_callback | 主Manager恢复或观察当前Loop，输入终端拥有事件入口与输入链路回执 |
| 用户直投 | user_direct_unavailable_reason、chat_user_direct | Gateway 解码正式块；编排器只查已有上下文并在注入前无 await 复检，将有序块交给子会话 Inbox |
| Gateway握手/轮次同步 | AgentLoop.get_agents只读运行时投影及主Loop的活动/身份公开能力 | agents 为当前已加载 Agent 名单，未加载省略；await后重查 |
| 内部 Loop 交接 | replace_loop(continue_reply=True)、identity_refresh_pending/request_identity_refresh | 仅内部交接基础设施（无工具或API入口）；Manager发布/退役，刷新意图OR交接，不复用旧身份快照；用量在来源完整收尾后get_usage_snapshot/adopt_token_usage深复制交接 |
| RunTaskAgent | capture_active_llm_profile | 工具执行时捕父最新完整配置，非旧ToolContext快照 |
| Profile变更 | Store锁与replace_loops_using_profile | 根提交后更新所有选择，在途固定副本保持 |
| Shell工具/资源API | IShellManager的list/stop/migrate公开接口 | 按资源父ID+角色权限与真实cleanup状态 |
| Cron/动态工具及API | ICronRouter/IDynamicEndpointSystem公开实例方法 | 不跨工具模块读私有任务表/Timer或注册表 |
| 主会话终结/删除 | interrupt_for_termination、begin/is/end_session_delete、delete_session_runtime | 捕获身份停止和防并发恢复，不用取消状态冒充停妥 |
| Frontend交互/连接 | IFrontendSink公开确认/提问/注册/关闭接口 | Sink持连接和Future，不读其内部映射 |
| History/媒体/导出API | ensure_session_loop、Loop公开投影、媒体候选提交、export guard/capture | 骨架/页/资源索引可恢复已有主Loop；媒体与导出继续使用现有Loop契约 |
| 浏览器 MCP 配置Tab | MCP 配置位置API、Agentspace版本化文件接口 | MCPSystem不增加配置缓存或管理端点；保存文件不刷新连接 |
| 工具目录、Loop、LoadToolset、ShowTool 与分发 | IToolRegistry.get_toolset_catalog、get_definitions_for_loaded_toolsets、get_tool_for_actor | Registry 在锁内按 BaseToolSet.is_visible_to 与实际角色筛选，预热登记弱引用退役声明；动态说明按请求传角色。公开名按角色映射到唯一内部键，ToolsetCatalogEntry.load_key 用于会话加载 |
| MCPRefresh 与 MCPCore 刷新 | IMCPSystem.refresh(character_name=...)、MCPServerTask.toolset、is_current、connection_finished、shutdown | MCPSystem 的 _refresh_lock 串行协调读取、应用与报告。每个服务器任务持本次 MCPToolSet，归属改变先清理旧连接，操作及重试不改投同名新连接 |
| HTTP/MCP/同实例通信会话变更 | gateway.session_lifecycle.create_main_session/merge_main_sessions/terminate_main_session | 无状态函数共用继承和终结，网络请求归Gateway TaskOwner，内置调用归ToolRegistry；不新增System/叶对象或反向依赖 |
| 同实例通信与互联 MCP | gateway.session_queries.get_session_usage/list_llm_profiles、entry.session_conversation.read_session_conversation | 共用正式查询结果，无运行时缓存；原 core ReadSession 参数与投影保持不变 |
| 同实例通信与动态端点 | entry.input_terminal.publish_directed_input、entry.input_routing.directed_input_target | 定向入队共用可用性检查、队列和消费屏障；本地身份取实际 ToolContext，不注册动态端点 |
| 互联MCP | SessionManager查询/直接模式创建/加载、Loop用量/对话/system状态投影、Profile名称列表、动态端点接口 | Gateway持MCP叶服务，单次上下文提供服务与origin，创建固定YOLO并返回端点 |
| 主会话终结 | assert_termination_target、get_session_export_guard、message_queue.is_idle_for_background_input | 固定对象/History/活动代际和队列复核，无protected访问，跨等待变化拒绝归档 |
| 配置恢复/摘要后缀 | resolve_saved_session_profile、agent_support.messages.extend_summary_message_context | 恢复只容忍失效名称，不吞坏文件；Loop与Gateway共用一次后缀采集，目标身份决定继承受众 |
| 主Loop/设置API | ISessionManager.get_context_limit_state/set_context_limit_mode | Runtime循环同步读写独立会话设置，比较revision后保存；`fixed_builtin` 不可修改，不恢复Loop |
| 自动压缩共享函数 | AgentLoop.commit_prefix_compression、history/session_store/get_session_export_guard/publish_output/get_usage_snapshot | 候选局部准备，立即刷盘候选、原容器发布、计时重映射与用量失效；无外部protected访问 |
| 主会话Loop/会话编排/压缩与进化工具/子Agent编排 | IHistoryPersistenceSystem 的登记、换绑、注销、脏登记、立即刷盘、候选刷盘、显式写入与暂停等待接口 | 唯一全局脏登记与计时器、I/O 暂停/重试门禁；调用方只持 History 引用并使用公开接口 |
| 活动轮次/工具执行 | observe_dream_memory_round、observe_tool_call、observe_agentspace_access、observe_user_replacement、observe_incomplete_round、is_dream_memory_response_complete、review_dream_memory | 统一主会话仅绑定实际前端输入的轮次局部观察器，核对角色和正式输入身份，以短同步锁封闭写入资格；审查作为当前主 Agent 的后续请求，复用已选 Profile、主系统提示和完整 History 的隔离视图，审查状态只暴露 Read/Write/PatchEdit/Delete，并由文件工具白名单限制到 `ws:dream-memory/` 下的 `.md` 文件、跳过普通审批；持久化暂停门禁与工作空间版本检查继续生效，回顾通过 append_system_status 内存提交并登记脏、publish_output 发布正式事件；不新增 System 或后台任务 |
| 标题/标签/摘要 | ISessionMetadataService | 专属Profile选择、Scope、真实请求及持久提交 |
| 目标工具/API/队列 | ISessionManager.goals | 唯一目标缓存、严格Store与自动续行准入 |
| 视觉/变量/文件记录 | IAgentspaceService所属叶服务 | 共享业务预算/事件/版本，非新全局System |
| 跨端点/子反馈通知 | gateway.notifications | 发送边界序列化，明确断线才略过 |

当前仍需明确记录的内部跨模块耦合：

| 访问方 | 内部入口 | 用途与限制 |
|---|---|---|
| （保留项见上表） | — | 新增跨类访问优先公开方法，不以反射或字典化绕过字段契约 |

以上清单覆盖主要协作者，不宣称源代码不存在其他局部实现耦合。维护跨类契约时同时核对定义、调用方与此表，已改为公开接口的旧protected访问不继续登记为当前事实。

## 模型与工具执行关系

```mermaid
classDiagram
    BaseTool <|-- TypedTool
    ToolExecution <|-- TypedToolExecution
    BaseToolSet o-- BaseTool
    ToolRegistry o-- BaseToolSet
    BaseTool --> ToolExecution : create execution
    ToolExecution *-- ToolContext
    TypedTool --> ToolHandlerResult : handle
    ToolHandlerResult *-- ToolOutput
    ToolExecution --> PreparedToolResult : prepare and commit
    PreparedToolResult --> ToolResultMessage
    History o-- HistoryMessage
    HistoryMessage --> ContentMessage : union member
    HistoryMessage --> AssistantReplyMessage : union member
    ContentMessage --> ToolResultMessage : union member
    AssistantReplyMessage *-- ReplyToolCallPart
    ToolResultMessage o-- EmbeddedUserMessage
    ToolResultMessage o-- ToolCallMeta
```

TypedTool[S]声明具体状态类型，handle返回ToolHandlerResult[S]，无状态用None；错误不伪造成功state。Registry以公共ToolExecution调度异构工具，但typed访问保留S。ToolOutput有有序正文、is_error和独立user_blocks。execution持单次上下文、prepared、History引用/位置、取消及after状态，不能写共享BaseTool/BaseToolSet/Application或持久化。

批次声明在审批执行前截断；before/handle由Registry真实任务管理，Loop提交正式结果，after再经Registry执行，最后通知。正文/调用元信息/嵌入分别持有；after替换仅body/is_error，保留原metadata/预订/嵌入，不新增user后续。工具主体异常无after，业务错误可after，未知后处理失败传播。

ToolContext含当前session/round/stream/角色、完整请求或实例Profile、goal_guard与调用级进化意图。resource_session_id通过Loop公开方法取父主ID；不能拿子会话ID给长期资源建目录。EvolveCodeTool.after_handle仅在真实结果提交并立即刷盘该 History 成功后消费进化意图并请求关闭，Loop处理停止轮次效果。

entity.puretype_after 使用当前消息模型，entity.messages 从 entity.history_type 转出正式类型，并保留宿主钩子原有输入契约。`UserMessage`、工具结果和系统消息分别保存正式块；`AssistantReplyMessage.parts` 按顺序持有 `ReplyBodyPart`、`ReasoningPart` 和 `ReplyToolCallPart`，本地调用参数只保存在调用部件。`presentation` 可覆盖前端展示，但不替代同来源回放的部件。`StreamConsumer` 交付正式响应和有序展示投影，History 页面与离线导出复用投影；参与者最终回复经 `WorkerResult` 交给共享 History。密文和签名不进入公开展示。钩子收集器将宿主返回值转成带模式的 `UserMessage.context_extensions`；末用户从当前历史推导，不存独立引用。

## 配置与客户端作用域

```mermaid
flowchart LR
    Store[LLMProfileStore 根图] --> Selection[主Loop已选引用]
    Selection --> Request[每逻辑请求完整快照与身份]
    Store --> Instance[子Agent / 非主Multi实例快照]
    Selection -->|Task工具执行时捕获| Task[Task实例快照]
    Request --> Scope[局部 LLMClientScope]
    Instance --> Scope
    Task --> Scope
    Scope --> Managed[ManagedLLMClient]
    Managed --> Retry[EmptyResponseRetryClient]
    Retry --> Provider[BaseLLMClient实现]
    Scope -->|退役登记| Cleanup[Runtime清理生产者]
```

Scope不是System或全局池，Provider必须aclose。Managed持真实请求/流/关闭，外部不能在读取并发时另行aclose；退出只登记退役不丢真实任务。EmptyResponseRetryClient只有底层_client，尝试计数/输出判定是单调用局部；纯思考不算有效完成，空响应最多初次+两次，残缺工具调用不重试。

Profile根存储为v2.2，兼容v2.1/v2。default_headers 和 client_kwargs 均参与完整配置快照。候选/最终提交材料在写盘前深隔离，保存后仅对原根实例赋值。JSON比较区分bool与number、忽略对象键顺序，保留数组顺序及Profile图的循环与共享身份。前端JSON文本草稿归useLlmProfileEditor。

主LoopProfile根选择可被更新/删除替代，当前请求副本不变，下一请求重捕获；非主实例不热跟随。主身份在请求准备应用，Multi主槽位由_main_agent_name定位，不能按改名字符串猜旧主。入口initial_main_request局部快照仅首主请求消费一次，即使非主先await；未运行主槽位不带到下次级联。

媒体显式引用随完整图固定，全局回退每次转发读取。AgentHistoryContext 持有一次请求的 MediaRequestPlan、模板读取器及按客户端身份和选项核对的初始流正文；计划持候选视图与阶段内 TaskGroup，编码器提供实际媒体节点，抽象层计量。正典身份及可信描述保存与隔离视图分开，已完成保存不因兄弟失败回滚。

## 输入、Loop 交接与目标所有权

InputDeliveryBuffer为唯一登记表，sequence由Runtime分配。Queue/Inbox持缓冲，Loop取得处理锁后预订ready输入；APPENDED即不可重放，内存提交并登记脏后标PERSISTED再通知（不代表已落盘）。工具嵌入的预订在真实结果绑定后消费一次，只有未APPENDED可释放。关闭刷新不执行新模型。主会话consumer与新子会话启动在持久化暂停时停于安全点，未消费输入保留内存队列。

SessionMessageQueue持consumer与round child，IMainSessionLoop只把已取得处理锁的单次回复登记_active_round_task；不能中断长期consumer。reply_scope提前登记等锁请求以便完整关闭。中断先协作、后只取消目标task，finally清旧取消，不污染后续输入。

replace_loop共享History时先发布目标但hold消费，Manager持退役Loop和唯一协调task；等待来源完整停止后转移原sequence和最终用量，再release。LoopContinuationState只含phase/activity_id，来源出向与目标入向共用，非持久化。consumer优先结算接续，中断取消接续但保真实输入；finish/abort领取一次通知，退役Loop不旋转或清新活动。

SessionGoalService由SessionManager持有，Store/模型/日志不是新增System。goal工具handle只准备，after用GoalMutationGuard核对Loop、generation、round和取消后提交。自动续行由已有空闲事件唤醒，Runtime→Cron→InputBuffer准入同步段不做I/O。prepared转移恢复先严格读原索引，parents唯一关系事实；取消目标与停止真实轮次分别报告。

## 文件、网络与外部资源所有权

FileSystem不拥有返回流、锁、线程池或任务；调用方with关闭，后台真实文件工作须在服务解绑前完成。System声明依赖并get_system，非Systemhelper/Store在实际I/O内部查Application，不新增FS参数/字段。Sandbox负责授权/绑定，FileSystem负责物理操作；启动前/离线util入口显式选用，不自动回退。

Gateway父System持全部APIComponent，组件字段仅配置/framework绑定，无当前请求、连接、结果、订阅。StrictDiscovery调用局部收集，Gateway局部排序后全部绑定再display，server仅工厂；一次装配失败不reload/克隆恢复。Gateway TaskOwner持路由工作，FrontendSink持WS/交互，Agentspace持订阅源，SessionExportService持真实线程容量/证明但不缓存History。

Gateway另持InteragentMCPService叶对象：专用工具目录在启动时发现，Streamable HTTP manager归FastAPI lifespan，工具请求归Gateway TaskOwner。SessionManager通过公开ensure入口在所属循环恢复主会话。SessionManager依赖CronRouter并向其绑定主会话判定与加载回调；DynamicEndpointSystem依赖SessionManager并向其绑定归档效果回调。两组均不添加反向System依赖。

## RunScript 的所有权

ToolExecutor 在本次 ToolContext 上保留 PreparedScript，RunScriptTool 在写入前向 ISessionManager.scripts 预留资源。SessionManager 持有唯一 ScriptExecutionService，通过 ISandbox → ISubprocessRunner 或 IShellManager 执行；不新增 System 槽位。ShellManager 持有命令协议及输出，TaskOwner 跟踪真实任务。后台结果通过 SessionManager.publish_script_result 进入当前主会话的定向输入队列，不持有旧 Loop、History 或 ToolContext。会话旋转迁移执行归属，关闭时先冻结投递再清理。

TaskOwner要求任务结束和结果交接同时完成。Registry持真实同步Future，SubprocessRunner持进程/消费者，Shell持PTY/reader，LSP持完整操作锁/句柄，Browser/MCP持自有连接和子进程；取消包装不解除这些Owner。资源清理登记器允许已知纯释放pending，必要业务失败仍传播。TaskOwner可按Owner注入expected_error，默认仅准入停止拒绝；请求仍交回原异常，后台与取消后结果按逐叶分类隔离，未知与LifecycleFailure不能通过预期标记豁免。ManagedTaskRecord.terminal_observed只控制非持久化终局结算，不改存储key。MCP连接重试耗尽保留该服务的失败状态，由refresh清理真实旧资源后恢复，不再把外部服务不可用本身上报全应用失败。CPython Proactor私有Handle/transport/server访问仅system.asyncio_connections标准库兼容边界使用，核对真实回调与栈帧后完成释放，不扩展项目protected访问权限。LSP状态锁不跨阻塞等待，Shell同原生对象不得并发close。

## 前端状态所有权

| Owner | 数据/资源 | 隔离要求 |
|---|---|---|
| chatRuntimeStore/Controller | Store持骨架、正文、覆盖范围、实时行与明确关联；Controller持骨架、页、尾部同步及资源请求 | session/generation和请求归属隔离；骨架与关联一次发布，正文页独立合并。历史失效保留指令后新流，WS同步仅触发补读 |
| RichInput / RouteAgentMenu | 路由标签两级菜单（标签选择与 Agent 多选）与不可编辑 route chip | 输入框不持久保存受众/响应选择；无标签时默认全体可见、主Agent响应，发送不带结构化名单；只读运行时名单来自 WS 投影 |
| mention 引用菜单 | `/` 技能与工作空间文件引用 | 目录下钻与文件/技能 chip 保持输入框内草稿状态，不持久化跨会话 |
| pendingMessages | 每目标接收与独立主消费事实 | 乱序合并、未知不重发，deadline不持正文 |
| useSessionStore | 全局会话列表/标签的快照与读请求、周期同步、交互/资源Scope | 全局列表不随sid重置，页面可见期间结算后3秒补读；主动查询和已确认本地修改使旧读失效，隐藏取消后台读；交互与单会话资源按请求归属、sid/代际隔离，已提交交互detached不反答 |
| useSubagentManager | 有序子反馈、正式用户行合并、等待确认与运行确认 | epoch/requestSequence/wsRevision 与发布序号共同隔离；旧等待不显示，启动状态不入气泡 |
| SubagentInput | 子会话输入栏的草稿和待发送媒体 | 按所属主会话和子会话隔离；只从可见输入栏发起，提交前由 WebSocket 层复核 |
| useTabSystem | Tab、site、能力、目标和文件记录Hook | 切sid同步屏蔽，正式页与预览共用 |
| TabDataProvider | 角色/动态空间/媒体/变量/MCP配置Hook | 每种唯一，预览不请求；MCP配置草稿与版本归useMcpConfig，预览只接收计数和状态 |
| useSessionGoals | summary与五个页面通道 | 各自Owner/revision/cursor，摘要不擦页面错误 |
| characterAvatarStore/Sync | 实际会话身份与映射 | sid/generation/owner/revision，待用Profile不驱动 |
| useGlobalTooltip | 唯一DOM浮层、隐藏timer、活动/抑制宿主和临时MutationObserver | 多Agent用量仅名称/条行，限高内部滚动；仅可见context浮层命中，按会话、主身份、审批模式与名单退役宿主；context与消息角色提示观察宿主卸载，后者还跟随宿主提示文本变化，关闭移除焦点项/活动引用并断开观察 |
| useSessionVisualResource/ChatStyle | HEAD链、CSS请求、timer/controller | entry与目录独立，旧finally不改新代际 |
| useAgentspace/MediaFilePreview | 文本/媒体标签、SSE、HEAD/player来源租约 | kind/id/path/epoch，播放器按effect释放 |
| useMcpConfig（由TabDataProvider持有） | 全局配置 JSON 草稿、版本与唯一读写请求 | 激活才读取；不持久化草稿；冲突和结果不明重新读取，不自动重发；预览仅投影已确认配置 |
| useLlmProfileEditor / useAgentLoopSettings | 内存草稿与写入不确定状态 | 不由读取覆盖脏值，不重放未知写入 |
| useLlmProfiles | 可选SOUL文件列表及读取请求 | 读取结果不改草稿，未知/缺失禁保存，过期请求不能覆盖新目录 |
| useSessionContextLimit | 当前会话权威选择、读取/保存/不确定状态及唯一请求 | Layout唯一持有，sid/generation隔离；不乐观翻转或重发未知写入，重读后以revision比较写入 |
| useOnboardingTour | 临时布局、准备租约与观察器 | 不写业务/持久偏好，迟到准备先失效 |
| SessionExport controller | 捕获、资源队列、ZIP worker/Blob | sid/generation，verify后下载，取消释放 |

这些Owner不新增后端System。独立预览在外部工程模拟通信/资源，正式组件不保存预览标记。完整前端契约见[frontend文档](origin_agent/frontend/DEV-README.md)。

## 维护要求

新增全局对象先指定所属System或叶服务，新增单次材料先指定调用Owner。接口/纯类型/持久key/所有权变化同步本表与所属包；不恢复旧Application服务属性、Runtime身份、ToolsetEntry、AgentConfig、裸队列或共享SDK缓存。新增异常/常量遵守集中定义，不通过反射掩盖类型缺口。

关闭准备在绑定期间执行，失败启动维持STOPPING可查询FS但不准入业务；准备失败不先拆依赖，根级联成功后才最终drain，App在asyncio.run结束后解除5秒watchdog。文档只说明当前契约，不代表运行验收通过；开发助手AI不运行测试、校验、构建或应用。
