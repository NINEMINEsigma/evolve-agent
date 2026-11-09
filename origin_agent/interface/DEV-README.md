# interface/ — System与事件、端点组件契约

## 用户直投子会话准入（2026-11-09）

ISubAgentOrchestrator新增同步`user_direct_unavailable_reason(parent_session_id, session_id) -> str | None`，只检查现有父会话上下文，不创建上下文或History快照；None仅表示当前具备资格，不表示已接收。普通子Agent必须未完成、未终止且Inbox未冻结，临时Agent拒绝用户交互。真实chat_user_direct注入前复用检查且中间无await；接口槽位、System依赖和生命周期保持。

非持久化输入投递回执模型位于entity/puretype/ws.py并显式导出。它不进入IAgentSink、typeref或History，accepted不承诺模型响应/保存完成。需配套前后端部署；未运行测试、导入、校验、构建或应用。

## 工具时间投影与机器接口（2026-11-06，适配类型化结果）

`ISessionManager.query_sessions`返回的SessionQueryItem.last_activity_at保持float，IShellManager的ShellInfo起始／活动时间及IDynamicEndpointSystem的端点created_at仍为数值Unix秒。ListSessions、StartShell／StopShell、ListDynamicEndpoints各自在工具输出副本中、包装ToolOutput之前转换日期文本；该行为不修改接口签名、服务对象、业务REST或导航栏排序。

`IAgentSink.emit_tool_result`的独立tool_call_meta仍携带数值application_time_ms及int耗时／相对偏移，application_time文本可带毫秒与UTC偏移。正式工具消息get_content从call_meta为模型生成另一个只读元信息副本，保留可读时刻并移除重复的绝对毫秒，不把模型副本传回Sink或存储，不再从工具正文提取框架元信息。旧History v1/v2先经加载在内存迁移为v3；时间展示不额外新增System、接口字段或持久化版本，合并版本的正式结果及History v3契约以下节为准。未运行导入、校验、构建或应用，用户人工验收见任务2026-11-06_3。

## 模式切换接续公开契约（2026-11-09）

ISessionManager.replace_loop增加keyword-only continue_reply: bool=False，True用于已提交切换工具后的同会话自动接续，等待和失败仍由SessionManager/现有队列所有者负责。History、Profile及身份刷新交接保持；不新增System槽位。

IMainSessionLoop（entry/base_agent_loop.py）新增run_loop_continuation(state)、is_current_session_loop、get_on_round_done及notify_round_done；BaseAgentLoop实现回调存取及adopt_token_usage，只接收来源收尾后累计值并构造独立内存记录，不写新存储。Parent/Multi实现接续入口，Colloquy继承Parent但不开放模式替换。LoopContinuationState来自消息前纯类型，仅phase/activity_id，不含运行对象且不持久化。

队列finish/abort返回bool表示本次是否领取最终结算，只有领取者在当前注册且Runtime运行时通知；跨类只用公开契约。没有HTTP/WS参数或easysave key变化。仅源码实施与只读审阅，未运行导入、测试、校验、构建或应用。

## 会话SOUL身份接口（2026-11-09）

IRuntimeSystem的main_agent_character_name与refresh_main_agent_character_name退役，不保留兼容入口。IMainSessionLoop声明/实现会话身份初始化、请求准备、只读main_agent_identity、登记刷新和发布；owner复用现有公开Loop实例身份。IFrontendSink增加emit_main_agent_identity(session_id, identity, *, agents=None)，沿原SYSTEM消息发送，不给子Agent Sink增加身份广播能力。

IMainSessionLoop增加只读identity_refresh_pending: bool，直接公开已有待刷新标记，写入仍由request_identity_refresh完成。SessionManager.replace_loop在发布与队列handoff前的同步Profile交接段读取旧值：为真则登记新Loop刷新，为假不清除新Loop自己的真值。该OR交接不消费旧标记、不读取meta、不覆盖新owner/revision；下一请求按最新已提交Profile准备。Multi入口首请求快照仅在级联/Worker构造的局部参数中一次性传递，Worker统一request_provider公共协议不变，无新共享或持久化字段。

ISessionManager增加同步update_multi_agent_participants(session_id, *, expected_loop, agents)，核对注册实例后严格保存候选名单。头像响应增加session_id和身份快照，所有新模型均为消息前纯类型且不持久化；无新System或存储key。必须配套部署接口和实现并重启，未运行校验或应用，验收见任务2026-11-08_5。

## IFileSystem物理I/O契约（2026-11-08，最终实施）

新增`filesystem.py::IFileSystem`，继承ILoggableSystem，仅依赖Logger，不继承IDPRuntimeSystem。公开同步路径、元信息、流/fd、普通读写、原子操作及带EasySaveConfig的contains/load/save/save_model_atomic；IFileSystemEntry封装目录项的延迟元信息，不持有业务模型。IFileSystem由包入口显式导出，调用方优先导入窄模块。

Runtime及Sandbox、存储、Agentspace、审批、模态、LSP/Shell、Cron、动态端点、会话/子Agent、MCP、工具发现和Gateway等消费者System已声明依赖，普通System通过自身get_system(IFileSystem)取得服务。AgentLoopSettingsStore等非System叶对象保持业务构造参数，在私有只读属性中查询Application架构；StrictDiscovery实际遍历时同样内部查询，不给Gateway增加构造传参。返回流/目录上下文/fd由调用者关闭，FileSystem不拥有Runtime准备任务。load区分缺文件与缺key；save_model_atomic直接存BaseModel，业务类型配置仍由调用方提供。open_text按P1预留条款及P4补充可选keyword-only buffering: int = -1，逐层透传stdlib open；原调用沿默认，MCP传1保留行缓冲，不改变所有权。完整参数、例外与交付要求见[FileSystem文档](../system/filesystem/DEV-README.md)。

SessionStore/SessionFileChangeStore/SessionGoalStore、SessionExportService及子Agent编排上下文保持原业务构造参数，不传递或缓存FS实例；Store在实际I/O时通过私有只读属性查询Application.current().get_system(IFileSystem)。持有它们的System保留显式FS依赖以保证生命周期顺序。共享load_history_file(path)在函数内延迟导入并查询架构，纯版本转换不要求Application。三个Profile API现有构造已核对匹配，所有计划内运行期迁移已实施；旧util.atomic_io/easysave_io退役，不提供兼容接口。实施仅经源码审阅，运行验收未执行。

ISandbox新增bind_read/stat/read_bytes/open_read；后面三个便利方法分别执行一次绑定，跨多个动作需要保留同一个ISandboxReadAccess。读取对象公开logical/real/namespace和只读文件方法，不重新解析动态映射；namespace使用str，real只供展示/第三方适配，不供项目工具直接I/O。iterdir返回ISandboxDirectoryEntry，仅含name/logical和is_file/is_dir/is_symlink/stat/lstat，无内容读取或写入方法。接口位于sandbox.py，具体运行时包装位于system/sandbox_read_access.py，未新增纯数据或持久化类型。

## 动态端点与输入预订契约（2026-11-07）

IDynamicEndpointSystem.lookup_endpoint/unregister_endpoint均接收session_id、agent_name、name；前者返回记录副本或None，后者仅删除指定归属。register/list/迁移/清理签名保持，列表增加absolute_url_note字符串。store_path指向v2文件，旧名称键查询/注销没有兼容入口，宿主调用方须成组适配。具体存储与锁仍由唯一DynamicEndpointSystem持有，不增加System槽位。

IMainSessionLoop位于entry/base_agent_loop.py：get_tool_input_injector增加必需character_name关键字，run_pending_round改为必需reservation_id关键字及bool结果，新增同步can_respond_as与共用异步report_unavailable_dynamic_target。Parent/Multi配套实现，Colloquy继承Parent；独立子Agent路径不扩大权限。无新持久化类型/key或依赖，部署须配套重启；未运行校验或应用。

## 正式工具结果契约（2026-11-07，当前约定）

`IAgentSink.emit_tool_result(..., *, is_error: bool)` 的错误标志为必需关键字；FrontendSink与ParentAgentSink同签名，工具正文仍为MessageContent，耗时、嵌入消息和消费回执独立传输。Message与SubAgentFeedback的通用字段允许其他事件缺省，但所有tool_result生产入口提供真实bool，前端校验后消费，不从块数组猜测成功。

IToolRegistry复用puretype中的JSONObject/JSONValue，调度BaseTool工厂创建的公共执行对象；具体state由TypedToolExecution[S]独占。IMainSessionLoop提供类型化输入预订器，预订返回正式嵌入消息而不改写工具业务字典。没有新System或生命周期所有者，原准入、保存和取消边界保持；未运行校验或应用。

## 主会话列表查询契约（2026-11-06）

`ISessionManager.query_sessions(self, request: SessionQueryRequest) -> SessionQueryPage` 为同步只读接口，必须在所属Runtime事件循环内连续捕获，不得从同步工具线程调用或在捕获中await。请求／概况／分页三个类型定义于`entity/puretype/session_query.py`，经包入口显式导出；不依赖正式消息、后期纯类型或Gateway实现，不持久化。

请求支持归档状态与loaded_only筛选，默认全部主会话（含随意聊聊），最后活动时间降序、同时间ID升序，默认20条／最多100条。返回ID、标题、时间、状态、类型、loaded、processing、phase及筛选后total和next_offset；未加载时processing=false、phase=null。运行类型通过`IMainSessionLoop.loop_type`读取，活动沿用is_active和公开快照，不将归档或连接状态作为加载依据。停止沿ApplicationStoppingError传播，无loop／外来loop为现有LifecycleFailure，未知失败不伪空。

不新增System、HTTP／WS协议、存储key或业务状态；原get_all／get_session_views契约与导航栏排序保持。源码与文档已实施，未运行导入、校验、构建或应用；用户人工验收见任务2026-11-06_1的V01—V27。

## Profile选择与LLM资源契约（2026-11-05）

IRuntimeSystem增加只读llm_cleanup_producer: CleanupProducer，具体类型只在TYPE_CHECKING导入；共享唯一资源预留者，不新增System。ILLMProfileStore.snapshot_profile签名保持，明确根身份校验与完整图复制。

IMainSessionLoop增加同步capture_active_llm_profile() -> LLMProfile | None；BaseAgentLoop提供共用set_profile/capture实现，选择不构造SDK且请求捕获不写选择指针。ISessionManager.replace_loops_using_profile替代旧idle-only方法，所有主选择同步更新，返回switched/pending仍用于描述当前请求是否尚在运行，旧签名不兼容。

ISubAgentOrchestrator.launch移除temperature，其余参数保持；普通子Agent从角色完整配置取得温度。新BaseLLMClient.aclose为必需契约，插件须更新。纯类型、History及Profile持久化key未变，未运行导入/校验/构建或应用。

## 会话查询与归档契约（2026-11-05，当前约定）

ISessionManager新增 `get_session_views(self, *, include_colloquy: bool = False) -> list[SessionView]`。默认生成普通会话的调用局部关系投影；显式True包含随意聊聊，供需要完整关系的调用方使用。get/get_all签名与内部SessionInfo类型保持，continuations只属于SessionView，不在内部状态或索引中保存；输出复制可变列表、按创建时间/ID排序延续。

`archive(self, session_id: str, *, strict: bool = False) -> None` 移除continuation_sid，只归档状态；关系只认子会话parents，目标自动延续保留严格提交选项。实现、上层委托、HTTP和主/多Loop调用方配套更新，旧签名/单值字段不保留兼容。新增纯类型在entity.puretype显式导出，无反向业务依赖或新System。未运行测试、导入、校验、构建或应用；部署与人工验收见任务2026-11-04_2。

## 目标服务、审批事件与Cron边界（2026-11-04）

`ISessionManager.goals`公开唯一SessionGoalService叶服务，具体类仅TYPE_CHECKING导入；`close_active_goals_for_shutdown`由Application在冻结业务后关闭目标。`create/create_with_context/archive/remove`新增默认false的strict参数，严格索引创建/归档/删除由目标服务与真实主索引提交协调，普通调用保持原行为。

`IFrontendSink.emit_approval_mode(session_id, ApprovalMode)`复用既有HANDSFREE_MODE消息，StartGoal和原MessageRouter共用，不增加WS类型。`ICronRouter`新增无待通知任务检查与同步准入方法，锁内只运行内存队列action，真实资源所有权不变。

System槽位/依赖图、APIComponent发现、第三方依赖和原History存储不变。仅源码/文档修改与只读审阅，未运行导入、校验、构建或应用。

## 审批叶类型注解来源（2026-11-02）

`IApprovalSystem`的`ToolAllowlistStore/ApprovalBackendManager/ApprovalModeStore`类型注解来源随审批包迁移至`system.approval`各子模块，仍仅在`TYPE_CHECKING`中导入，不增加运行期实现导入、接口基类或属性/方法签名变化。`ApprovalSystem`仍按原接口槽位装配，完整归属见[审批系统文档](../system/approval/DEV-README.md)。本次仅来源同步与文本审阅，未运行校验、实际导入、测试、构建或应用。

## 工具结果内容契约（2026-11-02）

`IAgentSink.emit_tool_result` 的 `content` 参数为 `entity.puretype.MessageContent`：字符串或序列化媒体块列表。其余参数、默认值、工具调用 ID、独立耗时与嵌入消息通道保持不变。`FrontendSink` 将完整内容放在 `tool_result.result`，`ParentAgentSink` 将其放在子会话 `tool_result` 事件的 `content`；两个实现都不在接口边界把媒体转换成占位文本。

内容来自已提交工具消息的共享展示投影，日志文本视图仍独立。没有新增 System、服务依赖、事件名称或持久化字段；父Agent纯文本反馈与关闭/发送所有权保持。前后端需同步更新，实际运行、校验与构建未由开发助手AI执行。

本包声明公开接口与公共能力基类，不承载具体业务服务实现，也不创建Application、连接或后台任务。System查询/依赖/装配使用I...接口槽位；实现及资源所有权仍在各业务包，现有21个System槽位不因API端点组件增加。

## APIComponent

`api_component.py::APIComponent`继承framework.AsyncComponent和ABC，是API端点组件契约，不是System槽位，也不继承BaseModel。具体实现均位于gateway/apis，每个具体类独立文件，由唯一GatewaySystem通过add_component持有。

公开能力：
- priority类级元数据：`ClassVar[int]`，默认使用GATEWAY_API_DEFAULT_PRIORITY（0）；数值小者先display，同值保留发现顺序。Gateway应用保留1000作为唯一末尾声明，普通组件必须小于1000；通用发现入口不检查优先级。
- gateway只读property：通过framework公开parent_system取得并显式核对IGatewaySystem；未绑定/绑定错误直接RuntimeError。
- get_system(system_type)：委托同一父Gateway查询其他已就绪System，不缓存服务或架构镜像。
- display(router)：具体类显式登记原URL、方法、name和响应模型；不根据类名生成路径。
- handler：具体实现提供FastAPI可检查的真实参数/同步或异步签名；不统一包装成async，不修改__signature__。

构造/导入/注册只建立协议元数据，不查询Application或外部资源。Gateway在自身awake完成前装配组件，因此工厂接收已绑定Gateway参数，不能再从Application查询尚未awake的IGatewaySystem，也不读取尚未赋值的fastapi_app。没有额外组件初始化/清理服务；重复装配作为逻辑错误快速失败。

组件不保存当前Request、WebSocket、session_id、订阅、单次Future或结果。原System/TaskOwner负责真实资源和取消交接，组件父关系不会取代生命周期所有权。异常来自entity.error或框架，不在此包复制定义。

## IGatewaySystem装配契约

`display_apis(self, router: APIRouter) -> None`是同步一次性装配入口。server工厂创建局部路由表后委托此接口，GatewaySystem收集模块级实例、稳定排序，全部绑定后再逐个display，并在include_router前检查重复路由。接口只依赖APIRouter，不反向导入APIComponent或具体发现实现。

模块内实例变量名不限，收集按类型并按身份去重；组件创建发生在模块导入时，构造仅建立framework内存字段，不取得运行时依赖。GatewaySystem的一次性状态拒绝重复装配，模块缓存中的已绑定实例也由framework拒绝再次绑定；不自动解绑、克隆、reload或复位重试，不承诺同进程第二次装配。

## 依赖方向

api_component单向依赖framework、FastAPI APIRouter和gateway_system接口；IGatewaySystem不反向依赖具体API实现。接口包入口显式再导出APIComponent，自身不执行发现或反射；按类型实例发现由独立StrictDiscovery承担，装配和display由GatewaySystem承担。消息前纯类型不反向导入接口实现/业务包；HTTPErrorDetail仅为不持久化的数据契约。

其他接口与ILoggableSystem/IDPRuntimeSystem继承、关闭准备及Logger根依赖保持既有规范，见根DEV-class_relationships和system开发文档。本轮未新增依赖版本、System、持久化模型或easysave key；未运行校验、导入、构建或应用，完整部署和运行验收由用户执行。
