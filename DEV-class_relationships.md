# Agent Loop 类关系图

## Application装配清单函数归属（2026-11-09）

原`system.application._build_system_manifest`迁至`util.system_manifest.build_system_manifest`，由Application.start在原位置调用；22个接口槽位、实现实例构造参数与顺序保持。新模块只在函数调用时导入具体实现并返回本次新实例，不注册、唤醒、缓存或查询Application。Application继续独立负责依赖图校验和framework注册表中的唯一System所有权，生命周期、继承、依赖声明、protected访问和持久化格式均不变。

此模块是util中明确的装配入口例外，不放宽其他辅助函数的业务依赖约束；旧函数不保留转发。须配套部署Application与新模块并重启。仅源码/文档与只读审阅，未运行导入、校验、测试、构建或应用；下文历史记录中的旧函数位置由本节覆盖。

## 握手与轮次的权威名单发送归属（2026-11-09）

ChatWebSocketAPI持有原请求局部manager/Loop，在身份发送await之后重新查询当前注册Loop，同步捕获并序列化History同步的名单、processing、计数与用量；普通/随意聊聊明确空列表，Multi实际名单，缺失不提供模式。MessageRouter轮次同步继续由当前注册Loop决定名单/processing，轮次参数Loop仅提供原History/用量。主Agent实际名字仍由既有MainAgentIdentity/身份事件负责。

以上均为连接/调用局部变量，不新增Owner、System、缓存、锁、protected访问或持久化字段，原继承关系及异常边界不变。与输入目标修复成组部署；未运行导入、校验、测试、构建或应用，人工验收见任务2026-11-09_4的P4/P5场景。

## 输入选择与投递结果归属（2026-11-09）

ISubAgentOrchestrator增加只读同步user_direct_unavailable_reason；唯一编排器查询已有父上下文，真实chat_user_direct在无await注入段复用准入。MessageRouter只保存调用局部完整目标结果并发送独立UserMessageDeliveryEvent纯模型，不引入投递System、共享账本或持久化字段。MultiAgentLoop仅增加初始ws响应失效状态，Parent/队列/Worker及模式交接继承关系不变。

前端唯一useWebSocket持有useInputTargetSelection；原localStorage三键所有权从Layout移到该hook。SessionStore拥有角色名单，SubagentManager拥有当前scope/token/revision和逐ID运行/不可用确认；同步ref与React发布同一快照。chatRuntimeStore.pendingMessages是输入材料和接收/主消费事实的唯一表，不保存到History。历史修改重建可显式保留同sid记录，真正切换清除。InputDeliveryNotices只在render投影材料，图片由既有Layout灯箱持有，无额外Owner。

无新增protected外部访问、System槽位、服务缓存、继承或存储版本。前后端成组部署及待用户验收见任务2026-11-09_4；未运行测试、导入、校验、构建或应用。

## 子会话启动状态与反馈归属（2026-11-09）

`_OrchestratorContext`的普通/临时Agent启动沿现有`_push_subagent_ws(event=None, status_override=running)`发布状态，`SubAgentUpdate.status`仍是运行状态载体，启动反馈为空。active/name登记、历史回放、初始提示、任务和waiter创建顺序及回滚所有权保持，不将启动通知加入History。

前端反馈仍由唯一`useSubagentManager`持有，其私有纯函数`isSubagentStartupFeedback`在实时与快照两入口精确识别旧status/started通知，清理当前更新涉及的子会话反馈；工具索引和快照匹配都使用清理后的数组。`SubagentCard`与消息转换器保持原责任，无新增字段、缓存、服务、protected外部访问、轮询或生命周期所有者，正式模型与存储版本不变。

本次仅源码/文档与只读审阅，未运行导入、测试、校验、构建或应用；配套部署、回滚和待用户人工验收边界见任务2026-11-09_2及subagent/frontend开发文档。

## 钩子系统提示词的声明与归属（2026-11-09）

`entity/puretype/hooks.py::MessageHookDefinition`是无方法、非持久化BaseModel，显式保存source_name及tag_fn/msg_fn/fixator_fn/system_prompt_fn；仅依赖标准库和pydantic，由puretype入口导出，不依赖正式消息类、不进入typeref。`load_message_hooks`仍是动态发现边界，按文件名排序返回声明模型；BaseAgentLoop的既有`_message_hooks_cache`由`list[dict] | None`改为`list[MessageHookDefinition] | None`，所有权及首次加载缓存保持，不保存说明文本或当前请求。

Base新增protected自用方法`_collect_hook_system_prompts() -> list[str]`，复用缓存并把当前Loop的session_id/workspace/runtime_ctx交给独立`collect_hook_system_prompts`。后者仅执行新说明回调，不调用tag/message/fixator，不读取他类protected字段，不建第二份注册表。Parent在自身提示词组装调用，Colloquy继承；Multi在每次request_provider的公共分支调用一次；普通Sub在自身组装调用并使用自己的sid。Task原显式空system覆写保持，不在基类历史拼接强行注入，不向Profile或History追加说明。

| 所有者 | 声明/材料 | 生命周期与访问 |
| --- | --- | --- |
| BaseAgentLoop | `_message_hooks_cache`、`_load_message_hooks()`、`_collect_hook_system_prompts()` | 同一Loop持有声明，继承类通过self调用；不新增外部protected访问 |
| MessageHookDefinition | 文件名、四种回调引用 | 纯声明，不持有Application、Runtime、模块、会话、返回文本或后台资源 |
| 各提示词组装调用 | `list[str]`说明及独立system消息 | 仅本次局部请求/视图；不缓存到AgentProfile/_ctx或持久化History |

新说明函数要求无副作用；缺失/空白合法，定义非法沿原ERROR加载边界跳过，执行异常及非法返回真实失败，旧message/fixator异常策略保持。反射仅用于外部可选导出发现，业务字段显式访问。无新继承层、System、框架依赖、Application字段、持久化类/type token/key。time hook只新增常态解释并纠正调用间隔/首次记录文案，缓存和启动标记所有权不改。仅源码/文档与只读审阅，未运行校验、测试、实际导入、构建或应用；完整边界和用户验收见任务2026-11-09_3及entry/subagent文档。

## 业务模块接口导入位置（2026-11-09）

Application、工具发现器、Gateway、子Agent编排器及主会话Loop相关业务模块合并运行期interface导入到模块顶层；具体实现及架构查询继续沿原延迟边界，纯注解继续TYPE_CHECKING。未新增继承关系、System依赖边、对象所有者、protected字段访问或持久化类型。接口包集中再导出及util运行期I/O入口的局部导入保持，完整范围见根DEV-README的「业务模块接口导入整理」。本次仅源码/文档及只读差异审阅，未运行导入、校验、测试、构建或应用。

## 工具时间展示与模型读取副本（2026-11-06，适配类型化结果）

时间展示不新增继承关系、System槽位、Application所有权、protected字段或跨类私有访问。四个工具模块各自拥有本次输出的展示副本，均在包装为ToolOutput之前转换：ListSessions在数值排序分页之后转换活动时间，Shell启动／停止共用_shell_info_to_result，端点只投影handler结果、不改公开服务适配函数；Cron由_format_cron_schedule_result／_format_cron_task_info复制成功结果与强类型任务快照，message和结构化next_run共用本地化字段，列表同时转换last_run。SessionQueryItem、ShellInfo、DynamicEndpointInfo的数值字段及CronTaskInfo的ISO字段仍属于原服务／存储；无类型镜像或第二份业务真相。

util.time_format提供秒／毫秒及带时区ISO到本地时间与偏移的无状态函数，ISO入口用UTC timedelta整日／整秒再委托原秒入口，不经浮点timestamp；Cron只依赖该公开函数和既有CronTaskInfo，无服务实现反向依赖。util.tool_result_metadata只依赖标准库及time_format，不反向引入entity或业务实现。正式ToolResultMessage.get_content从call_meta构造模型读取副本，格式化application_time并移除副本中的application_time_ms，再沿正式元信息文本边界交付；有序content、媒体及ModTextBlock身份保持，不解析正文或追加旧result_text_blocks。权威call_meta及ToolResultNotification里的ToolCallMeta仍保持原机器字段，模型副本与权威实例用途不得混用。

ToolExecutor与SubAgentLoop在原采样位置取得唯一绝对毫秒，格式化同一值为application_time；审批与执行耗时仍依原单调时钟和归属，不改时长定义。prepare_tool_result、after正文替换、Sink和前端meta提取继续读权威call_meta；OpenAI／Anthropic经get_content／as_content读取模型副本。辅助摘要由message_to_plain_text读取正式正文及嵌入消息，默认省略调用元信息；工具链大小估算显式包含原始call_meta并另外计入媒体载荷长度，不经get_content。时间投影不改变该元信息计量，业务正文的日期文本仍按实际长度计入，算法／阈值本身未改。

时间展示本身不再新增类、字段、持久化类型、type token或easysave key，正式结果字段与History v3以下文类型化契约为准。旧History v1/v2先经版本化加载在内存迁移为v3，再走同一模型读取入口；既有业务数值或Cron ISO正文不回填，不恢复旧dict／尾部文本结果协议。前端原业务REST保持：会话等仍用数值，Cron仍用带时区ISO及原精度，工具展示文本不回灌日期计算。时间变更无需单独前端构建，合并版本仍按类型化结果的配套部署要求交付。仅源码与文档实施及只读审阅，未运行导入、测试、校验、构建或应用；完整用户验收／配套部署见任务2026-11-06_3及根开发文档。

## 模式切换接续的所有权（2026-11-09）

`LoopContinuationState`是entity/puretype中的非持久化纯模型，只含phase和目标activity_id。来源SessionMessageQueue的`_outgoing_continuation`与目标的`_incoming_continuation`引用同一实例；不保存Loop/Task/Profile/消息，不进入typeref。目标队列唯一consumer调度`IMainSessionLoop.run_loop_continuation`，child归原_round_tasks，关闭协调归原_stop_task；SessionManager的_retirement_tasks只等待交接，不持有新LLM整段回复。

队列公开登记、claim、取消、finish、release_handoff及abort_handoff；finish/abort的bool结果只允许一个调用者领取最终通知。consumer在真实child结束后结算，停止协调者在consumer/child均结束后兜底未启动协程；超时保留真实工作并报告失败。mark_stopped只冻结退休来源，正式关闭才取消接续。

BaseAgentLoop公开get_on_round_done和adopt_token_usage；IMainSessionLoop公开notify_round_done、is_current_session_loop及接续契约。中断在expected task匹配后取消待接续，reply_scope异常使出向接续失败。Parent/Multi共享各自resume主体；自动路径活动由队列按ID结束。Manager通过公开getter/setter交接回调、通过用量getter/adopt交接最终统计，未新增跨类protected访问或System槽位。

Parent成功loop_replaced出口严格提交已执行前缀follow-up；Multi的三个级联外层出口核对当前注册身份，退役者不旋转。MessageRouter握手/输入绑定回调，processing按当前注册Loop投影。无持久化版本变化，未运行测试、校验、导入、构建或应用；完整约定及待用户验收见任务2026-11-09_1。

## 主会话SOUL身份归属（2026-11-09）

IMainSessionLoop共同持有_main_agent_identity、_identity_reload_requested和_identity_notified；Parent及Multi显式初始化，owner复用BaseAgentLoop公开get_session_export_guard()[0]。prepare_main_agent_request捕获完整Profile并同步应用候选，publish沿唯一IFrontendSink发布；Runtime的全局名称字段、读取器及接口移除。system/soul.py只有无缓存函数，实际I/O内部查询IFileSystem，不新增System。

SoulFileSelection/MainAgentIdentity/MainAgentRequestSnapshot/AgentRequestSnapshot与RefreshIdentityState是消息前非持久化纯类型；头像响应新增session_id和identity。StreamConsumer不保存构造期角色，每次consume显式传入；MultiAgentWorker唯一request_provider提供同次名称、Profile与提示词，角色只在请求间变化，round按实际创建者释放。主参与者候选先经SessionManager公开接口严格落名单再发布，不新增他类protected访问。

Multi三个输入入口捕获的MainAgentRequestSnapshot仅在本次_cascade及首个主_run_single_agent调用的局部作用域传递：非主槽位不消费，首次主槽位分发前清空级联待用值，主request_provider首次使用后清空闭包待用值；后续请求重新prepare，未调度主槽位不跨级联缓存。IMainSessionLoop的只读identity_refresh_pending直接公开已有_identity_reload_requested事实，不增加状态字段；SessionManager.replace_loop在同步Profile交接段通过此属性和request_identity_refresh按OR保留刷新意图，不读取他类protected字段、不改变新Loop的owner/revision或提前应用刷新。

不同名称沿History现有可见性隔离，不重写旧角色或资源；同名视为同一角色。线程头像组装接收明确身份和会话ID，不回查Loop/Runtime。前端仅一份当前会话映射，以session/generation/owner/revision控制提交。无持久化类型/key、System数量或第三方变更；本节覆盖下文进程级主角色名及固定头像来源的旧关系。部署与待用户验收见任务2026-11-08_5，未运行校验或应用。

## Agentspace前端媒体资源归属（2026-11-08）

本次只调整前端数据与资源归属，不新增Application/System/后端接口、跨类protected访问、History字段、持久化模型或easysave key。

| 所有者 | 状态/资源 | 边界 |
| --- | --- | --- |
| useAgentspace唯一reducer | TextOpenTab/MediaOpenTab联合、活动标签、previewRevision | 媒体固定干净且无冲突，不携带文本正文/版本；文本专属操作须kind和expectedPath守卫 |
| useAgentspace原请求登记 | epoch/generation及operationVersionsRef.appliedPathMove | 本地rename与SSE共用applyPathMove，失效旧/新路径与后代；按operation_id防重，元信息更新保留已应用事实，不另设操作表 |
| MediaFilePreview单次effect | AbortController、来源lease、该effect捕获的player和active标记 | HEAD/事件迟到不提交，取消/停播/清除src后释放租约；不把lease或player放入OpenTab或全局Store |
| MediaFilePreview组件 | 当前展示元信息、加载/失败状态及灯箱选择 | 只挂载活跃文件，路径/id/revision重建；Lightbox沿原Portal显示，离开卸载 |
| 独立预览来源适配 | 当前虚拟SVG生成的独立Blob URL | 逐次读取唯一模拟Store，租约唯一释放；不回源真实工作空间或新增全局媒体缓存 |

活动标签因跨类别改名关闭时先选右侧幸存者、再选左侧；纯reducer按实际关闭集合生成提示。锁从当前权威locks投影新路径，不改写锁记录。媒体只读操作仍使用现有public文件服务和Sandbox授权，SSE只发布失效，不增加轮询/连接。无身份watcher移动不承诺完整文件对象身份。

仅源码/文档实施与只读审阅，未运行类型检查、测试、构建或应用；用户部署、回滚和V01—V34人工验收边界见[前端开发文档](origin_agent/frontend/DEV-README.md)。

## 失败启动查询与内部文件标记（2026-11-08，P5实施）

Application.start的注册/唤醒错误分支先进入STOPPING；_cleanup_startup_failure向内部_unregister_systems显式传startup_failure=True，后者默认False供普通关闭使用。失败awake准备、真实工具工作屏障和全部System准备正常完成后，失败启动才进入FAILED，再沿原Logger根级联和已持有Runtime清理资源。准备期间current允许架构查询，Runtime仍拒绝新业务；准备失败或取消保留原hold、绑定依赖和硬截止，不提前终态。current对FAILED/CLOSED的拒绝规则保持，终态之后的清理只用原已持有对象，不新增FS字段、任务或资源所有者。

纯常量依赖为entity.constant.agentspace→entity.constant.filesystem：旧AGENTSPACE_ATOMIC_TMP_SUFFIX引用新FILESYSTEM_INTERNAL_ATOMIC_TMP_SUFFIX（.agentspace.tmp），模型保存用该内部标记，普通文本默认FILESYSTEM_ATOMIC_TMP_SUFFIX仍为.tmp。Watcher/Profile/编辑器沿旧名称取得原值，FileSystem不反向导入Agentspace或Runtime。此处修正下文阶段15中失败启动查询无遗漏的旧判断；P5源码已实施，仍待用户确认与重新REVIEW，未运行验收。

## FileSystem依赖与资源归属（2026-11-08，最终实施）

```mermaid
flowchart LR
    Tools[filesystem 工具集] --> Sandbox
    Sandbox --> FileSystem
    Runtime[RuntimeSystem] --> FileSystem
    Stores[运行期消费者] --> FileSystem
    FileSystem --> Logger[LoggerSystem]
```

Application持有唯一IFileSystem槽位，manifest顺序以Logger、FileSystem、Runtime开始，共22个System。图中箭头表示使用/依赖方向，FileSystem没有返回Runtime的依赖；非System消费者在操作时查询架构，不另存服务。以下阶段记录共同描述最终实现；部署、例外和用户验收见[FileSystem文档](origin_agent/system/filesystem/DEV-README.md)。

新增IFileSystem槽位与`system/filesystem/FileSystem`实现；继承ILoggableSystem，仅声明Logger依赖，不继承IDPRuntimeSystem。Application持有唯一实例，Runtime、LLMProfileStore、ApprovalSystem与ModalityCapabilitySystem显式依赖FileSystem；AgentLoopSettingsStore由Runtime持有，构造只接收业务路径，I/O通过私有只读_filesystem属性查询Application架构。依赖方向为Runtime→FileSystem→Logger，避免FileSystem反向依赖Runtime。

FileSystem无后台/缓存/自有流资源；返回的流、fd、目录上下文归调用者。业务锁、配置备份校验、Profile引用图及内存提交点仍由原Store拥有，实际物理I/O统一委托。Sandbox新增IFileSystem依赖，通过自身get_system查询服务，仍拥有命名空间、动态空间锁及权限解释。bind_read从同次解析取得ResolvedPath和根快照，创建单次调用持有的ISandboxReadAccess；其namespace为str，支持动态名称，不登记到Application或持久化。绑定读取对象及目录项在实际I/O时查询Application架构，不接收或缓存FS实例；ISandboxDirectoryEntry只开放元信息，不扩大内容读取权限，流仍由打开方关闭。

11个filesystem工具已各自独立声明在`buildin_tools/tools/filesystem/`，共享_access/_metadata/_lsp只提供无状态辅助，修改记录仍由父目录FileChangeRecorder处理。读取保存ISandboxReadAccess，目录项使用元信息接口；不向Application/工具共享实例写入单次调用材料，也不直接查询物理IFileSystem。没有新增protected字段跨类读取、持久化模型或key变化；整批计划内迁移已实施，用户验收未执行。未运行导入、校验、测试、构建或应用。

SessionStore、SessionFileChangeStore和SessionGoalStore通过私有只读_filesystem属性在使用时查询Application.current().get_system(IFileSystem)，不新增构造参数或实例缓存。文件修改记录的_cache/_locks仍由原Store持有，目标状态仍由SessionGoalService持有。SubAgentOrchestrator、Gateway及其他消费者System保留FS依赖；_OrchestratorContext、SessionExportService和Store之间不传播FS参数。共享util/history_storage的load_history_file(path)在函数内部延迟导入并查询架构，纯转换仍无需运行期服务。68项已核对三处Profile API的SessionStore原构造及指针链，未改变锁、根对象提交、缓存失效或广播顺序。没有新增模型字段、持久化key或后台资源。

AgentspaceService已将编辑器、路径身份及版本复核的物理操作委托FileSystem，通过自身只读_filesystem属性查询架构。其拥有的AgentspaceTrashStore、AgentspaceWatcher、SessionVariableService及SessionVisualResourceService保持原业务构造参数，通过只读属性或静态I/O函数内部查询Application架构，不另持FS字段。垃圾桶状态、变量预算/继承身份、视觉解析与版本计算仍由原叶对象负责；watchdog及Timer资源仍归Watcher，服务在解绑前完成原恢复任务及监听线程的退出等待。目录扫描返回的IFileSystemEntry只在扫描上下文内使用，流仍由业务调用者关闭。没有新增System、持久化字段或跨类protected访问。

SessionExportService、ApprovalModeStore与ToolAllowlistStore同样在私有只读属性中查询FileSystem；导出线程池、并发票据、取消与真实工作退出仍归原服务，关闭流不需要再次查询架构。local_fonts与能力缓存函数在I/O入口内部查架构；字体MIME等纯转换不查询。角色档案目录、附加提示词与头像校验使用Sandbox绑定访问，检查与正文读取沿同一授权目标。普通审批模式和白名单保留尽力保存，strict模式用FS.save_model_atomic成功后发布；能力缓存使用原默认EasySaveConfig类型配置和原key，不改存储图。各对象未增加FS构造参数、服务缓存或外部protected访问。

新增system.paths/templates/pkgmgr为无状态运行期函数模块，内部查IFileSystem，基于util.pathutils.__file__保留原路径基准；不注册新System。ToolDiscoverySystem显式增加IFileSystem依赖，路径与源码扫描均已接入；插件/客户端发现器及技能/mod文件访问截至阶段9也已委托。prompt和mods的自身磁盘访问通过架构查询，纯渲染不查询。entity.messages的CharacterConversationMessage.as_content仅新增可选template_reader方法参数，角色/身份前缀全局缓存、模型字段和持久化key保持；格式转换器显式传递回调且只交给角色对话分支，不进入普通消息kwargs。两份宿主客户端在普通/流式和resume中传system.templates.read_template，entity与格式转换模块均不导入Application，离线默认读法保留。

截至阶段8，LSPManager与ShellManager显式增加IFileSystem依赖，自身get_system执行文件/目录/可执行探测；pyright、ConPTY及读取/清理线程和任务的拥有关系保持。ShellManager._resolve_shell由私有静态方法改为实例方法，仅现有self调用，用于自身架构查询，没有新增业务参数。SearchEngine函数在I/O入口内部查FS，操作局部流/迭代与ripgrep回调局部服务引用仍归真实工具工作，纯匹配/忽略组装不查询架构；入口检查沿Sandbox绑定目标，子进程与溢出日志仍经Sandbox。StrictDiscovery通过私有只读_filesystem属性查询，ToolDiscovery的源码/遍历/元信息访问也已全部委托；无新FS字段、构造参数、全局服务定位器或System槽位。Gateway原调用时点和无参发现器构造保持，FileSystem就绪独立于Gateway自身awake完成，不形成回环依赖。

阶段9的插件/客户端发现、skills loader/manager及mod loader均为原函数入口内部查询FS，调用者不保存或传播服务实例。技能提示词、CreateSkill/RecallSkill、RecallMod、mod候选及客户端/技能列表保持原业务签名；列表API由所属Gateway查询FS完成自己的存在检查，Gateway原依赖已覆盖。mod有界流仍由原with持有并关闭，身份/类型/预算错误不降级，纯关联/关键词/模板/序列化不查询架构。没有新增数据模型、类型映射、持久化key、共享能力字段或System槽位。

阶段10的MCPSystem增加IFileSystem依赖，在自身查询下完成配置读/独占创建。MCPCore、MCPOAuthManager、McpTokenStorage与remove_oauth_tokens保持原业务签名，实际文件helper或只读属性内部查询架构；原Core Runtime引用、专用loop/thread、MCPThreadWork、OAuth请求/回调等拥有关系不改。stderr仍沿Core共享句柄/锁，开流经FS，关闭只操作已有流；P4文本流buffering可选参数从接口到stdlib透传，MCP传1保持行缓冲。OAuth JSON、0700/0600、O_EXCL、fsync、原子替换和mtime/到期恢复保持，不引入FS字段或数据模型变化。MCPSystem绑定期间等待原Core/Manager/工作线程真实退出，FileSystem仍无Runtime反向依赖。

阶段11的CronRouter和DynamicEndpointSystem显式依赖IFileSystem，在自身get_system查询下处理JSON、目录、日志流及原子发布，业务状态、锁和Timer/进程所有权不变；日志仍经Sandbox授权，流在原with中关闭。chat.SessionManager通过私有只读_filesystem属性查Application，保持原业务构造及普通/严格索引恢复和提交边界，不缓存FS。正式SessionManager已有FS依赖，多Agent模板流由自身查询打开并完整读取，ChatSessionManager及两个Store构造保持原参数。没有新增共享服务字段、protected跨类访问、数据模型/key或System槽位。

阶段12的MessageRouter上传和frontend_assets运行期函数在实际I/O时内部查询Application；server与API组件通过已绑定Gateway查询FS，启动装配不反查尚未awake的Gateway槽位。上传源与结果、页面/静态文件、视觉探测及ZIP材料仍属单次调用，未存入共享组件或System。原文件选择器子进程/执行器、serve/ZIP同步线程池及流with关闭保持；FileResponse、StaticFiles与zipfile内部访问仍归库边界。字体及Profile API调用核对完成，无FS形参/实例缓存、新System、protected跨类访问或持久化结构变化。

阶段13的Base/Multi Loop、SubAgentLoop通过已有app属性查询FS，app本身仍返回Application.current，没有新增服务字段或构造参数。钩子扫描、子Agent临时目录及evolve运行期I/O函数内部查询架构；已有SubAgentOrchestrator、SessionManager和Gateway的依赖与关闭编排覆盖原业务工作。History继续按原key、类型配置和校验时点直接保存模型，模板全局缓存/纯渲染、钩子模块身份及任务/客户端退出所有权保持。进化、前端和多Agent工具沿原Sandbox授权与架构查询，命令/后处理不改；其他共享模板、角色绑定与构造调用只核对原接口。没有新增System、持久化字段/key、protected跨类访问或后台资源。

阶段14的归档/差异、浏览器/自动化及已知宿主记忆钩子均在实际I/O函数内部查询FS，业务签名与原资源拥有关系保持，无服务字段或参数传播。差异工具移除导入期磁盘resolve，在业务调用按同一__file__基准计算fast/origin根，保留原fork路径缓存；没有新增FS缓存。浏览器进程、CDP连接、截图与GDI/Pillow/OpenCV仍归原业务或库，FS只处理自有目录、探测和字节读取。钩子内部导入与查询位于函数体，五区快照、独立JSON版本及标记先于返回的提交关系保持，不查询History或新增后台工作。FileSystem仍只依赖Logger，不持有这些工具、钩子或Runtime。

阶段15只读核对运行期/离线调用与关闭链后，删除无外部调用的util/atomic_io.py和util/easysave_io.py，不保留转发。Application仍先封闭并等待真实工具工作，提交主/子History，在绑定期间完成MCP、Watcher/Timer、Cron和导出线程池准备，再由Logger根级联注销。Runtime在FS之后唤醒并依赖FS；FileSystem不属于Runtime准备类、无自有资源，唤醒/注销均空操作；解绑后Runtime只更新内存，最终cleanup使用已捕获对象引用。MCP stderr关闭仅操作已持有流，不重新查询架构。此结论为源码审阅，未验证真实退出；四个非退役依赖的宿主钩子按FS-D4/FS-D6范围外保留，未新增其架构依赖或改变持久化。

## ReadForward内置工具与调用资源归属（2026-11-07）

`buildin_tools/tools/filesystem/read_forward.py::ReadForwardTool`继承TypedTool[None]，由独立filesystem TOOLSET交给既有ToolDiscoverySystem/ToolRegistry发现、预热与merge注册；宿主旧自定义声明删除。无新增System或发现器入口，工具共享实例不保存本次会话、文件、Profile、客户端、结果或状态。旧read_forward加载记录不迁移，当前工具按filesystem过滤，工具名与History消息结构保持。

| 所有者/边界 | 材料及公开访问 | 生命周期 |
| --- | --- | --- |
| ReadForward本次handler | 参数、经Sandbox解析的文件验证表、有序正式块及JSON计量 | 本次调用局部，不保存到共享工具或持久化 |
| 唯一ILLMProfileStore | locked内get_profile后snapshot_profile，完整保留引用图 | 根对象仍归Store；独立快照只用于本次请求，不在await后重新选择 |
| 本次LLMClientScope/ManagedLLMClient | 通过IRuntimeSystem取得既有资源预留能力，get_client后一次逻辑chat，finally close | Scope退役，真实请求/SDK关闭由既有Runtime登记器持续持有；取消/双失败/迟到失败不转成功 |
| ToolContext/AgentspaceService | agentspace_access逐个登记明确文件，recursive=False | 登记上下文不跨await，锁保留到所属回复轮次统一释放；非ws按原服务忽略 |
| entity.constant/util.media_files | 七项MIME/单文件限制/音频映射，公开推断/分类函数 | 静态共享定义及无目标媒体读取的辅助接口，无业务Owner；标准库MIME初始化保持 |

Read只改变公共依赖来源，原媒体路由、meta及文件锁保持。两工具之间无私有导入，新handler只通过ToolContext和I...接口访问服务，异常从entity.error统一导入；没有新protected字段外部访问、调用状态模型、接口签名、typeref或easysave key变化。结果为ToolOutput的一个StructuredDataBlock，媒体仅发送到指定目标，不加入调用方History或user follow-up。完整依赖、错误和部署边界见buildin_tools文档；未运行导入、校验、测试、构建、应用或模型请求，人工验收仍待用户执行。

## 动态端点归属与三条输入接收路径（2026-11-07，当前约定）

DynamicEndpointSystem继续占用IDynamicEndpointSystem槽位，唯一持有`_records: dict[tuple[str,str,str], DynamicEndpointInfo]`、锁及v2 JSON路径；记录不可变，候选验证/原子写成功后才替换表。三元键依次为session、Agent、name，公开查询返回副本；合法缺失会话记录保留但不开放。旧_endpoints名称键与按名称覆盖/删除机制退役，legacy只读加载、v2优先且坏版本不回退。DynamicEndpointAddress/StoreV2属于puretype，不依赖messages，不进入typeref。

ToolInputReservation新增调用级`_character_name`，通过IMain.get_tool_input_injector的必需角色参数由ToolExecutor实际char_name传入；不能从Multi的代表角色推断。InputDeliveryBuffer的include谓词选择匹配目标，未ready/强制调用工具/目标续行仍为屏障，选完才统一预订。预订材料仍不进入History或共享工具对象。

IMain.run_pending_round改为reservation_id关键字输入与bool结果，Parent/Multi取得reply_scope处理锁后向原SessionMessageQueue选批。队列新增reserve_round_inputs、reserve_character_inputs及release_input_reservation，consumer不提前占用等锁输入。Multi._consume_character_inputs在_cascade弹出已有目标、创建Worker前await正式提交；工具嵌入、级联交替和空闲共用sequence确认，不新增队列/System或全局所有者。

IMain.can_respond_as由Parent比较实际当前角色、Multi核对当前参与者及动态可用档案；HTTP经此拒绝不可用目标，晚期失效由公共report_unavailable_dynamic_target保存SystemStatusMessage并通知，不替换响应角色。Parent构造动态消息保留原目标，避免Loop替换后把正文变为主Agent可见。History v3与Profile存储不变；源码实施不等于V01—V40人工验收通过。

## 类型化工具执行与冻结旧类型（2026-11-07，当前约定）

本节覆盖下文历史记录中的字典结果、`result_text_blocks` 和History v2描述。依赖方向保持 `puretype → messages → puretype_after`，`messages` 不反向导入消息后包；纯类型不持有运行服务。

| 所有者 | 字段及公开边界 | 生命周期 |
|---|---|---|
| `TypedTool[S]` | `_state_type`，通过只读 `state_type` 声明具体模型或NoneType；`create_execution` 创建关联执行 | 注册表共享工具声明 |
| `TypedToolExecution[S]` | `typed_tool`、`state: S \| None`；阶段 `invoke_*`、`clear_body_result`；公共注册表不读取state | 单次调用，不持久化 |
| `ToolHandlerResult[S]` | `output: ToolOutput`、`state: S \| None`；带构造校验的泛型BaseModel，位于业务模块 | 单次主体返回，不持久化 |
| `PreparedToolResult` | 正式消息、follow-up、输入预订、通知及执行关联；after只替换正文与错误标志 | 单次提交/通知 |
| `ToolResultMessage` | 正文、错误标志、调用元信息、嵌入用户消息；不持有state或follow-up | History v3 |

四个具体状态为 `HistoryCompressionState`、`GoalMutationToolState`、`EnterMultiAgentState`、`ExitMultiAgentState`；目标读取工具仍为None。多Agent切换从ToolContext确认当前Loop身份，状态模型不保存Loop引用。Application、System槽位及原生任务所有权不新增。

冻结的 `LegacyHistoryV1/V2`、`LegacyToolResultV1/V2` 仅属于消息后纯类型，由版本化解码namespace引用，不继承新版运行模型，不进入新保存typespace。共享加载器以memo连接旧根/消息与新版对象，复用未变消息/媒体及last_user_message身份；完整图验证不重建对象图。主存储与普通子Agent保存前验证并直接写v3；辅助读取只做内存转换和媒体占位。新工具消息、结构化数据块、嵌入用户消息使用v3稳定名，ToolCallMeta使用v1稳定名。

两层 `MessageBlockLocation` 贯通媒体控制、请求快照、描述提交与资源展示；嵌入媒体使用工具能力，不另建用户轮次。普通子Agent只提交内存描述，停止时保存；临时Agent不保存。Sink、WS、子快照和前端均携带正式错误标志。源码与文档已迁移，未运行导入、类型检查、测试、构建或应用；用户验收仍待完成。

## 主会话查询与实际类型公开契约（2026-11-06）

现有调用链新增`ListSessionsTool → ISessionManager.query_sessions(SessionQueryRequest) → SessionManager → SessionQueryPage`，请求／概况／分页模型集中在`entity/puretype/session_query.py`，不持久化，不依赖正式消息或后期纯类型。工具通过调用局部ToolContext取得唯一System，未新增服务镜像、System、缓存、锁或后台任务。

`IMainSessionLoop.loop_type -> Loop`为只读抽象属性，ParentAgentLoop返回parent，MultiAgentLoop返回multi，ColloquyLoop显式覆写colloquy；继承关系保持，不增加类型字段。该属性反映实际实例，已加载时查询用它而非索引类型，未加载时才使用索引值；多Agent恢复回退普通Loop的原有行为和索引保持。

SessionManager只在所属Runtime事件循环同步无await执行查询：调用既有get_session_views(include_colloquy=True)、get_all_loops，在自身已有删除锁内复制局部删除集合，过滤后排序分页；只对当前页调用公开loop_type、is_active及get_main_session_activity。所有元数据投影、Loop映射、删除集合及返回模型均为调用局部，不跨线程传递活动Loop，不向输出暴露可变内部引用；无新增外部protected访问或业务状态所有权。

最后活动时间、归档与关系持久语义不变，无新存储版本或typeref登记，正常工具History管线保持。新增抽象契约与全部实现须配套部署，未运行导入、校验、测试、构建或应用；单次连续捕获不承诺跨页或任意外部线程的全局事务快照，完整人工验收与部署说明见任务2026-11-06_1及根开发文档。

## 自动化窗口ABI与调用级状态归属（2026-11-06）

`buildin_tools/automation/window_find.py`、`window_enum_child.py`及`screen_capture.py`显式依赖同包`_win32.py`，后者只依赖标准库ctypes/wintypes。模块级独立WinDLL及函数包装只承载Windows ABI签名缓存，无Application查询或业务生命周期，不新增System、业务单例、客户端池、工具对象或Application字段，不持有窗口/DC/位图/线程/会话资源。截图内部旧GDI与DPI路径不迁移。

标准`wintypes.RECT`属于ctypes ABI结构，不是项目纯数据模型，不加入entity/puretype或typeref，不持久化。两个helper各自按调用分配输出RECT；共同WNDENUMPROC只定义回调类型，每次枚举的回调包装实例、结果列表和首个BaseException均由本次调用局部持有到原生返回，不写共享工具实例、模块业务字段或持久存储。回调入口已有异常时停止采集，原生返回后优先抛原异常；矩形读取失败立即以当前线程last-error抛标准WinError。

无新增跨类protected访问、正式消息类型或存储key变化。依赖与签名契约见[内置工具开发文档](origin_agent/buildin_tools/DEV-README.md)；仅源码/文档实施及只读审阅，未运行实际导入、测试、校验、构建或应用，运行验收由用户执行。

## 目标修订的调用与读取归属（2026-11-05）

IMainSessionLoop新增公开async interrupt_for_termination(self) -> None，普通LoopSessionManager与MultiAgentLoop公共终结委托；Gateway在termination_scope内先等待该能力再停止子Agent，单次expected_loop属于调用局部，不放APIComponent或Application。捕获任务匹配、不能自等、真实停止结果及Loop变化拒绝由公共能力/HTTP边界分别负责，无新System/持久化字段/异常族。

目标服务仍只持有原合并Handle；Cron拒绝准入不自行重排检查，真实Cron/队列/Loop事件负责下一次唤醒。前端useTabSystem持有单份目标hook，summary与五读取通道各持自身请求身份/取消控制/代际；前端历史headIds、日志覆盖区间和分页前缀是非持久调用状态，不替代服务端事实。图形和子组件只消费快照、不持有网络或业务执行；取消写权限与只读查询启用分开。GoalsPanel独立持有非持久的单条目展开状态，默认收起且不跟随hook自动选中展开；GoalsTab以ws.sessionId为面板key，切会话清除展开状态而不重建useTabSystem内的请求持有者。目标内嵌日志/全部会话日志的展开互斥，均经既有selectGoal/setJournalMode操作唯一hook，正文复核目标ID/日志范围后才渲染，不创建第二个hook或缓存。

独立预览以PreviewGoalsData作为唯一内存目标根，内部模型在预览types定义，正式前端只提供查询DTO。没有从正式前端导入不存在的SessionGoalsData/SessionGoalRecord，也不为预览增加后端类型入口。目标/transfer easysave v1、History/Profile/审批版本和全部关系投影保持。仅源码/文档与只读核对，未运行类型检查、导入、构建或应用。

## 完整配置与客户端资源归属（2026-11-05，当前约定）

BaseAgentLoop持有唯一已提交根选择_active_llm_profile，公共set_profile只校验/保存/发布选择，不创建SDK；capture_active_llm_profile在Store共享锁内完整复制。Parent/Multi共享实现，IMainSessionLoop声明捕获契约。Parent请求local profile及Worker的两个调用局部provider控制配置与提示词，不将请求配置放入Application/共享工具。ToolContext.llm_profile是明确请求/实例副本，None不隐式回退。Task工具通过ISessionManager取得当前父主会话最新捕获，不继承旧ToolContext副本。

entity.puretype.agent集中AgentProfile(character_name/system_prompts/llm_profile)与SubRuntimeContext(llm_profile/system_prompts/tool_timeout)；AgentConfig、旧typeref/版本常量、entry中的旧运行类定义与Sub上下文旧导出退役。非主AgentProfile保存完整固定图，主AgentProfile不复制根选择。Parent/Sub/Multi及Worker不再保存独立客户端/标量配置镜像；客户端作用域属于Parent一次工具循环、Worker一次run、普通/临时子Agent整个run，审批作用域由其后端持有，辅助模型在真实请求内部持有局部作用域。

RuntimeSystem直接持有唯一_llm_cleanup_producer，通过公开属性向资源所有者提供；ManagedLLMClient拥有真实chat任务/流集合及客户端关闭handle，ManagedLLMStream拥有真实读取、迭代器及唯一关闭handle。Scope只维护当前可复用代际。Registry在业务对象退出后保留尚未释放对象；不新增System或跨会话客户端池。类之间使用公开操作或明确回调交接，不访问他类私有字段。

util.llm_profile_graph只依赖entity纯类型，无Application、System或I/O；Store严格根成员检查与运行副本图复制分离。图复制保留所有普通字段及三条显式引用的拓扑，不model_dump降级。流先封闭准入，再结算实际读取/关闭迭代器，最后释放活动计数；客户端退役等待全部真实操作。必要收尾独立尝试、异常组保留取消及真实清理错误。现行持久化字段/key不变，新类型不进入typeref。详细签名、依赖和验收见任务2026-11-05_1；未运行校验、导入、测试、构建或应用。本节覆盖下文旧字段和类图中的AgentConfig/长寿命客户端记载。

## 会话关系投影的模型与对象归属（2026-11-05，当前约定）

`entity.puretype.session.SessionInfo` 仅持有内部会话元数据，移除continuation；parents为唯一持久化关系，parent仍是由parents[0]得到的旧冗余标量。新增无方法 `SessionView(SessionInfo)`，其continuations必需且仅属于调用局部响应；`SessionListResponse.sessions`显式保存这些投影，不是easysave类型，不进入typeref。

`gateway.session_projection.project_session_views(Sequence[SessionInfo]) -> list[SessionView]` 在调用局部一次建边、分组排序，显式复制parents/tags/agents等可变列表，保持顶层会话顺序，不修改内部对象。底层ChatSessionManager持有唯一会话表，完整加载成功后替换；公开 `get_session_views(*, include_colloquy=False)` 经上层SessionManager和ISessionManager委托，默认普通列表先过滤再投影，显式全范围可用于扩展。get/get_all保持内部类型，无新增缓存、Loop字段、Application成员、System或跨类protected访问。

归档接口接受session_id及可选strict关键字参数，只更新状态，不维护反向字段；strict用于目标自动延续先持久提交再发布内存。主/多会话的终结、合并和旋转均不传continuation_sid，原摘要hook与生命周期所有权不变。索引实际写入失败传播，原上层边界与内存先变更不自动回滚的事实保持；正常索引写入剔除旧反向字段，启动不修复关系。前端与预览只保存各自职责内的视图/事实，不双写反向状态。仅源码与文档实施、只读审阅，未运行测试、导入、校验、构建或应用；见任务2026-11-04_2的部署与人工验收。

## 目标服务、调度与会话所有权（2026-11-04）

`SessionManager` 持有唯一 `SessionGoalService` 叶服务，`ISessionManager.goals` 为访问入口；无新System/Application字段或独立Loop。服务拥有每会话目标根、转移记录、generation、Loop绑定、待检查Handle、终结scope及handoff事实，保存由`SessionGoalStore`执行，严格校验在`validation.py`。所有业务提交位于Runtime主循环；失败封闭会话写入并保留异常，非跨History事务。

`ToolContext` 增加非持久 `goal_guard`，ToolExecutor审批前捕获，Core七个工具after_handle提交；`BaseTool.main_agent_only`由Loop主Agent身份、Executor和Registry共同检查。`QueuedMessage.goal_ticket`来自`session.py`的GoalExecutionTicket，session→session_goals单向，GoalCancelResponse复用MainSessionInterruptResult；AgentResponse/WorkerResult移至`puretype.multi_agent`，后者增加stop_cascade，运行Worker类仍由entry实现。

`SessionMessageQueue`公开空闲判定、goal输入与合并检查，InputDeliveryBuffer增加accept_if_empty；`reply_scope`、轮次回调、Loop绑定及Cron状态变化触发检查。Cron增加has_pending_agent_notification/try_when_no_agent_notification，按Runtime→Cron→InputBuffer锁序接收；其他模块不直接访问私有任务表。

`IMainSessionLoop`提供primary_agent_name、has_pending_replies、active_round_task与匹配捕获轮次的中断；用户中断先取消目标，目标REST取消先按ID关闭再停止原轮次。程序关闭经SessionManager.close_active_goals_for_shutdown按权威缓存逐会话持久中断。终结scope覆盖HTTP/普通/多Agent公共入口，阻止终结期间新goal与自动续行。

`ChatSessionManager`持有启动`GoalRecoveryIndex`深快照与严格主索引读取，严格创建/归档/删除通过公开参数；prepared转移用来源归档状态、原主索引目标的parents与两端转移ID确认提交，退役continuation不参与。自动延续服务持有两根及逐次转移记录。S4严格归档后立即发布源/目标缓存并handoff blocked，S5记录持久成功后资源迁移，Loop/Cron改挂完成才解除；S5/S7异常按target/goal关闭。启动先只读prepared，存在时禁止旧索引备份/重建写回，全部恢复结束才允许随意聊聊初始化，关系修复保持移除。手动分支/合并保持空目标，合法永久删除授权在删除前写入关联committed记录。

`AgentResponse`和`WorkerResult`属于消息前非持久类型，不迁移History格式；goal ticket/guard/handoff/recovery index不进easysave。仅源码/文档实施与静态审阅，未运行校验、测试、构建或应用；完整接口说明见[目标包文档](origin_agent/system/session_goals/DEV-README.md)。

## 目标纯类型与存储基础（2026-11-04，实施中）

新增消息前类型 `entity/puretype/session_goals.py`：会话TODO、目标根、日志、逐次转移记录及请求/响应/调用级材料。`GoalExecutionTicket`在`entity/puretype/session.py`定义；目标响应单向引用同模块的MainSessionInterruptResult，session模块不反向依赖目标模型，消息体系依赖方向保持。所有纯模型无方法，复杂校验在`system/session_goals/validation.py`。11个持久类型/枚举分别登记目标或转移v1稳定名，非持久ticket/guard/handoff不登记。

SessionGoalStore目前仅持有sessions根路径，无缓存、Application查询或后台资源。`util.easysave_io.save_model_atomic`直接传BaseModel给easysave，临时文件属于单次调用；新异常集中entity/error/system.py，必要保存失败继承LifecycleFailure。尚未装配服务、修改Loop字段或注册System；该阶段不提供自动继续能力。后续计划因启动索引恢复衔接问题待修订，实施事实以任务文件为准；未运行实际导入、校验、测试、构建或应用。

## 摘要扩展与旋转回调归属（2026-11-04，含继承补充）

`BaseAgentLoop.extend_summary_message_context(self, message: CharacterConversationMessage, session_id: str) -> CharacterConversationMessage` 为调用方新构造的摘要同步收集一次hooks，通过model_copy只设置已有message_suffix/dynamic_message_suffix，保留原角色名、正文、可见性及mod字段，不修改原对象、History或Loop身份，也不保存/通知/重置钩子状态。原 `build_compression_summary_message(self, summary: str, *, session_id: str)` 保留签名，构造原system摘要后委托该方法一次；自动滑窗和CompressHistory调用点不重复收集。

`BaseAgentLoop.merge_sessions`在new_sid初始化try及变量安装上下文中调用公开扩展方法，单源/多源继承的唯一system摘要均以new_sid收集一次。`terminate_and_rotate_session`新增必需 `summary_context_extender: Callable[[CharacterConversationMessage, str], CharacterConversationMessage]` 参数，由LoopSessionManager传来源Loop绑定方法、MultiAgentLoop传自身绑定方法；回调只属于本次调用，不存入System/Loop或持久化。旋转在原USER_CHARACTER_NAME摘要构造后、初始History保存前以new_sid调用；不提前创建目标Loop或切换来源session_id/History。保存、父归档、迁移、运行时切换及失败清理责任保持原归属。

无新protected字段、跨类私有访问、Application成员、System、模型类型、持久化字段/key/type token或反向依赖；工具通过公开Loop方法复用，原审批专用get_hooks_context删除保持。固定/动态后缀仍按原可见性及最后用户消息身份发送，mod请求前准备保持；多Agent动态发送缺口不修复。钩子外部状态不重置、不承诺与History事务一致，原单hook跳过及失败传播保持。自动滑窗截断方向和实时历史失效边界未修改，详见entry文档。仅源码/文档实施与只读审阅，未运行校验、测试、导入、构建或应用；用户验收见任务2026-11-04_1及R2/R2.1。

## 审批与上下文钩子解耦（2026-11-03，当前约定）

`ToolExecutor.execute` 移除审批前的 `get_hooks_context` 调用；`execute_with_approval → request_user_confirm → _handsfree_confirm` 移除 `hooks_context` / `extra_context` 参数与传递，审批模型请求不再附加 `context` 字段。删除无其他调用方的 `BaseAgentLoop.get_hooks_context()`，保留用户消息及重新生成使用的 `_collect_hooks_context()` 与原钩子缓存。审批不再执行动态钩子或固着器，不改变模式分流、白名单、拒绝结果或子会话审批策略。

无新增字段、System、持久化类型或存储key变化；下文历史图中的 `_get_hooks_context` 记载不再代表现行接口。仅源码与文档修改、只读差异审阅，未运行校验、测试、构建或应用。

## Profile保存与共享读取的局部所有权（2026-11-03，当前约定）

`AgentspaceService`仍唯一持有`AgentspaceWatcher`，`LLMProfileStore`仍唯一持有配置根图和共享RLock；无新增System、锁、Application字段、Agent Loop字段或跨类私有访问。Profile外层临时文件复用已有`AGENTSPACE_ATOMIC_TMP_SUFFIX`，内层easysave事务名称自然继承，分类器及移动投影不变。

新`util.atomic_io.read_bytes_shared_delete`为无业务依赖的调用级辅助函数；Windows条件分支复用kernel32 DLL，新增CreateFileW/CloseHandle完整ABI绑定及msvcrt。HANDLE在转换成功前属于函数，open_osfhandle成功后由函数持有的CRT fd负责关闭；fdopen(closefd=False)创建借用流，先关流再关fd，不因流部分构造失败重复关闭底层资源。每阶段释放仅尝试一次，失败不宣称已释放，无后台回收登记或持久化状态。

`AgentspaceWatcher._version`是唯一新调用点，保持文本正规化与哈希。辅助函数的局部错误列表保留原操作及释放失败，单失败原样、多失败标准异常组；仅watcher非权威观察将单OSError或全OSError叶子组映射None（组完整记录），混合组原样传播。释放失败日志只含阶段、路径及异常，不输出配置正文。

`LLMProfileStore._save_unlocked`新增的primary_error仅为本次调用局部；外层路径missing_ok清理不覆盖主保存失败，双失败保留标准异常组。mkstemp初始fd关闭保持原边界。候选保存成功后提交原图的顺序、BaseModel身份、持久化字段、typeref和v2.1/冻结v2均不变。Windows共享删除不提升访问权限、不保证最新快照或解除外部独占；未确认本次日志占用者。仅源码与只读差异审阅，未运行实际导入、测试、校验、构建或应用，用户验收见任务2026-11-03_2及R1扩展。

## Read 媒体策略的字段与对象归属（2026-11-03，当前约定）

`entity.puretype.llm.LLMProfile`新增 `force_read_media_as_user: StrictBool` 默认false，HTTP `LLMProfilePayload`同名必需StrictBool；两者仍为无方法纯类型。唯一LLMProfileStore持有原根图，候选model_copy保留标量并按原逻辑重连三个配置引用和各全局用途引用；create/to_payload/_apply_profile_fields显式传递新值，提交不替换原配置身份。新增静态字段检查只校验profiles必要容器和该bool，不是全量根图验证器。

`SubRuntimeContext`新增同名默认false运行标量，不进入easysave。普通子Agent在build_subagent_context复制，_build_llm_client标量重建时传入；已启动实例保持自己的值。临时Agent保留snapshot_profile完整深快照与非空ctx.llm_profile优先，标量只保持上下文一致。多Agent原AgentProfile.llm_profile、ToolContext公开字段和所有权不变，无新增protected字段或跨类私有访问、AgentConfig持久化字段。

`filesystem._select_read_media_route`为无I/O纯函数，三类媒体基于完整能力与局部固定bool选择原_blocks/_user_blocks/转发出口；不改变共享能力事实、History/媒体类型和follow-up消费路径。系统提示词只单独显示策略，不触动探针/缓存。无新System、接口、依赖边或Application成员。

根对象easysave写key与稳定名升级v2.1，仅无新key才兼容v2；typeref同时映射两版根稳定名。旧字段默认false由模型构造提供，加载后/写盘前显式检查防止赋值绕过严格类型。保留v2冻结快照，不同步旧值，新key坏时不降级；此节覆盖下文v2-only描述，History等版本不变。

用户配套部署后端和前端及所有可能运行/提升/修复的版本；旧包只见冻结v2，不能交替写入。仅源码/文档与只读审阅，未运行校验、实际导入、测试、构建或应用；验收见任务2026-11-02_4_read-media-force-user-profile V01–V23及R1。

## 会话视觉两阶段请求所有权（2026-11-03，当前约定）

`AgentspaceService`继续唯一持有`SessionVisualResourceService`。新增`get_entry_version`复用入口内容哈希，原`get_version`承担site/chat_style有界目录签名并在递归前跳过.git；stage委托入口方法。`ServeWorkspaceFileAPI`通过显式`SessionVisualProbeMode`解析entry/1，在原/files路由返回最终模式回显与版本头，不新增接口槽位、System、缓存、watcher或持久化模型。SessionVisualProbeMode为不持久化枚举，公开导出；原会话status模型保持。

前端`sessionVisualApi`为无状态HEAD适配；每个既有`useSessionVisualResource`实例独立持有当前会话/kind代际、唯一在途浏览器请求、定时器、有限pending、入口及完整目录基线。入口先发布ready，目录失败单独投影；入口重验终结当前异常链，5秒整链/15秒目录失败截止防止跨轮忙循环。旧请求finally不能解除新请求所有权。浏览器取消不代表同步服务端扫描已结束。

`SiteTab`的首次激活和会话key保持，入口与目录确认可分两次保守刷新；`useSessionChatStyle`单独持有CSS获取/转换的effect代际，探测错误不驱动加载，成功HEAD不清CSS加载错误。没有新增Agent Loop字段、跨类私有访问、History字段或easysave key变更。前后端须配套部署；仅源码与只读审阅，运行验收由用户执行。

## 请求级媒体并发所有权（2026-11-02，当前约定）

`prepare_main_multimodal_request` 在既有 PreparedMultimodalRequest 快照和能力探测后，创建请求局部 TaskGroup、原消息/块位置到 `Task[MessageBlock]` 的映射及公开 `context.loop.cancel_event` 等待任务。内嵌 `prepare_media_block(occurrence)` 执行独立路由、描述校验与同步 `commit_media_description`，任务组成功退出后才按原位置组装请求视图；无新增模型或持久化字段，消息/块/最后用户副本关联保持。

请求级组持有包装任务，ModalityCapabilitySystem原TaskOwner持有每项真实描述任务及清理交接。父协程观察单项取消并升级为整批取消，中断等待任务由同组finally收尾；普通异常不由父协程重复抛出。私有 `_raise_media_preparation_error` 复用 `requires_lifecycle_propagation`，原样传播生命周期异常组，兼容裸单项错误、纯不可用配置指引及混合普通错误的完整树。TaskOwner、BaseAgentLoop及两个调用方无需修改。

缓存按描述完成顺序在同一事件循环同步提交候选，保留最新开关、first-success-wins及迟到身份校验；输出顺序与提交顺序独立。原消息视图不被描述文字覆盖，多Agent的last_user_message=None行为保持。无跨类私有字段访问、protected字段、System槽位、接口、typeref或easysave key变化。system模块仅新增含media_id的started/success诊断，不承担批次调度。

本次仅源码与文档实施、只读差异审阅，未运行测试、校验、实际导入、构建或应用；用户部署后按 `.tasks/2026-11-02_4_media-description-concurrency.md` V01–V19验收。

## 审批业务包迁移（2026-11-02，当前约定）

`component/approval/`的10个Python文件整体迁至`system/approval/`，旧路径不保留源码或兼容转发。`ApprovalSystem`继续只继承`IApprovalSystem`，通过原接口槽位由Application持有；其Runtime/Logger依赖来自`IDPRuntimeSystem`，显式Profile依赖、21个System槽位、装配顺序及绑定期间关闭准备不变。`ApprovalModeStore`、`ApprovalBackendManager`、`ToolAllowlistStore`、`TaskOwner`仍由同一System唯一持有，后端管理器仍持有`ProfileApprovalBackend`及其客户端缓存。

Application只在`_build_system_manifest`内延迟导入新实现，接口的三个具体叶类型来源只在TYPE_CHECKING切换，包内Application查询相关导入继续在函数体内。主/子会话、Gateway及必要宿主调用方只改前缀，公共24项__all__与原业务签名保留；无新增类、protected字段、跨类访问、反射、服务镜像或System依赖边。

唯一非路径逻辑补齐在模式Store的既有加载函数内：contains确认v1后才load，缺key明确warning并回退手动模式、不写盘；其他加载/缓存/保存和审批分流策略保持。纯数据类型仍在entity/puretype/approval.py，typeref稳定类型名、easysave key及持久化引用关系不变，不升级格式。

完整约定见[审批系统文档](origin_agent/system/approval/DEV-README.md)。本节覆盖下文“Approval目录化”、旧Application直接持有审批服务、旧审批包位置及五包迁移时审批仍留component的历史描述；历史记录不全量改写。用户停机配套部署新包、调用方与共享扩展，并定向处理旧源码残留；开发助手AI不操作运行时副本。本次仅源码/文档与只读文本审阅，未运行测试、实际导入、校验、构建或应用。

## 工具结果媒体通知类型（2026-11-02，当前权威约定）

`ToolResultNotification.display_content` 与 `SubAgentFeedback.content` 改用消息前纯类型 `MessageContent`。`IAgentSink.emit_tool_result` 的 `content` 参数及 `FrontendSink` / `ParentAgentSink` 两个实现同步为该类型，消息关系为正式 `ToolResultMessage → project_message_display_content → 调用级通知 → Sink → 前端工具卡片`，中间不再转成纯文本。首次结果与 after 替换结果共用投影；FrontendSink 直接构造通用 Message 并复用原请求/发送边界，ParentAgentSink 透传子会话事件。

共享展示投影过滤所有工具文本块的内部字段并保留媒体和附加文本；私有 `_tool_result_metadata_fields` 只读解析原生 dict 或末尾元数据 TextBlock，两个已有提取函数复用它，历史卡片独立耗时与嵌入消息不丢失。子会话工具快照/回放使用相同完整投影，父Agent收到的 `SubAgentFeedbackDelivery.text` 不变。

无新增 protected 字段、跨类访问、System、持久化字段或对象图关系；History/easysave key/typeref 均不变。两个字段所属模型仍只用于通知与前端视图，不写入 History。前后端需配套部署；本次仅源码实施与只读审阅，未运行测试、校验、实际导入、构建或应用。

## mod消息与请求前准备（2026-11-01，当前权威约定）

继承新增MessageBlock→TextBlock→ModTextBlock。后者持有mod_name/resource_session_id/visible_characters及继承text，带to_text/is_visible_to/as_fixator_text行为，属于正式消息模型。BaseMessage新增mod_fixators和mod_keywords_processed；ToolResultMessage新增通用result_text_blocks。正文与来源是同一块对象，没有独立永久加载状态或新增System。

BaseAgentLoop公开get_resource_session_id/get_mod_context_characters/prepare_mod_context；SubAgentLoop返回真实父主会话资源ID，MultiAgentLoop返回实际角色集，ToolContext统一委托。entry/mod_context只返回puretype_after.ModMessageReplacement调用级候选；先保存后发布，子会话只发布内存。processed是输入评估标志，不是去重依据。去重只看当前可见typed块的名称、owner和受众，不比较全文。

ToolHandlerResult/ToolExecution默认空result_text_blocks，Registry成功后与result/state一起赋值；prepare_tool_result保存到正式ToolResultMessage并配对，payload替换清空块以失效来源。Provider get_content保留正典，UI独立project_message_display_content过滤内部字段后追加文本。所有调用级对象仍不持久化；只存真实消息和块。

History采用v2 key/v2::History，旧v1根有显式读取别名，ModTextBlock使用v1稳定类型名；只在无v2时读v1，损坏不回退。候选替换、导出和多模态快照显式复制新列表。既有System槽位、权限和关闭顺序不变；目录/自动准备错误仍可能沿主队列导致应用FAILURE关闭。

四个旧build_session_*_block和五份详细模板已退役，本节覆盖下文相关旧类关系/提示词注入记录；保留GENE/SOUL、路由、动态事实与必要拒绝协议。普通/多/子/临时请求均准备；Task无system不变。仅源码实施与只读审阅，未运行校验/导入/构建/应用，详见任务2026-10-31_3的人工验收矩阵。

> **迁移前基线说明**：本文件的继承关系图、`## 字段归属（已确认）` 表中的 `_toolsets` 行，以及 `### 工具注册表生命周期迁移（S10）`、`### 工具显式注册与发现生命周期迁移（S20）` 两节，记录的是对象工具化迁移之前的实现。自 2026-10-15 起，唯一权威的工具对象与四阶段执行契约见文末 `### 对象工具与四阶段执行迁移（2026-10-15，权威）`；`ToolEntry`/`ToolsetEntry` 元数据镜像、`register_tools(registry, ui_events)` 函数注册协议、`registry.register()` 顶层注册与 `UIEventRouter` 均已退役。本文件其余历史章节保持原文，不因本次迁移改写。

> **异常定义位置的权威覆盖（2026-10-30）**：origin仓库所有自定义异常（含内部控制信号）统一定义于异常定义包 `entity/error/`，公共类型由包入口显式导出，调用方使用 `from entity.error import X`；私有 `_SourceUnavailable` 只从 `entity.error.session_export` 显式导入且不公开。标准库/第三方异常来源不变。下列历史章节中业务模块、util 或旧路径为异常定义位置的记载仅反映当时实现，现行约定以本说明及 [entity/error/DEV-README.md](origin_agent/entity/error/DEV-README.md) 为准。

## 继承关系（mermaid）

```mermaid
classDiagram
    class BaseAgentLoop {
        +session_id
        +app
        +max_tool_turns
        #_inbox
        #_cancel_event
        #_message_hooks_cache
        #_history
        #_session_store
        #_token_usage
        #_last_prompt_tokens
        +history_store_dir
        +inbox
        +interrupt()
        +is_interrupted()
        +get_token_usage()
        +get_context_tokens()
        +reset_context_tokens()
        +get_session_messages()
        +get_session_history_skeleton()
        +get_session_history_page()
        +get_session_history_resources()
        +get_session_export_guard()
        +capture_session_export_source()
        #_session_export_instance_id
        #_session_export_epoch
        +edit_session_message()
        +delete_session_messages()
        +delete_single_message()
        +regenerate_response()
        +get_tool_resources()
        +pop_session_rotated()
        +is_processing()
        +terminate_session()
        +merge_sessions()
        +persist_history()
        +load_history()
        #_check_cancel()
        #_push_usage_update()
        #_persist_token_usage()
        #_persist_message()
        #_overwrite_history_file()
        #_remove_last_user_message()
        #_load_message_hooks()
        #_collect_hooks_context()
        #_get_hooks_context()
        #_set_dynamic_suffix()
        #_get_sink()*
        #user_character_name*
        #append_user_message()*
        #process_message()*
    }

    class History {
        +remove_message_with_pairing()
        +replace_range()
    }

    class SessionMessageEditResult {
        +updated
        +session_id
        +index
        +role
        +content
        +visible_characters
        +error
    }

    class SessionMessageDeletionResult {
        +deleted
        +session_id
        +removed_indices
        +remaining_count
        +history_count
        +token_usage
        +context_tokens
        +error
    }

    class SessionRegenerateResult {
        +regenerate
        +session_id
        +last_user_content
        +remaining_count
        +message_index
        +message_suffix
        +dynamic_message_suffix
        +visible_characters
        +response_characters
        +error
    }

    class SessionToolResources {
        +session_id
        +task_progress
        +dynamic_endpoints
    }

    class SessionRuntimeResourceTransferResult {
        +old_sid
        +new_sid
        +tool_resources_error
    }

    class SubAgentLaunchResult {
        +success
        +session_id
        +error
    }

    class SubAgentChatResult {
        +success
        +session_id
        +feedback
        +note
        +error
    }

    class SubAgentApprovalResult {
        +success
        +session_id
        +processed
        +results
        +feedback
        +error
    }

    class SubAgentStopResult {
        +success
        +session_id
        +session_path
        +error
    }

    class SubAgentSnapshot {
        +session_id
        +name
        +status
        +feedback
        +pending_approvals
        +interactive
    }

    class SubAgentSnapshotResponse {
        +session_id
        +subagents
    }

    class SubAgentUpdate {
        +session_id
        +name
        +status
        +feedback
        +pending_approvals
        +removed
        +interactive
    }

    class SessionMergeResult {
        +merged
        +session_id
        +sources
        +error
    }

    class BasePrivateChatAgentLoop {
        #_get_llm_client()*
        #_get_context()*
        #_get_tool_definitions()*
        #_on_context_over_limit()*
        #_build_system_prompt()*
        #_is_auto_executable()
        #_is_auto_approved_tool()
        #_execute_tool()
        #_get_history()
        #_append_history()
        #_build_history_messages()
    }

    class IMainSessionLoop {
        +loop
        +current_character_agent*
        +pop_session_rotated()*
        +get_token_usage()*
        +get_context_tokens()*
        #_interrupt_lock
        #_active_round_task
        #_init_round_registry()
        +register_round_task()
        +unregister_round_task()
        +has_active_round()
        +request_interrupt()
    }

    class ParentAgentLoop {
        #_frontend_sink
        #_llm
        #_lifecycle
        #_tool_executor
        #_stream_consumer
        #_processing
        #_process_lock
        #_event_loop
        +subagent_orchestrator
        #_session_manager
        +set_session_manager()
        +add_memory_provider()
        +get_all_tool_stats()
        +process_message()
        +process_inbox()
        +schedule_inbox_processing()
        +append_user_message()
        +terminate_session()
        +merge_sessions()
        #_run_tool_loop()
        #_maybe_inject_inbox()
        #_append()
        #_blocks_from_dicts()
        #_get_full_history()
        #_store_assistant_with_tools()
        #_extract_text()
        #_collect_skill_prompts()
        #_emit_stream_done()
        #_load_history_from_disk()
    }

    class MultiAgentLoop {
        #_history
        #_agents
        #_sink
        #_agent_names
        #_session_store
        #_token_usage
        #_last_prompt_tokens
        +_get_sink()
        +user_character_name
        +append_user_message()
        +current_character_agent
        +get_token_usage()
        +get_context_tokens()
        #_resolve_llm_client()
        +get_session_messages()
        +clear_session()
        +edit_session_message()
        +regenerate_response()
        #_execute_tool()
        +get_tool_resources()
        +terminate_session()
        +merge_sessions()
        +process_message()
        #_get_available_subagents()
        #_cascade()
        #_run_single_agent()
        #_aggregate_worker_usage()
    }

    class MultiAgentWorker {
        +character_name
        #_system_prompts
        #_messages
        #_tools
        #_llm
        #_sink
        #_loop
        #_stream_consumer
        #_tool_executor
        #_total_token_usage
        #_last_prompt_tokens
        +run()
        #_parse_routing_tags()
        #_error_result()
        #_emit_text()
    }

    class ToolExecutor {
        #_loop
        #_llm
        #_tool_stats
        +get_tool_stats()
        +execute()
    }

    class SessionMessageQueue {
        #_loop
        #_pending
        #_wakeup
        #_event_loop
        #_consumer_task
        #_stopped
        +last_known_sid
        +push()
        +drain_injected()
        +stop()
        +mark_stopped()
    }

    class StreamConsumer {
        #_llm
        #_sink
        #_character_name
        #_cancel_event
        +consume()
    }

    class IAgentSink {
        +ask_question()*
        +request_approval()*
        +emit_tool_call()*
        +emit_tool_result()*
        +emit_user_message()*
        +emit_assistant_message()*
        +emit_stream_delta()*
        +emit_stream_done()*
        +emit_usage_update()*
        +emit_progress()*
        +emit_subagent_update()*
        +emit_system_message()*
    }

    class FrontendSink {
        #_ws_sinks
        #_pending_confirms
        #_confirm_session_map
        #_pending_asks
        #_ask_session_map
        +register_ws()
        +unregister_ws()
        +close_session()
        +get_ws()
        +get_all_ws()
        +request_approval()
        +resolve_confirm()
        #_deny_session_confirms()
        +ask_question()
        +resolve_ask()
        #_deny_session_asks()
        #_send_msg()
        #_send_stream_event(StreamEvent)
    }

    class ParentAgentSink {
        #_loop
        +ask_question()
        +request_approval()
        +emit_tool_call()
        +emit_tool_result()
        +emit_user_message()
        +emit_assistant_message()
        +emit_stream_delta()
        +emit_stream_done()
        +emit_usage_update()
        +emit_progress()
        +emit_subagent_update()
        +emit_system_message()
    }

    class SubAgentLoop {
        #_name
        #_ctx
        #_parent_session_id
        #_parent_character_agent
        #_tools
        #_allowed_tool_names
        #_llm
        #_on_message
        #_outbox
        #_pending_approvals
        #_last_message_from_parent
        #_paused_event
        #_wake_event
        #_completed
        #_terminated
        #_round_active
        #_build_llm_client()
        +current_character_agent
        +user_character_name
        #_get_llm_client()
        #_get_context()
        #_get_sink()
        #_get_tool_definitions()
        +get_effective_visible_tool_names()
        #_build_system_prompt()
        #_on_context_over_limit()
        +append_user_message()
        +run()
        +stop()
        +save_history()
        +inject_parent_message()
        #_maybe_inject_inbox()
        #_queue_for_approval()
        #_execute_approved_tool()
        #_make_tool_msg()
        #_emit()
    }

    class TaskAgentLoop {
        #_build_system_prompt()
        #_is_task_tool_authorized()
        #_get_effective_tool_definitions()
        +run()
    }

    class LoopSessionManager {
        #_loop
        #_history_store_dir
        #_session_rotated_notify
        +initialize()
        +is_context_over_limit()
        +rotate_session_for_continuation()
        +terminate_session()
        +pop_session_rotated()
    }

    class _OrchestratorContext {
        #_parent_session_id
        #_agent_loop
        #_active
        #_active_task
        #_subagent_names
        #_starting
        #_startup_tasks
        #_waiter_tasks
        #_interrupted
        #_shutting_down
        +launch()
        +chat_user_direct()
        +chat()
        +approve()
        +stop()
        +get_snapshot()
        +shutdown()
        #_drain_outbox()
        #_push_subagent_ws()
        #_start_subagent()
        #_cycle_loop()
        #_collect_and_inject()
    }

    class SessionManager {
        #_app
        #_chat_sm
        #_loops
        #_store_path
        #_deleting_sessions
        #_deleting_sessions_lock
        +create_session()
        +get_loop()
        +terminate_session()
        +delete_session_runtime()
        +begin_session_delete()
        +is_session_deleting()
        +end_session_delete()
        +replace_loop()
        +rotate_session()
    }

    class MessageRouter {
        +ws
        +sid
        +agentspace_path
        +route()
        #handle_user_message()
        #handle_confirm_response()
        #handle_ask_response()
        #handle_interrupt()
        #handle_file_upload()
        #handle_handsfree_mode()
        #handle_ping()
        #handle_system_message()
        #handle_unsupported()
        #_auto_generate_title()
        #_dispatch_subagent_messages()
        #_process_main_session()
        #_handle_session_rotation()
        #_emit_assistant_reply()
        #_send_token_update()
    }

    class LLMProfileStore {
        #_data
        #_lock
        +list_profiles()
        +get_profile()
        +create_profile()
        +update_profile()
        +remove_profile()
        +get_toolchain_summary_profile()
        +set_toolchain_summary_profile()
        +to_payload()
    }

    class SessionMetadataService {
        #_runtime_context
        #_llm_profile_store
        #_profile_lock
        #_session_store
        +get_state()
        +select_profile()
        +get_toolchain_summary_state()
        +select_toolchain_summary_profile()
        +generate_title()
        +generate_tags()
        +generate_summary()
        +regenerate_summary()
        +ensure_summary()
        +generate_tool_chain_summary()
    }

    class LLMProfileData {
        +profiles
        +approval_profile
        +metadata_profile
        +toolchain_summary_profile
        +global_vision_image_profile
        +global_audio_profile
        +global_vision_video_profile
    }

    class Application {
        +runtime_context
        +session_metadata_service
        +agentspace_service
        +session_manager
        +approval_mode_store
        +approval_backend_manager
        +cron_router
        +tool_registry
        +frontend_sink
        +subagent_orchestrator
        +subprocess_runner
        #_shutdown_event
        +current()$
        +link_shutdown_event()
        +shutdown_event
        +shutdown()
    }

    class ApprovalModeStore {
        #_sessions_dir
        #_modes
        #_lock
        +get_mode()
        +initialize_session()
        +inherit_session()
        +set_mode()
        +forget_session()
        +reset_all_non_manual_modes()
    }

    class ApprovalBackendManager {
        #_ctx
        #_backend
        #_failed
        +get_backend()
        +shutdown()
    }

    class BaseLLMClient {
        +chat()*
        +chat_stream()*
    }

    class EmptyResponseRetryClient {
        #_client
        +chat()
        +chat_stream()
    }

    class AgentProfile {
        +character_name
        +system_prompts
        +tools
        +llm_client
    }

    class AgentResponse {
        +content
        +visible_characters
        +response_characters
        +reasoning
    }

    class WorkerResult {
        +character_name
        +parsed_json
        +raw_json
        +stream_buffer
        +stream_id
        +total_token_usage
        +last_prompt_tokens
        +reasoning
    }

    class AgentspaceService {
        #_event_hub
        #_lock_registry
        #_operation_gate
        #_trash_store
        #_watcher
        +start()
        +shutdown()
        +list_directory()
        +read_file()
        +write_file()
        +rename_path()
        +move_to_trash()
        +restore_trash()
        +agent_access()
        +release_agent_access()
    }

    class AgentspaceLockRegistry {
        +acquire()
        +release_round()
        +matching()
        +snapshot()
    }

    class AgentspaceEventHub {
        +bind_loop()
        +subscribe()
        +publish_threadsafe()
        +close()
    }

    class Sandbox {
        #_ctx
        #_runner
        #_dynamic_spaces_path
        #_dynamic_spaces_lock
        #_dynamic_spaces_data
        #_dynamic_space_availability
        +list_dynamic_spaces()
        +list_dynamic_spaces_with_availability()
        +normalize_dynamic_space_path()
        +add_dynamic_space()
        +update_dynamic_space()
        +remove_dynamic_space()
        +is_namespaced_path()
        +namespace_bases()
        +resolve()
        +resolve_read()
        +resolve_write()
        +run()
        +run_async()
        +run_async_line_processor()
        +kill_active()
    }

    class ShellManager {
        #_sandbox
        #_shells
        #_session_aliases
        #_registry_lock
        +start_shell()
        +read_shell()
        +write_shell()
        +interrupt_shell()
        +stop_shell()
        +list_shells()
        +stop_shell_for_user()
        +migrate_session()
        +stop_session()
        +shutdown()
    }

    class _ShellSession {
        +shell_id
        +session_id
        +character_name
        +shell_type
        +cwd
        +pid
        #pty
        #reader_thread
        #operation_lock
        #output_event
        #normalizer
        #raw_text
        #text
        #base_offset
        #total_chars
    }

    class SubprocessRunner {
        #_active_procs
        #_procs_lock
        +run()
        +run_async()
        +run_async_line_processor()
        +kill_active()
    }

    class _CronTask {
        +task_id
        +session_id
        +name
        +schedule_type
        +schedule_value
        +command
        +cwd
        +should_schedule
        +next_run
        +run_count
        +last_run
        +log_path
        +skip_agent_notify
        +is_wait
        +wait_message
        #_timer
    }

    class CronRouter {
        #_tasks
        #_lock
        +register()
        +unregister()
        +dispatch()
        +cleanup_session_cron_jobs()
        +migrate_session_cron_jobs()
        +list_cron_tasks_for_session()
    }

    BaseAgentLoop --> SessionMessageEditResult : returns
    BaseAgentLoop --> SessionMessageDeletionResult : returns
    BaseAgentLoop --> SessionRegenerateResult : returns
    BaseAgentLoop --> SessionToolResources : returns
    BaseAgentLoop --> SessionMergeResult : returns
    LoopSessionManager --> SessionRuntimeResourceTransferResult : returns
    _OrchestratorContext --> SubAgentLaunchResult : returns
    _OrchestratorContext --> SubAgentChatResult : returns
    _OrchestratorContext --> SubAgentApprovalResult : returns
    _OrchestratorContext --> SubAgentStopResult : returns
    _OrchestratorContext --> SubAgentSnapshotResponse : returns
    SubAgentOrchestrator --> SubAgentLaunchResult : returns
    SubAgentOrchestrator --> SubAgentChatResult : returns
    SubAgentOrchestrator --> SubAgentApprovalResult : returns
    SubAgentOrchestrator --> SubAgentStopResult : returns
    SubAgentOrchestrator --> SubAgentSnapshotResponse : returns
    SubAgentSnapshotResponse --> SubAgentSnapshot : contains
    SubAgentSnapshot --> SubAgentFeedback : contains
    SubAgentSnapshot --> SubAgentPendingApproval : contains
    SubAgentUpdate --> SubAgentFeedback : contains
    SubAgentUpdate --> SubAgentPendingApproval : contains
    History --> SessionMessageDeletionResult : returns
    BaseAgentLoop <|-- MultiAgentLoop
    BasePrivateChatAgentLoop <|-- ParentAgentLoop
    BasePrivateChatAgentLoop <|-- SubAgentLoop
    SubAgentLoop <|-- TaskAgentLoop
    IMainSessionLoop <|.. ParentAgentLoop
    IMainSessionLoop <|.. MultiAgentLoop
    IAgentSink <|-- IFrontendSink
    IFrontendSink <|.. FrontendSink
    IAgentSink <|.. ParentAgentSink
    FrontendSink --> StreamDeltaEvent : constructs and sends
    FrontendSink --> StreamDoneEvent : constructs and sends
    StreamDeltaEvent --> ToolCallRequest : contains
    StreamDeltaEvent --> ToolCallDelta : contains
    StreamDoneEvent --> MessageMetrics : contains
    BaseLLMClient <|-- EmptyResponseRetryClient
    EmptyResponseRetryClient --> BaseLLMClient : decorates one provider client
    MultiAgentLoop --> MultiAgentWorker : creates
    MultiAgentLoop --> AgentProfile : holds
    MultiAgentWorker --> WorkerResult : returns
    MultiAgentWorker --> AgentResponse : parses
    ParentAgentLoop --> ToolExecutor : creates
    ParentAgentLoop --> StreamConsumer : creates
    ParentAgentLoop --> FrontendSink : holds
    ParentAgentLoop --> LoopSessionManager : creates
    ParentAgentLoop --> SessionMessageQueue : holds
    MultiAgentLoop --> SessionMessageQueue : holds
    ParentAgentLoop --> _OrchestratorContext : has via SubAgentOrchestrator
    ParentAgentLoop --> SessionManager : registered by
    SubAgentLoop --> ParentAgentSink : creates
    _OrchestratorContext --> SubAgentLoop : manages
    SessionManager --> IMainSessionLoop : manages
    MessageRouter --> SessionManager : uses
    MessageRouter --> IMainSessionLoop : routes to
    Application --> LLMProfileStore : holds
    Application --> SessionMetadataService : holds
    SessionMetadataService --> LLMProfileStore : resolves Profile
    SessionMetadataService --> SessionStore : reads target session
    LLMProfileStore --> LLMProfileData : owns root
    Application --> SessionManager : holds
    Application --> ApprovalModeStore : holds
    Application --> ApprovalBackendManager : holds
    Application --> FrontendSink : holds
    Application --> SubAgentOrchestrator : holds
    Application --> SubprocessRunner : holds
    Application --> ShellManager : holds
    ShellManager --> _ShellSession : owns
    ShellManager --> Sandbox : resolves cwd and namespaces
    Application --> AgentspaceService : holds
    AgentspaceService --> Sandbox : uses
    AgentspaceService --> AgentspaceLockRegistry : owns
    AgentspaceService --> AgentspaceEventHub : owns
    ApprovalBackendManager --> ApprovalBackend : manages
    Sandbox --> RuntimeContext : holds
    Sandbox --> SubprocessRunner : delegates
    CronRouter --> _CronTask : manages
```

---

## 字段归属（已确认）

| 字段 | 定义类 | 类型 | 说明 |
|---|---|---|---|
| `_client` | `EmptyResponseRetryClient` | `BaseLLMClient` | 正式加载器创建的底层Provider客户端；计数、流式有效输出标记、待交付usage/finish均为单次调用局部状态，不新增Loop字段或外部protected访问 |
| `_session_export_instance_id` / `_session_export_epoch` | `BaseAgentLoop` | `str` / `int` | 只读导出使用的非持久化实例身份和变更代际；保存、新活动、会话切换及历史加载/重置边界更新，不改变 History 存储 |
| `_inbox` | `BaseAgentLoop` | `Inbox` | 收件箱；子类通过 `self._inbox` 访问属合法继承 |
| `_cancel_event` | `BaseAgentLoop` | `asyncio.Event` | 取消/中断信号；`ToolContext.is_interrupted` 读取 `loop._cancel_event` |
| `_message_hooks_cache` | `BaseAgentLoop` | `list[MessageHookDefinition] \| None` | 消息和系统提示词共用的hook回调声明缓存，不缓存返回文本 |
| `_history` | `BaseAgentLoop` / `MultiAgentLoop` | `History` | BaseAgentLoop 定义；MultiAgentLoop 覆盖传入 |
| `_session_store` | `BaseAgentLoop` / `MultiAgentLoop` | `SessionStore \| None` | BaseAgentLoop 定义；MultiAgentLoop 覆盖 |
| `_token_usage` | `BaseAgentLoop` / `MultiAgentLoop` | `int` | 累计 token；MultiAgentLoop 独立维护 |
| `_last_prompt_tokens` | `BaseAgentLoop` | `int` | 最近一次 prompt tokens |
| `_agentspace_round_ids` | `BaseAgentLoop` | `dict[str, str]` | 角色名到当前 Agentspace 回复轮次 ID；完整收尾后释放路径锁 |
| `_loaded_toolsets` | `BaseAgentLoop` | `set[str]` | 会话级已加载工具集名称集合；由 `_restore_loaded_toolsets` 从 SessionStore 恢复 |
| `_toolsets` | `ToolRegistry` | `dict[str, ToolsetEntry]` | 工具集元数据表；由 `register_toolset` 或工具注册时自动创建 |
| `round_id` | `ToolContext` | `str` | 当前 Agent 回复轮次唯一 ID，明确 `ws:` 文件接触登记的 owner |
| `_get_sink()` | `BaseAgentLoop` | abstract method | `ToolContext.sink` 调用 `loop._get_sink()` |
| `_overwrite_history_file()` | `BaseAgentLoop` | method | 类内部使用 |
| `_remove_last_user_message()` | `BaseAgentLoop` | method | 类内部使用 |
| `_update_last_user_message()` | `History` | method | 被 `BaseAgentLoop._remove_last_user_message()` 调用，属于跨类访问 |
| `_frontend_sink` | `ParentAgentLoop` | `FrontendSink` | sink 实例 |
| `_llm` | `ParentAgentLoop` | `BaseLLMClient` | LLM 客户端（通过 `create_llm_client()` 工厂构造） |
| `_lifecycle` | `ParentAgentLoop` | `LoopSessionManager` | session 生命周期管理 |
| `_tool_executor` | `ParentAgentLoop` | `ToolExecutor` | 工具执行器 |
| `_stream_consumer` | `ParentAgentLoop` | `StreamConsumer` | 流消费器 |
| `_processing` | `ParentAgentLoop` | `bool` | 是否正在处理 |
| `_process_lock` | `ParentAgentLoop` | `asyncio.Lock` | 处理锁 |
| `_event_loop` | `ParentAgentLoop` | `asyncio.AbstractEventLoop \| None` | 事件循环引用 |
| `_session_manager` | `ParentAgentLoop` | `SessionManager \| None` | gateway session manager |
| `_interrupt_lock` | `IMainSessionLoop`（公共实现） | `asyncio.Lock` | 同会话中断请求互斥锁 |
| `_active_round_task` | `IMainSessionLoop`（公共实现） | `asyncio.Task \| None` | 已取得 `_process_lock` 的当前单次主会话回复 task；长期队列 consumer 与等待处理锁的 child 不登记 |
| `_agents` | `MultiAgentLoop` | `dict[str, AgentProfile]` | Agent 配置档案 |
| `_sink` | `MultiAgentLoop` | `IAgentSink` | sink |
| `_agent_names` | `MultiAgentLoop` | `list[str]` | agent 名列表 |
| `_system_prompts` | `MultiAgentWorker` | `list[str]` | Agent 系统提示词 |
| `_messages` | `MultiAgentWorker` | `list[BaseMessage]` | 该 Agent 视角的历史消息 |
| `_tools` | `MultiAgentWorker` | `list[dict]` | 该 Agent 可用的工具定义 |
| `_llm` | `MultiAgentWorker` | `BaseLLMClient` | LLM 客户端 |
| `_sink` | `MultiAgentWorker` | `IAgentSink` | 前端流式输出 sink |
| `_loop` | `MultiAgentWorker` | `IMainSessionLoop` | 所属 MultiAgentLoop 引用 |
| `_stream_consumer` | `MultiAgentWorker` | `StreamConsumer` | 流消费器（每轮独立 stream_id） |
| `_tool_executor` | `MultiAgentWorker` | `ToolExecutor` | 工具执行器（复用统一逻辑） |
| `_total_token_usage` | `MultiAgentWorker` | `int` | 被 `MultiAgentLoop._aggregate_worker_usage` 读取 |
| `_last_prompt_tokens` | `MultiAgentWorker` | `int` | 被 `MultiAgentLoop._aggregate_worker_usage` 读取 |
| `_llm` | `StreamConsumer` | `BaseLLMClient` | LLM 客户端 |
| `_sink` | `StreamConsumer` | `IAgentSink` | 前端 sink |
| `_character_name` | `StreamConsumer` | `str` | 当前角色名 |
| `_cancel_event` | `StreamConsumer` | `asyncio.Event` | 共享的当前回复轮次取消信号；消费器将其与流读取竞速 |
| `_last_partial` | `StreamConsumer` | `LLMResponse \| None` | 当前 stream 正常结束或强制取消前保存的部分结果；每次 `consume()` 开始时重置 |
| `_loop` | `ToolExecutor` | `IMainSessionLoop` | 持有 loop 引用，访问其内部字段 |
| `_llm` | `ToolExecutor` | `BaseLLMClient` | LLM 客户端（用于 ask_agent_reason） |
| `_tool_stats` | `ToolExecutor` | `dict[str, dict[str, int]]` | 工具调用统计 |
| `_cancel_cleanup_tasks` | `ToolExecutor` | `set[asyncio.Task[Any]]` | 超过同步清理窗口的已取消 handler task 强引用集合；done callback 负责观察异常并移除 |
| `_loop` | `SessionMessageQueue` | `IMainSessionLoop` | 所属主会话 loop |
| `_pending` | `SessionMessageQueue` | `deque[QueuedMessage]` | 待消费 FIFO；每次只取一条消息，每条保留自己的 `llm_profile_name`；当前工具轮不再 drain 用户消息 |
| `_wakeup` | `SessionMessageQueue` | `asyncio.Event \| None` | 空闲消费循环的唤醒事件 |
| `_event_loop` | `SessionMessageQueue` | `asyncio.AbstractEventLoop` | 构造时捕获运行中的事件循环，供跨线程入队 |
| `_consumer_task` | `SessionMessageQueue` | `asyncio.Task \| None` | 懒启动的空闲消费任务 |
| `_stopped` | `SessionMessageQueue` | `bool` | `stop()` / `mark_stopped()` 置位 |
| `last_known_sid` | `SessionMessageQueue` | `str` | 旋转检测：与当前 session_id 比对 |
| `_llm_profile` | `SubAgentLoop` | `LLMProfile \| None` | 临时Agent使用调用时 Profile 快照；普通角色子Agent的运行字段来自动态角色档案引用的 Profile |
| `_tools` | `SubAgentLoop` | `list[dict]` | 构造期静态全量 SUBAGENT 工具 schema 清单；**仅作静态授权清单派生源**（`_allowed_tool_names`），不再作为 LLM 工具表来源（LLM 调用点动态走 `_get_tool_definitions()`） |
| `_allowed_tool_names` | `SubAgentLoop` | `set[str]` | 从构造传入 tools 派生的静态授权清单；执行期闸门使用，并在 `_execute_approved_tool` 中叠加「已加载工具集」检查；`allowed_tool_names` property 返回其副本（ShowTool 已改走动态口径） |
| `get_effective_visible_tool_names()` | `SubAgentLoop` | public method | 按动态口径（loaded ∩ scope ∩ check_fn）返回可见工具名集合，供 ShowTool 复用；TaskAgentLoop 经虚分派自动叠加 safe 过滤 |
| `llm_profile` | `SubRuntimeContext` | `LLMProfile \| None` | TaskAgent持有调用时活动 Profile的非持久化深快照；普通角色子Agent不持久化独立配置 |
| （无新增字段） | `TaskAgentLoop` | — | 全部继承 `SubAgentLoop`；覆写无系统提示词、`TASKAGENT ∩ safe` 定义/执行授权及完成即终止行为 |
| `_ws_sinks` | `FrontendSink` | `dict[str, WebSocket]` | session_id → WebSocket 映射 |
| `_pending_confirms` | `FrontendSink` | `dict[str, Future]` | 外部解析确认结果 |
| `_confirm_session_map` | `FrontendSink` | `dict[str, str]` | 外部映射确认到 session |
| `_pending_asks` | `FrontendSink` | `dict[str, Future]` | 外部解析提问结果 |
| `_ask_session_map` | `FrontendSink` | `dict[str, str]` | 外部映射提问到 session |
| `_loop` | `ParentAgentSink` | `SubAgentLoop` | 持有 SubAgentLoop 引用，访问其内部字段 |
| `feedback_event` / `_feedback_records` | `SubAgentLoop` | `asyncio.Event` / `list[SubAgentFeedbackDelivery]` | 反馈记录由子Agent公开追加与确认，编排器不再清空裸 outbox |
| `_pending_approvals` | `SubAgentLoop` | `list[PendingToolCall]` | 被 `ParentAgentSink` 读取/写入 |
| `_paused_event` | `SubAgentLoop` | `asyncio.Event` | 被 `ParentAgentSink` 读取/设置 |
| `_emit()` | `SubAgentLoop` | method | 被 `ParentAgentSink` 调用 |
| `_parent_session_id` | `SubAgentLoop` | `str` | 被 `ParentAgentSink` 读取 |
| `_loop` | `LoopSessionManager` | `ParentAgentLoop` | 大量访问 loop 的 protected 字段 |
| `_history_store_dir` | `LoopSessionManager` | `Path \| None` | 历史存储目录 |
| `_session_rotated_notify` | `LoopSessionManager` | `dict[str, str]` | session 旋转通知 |
| `_session_manager` | `_OrchestratorContext` | `SessionManager` | 只通过管理器查询真实父会话Loop，不保留启动用Loop回退 |
| `_active` / `_active_task` | `_OrchestratorContext` | `dict` | 管理已提交的 SubAgentLoop 实例及其运行任务 |
| `_starting` / `_startup_tasks` | `_OrchestratorContext` | `dict` | 登记启动中的子Agent并跟踪可取消的初始化任务；用于重复启动防护和失败回滚，不限制数量 |
| `_loops` | `SessionManager` | `dict[str, IMainSessionLoop]` | 管理 loop 映射 |
| `_deleting_sessions` | `SessionManager` | `set[str]` | 正在永久删除的主会话 ID；Gateway 在持久化移除完成前据此拒绝恢复连接 |
| `_deleting_sessions_lock` | `SessionManager` | `threading.Lock` | 删除中集合的检查并添加、查询和移除同步边界 |
| `ws` | `MessageRouter` | `WebSocket` | WebSocket 连接引用 |
| `sid` | `MessageRouter` | `str` | 当前 session_id（旋转时更新） |
| `agentspace_path` | `MessageRouter` | `Path \| None` | 文件上传目标目录 |
| `_shutdown_event` | `Application` | `asyncio.Event \| None` | `main.py::App` 绑定的进程关闭信号；Gateway 通过只读 `shutdown_event` 属性让 SSE 长连接正常退出 |
| `runtime_context` | `Application` | `RuntimeContext` | 运行时上下文 |
| `_profile_lock` | `Application` | `threading.RLock` | Profile 根对象、名称指针与会话选择共用的进程锁 |
| `_llm_profile_store` | `Application` | `LLMProfileStore \| None` | 进程内唯一的 `LLMProfileData` 根对象存储 |
| `_session_metadata_service` | `Application` | `SessionMetadataService \| None` | 进程内唯一的标题、标签、摘要生成服务；解析全局元数据 Profile与目标会话回退 |
| `_approval_mode_store` | `Application` | `ApprovalModeStore \| None` | 进程内唯一的主会话审批模式缓存与持久化服务 |
| `_sessions_dir` | `ApprovalModeStore` | `Path` | sessions 根目录；各主会话模式保存到自身目录的 `approval_mode.es` |
| `_modes` | `ApprovalModeStore` | `dict[str, ApprovalMode]` | 已惰性读取或当前进程已修改的会话审批模式缓存 |
| `_lock` | `ApprovalModeStore` | `threading.RLock` | 缓存读取、磁盘恢复、模式更新和兼容批量重置的同步边界 |
| `_runtime_context` | `SessionMetadataService` | `RuntimeContext` | 创建单次元数据 LLM 客户端所需的运行时上下文 |
| `_llm_profile_store` | `SessionMetadataService` | `LLMProfileStore` | 读取全局元数据 Profile和目标会话回退 Profile |
| `_profile_lock` | `SessionMetadataService` | `threading.RLock` | 解析根对象并复制单次 Profile快照的同步边界 |
| `_session_store` | `SessionMetadataService` | `SessionStore` | 读取目标会话 Profile名称指针、History和摘要 |
| `_subprocess_runner` | `Application` | `SubprocessRunner \| None` | 进程内唯一的内部子进程执行器（同步、真异步与逐行消费），注入 Sandbox 委托 |
| `_shell_manager` | `Application` | `ShellManager \| None` | 进程内唯一的 Windows ConPTY Shell会话管理器；持有长期交互式 Shell |
| `_shells` | `ShellManager` | `dict[str, _ShellSession]` | Shell ID 到运行时会话状态的唯一注册表 |
| `_session_aliases` | `ShellManager` | `dict[str, str]` | 自动旋转后的旧主会话 ID 到新 ID 别名，仅供活动旧上下文解析 |
| `_registry_lock` | `ShellManager` | `threading.RLock` | Shell 注册表、所有权迁移和别名链的同步边界 |
| `pty` / `reader_thread` | `_ShellSession` | `PTY` / `threading.Thread \| None` | ConPTY 对象与唯一输出读取线程 |
| `operation_lock` / `output_event` | `_ShellSession` | `asyncio.Lock` / `asyncio.Event` | Agent 操作串行化与输出/退出唤醒 |
| `raw_text` / `text` / `base_offset` / `total_chars` | `_ShellSession` | `str` / `str` / `int` / `int` | 有界原始与规范化输出及绝对字符位置边界 |
| `_agentspace_service` | `Application` | `AgentspaceService \| None` | Agentspace 版本化 CRUD、文件锁、垃圾桶、watcher 与 `AgentspaceEventHub` 的唯一业务服务；Gateway适配为独立编辑器 SSE和聊天 WebSocket事件 |
| `session_manager` | `Application` | `SessionManager \| None` | session 管理器 |
| `approval_mode_store` | `Application` | `ApprovalModeStore \| None` | 主会话审批模式存储，只读属性暴露 Application持有实例 |
| `approval_backend_manager` | `Application` | `ApprovalBackendManager \| None` | 审批后端管理器 |
| `cron_router` | `Application` | `CronRouter \| None` | Cron 路由器 |
| `tool_registry` | `Application` | `ToolRegistry \| None` | 工具注册表 |
| ~~`frontend_sink`~~ | ~~`Application`~~ | ~~`FrontendSink \| None`~~ | 已迁移为 `AsyncSystem`，经 `get_system(IFrontendSink)` 取得（S09） |
| `SubAgentOrchestrator` | `SubAgentOrchestrator` | `AsyncSystem` | 由 framework 注册表持有，经 `get_system(ISubAgentOrchestrator)` 取得 |
| `_backend` | `ApprovalBackendManager` | `ApprovalBackend \| None` | 审批后端实例（懒加载） |
| `_failed` | `ApprovalBackendManager` | `bool` | 审批后端是否不可用 |
| `character_name` | `AgentProfile` | `str` | Agent 角色名 |
| `system_prompts` | `AgentProfile` | `list[str]` | 系统提示词列表 |
| `tools` | `AgentProfile` | `list[dict]` | 工具定义列表 |
| `llm_client` | `AgentProfile` | `BaseLLMClient` | LLM 客户端实例 |
| `_ctx` | `Sandbox` | `RuntimeContext` | 被多个 extools 直接访问 `sb._ctx.agentspace` |
| `_runner` | `Sandbox` | `SubprocessRunner \| None` | 子进程执行委托目标；`None` 时惰性获取 `Application.current().subprocess_runner` |
| `_dynamic_spaces_path` | `Sandbox` | `Path` | workspace 根下独立动态空间 easysave 文件路径 |
| `_dynamic_spaces_lock` | `Sandbox` | `threading.RLock` | 动态空间根对象、持久化和可用性状态的并发边界 |
| `_dynamic_spaces_data` | `Sandbox` | `DynamicSandboxSpaceData` | fast 模式全局动态沙盒空间持久化根对象；fallback 为空 |
| `_dynamic_space_availability` | `Sandbox` | `dict[str, bool]` | 上次记录的目录可用性，用于状态变化日志去重 |
| `_active_procs` | `SubprocessRunner` | `dict[str, list[Popen \| Process]]` | session_id → 活动子进程登记（同步 `Popen` 与异步 `Process` 混合） |
| `_procs_lock` | `SubprocessRunner` | `threading.Lock` | 活动进程登记表锁 |
| `_tasks` | `CronRouter` | `dict[str, dict[str, _CronTask]]` | 被 cron_tools 模块级函数直接访问 |
| `_lock` | `CronRouter` | `threading.Lock` | 被 cron_tools 模块级函数直接访问 |
| `_timer` | `_CronTask` | `threading.Timer` | 被 cron_tools 模块级函数直接访问 |

---

## 已识别的外部访问（跨类/跨模块）

| 访问方 | 被访问字段 | 被访问类 | 位置 | 说明 |
|---|---|---|---|---|
| `ToolContext.resource_session_id` | `parent_session_id`（若公开且非空） | `SubAgentLoop` / `TaskAgentLoop` | `entry/base_agent_loop.py` | 为长期资源选择父主会话 ID；其他 Loop 回退当前 session_id |
| `RunTaskAgent` handler | `llm_profile` / `snapshot_profile()` | `ToolContext` / `LLMProfileStore` | `buildin_tools/multiagenttools/run_taskagent.py` | 通过公开工具上下文取得活动 Profile，并在 Store共享锁内创建非持久化深快照；不访问主会话 protected字段 |
| Shell 工具 handlers | `shell_manager` | `Application` | `buildin_tools/tools/shell.py` | 按资源主会话 ID 与角色名创建或操作 Shell会话 |
| 会话终结/旋转 | `stop_session()` / `migrate_session()` | `ShellManager` | `entry/session_manager.py`、`entry/multi_agent_loop.py` | 手动终结停止；自动旋转迁移 Shell 所有权 |
| Gateway Shell REST | `list_shells()` / `stop_shell_for_user()` | `ShellManager` | `gateway/server.py` | 用户查看同会话元数据并直接停止 Shell |
| `ToolContext.sink` | `_get_sink()` | `BaseAgentLoop` | `entry/base_agent_loop.py` | 工具通过 `ctx.sink` 访问 loop 的 sink |
| `ToolContext.is_interrupted` | `_cancel_event` | `BaseAgentLoop` | `entry/base_agent_loop.py` | 工具通过 `ctx.is_interrupted` 读取取消状态 |
| `ToolContext.agentspace_access` | `agentspace_service` | `Application` | `entry/base_agent_loop.py` | 以 `round_id` 向 `AgentspaceService` fail-closed 登记明确 `ws:` 路径 |
| `ToolExecutor.execute` | `is_toolset_loaded()` | `BaseAgentLoop` | `entry/tool_executor.py` | 审批前检查工具集加载状态 |
| `ToolRegistry.dispatch/async_dispatch` | `is_toolset_loaded()` | `BaseAgentLoop` (via `ToolContext.loop`) | `abstract/tools/registry.py` | 分发前统一拦截未加载工具 |
| `build_system_prompt` | `get_loaded_toolsets()` | `BaseAgentLoop` | `system/prompt.py` | 构造工具集目录提示词块 |
| `LoadToolset handler` | `load_toolsets()` | `BaseAgentLoop` (via `ToolContext.loop`) | `buildin_tools/tools/load_toolset.py` | 加载工具集并持久化 |
| 各 Agent Loop 回复收尾 | `release_agent_access()` | `AgentspaceService` | `entry/parent_agent_loop.py`、`entry/multi_agent_loop.py`、`subagent/loop.py`、`subagent/taskloop.py` | 主Agent、参与Agent、子Agent与临时Agent在匹配 round `finally` 释放 |
| `BaseAgentLoop._remove_last_user_message` | `_update_last_user_message()` | `History` | `entry/base_agent_loop.py` | 跨类调用 History 的 protected 方法 |
| `MultiAgentLoop._aggregate_worker_usage` | `_total_token_usage` | `MultiAgentWorker` | `entry/multi_agent_loop.py` | 读取 worker 内部 token 统计 |
| `MultiAgentLoop._aggregate_worker_usage` | `_last_prompt_tokens` | `MultiAgentWorker` | `entry/multi_agent_loop.py` | 读取 worker 内部 token 统计 |
| `MultiAgentLoop._run_single_agent` | `cancel_event` / `history` / `persist_history` / `session_id` | `BaseAgentLoop` (via `IMainSessionLoop.loop`) | `entry/multi_agent_loop.py` | 通过 `self._loop.loop._xxx` 访问 loop 内部 |
| `MultiAgentWorker.__init__` | `_cancel_event` | `BaseAgentLoop` (via `IMainSessionLoop.loop`) | `entry/multi_agent_worker.py` | 通过 `self._loop.loop.cancel_event` 读取 |
| `MultiAgentWorker.run` | `_history` / `persist_history()` | `MultiAgentLoop` (via `IMainSessionLoop.loop`) | `entry/multi_agent_worker.py` | 通过 `self._loop.loop.history` / `persist_history` 访问 |
| `ToolExecutor.execute` | `cancel_event` / `get_sink()` / `session_id` | `BaseAgentLoop` (via `IMainSessionLoop.loop`) | `entry/tool_executor.py` | 通过公开接口访问；审批不再收集 hooks |
| `ToolExecutor.execute` | `is_interrupted()` / `current_character_agent` | `IMainSessionLoop` / `BaseAgentLoop` | `entry/tool_executor.py` | 访问 loop 状态 |
| `ParentAgentSink.request_approval` | `_parent_session_id`, `_pending_approvals`, `_paused_event`, `_emit()` | `SubAgentLoop` | `entry/agent_sink.py` | 直接访问子 agent 内部字段/方法 |
| `ParentAgentSink.emit_*` | `_emit()` / `_parent_session_id` | `SubAgentLoop` | `entry/agent_sink.py` | 转发事件时读取子 agent 内部 |
| `ParentAgentSink.emit_stream_done` | `get_system(IFrontendSink)` | `Application` | `entry/agent_sink.py` | 通过 `Application.current().get_system(IFrontendSink)` 转发到父会话前端 |
| `ShowTool._visible_tool_names` | `get_effective_visible_tool_names()` | `SubAgentLoop`（TaskAgentLoop 经虚分派覆写） | `buildin_tools/tools/show_tool.py` | 子Agent可见性查询走公开方法，动态口径（loaded ∩ scope ∩ check_fn） |
| `LoopSessionManager.initialize` | `_session_store`, `_history`, `session_id` | `ParentAgentLoop` | `entry/session_manager.py` | 初始化时读写 loop 内部 |
| `LoopSessionManager.is_context_over_limit` | `_last_prompt_tokens`, `app.runtime_context` | `ParentAgentLoop` | `entry/session_manager.py` | 读取 loop 内部 token 和配置 |
| `LoopSessionManager.rotate_session_for_continuation` | `_history`, `_session_store`, `_session_manager`, `handoff_token_usage`, `load_history`, `save_history` | `ParentAgentLoop` | `entry/session_manager.py` | 旋转时封存来源用量并切换 History，不再就地清零来源 token 记录 |
| `LoopSessionManager._terminate_session` | `_session_manager`, `_session_store`, `_history`, `_llm`, `get_full_history` | `ParentAgentLoop` | `entry/session_manager.py` | 终结会话时大量调用 loop 内部 |
| `TaskAgentLoop`（模块级 import） | `_interrupted_result()` | `entry/tool_executor.py`（模块级函数） | `subagent/taskloop.py` | 跨模块导入 protected 函数，构造中断/异常时的工具结果占位 |
| `_OrchestratorContext._drain_outbox` | `get_pending_feedback()` / `mark_feedback_delivered()` | `SubAgentLoop` | 仅通过反馈公开接口确认一次性交付 |
| `_OrchestratorContext.get_snapshot` | `_history.messages`, `pending_approvals_info` | `SubAgentLoop` | `subagent/orchestrator.py` | 读取子 agent 历史 |
| `_OrchestratorContext._start_subagent` | `_history` | `SubAgentLoop` | `subagent/orchestrator.py` | 加载历史时覆盖 `_history` |
| `_OrchestratorContext._flush_subagent_message` | `get_pending_feedback()` / `mark_feedback_delivered()` | `SubAgentLoop` | 正常运行反馈投递；关闭时改走SessionManager专用交接 |
| `_OrchestratorContext._collect_and_inject` | `process_message()` | `ParentAgentLoop` | `subagent/orchestrator.py` | 调用父 loop 公共方法 |
| `MessageRouter.route` | `get_loop()` | `SessionManager` | `gateway/message_router.py` | 通过 `_get_sm().get_loop()` 获取 loop |
| `MessageRouter._handle_session_rotation` | `unregister_ws()` / `register_ws()` | `FrontendSink` | `gateway/message_router.py` | 旋转时更新 WebSocket 映射 |
| Gateway 永久删除 | `close_session()` | `FrontendSink` | `gateway/server.py::delete_session` | 先移除连接映射、拒绝待处理交互，再以 4004关闭已建立的被删除会话连接 |
| Gateway 永久删除与恢复 | `begin_session_delete()` / `is_session_deleting()` / `end_session_delete()` / `delete_session_runtime()` | `SessionManager` | `gateway/server.py` | 封闭删除期间的连接重建竞态，并回收 Loop、活动回复、消息队列、客户端信息和 Cron 注册 |
| `MessageRouter._dispatch_subagent_messages` | `get_snapshot()` / `chat_user_direct()` | `SubAgentOrchestrator` | `gateway/message_router.py` | 转发消息到子 Agent |
| `gateway/session_manager.replace_loop` | `_agents` | `MultiAgentLoop` | `gateway/session_manager.py` | 读取 multi loop 的 agents |
| `gateway/session_manager.replace_loop` / `rotate_session` | `session_id` | `BaseAgentLoop` | `gateway/session_manager.py` | 写入 loop 的 session_id |
| `FrontendSink` 外部 | `_ws_sinks`, `_pending_confirms`, `_confirm_session_map`, `_pending_asks`, `_ask_session_map` | `FrontendSink` | `gateway/message_router.py` | MessageRouter 解析确认和提问结果 |
| `SubAgentLoop` 外部 | `get_pending_feedback()` / `mark_feedback_delivered()` | `SubAgentLoop` | `subagent/orchestrator.py` | 编排器只通过公开反馈记录接口交接 |
| `SubAgentLoop` 外部 | `_history` | `SubAgentLoop` | `subagent/orchestrator.py` | orchestrator 读取子 agent history |
| `cron_tools` 模块函数 | `_lock`, `_tasks` | `CronRouter` | `component/extools/cron_tools.py` | 直接访问 CronRouter 内部字段 |
| `cron_tools` 模块函数 | `_timer` | `_CronTask` | `component/extools/cron_tools.py` | 直接访问任务内部 timer |
| `diagram.py` / `mermaid_tools.py` / `docgen_tools.py` / `web_browser.py` | `_ctx` | `Sandbox` | `component/extools/*.py` | 直接访问 Sandbox 的 `_ctx` 获取 agentspace |
| 全局 `Application.current()` | `session_manager`, `get_system(IFrontendSink)`, `get_system(ISubAgentOrchestrator)`, `get_system(IApprovalSystem)` | `Application` | 多处 | 各模块通过单例访问子系统；编排器、frontend_sink与审批均迁移为 `get_system(T)` |
| 审批模式公共函数 | `get_mode()` / `set_mode()` / `reset_all_non_manual_modes()` | `ApprovalModeStore` | `system/approval/handsfree.py` | 保持公共审批 API稳定，统一委托 ApprovalSystem持有的 Store恢复、更新和显式重置模式 |
| Gateway主会话生命周期 | `initialize_session()` / `inherit_session()` / `forget_session()` | `ApprovalModeStore` | `gateway/session_manager.py`、`entry/session_manager.py` | 新建普通/派生/随意聊聊主会话及分支/合并会话初始化手动模式；上下文超限自动延续继承来源主会话当前模式；永久删除成功后清理缓存 |
| Gateway / Agent Loop 会话元数据入口 | `session_metadata_service` | `Application` | `gateway/server.py`、`gateway/message_router.py`（首条用户消息经 `maybe_generate_first_title` 触发一次性 LLM 标题生成+截取回退，SessionManager/FrontendSink 由服务动态取得）、`entry/base_agent_loop.py`、`entry/session_manager.py`、`entry/multi_agent_loop.py`、`entry/colloquy_loop.py` | 标题、标签、摘要及延续摘要保障统一经全局元数据服务，Loop 不再自行选择元数据客户端 |
| 动态空间管理工具与管理弹窗 | `add_dynamic_space()` / `update_dynamic_space()` / `remove_dynamic_space()` / `normalize_dynamic_space_path()` | `Sandbox` | `buildin_tools/tools/sandbox_spaces.py`、`gateway/server.py` | Agent 工具经 critical 审批；用户命令菜单管理弹窗经 REST 直接修改，均复用 Sandbox 校验 |
| 动态空间 Prompt 构建器 | `list_dynamic_spaces_with_availability()` | `Sandbox` | `system/prompt.py` | 生成结构化动态命名空间系统提示词块 |
| Gateway Agentspace SSE | `RuntimeSystem.shutdown_event` | `RuntimeSystem` | `gateway/server.py::agentspace_events` | 独立 Agentspace 编辑器通过共享进程关闭信号主动结束 SSE，等待任务经 `GatewaySystem.task_owner` 登记，避免阻塞 uvicorn 优雅关闭 |
| Gateway聊天 WebSocket Agentspace桥接 | `subscribe_events()` / `unsubscribe_events()` | `AgentspaceService` | `gateway/server.py::ws_chat`、`gateway/agentspace_event_bridge.py` | 每条聊天连接订阅一次 EventHub，发送初始 `resync/locks/watcher_error`，积压折叠为 `resync`（日志按时间窗限流携带累计 dropped），断线时取消 task并注销；自动旋转复用物理连接与订阅；单事件发送超时抛 `AgentspaceSendTimeout`，回调经 `TaskOwner.mark_expected_failure` 标记例常驱逐后 1011 断连 |
| Gateway History REST | `get_session_history_skeleton()` / `get_session_history_page()` / `get_session_history_resources()` | `BaseAgentLoop` (via `IMainSessionLoop.loop`) | `gateway/server.py` | 主会话只读投影；子Agent虽继承实现但没有对应 Gateway 路由 |
| Gateway / 搜索 / LSP | `resolve_read()` / `namespace_bases()` | `Sandbox` | `gateway/server.py`、`system/search_engine.py`、`system/lsp.py` | 复用唯一 Sandbox 的动态映射与有效 base |

> 注：子类对父类 protected 字段的 `self._x` 访问（如 `ParentAgentLoop` 访问 `self._history`）属于合法继承访问，不列入"外部访问"。

---

### 会话视觉资源服务

`Application` 持有 `SessionVisualResourceService`；Gateway 的视觉入口、会话 status REST、`buildin_tools/tools/filesystem.py` 的视觉源 `Read` 错误转换及扩展调用方通过其公开接口读取状态。该服务只解析源目录 `.meta` 一次，不持久化视觉状态，不访问目标目录 `.meta`；新增纯数据模型位于 `entity/puretype/session_visual.py`。



`BaseAgentLoop` 新增 `_main_session_activity` 与 `_main_session_activity_revision`，并提供 `ensure_main_session_activity()`、`set_main_session_activity_phase()`、`get_main_session_activity()`、`finish_main_session_activity()`、`is_active()`。`SessionMessageQueue`、`ParentAgentLoop`、`MultiAgentLoop`、`MultiAgentWorker`、`StreamConsumer` 和 `ToolExecutor` 只通过这些生命周期入口更新活动状态。Gateway 读取快照并返回给前端，前端不依赖新的 WebSocket 活动事件。

### Pydantic 数据模型

以下类继承 `pydantic.BaseModel`，属于纯数据结构或带轻量验证的响应模型：

| 类 | 定义文件 | 继承 | 说明 |
|---|---|---|---|
| `SessionTagsUpdateRequest` / `SessionTitleUpdateRequest` / `SessionMessageEditRequest` / `SessionRegenerateRequest` / `SessionMergeRequest` | `entity/puretype/session.py` | `BaseModel` | Gateway 会话 REST 入站请求模型；HTTP 边界解析后通过属性访问，保持既有默认值和错误语义 | 
| `ConfirmResponseRequest` / `AskResponseRequest` | `entity/puretype/ws.py` | `BaseModel` | Gateway HTTP 交互响应请求模型；分别承载 confirm 和 ask 的稳定字段 | 
| `DynamicEndpointRequest` | `entity/puretype/extools.py` | `BaseModel` | 动态端点 HTTP 入站请求；content 使用稳定多模态 block 联合类型 | 
| `AgentspaceOperationRequest` | `entity/puretype/agentspace.py` | `BaseModel` | Agentspace 垃圾桶恢复、永久删除和清空请求中的 operation_id | 
| `TextContentBlock` / `ImageContentBlock` / `AudioContentBlock` / `VideoContentBlock` | `entity/puretype/_base.py` | `BaseModel` | Gateway 入站多模态 content block；未知扩展字段保持兼容 | 
| `SessionHistorySkeletonRow` / `SessionHistorySkeletonResponse` | `entity/puretype/session.py` | `BaseModel` | 前端全历史骨架及后缀响应，不含正文或富媒体 |
| `SessionHistoryContentRow` / `SessionHistoryPageResponse` | `entity/puretype/session.py` | `BaseModel` | 按 History 索引范围返回的完整前端投影行 |
| `SessionHistoryImageResource` / `SessionHistoryDownloadResource` / `SessionHistoryResourcesResponse` | `entity/puretype/session.py` | `BaseModel` | 完整 History 的图片与下载资源索引 |
| `SessionTerminationResult` | `entity/puretype/session.py` | `BaseModel` | 会话终结结果；元数据失败通过 `metadata_warnings`返回但不改变归档成功 |
| `SessionMessageEditResult` / `SessionMessageDeletionResult` / `SessionRegenerateResult` | `entity/puretype/session.py` | `BaseModel` | `BaseAgentLoop` 消息编辑、删除和重新生成前置处理的稳定结果；Gateway 通过属性访问，HTTP边界再序列化 |
| `SessionToolResources` / `SessionMergeResult` | `entity/puretype/session.py` | `BaseModel` | `BaseAgentLoop` 工具资源快照与会话合并/分支结果 |
| `SessionRuntimeResourceTransferResult` | `entity/puretype/session.py` | `BaseModel` | `LoopSessionManager` 会话旋转时运行态资源迁移的稳定结果 |
| `SubAgentLaunchResult` / `SubAgentChatResult` / `SubAgentApprovalResult` / `SubAgentStopResult` | `entity/puretype/subagent.py` | `BaseModel` | `SubAgentOrchestrator` 与 `_OrchestratorContext` 的启动、对话、审批和停止稳定结果；工具层只在边界序列化 |
| `SubAgentSnapshot` / `SubAgentSnapshotResponse` / `SubAgentUpdate` | `entity/puretype/subagent.py` | `BaseModel` | 统一子Agent快照与前端状态更新中的 `status`、`feedback`、`pending_approvals`、`interactive` 字段 |
| `MetadataProfileUpdateRequest` / `MetadataProfileState` / `MetadataProfileMutationResponse` | `entity/puretype/metadata.py` | `BaseModel` | 全局元数据 Profile REST 请求、权威状态与变更响应 |
| `ToolchainSummaryProfileUpdateRequest` / `ToolchainSummaryProfileState` / `ToolchainSummaryProfileMutationResponse` | `entity/puretype/metadata.py` | `BaseModel` | 工具链摘要 Profile REST 请求、权威状态与变更响应 |
| `ToolChainSpan` | `entity/puretype/session.py` | `BaseModel` | 可压缩工具链在 History 中的半开索引区间 [start, end) |
| `ToolChainReplacement` | `entity/puretype_after/session.py` | `BaseModel` | 消息后纯类型的非持久化替换材料：`start` / `end` 与直接引用正式消息类的 `messages: list[BaseMessage]`，供两个压缩工具共用摘要准备逻辑 |
| `ModalityProfileState` / `ModalityProfileUpdateRequest` / `ModalityProfileMutationResponse` / `ModalityProfileStates` | `entity/puretype/modality.py` | `BaseModel` | 图片、音频、视频三路全局回退 Profile 的 REST 状态、更新请求和完整状态快照 |
| `SessionApprovalModeState` | `entity/puretype/approval.py` | `BaseModel` | easysave类型保留的会话审批模式根对象，只含 `ApprovalMode`；文件版本由 ES key、类型稳定性由 typeref stable type token管理 |
| `InboxMessage` | `entry/base_agent_loop.py` | `BaseModel` | 收件箱消息基类，含 `to_text()` |
| `UserMessage` | `entry/base_agent_loop.py` | `InboxMessage` | 用户消息 |
| `ApprovalDecisionMessage` | `entry/base_agent_loop.py` | `InboxMessage` | 审批决定消息（当前未使用） |
| `CronResultMessage` | `entry/base_agent_loop.py` | `InboxMessage` | Cron 任务结果消息 |
| `ContextLimitMessage` | `entry/base_agent_loop.py` | `InboxMessage` | 上下文超限消息 |
| `InterruptMessage` | `entry/base_agent_loop.py` | `InboxMessage` | 中断消息 |
| `AgentResponse` | `entry/multi_agent_worker.py` | `BaseModel` | 多 Agent 模式下单 Agent 的解析后响应 |
| `WorkerResult` | `entry/multi_agent_worker.py` | `BaseModel` | Worker 执行结果，含 DSL 路由元数据 |
| `ShellInfo` | `entity/puretype/shell.py` | `BaseModel` | Shell会话元数据快照，`termination` 区分 natural/forced/error，`exit_code` 仅为进程退出码 |
| `ShellOutputSlice` | `entity/puretype/shell.py` | `BaseModel` | 规范化输出的绝对字符位置切片 |
| `ProcessLineStreamResult` | `entity/puretype/runtime.py` | `BaseModel` | 逐行消费子进程输出后的退出码、stderr、截断与行数摘要 |
| `ClientDiagnostic` / `ClientDiagnosticKind` / `ClientDiagnosticPhase` | `entity/puretype/ws.py` | `BaseModel` / `Enum` | 会话预检与 History关键请求超时的脱敏传输诊断；只写 Gateway日志，不进入 History |
| `StreamDeltaEvent` / `StreamDoneEvent` | `entity/puretype/ws.py` | `BaseModel` | 按固定 `type` 区分的下行流式事件，`StreamEvent` 为其判别联合；必填非空会话/流标识，工具载荷和计时模型在唯一发送边界序列化 |
| `HistoryRowLink` | `entity/puretype/ws.py` | `BaseModel` | WebSocket实时行 ID到正典 History投影行 ID的非持久化关联 |
| `DynamicSandboxSpace` | `entity/puretype/sandbox.py` | `BaseModel` | 单个全局动态沙盒空间的名称、绝对路径、用途描述和工具层只读标志 |
| `DynamicSandboxSpaceData` | `entity/puretype/sandbox.py` | `BaseModel` | `dynamic_sandbox_spaces.es` v1 的持久化根对象 |
| `RefWrapper[T]` | `entity/gentype.py` | `BaseModel, Generic[T]` | 可变引用容器，供 loop 与 `ToolExecutor` 等组件共享可变值 |
| `LLMProfile` | `entity/puretype/llm.py` | `BaseModel` | LLM 配置；三个多模态字段为根对象内实例引用 |
| `LLMProfileData` | `entity/puretype/llm.py` | `BaseModel` | `llm_profiles.es` v2 的持久化根对象 |
| `LLMProfilePayload` | `entity/puretype/llm.py` | `BaseModel` | HTTP 扁平 Profile DTO，以名称/null 表达引用 |

---

## 会话变量池叶服务（2026-10-13）

`AgentspaceService`新增protected字段`_session_variables: SessionVariableService | None`，仅由其virtual_awake在取得唯一Sandbox后构造；公开只读`session_variables`属性。无新AsyncSystem、后台Owner、watcher或模块单例，Application拓扑仍为21个System。业务类位于system/session_variables.py，纯字段响应/继承材料位于entity/puretype/session_variables.py，未进入easysave或typeref。

`ReadSessionVariables`及Gateway变量REST经`get_system(IAgentspaceService).session_variables.read_pool`调用共享解析；工具通过公开ToolContext.resource_session_id取得主会话归属，并经agentspace_access登记精确文件。Parent/Multi/Sub提示词只用公开构建器追加协议，不读取变量、不新增Loop protected字段；临时Agent空prompt与safe交集不变。

`terminate_and_rotate_session`和BaseAgentLoop.merge_sessions调用capture_inheritance/install_inheritance，在同步初始化scope内完整复制并复查来源/目标、写History，之后归档。安装失败按独占目录二元身份回收，文件四元身份只用于读取变动检测；取消/History/必要清理失败传播，多个失败异常组保留，提交后错误不删除已提交副本。普通子Agent旧parent_session_id不自动重绑，不把独立文件继承宣称为跨文件事务。正常永久删除不清理工作空间变量文件，History重新生成不回滚变量。上述仅源码实施与静态复核，未运行验证。

## 关键设计变更记录

### 外部资源清理超时降级（2026-10-22）

`RuntimeSystem` 新增叶对象 `ResourceCleanupRegistry`，不新增 AsyncSystem。登记器只保存资源身份、所属 loop、真实清理任务和终局事实；子进程、Shell、浏览器、LSP、MCP、文件监听、Gateway 和前端连接各自执行释放。`TaskOwner.handoff_cleanup` 只允许已完成业务交接的 MCP 连接任务使用。公开清理结果使用 `CleanupReport`，不加入 easysave 或 typeref。

### LLM空响应有界重试（2026-10-16）

`abstract/llm/loader.py::create_llm_client` 在验证插件工厂返回类型后只包装一次 `EmptyResponseRetryClient`，其继承 `BaseLLMClient`，唯一 `_client` 字段持有原Provider对象；Application经原有Loop/System间接持有两者，不新增全局对象、连接、Loop字段或跨类protected访问。装饰器不读取底层私有状态，原公共参数和返回类型不变，插件继续只负责原Provider实现。`client.py::LLMEmptyResponseError` 是非持久化RuntimeError子类，`LLM_EMPTY_RESPONSE_MAX_ATTEMPTS`集中定义并导出。

正文零长度且无工具调用的正常返回最多3次尝试；完整工具调用合法，只有工具参数增量而无正文/完整调用时失败不重播。每次使用原请求，不重跑工具/业务输入。流式reasoning保持连续展示，失败空尝试的usage/finish不作为完成；装饰层决定事件交付语义，StreamConsumer仍聚合/计时并关闭外层流，装饰器以aclosing关闭内层流，关闭失败/取消不重试。每次调用的状态局部隔离，不持久化、不修改消息类型或前端协议。

正式入口覆盖辅助模型：模态探针持续空时整次TaskGroup失败且不写能力缓存，保留既有异常组传播政策；审批不放行，元数据/转发维持失败出口。新策略与Provider/SDK重试组合的请求次数/等待边界见abstract开发文档，单调用预算不代表六路探测或账单总量。已完成源码实施与只读审阅，未运行校验、构建或应用，用户人工验收待完成。

### 消息前/后纯类型划分（2026-10-14）

保留 `entity.puretype` 作为消息前纯类型包，新增同级 `entity.puretype_after` 作为消息后纯类型包。依赖方向为 `puretype_after → messages → puretype`，后期包也可直接依赖前期包；两个时期表示类型依赖顺序，不对应 Application 生命周期阶段。前期包不得直接、间接或仅在 `TYPE_CHECKING` 下引用消息体系或后期包，消息定义层的模块级依赖不得反向导入后期包。两个包分别通过各自 `__init__.py` 显式导出，不建立统一聚合或旧入口的后期类型兼容别名。

`ToolChainSpan` 只有索引字段，继续留在 `puretype/session.py`；与它配合的 `ToolChainReplacement` 因持有正式消息实例列表迁入 `puretype_after/session.py`，直接导入 `BaseMessage`。共享压缩准备入口同步迁移导入并删除跨层 `model_rebuild`，函数签名、摘要准备与提交行为保持。已有持久化类型路径、type token、typeref 映射和存储版本均不变，后期替换材料仍不持久化；没有新增 System、运行时初始化或 Agent Loop 字段。本次已实施源码，未运行导入验证、构建或应用验收。

### 独立工具链压缩（2026-10-14）

新增 `CompressToolChains` 与现有 `CompressHistory` 分工：前者仅替换全部历史中的完整工具链，不截断轮次、不插入会话摘要，后者保持旧轮次截断及保留轮次链压缩。两个 handler 共用 `component/tools/_history_compression.py::prepare_tool_chain_replacements(messages, *, session_id, metadata_service, start_index=0)`，该入口只准备摘要及 `ToolChainReplacement`，不修改 History、不查询 Application；唯一摘要服务仍由 handler 的 `ToolContext.app.get_system(ISessionMetadataService)` 取得，无新 System、缓存或全局生命周期对象。

`ToolChainReplacement` 为 `entity/puretype_after/session.py` 中的消息后纯类型 BaseModel，包含半开区间与正式 `BaseMessage` 列表，经 `entity.puretype_after` 显式导出，不加入 easysave/typeref。它在定义模块中直接导入真实 `BaseMessage`，不再放在消息前纯类型包中，也不再由共享准备模块调用 `model_rebuild` 补装配；导入期不查询运行时或注册工具。

`BaseAgentLoop.reset_context_tokens()` 是新公开接口，仅清零原 `_token_record.prompt_tokens`；两工具通过它替代跨类私有字段访问，不新增 protected 字段。检测层要求链包含真实调用，跳过纯 `CompressedToolChain` 占位链。摘要全部成功才逆序替换，保存沿原 `save_history` 责任；新工具提交前检查协作式中断，无符合条件链时不保存或调用模型。原 `MAIN` / `critical` / `no_timeout` 范围保持，不扩展其他 Loop；本轮未完成的压缩调用不被配对清理删除。源码已实施，未运行验证。

> **异步架构迁移（已完成源码实施）**（按 `.tasks/2026-10-07_1_async-architecture-system-lifecycle.md`）：`Application` 继承 `AsyncArchitecture`，不持有服务镜像字段；21 个 framework `AsyncSystem` 由 `Application.start()` 按固定拓扑顺序串行注册，业务系统一律经 `app.get_system(T)` 取得。`LLMProfileStore.locked()` 暴露唯一共享 RLock。`Application.frontend_sink` 等旧属性已移除，全量引用迁移为 `get_system(IFrontendSink)`；`SubAgentOrchestrator` 为依赖 `SessionManager` 的 `AsyncSystem`。关闭由 `Application.shutdown()` 统一编排并逆拓扑注销。上述为源码实施与静态审阅结果，尚未运行验证。

### 工具注册表生命周期迁移（S10）

`ToolRegistry` 继承 AsyncSystem，依赖 RuntimeSystem；工具表、工具集元数据、检查缓存/锁及唯一 ThreadPoolExecutor 均为实例字段。运行期统一 `app.get_system(IToolRegistry)`，不提供模块级单例或代理；声明期注册协议留待 S20。异步 handler 使用 TaskOwner 的 REQUEST 责任，原生线程使用 puretype/lifecycle.py 的 SyncToolCallRecord 保存真实 Future 和请求释放状态，取消包装任务不能代表线程已结束。关闭超时保留活记录，完成实际工作后再在线程中 join 执行器。调用方明确透传停止、生命周期与持久化失败，不将其作为普通工具失败继续执行。

### 工具显式注册与发现生命周期迁移（S20）

`ToolDiscoverySystem` 定义于 `abstract/tools/discover.py`，依赖已就绪的 Runtime、ToolRegistry、UIEventRouter 和 P1 列出的业务 System，包括 MCPSystem。构造仅声明依赖和建立内存记录，唤醒按固定顺序扫描五个内置子包及可选 custom_tools，再显式注册 MCP 管理工具和工具集元数据；不持有第二个注册表或重新连接 MCP。

工具模块顶层同步 `register_tools(registry, ui_events)` 是唯一声明入口，工具/事件注册迁入该函数，handler 运行时再取得业务 System。`_loaded_modules` 是实例拥有的唯一已成功注册模块名集合；同一次发现重复注册拒绝，Python 模块缓存保留，发现过程不重载/卸载/注入 sys.modules。读文件、AST、导入和注册失败传播，旧全局导入与顶层注册明确报迁移错误；ToolRegistry 未授权跨工具集名称覆盖现在抛错，不再仅日志后返回。

System 注销只清本次发现记录和自身添加的宿主导入路径，工具和事件条目继续由原 Registry/Router 管理。此次无新增 Agent Loop protected 字段或跨类状态访问。

### 主会话输入与工具提交迁移（S16进行中）

SessionManager已继承AsyncSystem并按依赖图获取服务，virtual_awake加载索引及随意聊聊索引，无构造期Application查询/磁盘I/O。外部系统引用经get_system(ISessionManager)，原Application.session_manager字段与旧构造签名不再有效。Manager新增退役Loop/交接任务、唯一停止任务和显式删除排除记录。

InputDeliveryBuffer是主队列唯一投递记录表，返回sequence之前同步登记，回调只唤醒。Parent/Multi的run_pending_round接收InputDelivery列表，消息构造保持角色/媒体/hook语义；append→标APPENDED→严格save→标PERSISTED之间不await，回显最后执行。累计报告独立于成功记录清理，保存失败由BaseAgentLoop持有并请求Runtime失败关闭，不重试。

PreparedToolResult是带方法的非持久化业务模型，ToolInputReservation持有真实消息引用；prepare只构造，store_tool_result提交消息与预订，emit发送既有事件。所有主会话ToolExecutor结果分支采用该返回类型，子会话旧finalize路径保留到S17。IMainSessionLoop.reply_scope登记等待锁/活动回复，SessionManager先结束consumer/reply/退役交接，再按全局sequence串行只落History；旧Loop未结束不得释放。完整失败/旋转边界仍需S16后续静态收尾，Gateway提前接收和应用装配在S21/P22完成。

### Cron 生命周期迁移（S15）

CronRouter继承AsyncSystem，依赖RuntimeSystem/Sandbox/SubprocessRunner；_CronTask及纯时间解析迁至component/cron_tasks.py。任务、路由、全部Timer、运行中命令及原生停止任务均归Router，工具不再访问_lock/_tasks/_timer或私有持久化/调度方法。get_system(ICronRouter)替代Application.cron_router，Gateway REST、会话注册/注销、旋转与主/子会话工具同步迁移。

唤醒严格加载不调度，RUNNING后activate；freeze不清除持久调度标记，callback只在统一接收边界内开始。Timer直接执行命令，退出确认后才移除真实线程，取消或删除任务仍保留运行中命令所有权。关闭先终止再join，不吞释放/保存错误；SubprocessRunner对迟到创建重新检查Runtime封闭状态。旧类图/字段表中的Cron工具跨类写字段描述为迁移前记录，实际以此节为准；输入与最终装配仍待S16/S17/P22。

### 多模态生命周期迁移（S14）

ModalityCapabilitySystem依赖RuntimeSystem/LLMProfileStore，持有_probe_locks、音频/视频探针、缓存路径及TaskOwner；virtual_awake准备媒体，模块导入无模板I/O。缓存查询、探测、有效Profile解析、转发与提示词查询改为实例入口；纯内容块构造/格式化与显式profile_data的引用解析保持独立函数。完整请求经run_request管理，六路TaskGroup子任务实际结束后才交还结果；取消请求不提前清除共享锁，关闭不启动新模型。缓存继续直接保存ModalityCapability对象，存储格式和引用规则保持。

### 浏览器生命周期迁移（S13）

BrowserSystem依赖RuntimeSystem，唯一持有_pw/_browser/_endpoint、按PID登记的_headless_procs以及连接锁和清理任务。多次无头启动不能覆盖尚未释放的旧进程；只有已登记自有无头进程会被终止。工具经Application.get_system(IBrowserSystem)调用明确实例API，_connection无可变连接状态，常量在entity/constant/browser.py。get_browser使用TaskOwner请求，断连和原生进程释放持有独立任务并在真实完成后回收，取消/超时不清空活句柄。

### LSP 生命周期迁移（S12）

`LSPManager` 是依赖 RuntimeSystem/Sandbox 的 AsyncSystem，持有 pyright 进程、唯一 stdout reader、stderr reader、pending 请求、原生响应等待与关闭任务。组件工具及文件修改后的诊断附加经 `get_system(ILSPManager)` 调用，移除独立 getter/cleanup。`start(root_logical)` 以及查询/通知方法复用唤醒时保存的 Sandbox，不再由外部传入；主loop固定为 Runtime.loop。替换/释放使用独立operation锁，状态锁不覆盖thread.join；实际退出后才清除资源句柄，失败传播。

### Gateway 快速失败与 Profile 提交顺序

Gateway 普通 HTTP 响应保留 BaseModel（含字典/列表中的嵌套模型），由 FastAPI 编码；显式 Response、WebSocket 和 SSE 仍在实际传输边界序列化。接口只转换专门的业务异常，意外错误不再被通用 `Exception`/`OSError` 包装成固定 500，也不返回空结果或默认请求掩盖失败。Profile 的 `ProfileNotFoundError`/`ProfileConflictError` 和动态沙盒空间的 `DynamicSandboxInputError`/`DynamicSandboxConflictError`/`DynamicSandboxNotFoundError` 均定义在所属业务模块，不新增全局生命周期对象。

`LLMProfileStore` 六个写方法改为候选根先保存、成功后提交共享内存；更新候选图先复制全部 Profile，再按对象身份重连三个 Profile 引用和六个全局引用，提交时仍更新原实例。不再维护 `_snapshot_profile`/`_restore_profile` 或失败回滚。`assert_removable`/`remove_profile` 的 `clear_global_selections` 关键字参数允许在一次根对象写入中清空指向删除目标的审批/元数据/工具链摘要引用，其他 Profile 与全局多模态引用依然阻止删除。先完成业务检查再修改，避免拒绝删除时已经清空全局选择；跨 Profile 文件、会话名称指针和通知仍无整体事务。

`ws_chat` 的初始化归入连接生命周期 `finally`，取消与意外错误继续传播；订阅清理即使失败也释放属于本连接的交互和连接登记。重新生成入口在 `finally` 中结束匹配的活动标识，包括请求取消与通知编码失败；不改变 Loop 的 task 登记归属。无新增 protected 字段或跨类访问。

### 流式事件模型与发送边界收敛

`IAgentSink.emit_stream_delta()` 及两个实现均接收 `ToolCallRequest` / `ToolCallDelta`，`StreamConsumer` 不再在调用前降级为 dict。`FrontendSink` 构造 `entity.puretype.ws` 中的 `StreamDeltaEvent` / `StreamDoneEvent`，以 `StreamEvent` 判别联合约束 `_send_stream_event()`，仅在此执行 `model_dump_json(exclude_none=True)` 并发送；模型/序列化错误不作为网络错误吞掉。`MessageMetrics` 全程保持实例，`ParentAgentSink` 通过属性适配原子会话反馈通道，主/子会话路由、History与中断收尾顺序不变。

`stream_delta` 的工具载荷改为顶层对象，前端两种流式事件在 `WSMessage` 中拥有独立类型，旧消息分支排除这两种 `type`，接收时校验实际结构。`stream_done` 的可选正文区分缺失与显式空字符串，既有 `emit_stream_done(content="")` 调用仍按原行为省略正文。前后端同步部署，不保留旧工具载荷内嵌 JSON。

删除未被调用的 `gateway.server._send_tool_event()`、`ParentAgentLoop._tool_event_callback` / `set_tool_event_callback()` 和 `main.py` 注册代码，避免重复编码逻辑继续漂移。无新增全局生命周期对象或跨类 protected访问；协议类型直接依赖 `entity.puretype`，不经 `gateway.chat` 反向导入。

### 子Agent数量限制与旧排队协议移除

普通子Agent和临时Agent直接进入启动流程，不再维护数量上限或等待队列；启动登记、重复角色防护、失败回滚及任务清理保持不变。移除非持久化编排响应中的 `waiting`、`queue_position`、`promoted` 和停止结果中仅用于排队提示的 `note`，删除 `SubAgentPromotion` 及其导出。子会话状态统一为 `running` / `completed` / `terminated`，前后端同步移除旧 `waiting` 状态，不保留兼容字段；History 持久化结构不变。

### system 角色用户消息前端显示偏好

前端 `chatRuntimeStore` 持有浏览器全局 `showSystemUserMessages` 偏好及更新入口，默认显示，localStorage 恢复/保存，独立于会话重置字段。`messageVisibility.ts` 提供无状态判断，主聊天统一行、子会话与工具结果嵌入消息共用；仅筛选 Role 为 `user` 且角色名为 `system` 的消息。`selectChatRenderRows` 在完整正典/实时关联之后过滤，Virtuoso 与小地图共用展示顺序，`chatRuntimeController` 把展示索引转换为原始 History 索引后请求内容页，滚动控制器同步处理显示切换与回底目标。无后端类、字段、protected 访问、History 存储或消息协议变更。

### 主聊天历史骨架、内容页与虚拟化

`History` 与 `history.es` 保持整体类型保留存储；`BaseAgentLoop` 新增三个只读投影接口，经 `entry/history_projection.py` 输出全历史骨架、按 History 索引范围的历史内容页和完整资源索引。Gateway 只向主会话暴露三个 REST，并以 `history_sync` 通知正典历史数量。前端使用 Zustand 隔离高频状态、Virtuoso 只挂载可视消息行，主聊天区 Minimap 改为逻辑映射；工具调用请求和匹配结果在只读投影层按 `tool_call_id` 聚合为一张工具调用卡片，结果可跨内容页返回，匹配结果不再产生独立视觉行；当前轮 live 行在内容页完成正典合并后再清理。

### 主聊天滚动追底协调

`useChatScrollController` 是主聊天区被动追底的唯一协调入口。实时内容提交、skeleton/liveRows 正典交接的布局提交与列表总高度变化先复用同一调度；被动追底只申请一个可取消的 `requestAnimationFrame` 任务，任务执行时读取 Virtuoso scroller 的最新 `scrollTop`、`scrollHeight` 和 `clientHeight`，并以 `scrollHeight - clientHeight` 为物理底部目标。`atBottomStateChange` 仅触发统一物理指标采样，不因自动滚动再次独立创建追底任务；连续流式增长允许按有效布局帧更新底部，但同一帧内不会重复写入被动追底位置。

用户滚动意图、消息高度变更、小地图拖拽、会话重置或状态离开 `following` 时取消待执行任务。Minimap 拖拽状态独占，物理底部观察和高度操作收尾不得提前退出；提交按实际 scroller 位置判断到底。显式回底由同一 Hook 持有局部动作序号、会话代际和可取消布局帧，页加载失败回到离底状态，用户新操作与生命周期变化使旧动作失效。快速滚动占位使用 Virtuoso 原行高度；物理离底指标仅驱动底部状态、自动追底和显式回底动作，`.scroll-to-bottom` 节点由 `ChatArea` 挂载时结构性常驻，不以 `detached`、`initialReady` 或其他滚动状态控制。最新流式消息超过视口时保持物理底部锚点，不切换到消息顶部，也不改变 History、Virtuoso 行顺序或消息协议。


### Memory 系统移除

`ParentAgentLoop` 中原有的 `_memory`（`MemoryManager`）和 `_memory_initialized_ids`（`set[int]`）字段已移除。`add_memory_provider()` 方法也已完全移除（不再保留空实现）。`LoopSessionManager` 中涉及 memory 的迁移逻辑已移除。记忆能力不再由核心管理；扩展可通过通用工具接口与上下文钩子接入。

`BaseAgentLoop` 中原为旧记忆扩展保留的空实现 `_get_memory_context()`（无调用者）已删除。旧的 `custom_tools/memory_tools/`（Remember / Forget / `_store.py`）与 `custom_hooks/memory_hook.py` 已移除，不再读取或写入 `ws:memory_data.json`；当前记忆能力由 `custom_hooks/` 的固着器钩子与 `custom_mods/` 的功能指导承载。通用钩子管线（`load_message_hooks()` / `_collect_hooks_context()` / `_set_dynamic_suffix()` / `collect_all_hooks_context()`）保持不变。

### LLM 抽象层引入

`ParentAgentLoop._llm` 类型从具体的 `LLMClient` 变为 `BaseLLMClient`（抽象基类）。实际客户端通过 `abstract/llm/loader.py::create_llm_client()` 工厂从 `custom_llm_client/` 动态加载。

`abstract/llm/formats.py` 提供 `to_openai_message()` 和 `messages_to_anthropic_list()` 两种 wire format 转换器，供 LLM 客户端复用。

### 子Agent编排返回值稳定类型化

`SubAgentOrchestrator` 与 `_OrchestratorContext` 的 `launch()`、`chat()`、`approve()`、`stop()`、`get_snapshot()` 统一返回 `entity/puretype/subagent.py` 中的 BaseModel。`SubAgentSnapshot`、`SubAgentUpdate` 共同定义状态、反馈、待审批调用和交互标志；`ListSubAgents`、Gateway 和消息路由通过属性读取。工具结果和 WebSocket/HTTP 仍在传输边界序列化，避免 `info.get(...)`、嵌套字典键漂移和 `tool_result(**result)` 的隐式字段耦合。


`abstract/mcp/system.py::MCPSystem` 依赖 `RuntimeSystem` 与 `ToolRegistry`，持有 `abstract.mcp.client::MCPCore`；服务器表、断路器、专用 loop/thread、stdio 进程、stderr 句柄和 OAuth Manager 均由 Core 唯一持有。单 server 的配置校验失败、连接超时或认证失败（如 401）只记录错误日志并按名称保留摘要，跳过该 server 的工具注册，不再中止应用启动，也不影响其他已连通 server；`MCPSystem.status()` 附加 `error` 字段暴露这些被跳过的 server，`MCPRefresh` 结果的 `failed`/`errors` 同步列出。`MCPServerTask` 的连接请求经 `TaskOwner` 管理，取消不丢 Future；stdio 进程由 `MCPStdioTransport` 直接持有真实句柄，Windows Job 通过 SDK `_job_object` 显式绑定。OAuth 认证任务、回调 HTTP 线程和 401 dedup 均由 `MCPOAuthManager` 收口，`close_admission` 主动停止回调线程，`aclose` 经 shield 等待真实 join。2026-10-09 独立静态复核确认无阻塞级缺陷，S19 已补齐。

`SubAgentOrchestrator` 现继承 framework `AsyncSystem`，通过依赖声明取得 `RuntimeSystem`、`SessionManager` 及子Agent业务System；`_OrchestratorContext` 只保存 `SessionManager`，不保存启动用父Loop。`Inbox` 使用 `InputDeliveryBuffer[InboxMessage]`，初始prompt与父消息共用sequence；反馈使用 `SubAgentFeedbackDelivery`，正常投递和关闭交接分别确认，普通子Agent停止先等待运行任务再刷新并保存，TaskAgent不保存。

`system/application.py::Application` 作为进程级唯一单例，替代了原有的模块级全局变量。所有子系统（`LLMProfileStore`、共享 Profile 锁、`SessionMetadataService`、`SessionManager`、`FrontendSink`、`SubAgentOrchestrator`、`ApprovalBackendManager`、`CronRouter`、`ToolRegistry`）通过 `Application.current()` 访问。

### Approval 目录化

`component/approval/` 从单文件重构为目录，包含：`__init__.py`（公共接口）、`core.py`（`request_user_confirm` 统一审批入口；`ask_agent_reason` 脱手模式向 Agent 主模型提问取上下文）、`policy.py`（预设策略 `MAIN_SESSION_POLICY` / `SUB_SESSION_POLICY` 与 `needs_approval()`；数据类 `ApprovalPolicy` 定义在 `entity/puretype/approval`）、`backend.py`（`ApprovalBackend` / `LocalApprovalBackend`）、`executor.py`（`execute_with_approval`）、`allowlist.py`（白名单逻辑）、`handsfree.py`（脱手模式）。`ApprovalBackendManager` 由 `Application` 持有，管理审批后端的懒加载和生命周期。

### MessageRouter 拆分

`gateway/message_router.py::MessageRouter` 从 `gateway/server.py` 的 `ws_chat` 中拆分，负责所有 WebSocket 消息类型的分发处理。`server.py` 仅保留静态路由表、连接生命周期管理与 `build_router_app()` 工厂。

### GatewaySystem 生命周期（S21）

`gateway/system.py::GatewaySystem` 是 FastAPI/uvicorn/socket 的唯一所有者（依赖 RuntimeSystem、ToolDiscoverySystem、SessionManager、SubAgentOrchestrator、DynamicEndpointSystem、FrontendSink、AgentspaceService、ApprovalSystem、LLMProfileStore、SessionMetadataService、CronRouter、ShellManager、Sandbox，最后唤醒、首先注销）。`gateway/server.py` 只含模块级静态 `APIRouter` 与 `build_router_app() -> FastAPI`；模块级 `_agentspace_path`/`_BUILD_HASH`/`set_agentspace_path`/旧 `create_server` 已删除，文件上传路径经 `RuntimeSystem.context.agentspace`，构建哈希存于运行实例 `app.state.build_hash`。`gateway/lifecycle.py::GatewayAdmission` 区分新业务（RUNNING + `admit_business`，HTTP 503）、WS 连接（STARTING/RUNNING + `admit_connection`）与已建连接每条输入（`require_open_connection`，1001）。路由启动的后台任务（USER_MESSAGE 准备、子会话转发、WS 中断、Agentspace 桥接、SSE 等待）全部经 `GatewaySystem.spawn_work`/`task_owner.track` 登记；关闭顺序为 `stop_accepting()` → `cancel_background_work()` → `stop_server()`。uvicorn 由 `_GatewayUvicornServer` 子类管理：禁用自身信号安装，startup 成功后置 `GatewayReadyTracker`；启动等待 ready、serve 提前结束、`GATEWAY_START_TIMEOUT_SECONDS` 三者竞速。启动前端口占用经 `check_port_available` 探测并抛 `GatewayPortBusyError`（按退出 0 的普通业务拒绝），bind 竞态失败属启动失败。

### MultiAgentWorker 独立工具执行

`MultiAgentWorker` 内部创建独立的 `StreamConsumer` 和 `ToolExecutor` 实例，复用 `ParentAgentLoop` 的统一工具执行逻辑，但拥有独立的 stream_id 生成和 token 统计。

### 工具结果后处理统一

`entry/tool_post_dispatch.py` 提供 `PreparedToolResult`，`SubAgentLoop` 与主会话统一使用 `prepare_tool_result → store_tool_result → emit`；普通子Agent先提交内存History，停止时严格保存，TaskAgent不新增持久化。

### 调用级进化意图（RV4）

进化不再解析工具结果文本，也不由 `finalize_evolution` 直接修改运行器：EvolveCode 验证通过只调用 `ToolContext.request_evolution()` 登记本次调用的非持久化标记；`ToolExecutor` 在构造 `PreparedToolResult` 时消费该标记为 `evolution_requested`；所属 Loop 的 `store_tool_result` 在真实消息严格保存成功后才调用 `RuntimeSystem.request_shutdown(EVOLUTION)`（D6），保存失败或中断占位不产生进化成功。请求之后 Runtime 进入 STOPPING，后续 tool_calls 经接收边界拒绝并补现有中断占位。`main.request_evolution`/`trigger_evolution_shutdown` 与 Gateway 文本回调触发路径已删除；进程退出码由 `App.run` 按关闭结果与 `RuntimeSystem.exit_code` 映射。

### 会话级消息队列（SP-4/SP-5）

`entry/session_message_queue.py::SessionMessageQueue` 由 `ParentAgentLoop` / `MultiAgentLoop`（及继承的 `ColloquyLoop`）持有。生产侧仍经 `call_soon_threadsafe` 落回事件循环；消费侧改为严格逐条 FIFO，每条前端消息保存自己的 `llm_profile_name` 并在执行前重新解析。当前工具轮期间到达的用户消息不再由 `drain_injected` 移出，而是在当前轮结束后依次执行。gateway 在 loop 消亡时调 `stop()`；`replace_loop` 场景用 `mark_stopped()` 标记停止而不 cancel。

### LLM Profile 根对象与名称边界

`Application` 持有唯一 `LLMProfileStore`、共享进程锁和 `SessionMetadataService`。`llm_profiles.es` 仅支持 v2 `LLMProfileData` 根对象，三个多模态分工字段、审批 Profile、全局元数据 Profile以及全局图片/音频/视频回退 Profile直接保存根列表中的 `LLMProfile` 实例引用；不存在 UID 或 v1 迁移。Gateway 只接收扁平名称 DTO 和单 Profile CRUD，三路全局回退通过独立 `/api/modality/profiles` 协议管理。主会话活动配置以名称指针持久化，每条前端消息只传 `llm_profile_name`；`IMainSessionLoop.set_profile()` 由 Parent/Multi 实现。`/regenerate` 请求明确接收 `llm_profile_name` 并在生成前更新活动 Profile；`/resume` 仅从当前历史恢复工具链，不接收、不更新 Profile，使用 `ParentAgentLoop` 当前已持有的活动 Profile。

### 模型配置分页与会话待用选择

新增只读 HTTP DTO `SessionLlmProfileState`（`entity/puretype/llm.py`，纯字段 BaseModel），通过 `GET /api/sessions/{id}/llm-profile` 返回会话持久化名称及既有全局最近使用回退、名称可用性。Gateway 在 Application 已有 `profile_lock` 内读取无状态 `SessionStore`；不创建 Loop、不新增生命周期对象、不写名称指针。响应不是正在执行的客户端快照。

前端 `useLlmProfiles(sessionId)` 组合 `useSessionLlmSelection`，将浏览器待用名称按主会话隔离。显式本地选择优先，无本地覆盖时读取服务端；每条主会话消息/重新生成仍独立捕获名称，resume不提交本地选择。模型抽屉仅管理定义和全局引用，唯一会话选择入口为顶部栏的独立浮层菜单。`useLlmProfileEditor` 独立管理内存草稿，切分页不重建草稿；没有新增 Agent Loop 字段或 protected 访问。

### Reasoning effort passthrough（2026-10-24）

LLM Profile 的 `reasoning_effort` 是不区分客户端和协议的原始字符串参数。前端提供 `none`、`minimal`、`low`、`medium`、`high`、`xhigh`、`max` 七个常见值，其中 `none` 表示“不启用”；OpenAI-compatible、Anthropic-compatible 与 KSCC 客户端均无条件发送该字段，Provider 或协议负责校验。旧 Profile 的空字符串在客户端构造时归一为 `none`。拒绝不会在客户端能力层静默过滤：现有 LLM 错误日志与主会话系统状态消息链路负责记录和前端展示。模型配置 UI 不维护按客户端区分的选项列表。

### 全局元数据 Profile 与延续摘要保障

`SessionMetadataService`是标题、标签和摘要生成的唯一业务入口。它优先使用 `LLMProfileData.metadata_profile`；仅在全局引用为空时通过 `SessionStore.read_active_profile_name(session_id)`按目标会话回退，并对选定 Profile执行浅拷贝形成单次调用快照。明确配置但无效或调用失败时禁止静默回退。手动终结中的摘要和标签为 best-effort，失败通过 `SessionTerminationResult.metadata_warnings`返回但仍归档；分支、合并与自动超限旋转必须先取得摘要。自动旋转在摘要或延续初始化失败时保持旧会话 active、保留触发消息并追加对 LLM 不可见的系统状态，成功初始化延续 History后才归档旧会话。

### 多模态能力探测内化

原探针工具已内化为 `system/modality_capability.py` 的系统自动行为：需要给活跃模型传递多模态块时先查 easysave 缓存（`modality_capability_cache.es`，按 model+base_url 联合索引、六项能力齐全才命中），未探测则伪装 Read 工具调用按 模态 × 消息路径（tool/user）六路并发探测；HTTP 400 类错误经模块级 `_is_modality_rejection` 统一判定，只识别客户端归一化的 abstract 层 `LLMAPIStatusError(400)`（openai/anthropic 协议非流式路径由客户端转换抛出、流式回退路径经 `StreamChunk.error_code` 重建），system 层不依赖具体 SDK 异常族；及客户端明确的 `UnsupportedModalityError` 判为对应模态不支持，网络/认证/超时等非模态错误上抛不写缓存。`build_modality_prompt_block()` 每轮生成 system prompt 注入块；活跃模型不支持某模态时经 `resolve_modality_reference_profile()` 按活动引用优先、全局对应媒体回退引用次之解析，再由 `forward_modality_to_ref_profile()` 单跳转发。全局三路引用保存为 `LLMProfileData` 根列表中的实例引用，Profile 被引用时受删除保护；显式活动引用失败不切换全局回退，非预期异常不被吞没。多模态预检调用（`ParentAgentLoop._run_tool_loop` 与 `MultiAgentWorker`）纳入模型错误转换边界：无法转发（`ModalityForwardUnavailableError`）时终止本轮并把配置指引持久化展示给前端，provider 错误降级为用户可见错误，不穿透炸轮次。

### 多模态探针 400 误判修复与无法转发的前端可见拒绝

2026-10-10 事故：glm-5.3（Anthropic 协议）图片探测收到 HTTP 400「Model only supports text input」，异常经客户端流式回退路径降级为裸 `RuntimeError`（状态码语义丢失），探针 except 链只识别 openai 族 400 而误判为致命错误上抛，从无保护的预检调用点穿透炸掉轮次并在 shutdown 时层层重抛（`Application shutdown failed`）。修复分四层：

1. `StreamChunk` 新增 `error_code: int | None`（`entity/puretype/llm.py`），客户端流式 400 在 error chunk 附带 HTTP 状态码；
2. `abstract/llm/client.py` 新增 `LLMAPIStatusError(RuntimeError)`（携带 `status_code`，继承 RuntimeError 保证既有 `except RuntimeError` 捕获点行为不变），作为客户端 API 状态错误的统一 abstract 层表达：客户端 API 状态错误须转换为统一的 `LLMAPIStatusError`（`raise ... from` 保留异常链）；流式错误块通过 `error_code` 保留 HTTP 状态码，回退收集路径据此重建同一类型，其余错误块维持原错误语义；
3. `system/modality_capability.py` 新增模块级 `_is_modality_rejection`，只识别 abstract 层 `LLMAPIStatusError(400)` 单一来源，system 核心不 import 任何具体 SDK（消除原探针对 openai 族异常的内联依赖与「openai 协议 = openai 库」假设，原 TODO 完成）；两个探针函数与 `_forward_modality_to_ref_profile` 的 400 判断全部收敛到该 helper；
4. `entry/agent_support/multimodal.py` 新增 `ModalityForwardUnavailableError(ValueError)`（无引用 Profile 时抛出，含配置指引文本）；`ParentAgentLoop._run_tool_loop`（`stream_id` 提前生成）与 `MultiAgentWorker` 的预检调用纳入与模型错误路径同构的边界转换——无法转发终止本轮并把指引持久化展示给前端，provider 错误降级为用户可见错误，生命周期异常照常放行。

修复合并了探针日志笔误（tool 路径 400 日志补 `single_probe(tool)` 后缀）。

### Agentspace 编辑器业务服务与回复轮次文件锁

`Application` 新增唯一 `AgentspaceService`。该服务把原先位于 Gateway 的全局布尔锁和直接文件操作替换为版本化 CRUD、`AgentspaceLockRegistry`、`AgentspaceOperationGate`、事务垃圾桶、`watchdog` watcher 与 `AgentspaceEventHub`。Gateway负责 typed HTTP及两种传输适配：独立 Agentspace 编辑器使用 SSE；聊天页会话视觉复用各自已有会话 WebSocket的 typed `agentspace_event`，每条连接订阅一次并在断线时注销，事件积压折叠为 `resync`。

`ToolContext` 携带必填 `round_id`。主Agent、参与Agent、子Agent与临时Agent在各自完整回复开始时创建 round，并在 History/事件/metrics 收尾后的 `finally` 幂等释放。内置文件、Shell 与 Python 工具只登记明确 `ws:` 路径；`Delete` 的永久删除和审批语义不变。用户从 Agentspace 编辑器删除时独立进入 `ws:.trash/`。

### MCP schema 规范化

`abstract/mcp/schema.py::normalize_mcp_input_schema()` 是 MCP 工具定义进入 LLM provider 前的独立兼容层。`abstract/mcp/client.py` 的工具发现和 sampling 路径共用该规范化入口，按 JSON Schema 结构位置递归处理映射、数组、组合分支、定义和 `additionalProperties`，避免业务参数名 `properties` 被误判为 schema 结构。异常值通过路径化诊断降级为 provider 可接受的形式；该过程只复制和调整 LLM-facing schema，不修改 MCP `tools/call` 的原始参数，也不新增 Agent Loop 字段或 protected 字段。

### LLM Profile 转发引用限制移除

`LLMProfileStore._validate_root()` 移除了自引用检查（`reference is profile`）与循环引用 DFS 检测（`visiting`/`visited` 集合）。Profile 间多模态分工字段（`vision_image_profile`/`audio_profile`/`vision_video_profile`）现允许自引用和循环引用。转发运行时 `forward_modality_to_ref_profile()` 为单跳机制，不递归触发转发，循环/自引用不会产生无限递归。保留的校验：引用必须为 `LLMProfile` 类型且在根列表内。前端 `LlmProfileDrawer.tsx` 同步移除三个多模态分工下拉框对当前编辑项的过滤。

### 子进程执行层抽取为 SubprocessRunner

`Sandbox` 原有的子进程执行逻辑（`run()`、`kill_active()`、`_kill_proc_tree()`、`_active_procs`/`_procs_lock` 登记表）迁移至 `system/subprocess_utils.py::SubprocessRunner`。`Application` 持有其全局单例（`_subprocess_runner`），在 `init()` 中创建并注入 `Sandbox(ctx, runner)`。`Sandbox` 保留命名空间校验与 cwd 解析层，`run()`/`kill_active()` 变为薄委托，并提供 `async run_async()` 与 `async run_async_line_processor()` 委托。`SubprocessRunner` 提供同步 `run()`、真异步 `run_async()`（`asyncio.create_subprocess_exec` + `wait_for(communicate())`）及逐行消费 `run_async_line_processor()`；后者供 `SearchFiles`/`Grep` 在达到结果上限时终止进程树并限制 stderr 缓冲。取消语义为自清理（杀树+限量 wait+re-raise）+ `kill_active` 兜底双保险。异步入口超时抛 `subprocess.TimeoutExpired`，取消 re-raise `CancelledError`（保 `ToolInterrupted("dispatch")` 语义）。`Sandbox.__init__` 的 `runner` 参数仍为可选（默认 `None`），委托方法可惰性获取 `Application.current().subprocess_runner`；业务运行时的临时 `Sandbox(...)` 构造已在全局动态空间改造中收敛到 `Application.sandbox`，保证动态注册表只有一个内存真相源。

根因：`RunCommand`/`RunPython`/`InstallPackage` 三工具注册 `is_async=True` 但内部调用同步阻塞子进程 API（`proc.communicate()`），被直接 await 在事件循环上冻结整个 loop——agent 用 run 系列工具执行 curl 打自己的动态端点时形成自死锁（uvicorn 无法处理请求直至 `tool_timeout`）。真异步化后子进程等待为协程挂起，事件循环保持响应。

### `soul_file` 移入 LLMProfile 与 `yolo` 升级为三态审批模式

两项全局配置从 `config.py`/CLI/`RuntimeContext` 移除：

1. **`soul_file`** 从 `RuntimeContext.soul_file` 迁移到 `LLMProfile.soul_file` 字段（每 Profile 独立，通过 `llm_profiles.es` 持久化）。`LLMProfile` 中已有字段定义但未接线，本次完成 DTO（`LLMProfilePayload.soul_file`）、Store（`_PROFILE_FIELDS`、`to_payload`、`create_profile`、`_assign_payload`、验证）和 Prompt 构建（`system/prompt.py::build_system_prompt()` 从 `profile.soul_file` 读取）的完整接线。`run.py` 初始 SOUL 文件复制改用硬编码 `"SOUL.md"`。

2. **`yolo`** 从 `RuntimeContext.yolo` 全局配置升级为会话级三态审批模式之一。新增 `ApprovalMode(str, Enum)` 枚举（MANUAL/HANDSFREE/YOLO）定义在 `entity/puretype/approval.py`。`component/approval/handsfree.py` 的 `_handsfree_sessions: dict[str, bool]` 升级为 `_approval_modes: dict[str, ApprovalMode]`，新增 `set_approval_mode()`/`get_approval_mode()`/`disable_all_non_manual_modes()`，保留旧函数（`set_handsfree_mode`/`is_handsfree_mode`/`disable_all_handsfree_modes`）作为兼容包装。`component/approval/policy.py::needs_approval()` 参数从 `handsfree: bool` 改为 `approval_mode: ApprovalMode`。`executor.py`、`subagent/loop.py` 的 YOLO 检查从 `get_runtime_context().yolo` 改为 `get_approval_mode(sid) == ApprovalMode.YOLO`。WS 协议中 `Message` 新增 `approval_mode` 字段（`handsfree_mode` 保留向后兼容）。前端 `useSessionStore` 新增 `approvalMode` 状态，`Header.tsx` 升级为三态审批模式选择器。

### 审批模式按主会话持久化

会话级三态审批模式从 `component/approval/handsfree.py` 的模块级字典迁移到 Application持有的唯一 `ApprovalModeStore`。Store 以业务 `RLock` 保护缓存与“先更新内存、后尽力保存”的顺序，按主会话惰性加载 `approval_mode.es` 的 easysave `v1` key；`SessionApprovalModeState` 直接交给 `save()`，通过 `entity/typeref.py` 中的 `v1::SessionApprovalModeState` stable type token重建，禁止 `.model_dump()` 降级。easysave负责路径锁、前置 `.bak`、同目录临时文件、`fsync`与原子替换；写入失败只记录日志且不回滚内存。旧会话缺文件以及损坏、缺 key或类型错误均回退手动模式。

普通新会话、单源分支、多父合并和首次创建的“随意聊聊”都经 Gateway `SessionManager` 统一初始化为手动模式；上下文超限产生的自动延续在新会话创建后、来源归档前，由 `ApprovalModeStore.inherit_session()` 继承来源主会话的当前模式。归档保留状态，永久删除会话目录后清理 Store缓存。审批 Profile清空、删除或配置失效不再调用模式批量重置，也不通过 Profile广播携带 `handsfree_mode=false`；已恢复的脱手模式保持不变，实际审批后端不可用时继续按既有失败路径拒绝。

### Agent 运行工具被 Shell会话取代

- `ShellManager` 使用 pywinpty 高层 `PtyProcess` 的 socket reader；通过受保护的 `PYWINPTY_BACKEND=0` 环境切换强制 ConPTY，停止时使用 `close(force=True)`，不直接依赖低层 PTY 读取/关闭 API。
- powershell/pwsh 使用 `-NoProfile`，并在启动阶段优先移除 PSReadLine、失败时回退为关闭预测；第一阶段不提供 PowerShell 行编辑能力。单行输入使用单独 CR；未换行提示符通过原始输出活动版本触发静默提交，规范化字符 offset 只在实际提交时增长。

### 全局动态沙盒空间

动态沙盒空间从会话和 LLM Profile 生命周期中独立，使用 workspace 根下的 `dynamic_sandbox_spaces.es` v1 根对象持久化，由 Application 持有的唯一 Sandbox 加载和修改。仅 fast 模式启用，但所有 Agent 共享解析能力；普通模式和多Agent模式主Agent通过按需加载的 `sandbox` 工具集执行 critical 增删，随意聊聊会话有意不能管理。Sandbox 统一提供动态前缀识别、目录可用性、工具层读写权限和 Prompt 快照；运行时临时 Sandbox 构造已收敛到 Application 单例。

### 主会话中断生命周期收敛

主会话的活动任务从长期 `SessionMessageQueue` consumer 收敛为已经取得 `_process_lock` 的单次回复 task。队列 consumer 为每批消息创建 child 并持续承载 FIFO；用户中断只设置该轮取消事件并等待/取消活动回复，不销毁 consumer。普通模式、多Agent模式及恢复/重新生成入口均在外层轮次开始时初始化控制事件，并在同轮 finally 清除后再注销 task。

`StreamConsumer` 通过共享取消事件自行终止当前 `__anext__()`，并作为异步迭代器唯一关闭者；外部不再并发 `aclose()`。工具 handler task 的取消使用有限清理窗口，超时 task 由 `ToolExecutor._cancel_cleanup_tasks` 强引用并观察。前端对 `history_sync.processing` 的 true/false 都按服务端权威值覆盖本地状态。

### 轮次后 HISTORY_SYNC 的 agents 口径修正

`MessageRouter._send_history_sync` 的 `agents` 字段从"轮次所属 Loop"改为"会话当前注册 Loop"（`_get_loop(self.sid)`）计算，与 `server.py` 握手处 HISTORY_SYNC 口径一致。原实现下 `ExitMultiAgent` 在旧 MultiAgentLoop 轮次内调用 `replace_loop`（推送 `{"agents": []}` 并注册 ParentAgentLoop）后，退役 loop 最后一轮收尾仍会执行轮次后回调：按退役 MultiAgentLoop 的 `_agent_names` 计算 agents 并随 HISTORY_SYNC 推送，把清空通知覆盖回过期多Agent列表，前端主徽章停留在多Agent配色。新 ParentAgentLoop 各轮 HISTORY_SYNC 中 `agents=None` 被 `exclude_none` 省略，前端 `setAgents` 两个分支均不触发，过期状态不会自愈。`agents` 属于会话级模式状态而非轮次级数据，因此取当前注册 Loop；token 统计等轮次级字段仍按轮次所属 Loop。

### 主会话永久删除与连接失效收敛

永久删除由 Gateway 分层执行：`SessionManager` 的删除中集合先封闭新连接与 Loop重建竞态，`FrontendSink.close_session()`从连接映射移除会话并以 4004关闭已建立连接，`delete_session_runtime()`再中断活动回复、停止长期消息队列、清除客户端信息并注销 Cron，最后由 `gateway.chat.SessionManager.remove()`统一删除索引与会话目录。握手前无法可靠向浏览器传递私有关闭码，因此前端通过 `/api/sessions/{id}/status` 的删除感知 `exists`字段二次确认；显式恢复已经删除或删除中的 ID不再创建随机新会话。

### 临时Agent继承活动 LLM Profile与工具权限收敛

`RunTaskAgent` 通过公开 `ToolContext.llm_profile` 取得调用发生时父主会话的活动 Profile，并由 `LLMProfileStore.snapshot_profile()` 在共享锁内验证根对象身份后创建非持久化深快照。快照完整保留客户端、采样、多模态分工等配置；临时Agent不再从 `SubRuntimeContext` 空默认值构造 `custom_llm_client.`，也不再暴露单次 temperature参数。普通角色子Agent不再使用注册配置，而是通过 `subagent/profile.py::CharacterProfileResolver` 动态读取角色档案；`AgentConfig` 仅作为 `AgentProfile` 的运行时适配对象。`TaskAgent` 仍只使用活动 LLM Profile 的非持久化快照。

`TaskAgentLoop` 不新增字段。它复用 `SubAgentLoop._allowed_tool_names` 与会话级已加载工具集，并在模型定义生成和执行期统一要求“已加载工具集 ∩ `TASKAGENT` 可用范围 ∩ `safe` 危险等级”。允许工具直接执行，越权调用直接返回失败工具结果，不进入父Agent或审批模型流程。`LoadToolset` 只扩展已加载集合，不扩大权限交集。

### 主聊天实时行到正典 History 行交接

实时行到正典 History 行的交接继续以明确 `live_id → history_row_id` 关联为准；滚动位置不参与消息身份或交接判断。工具调用请求和结果通过同一工具卡片关联，滚动控制器只负责视口物理位置，不改变正典交接语义。

`entry/stream_history_link.py` 统一发送 `stream_id/history_index` 与 `live_history_links`。`ParentAgentLoop`（含继承的 `ColloquyLoop`）和 `MultiAgentWorker`只使用实际 `History.add_message()`返回索引构造关联；`MultiAgentLoop._cascade()`继续负责最终 assistant 行。工具请求和匹配结果使用统一 `tool-card:<tool_call_id>` live ID，指向请求锚定的 `history:<index>:tool:<tool_index>` 工具调用卡片行；History 持久化顺序不变。`FrontendSink`必须透传 `tool_call_id`，持久化 system 状态携带 `index/is_system_status`。缺失、重复、孤立或非法倒序的 `tool_call_id` 不猜配：后端记录 warning，前端保留缺失结果卡片或独立降级行。子Agent与临时Agent的独立 History不映射到主会话。

前端 `chatRuntimeStore`持有通用实时行映射。user/assistant/tool/system 行只有在 skeleton 已存在目标行并完成正典交接后才从实时 footer移除；未映射、目标未出现或History请求失败的行保留并产生诊断。History数量减少表示结构代际替换，旧映射和旧实时尾部统一失效。

### 异步架构迁移：TaskOwner结果归属（RV11）

`SessionMetadataService`持有`TaskOwner`，通过`run_request`登记完整标题/标签/摘要操作，公开方法的请求方负责取得普通异常及取消。内部实现只调用内部方法，不重复登记同一操作。后台任务使用`create/track`，其意外失败由所属System报告；两者在创建时通过`TaskOwnership`确定，不依据是否有人偶然await动态分类。

`TaskOwner._records`持有`ManagedTaskRecord`，记录实际Task、请求等待方、预期取消、唯一清理task、固定取消截止、终局错误及交接状态；纯字段模型位于`entity/puretype/lifecycle.py`，不写入History或easysave。`pending`只列活任务，`is_idle`还包含未完成交接；请求异常已交还后不进入应用关闭失败集合。`LifecycleFailure`及异常组中的该类型始终上报，取消清理超时保留活任务及其依赖。

新增公共操作为`run_request/cancel/is_idle`，业务类不得跨类修改记录表。本节描述已实施公共契约，不表示运行验证已通过。

### 轮次导航条替换小地图（2026-10-12）

主聊天区逻辑小地图（Canvas 逻辑映射 + 视口高亮 + 拖拽跳转）与子会话卡片 Legacy 小地图（DOM 几何预览）整体退役，替换为「轮次导航条」（`RoundNavRail`，规范称谓见 DEV-glossary §11，旧称已入 §13 退役表）。每条目对应一条 Role 为 `user` 的展示行，杠+内容文本一体，杠按作者角色名 hue 散列着色（`utils/color.ts` 的 `hueFromString`，与头像一致），当前轮由 `ChatArea` 按 DOM 参考线判定（已渲染行中最后位于「视口顶 + `ROUND_NAV_JUMP_OFFSET_RATIO` 视口高度」以上的行所归属的条目）并放大+花纹凸显；点击跳转经 `useChatScrollController.jumpToRound(rowIndex)`（未加载先 `jumpToLogicalRow` 取页，再 `scrollToIndex` 定位到视口中部略偏上，近平滑远瞬时）。rail 常驻窄条、无折叠按钮，桌面 hover/focus 展开居中浮层，条目过多时虚拟滚动、过少时垂直居中。`ChatFollowMode` 移除 `minimap_dragging`，`ScrollEvent` 移除 `MINIMAP_START/MINIMAP_END`，`ChatVirtualListHandle` 的三方法（beginMinimapDrag/previewMinimapScrollTop/commitMinimapDrag）由 `jumpToRound` 取代；`minimapGeometry.ts` 删除，幸存的 `normalizeScrollMetrics`/`measuredHistoryRowHeights` 迁入 `scrollGeometry.ts`。骨架投影 `SessionHistorySkeletonRow` 新增 `content_excerpt`（仅 user 普通消息行填充，截断长度 `HISTORY_SKELETON_USER_EXCERPT_CHARS`），供轮次导航条展示未加载页的条目文本。无新增 Loop protected 字段或跨类访问。

### TaskOwner 预期失败标记与聊天 WS Agentspace 超时驱逐（2026-10-13）

`ManagedTaskRecord` 新增 `expected_failure` 字段，`TaskOwner.mark_expected_failure(task)` 在任务结算前标记例常预期失败；`_settle` 对已标记的 BACKGROUND 终局异常不再上报所属 System（`LifecycleFailure` 及含它的异常组仍始终上报，不豁免）。首个消费者为聊天 WebSocket 的 Agentspace 事件转发：`forward_agentspace_events` 单事件发送超 `AGENTSPACE_WS_SEND_TIMEOUT_SECONDS` 秒抛 `AgentspaceSendTimeout`（TimeoutError 子类哨兵），`_close_on_agentspace_failure` 先标记预期失败再以 1011 断连驱逐慢消费者连接，折叠日志按 `AGENTSPACE_WS_COALESCE_LOG_WINDOW_SECONDS` 时间窗限流携带窗口累计 dropped（日志级别维持 28bab6b 已定的 debug）。慢消费者超时定性为连接级例常事件而非进程级失败，不再触发应用失败关闭；done_callback 的注册顺序（标记回调先于 track 的结算回调）是该机制的正确性前提。

### 主会话媒体实例发送控制（2026-10-13）

新增继承关系：`MessageBlock → MediaBlock → ImageBlock / AudioBlock / VideoBlock`；`TextBlock`仍直接继承MessageBlock。媒体类的模块路径/type token和as_object输出不变。MediaBlock新增 `media_id: str`、`send_multimodal: bool`、`source_path: str | None`、`source_tool_call_id: str | None`、`forward_result_verified: bool`，原forward_result_content仍归MessageBlock。它们与原媒体同属History对象图，直接由easysave存储，不新增全局媒体System或状态镜像。

| 归属 | 新接口/模型 | 外部访问与责任 |
|---|---|---|
| BaseAgentLoop | `_persist_history_value(session_id, history)` | 类内严格保存候选，沿原HistoryPersistenceError/Runtime失败责任 |
| BaseAgentLoop | `ensure_media_identity`、`get_session_media`、`get_session_media_block` | Gateway和请求准备经公开接口读取；补缺身份先保存，不按历史索引持久控制 |
| BaseAgentLoop | `set_session_media_enabled` | Gateway解析StrictBool后同步调用，候选先保存再更新原实例，处理中不等process锁 |
| BaseAgentLoop | `commit_media_description` | 请求准备提交成功描述，校验旧sid/History/ID，first-success-wins，只改缓存不覆盖开关 |
| entry/history_media.py | HistoryMediaOccurrence与纯函数 | 通过History公开迭代/set_message组织身份、定位、投影和候选，不做I/O或Application查询 |
| entry/agent_support/multimodal.py | PreparedMultimodalRequest.capture | 非持久业务模型，消息/媒体浅副本固定开关；最后用户指针关联副本而非原对象 |
| ModalityCapabilitySystem | `describe_media_block` | TaskOwner持有单跳描述请求；通过ToolContext.app公开get_system取得LLMProfileStore，在共享锁内解析并快照引用 |
| entity/puretype/session_media.py | 四个REST纯模型 | Gateway保留BaseModel返回，前端完整解码轻量协议；无媒体载荷 |

ParentAgentLoop每轮消费独立request.messages，不覆盖原messages。MultiAgentWorker保留原full_messages，使同worker重新开启可恢复媒体；它继续传None，不扩展当前动态后缀行为。临时/普通子Agent独立History不进入新准备路径。工具结果来源由tool_post_dispatch传入转换函数，客户端输入不能覆盖内部身份/开关。

已实施字段/API与请求路径；没有新增protected状态字段、跨类私有字段写入或新的System拓扑。未运行验证，必要写盘失败可能沿现有生命周期终止应用。

### 媒体输入Tab中文相册展示修订（2026-10-14）

按用户反馈，旧MediaInputCard移除；前端新增 `MediaGalleryTile`（预览/名称/状态角标）与 `MediaDetailsWindow`（现有ModalWindow+portal、大预览/信息/发送开关），共用 `MediaPreview`。MediaInputTab只持有selectedMediaId和焦点锚点，详情数据始终从权威页按ID查，不保存独立过期副本；切会话/页/Tab或实例删除关闭，关闭后只对当前有效视图恢复焦点。thumbnail无交互媒体controls或开关，detail才启用播放器；组件清理停止音视频并恢复StrictMode effect重放后的src。

`zh-CN.json`为正式非代码文案资源，`labels.ts`用Vite raw机制显式校验后导出中文UI文本，源码标识与错误类型保持英文；服务端/协议错误作为中文错误详情区技术数据保留。常量/展示props在原frontend功能包内，无新增全局System、存储或模型接口；后端独立实例/转发/候选写盘契约完全不变。未运行验证。

### History辅助读取复用正式类型（2026-10-14）

开发助手AI专用 `dev_helpers/read_history.py` 复用 `entity.messages.History` / `MediaBlock` / 三种媒体子类、`entity.typeref.make_config()`、`History_Version` 和只读 `third/easysave.raw_load()`，不再维护独立对象图解码器或模型字段表。它只访问History的公开 `messages` / `last_user_message`、消息Role、媒体字段及BaseModel公开迭代接口；不调用配对清理、任何写盘方法或Application，不新增运行时System/protected字段，也不修改还原后的模型。媒体占位只存在于输出字典，未识别媒体类型快速失败。导入origin库是AGENTS.md登记的开发辅助例外，不授权直接启动origin仓库应用；easysave动态类型加载只用于受信任的本地项目历史。

### 右侧 Tab 悬停预览与会话资源 Scope 快照（2026-10-14）

新增只读前端能力，不改变 Agent Loop 继承关系、protected 字段归属或任何后端 System：

- `entity/puretype/extools.py::CronTaskInfo` 增加只读响应字段 `is_wait`/`wait_message`（`component/cron_router.py::_build_task_info` 显式映射 `_CronTask`），前端 `types.ts::CronTask` 增加对应可选字段；不改调度/持久化/审批/Timer/执行。
- `entity/puretype/session_media.py::SessionMediaListResponse` 增加六个全 History 聚合字段，由 `entry/history_media.py::project_history_media` 在同次遍历计算；分页与内容端点/开关语义不变。前端 `UseSessionMediaState` 增加独立 `aggregate`（翻页保留、切会话/404 清空）。
- 前端会话资源三源（Shell/Cron/动态端点）改由 `hooks/useSessionStore.ts` 的 `SessionResourceScope`（sessionId+generation）快照承载，`hooks/useSessionResourceSnapshot.ts` 提供唯一 data + 在途读与 Token 校验，`hooks/useWebSocket.ts` 原轮询经 Token/Scope 提交；旧数组 API 由同一快照派生，不再是第二份 state。
- 共享数据：`features/tabs/TabDataContext.tsx` 唯一 Provider 持有 characters/sandbox/media/variables 四个 hook 各一份，正式 Tab 与只读预览共享。悬停预览（`useTabPreview`/`tabPreviewSelectors`/`TabHoverPreview`/`useAnchoredHoverPreview`/`tabPreviewLabels.json`/`constants/tabPreview.ts`）只消费已加载快照，不发请求、不刷新、不切换 activeTab。
- 无 Loop protected 字段新增，无 Application 单例或持久化迁移；中文文案为正式 JSON 数据资源，源码标识保持英文。

### 会话网页首次激活加载（2026-10-14）

会话网页的入口探测与正文加载分离：`features/tabs/useTabSystem.ts` 仍持有唯一 `useSessionSite`，提前 HEAD 探测并复用原 WebSocket Agentspace 事件/HEAD 版本轮询；`SiteTab` 只有首次激活且入口 ready、URL 可用时才创建 iframe 与工具栏，未点击时不加载网页正文或运行脚本。局部 `hasBeenActivated` 在同会话切 Tab 后保留，原部署热刷新与按钮行为保持；首次激活后隐藏 Tab 也可热刷新，入口删除后同会话重部署可自动重建。

`useTabSystem` 的局部 `activeTabState` 携带 sessionId，render 同步将归属不匹配的旧活跃状态派生为 chat，再由 effect 提交当前会话聊天状态，避免旧 site 激活值在新会话首次 render 触发加载。注册表仅给 `SiteTab` 增加 sessionId React key，切会话重建其激活/全屏状态与 ref，返回原会话也重新等待点击；其他 Tab 外层、共享 Provider 与模型/动态沙盒草稿不重建，主界面区域仍使用 grid/visibility。

本次无后端类、Agent Loop protected 字段、跨类私有访问、System 拓扑、网络协议或持久化格式变化，无新增依赖。已按任务文件 v2 清单实施源码，尚未运行构建、类型检查或应用验收。

### 重新生成的前端局部历史截断（2026-10-15）

新增接口均属于既有前端状态/请求链路，不改变后端 Agent Loop 类关系或生命周期所有权：

| 归属 | 新增/调整接口 | 责任 |
|---|---|---|
| `features/chat/types.ts` | `RegenerateTrimPayload` | 既有 SYSTEM JSON 截断载荷的前端静态类型，无持久化或新 wire 字段 |
| `features/chat/regenerateTrim.ts` | `isRegenerateTrimPayload(value)` | 纯守卫，严格确认索引数量关系与 suffix 类型，无 I/O、状态或运行时查询 |
| `ChatRuntimeController` | `applyRegenerateTrim(sessionId, trim)` | 会话先检、取消旧历史请求、同步委托 Store；缺目标 user 骨架时按新代际补取 |
| `ChatRuntimeState` | `trimHistoryForRegeneration(trim)` | 单次状态提交截断骨架/正文/实时尾部及关联，保留前缀、草稿和当前活动；返回新 generation |
| `ChatRuntimeState` | `cancelOptimisticMainSessionActivity(activityId)` | 只清理精确匹配、仍 provisional 且语义为空的本地活动，不清已被实际流或轮询收编的状态 |
| `ChatRuntimeState` | `replaceSkeleton(rows, historyCount)` | 不再隐式清空同代际新到的实时映射及待结束流，历史结构边界负责旧流失效 |
| `useWebSocket` | 截断通知路由与重新生成请求归属 ref | 严格会话双检、帧缓冲取消、同步删除；本地请求序号/socket/目标索引关联 HTTP 终态，截断确认后请求失败不清服务端活动 |

工具请求按 skeleton 行和 `tool_call_id` 定位，结果用 `toolCard.result.historyIndex` 校验范围；实时结果无索引只可引用同请求的正典结果证据，无法证明时使正文与 loaded 标记失效而非保留旧工具附件。generation 复用既有 History 请求、活动轮询和滚动取消边界，无第二份 History 或活动真相源。

本次未新增 Application/AsyncSystem、Agent Loop protected 字段、跨类私有访问、后端接口、依赖或存储版本；通用自动重连策略不变，漏通知且数量未下降的恢复问题明确延期。源码已按 PLAN v2.1 实施并定向静态审阅，未运行类型检查、构建或应用，用户验收仍待完成。


### 异常定义包集中迁移（2026-10-30，当前约定）

异常类型按职责集中到 `entity/error/` 的 `abstract.py`、`entry.py`、`gateway.py`、`session_export.py`、`subagent.py`、`system.py`、`util.py`，公共类型由 `__init__.py` 显式导出，业务调用方统一使用 `from entity.error import X`。私有 `_SourceUnavailable` 由使用方从 `entity.error.session_export` 显式导入，不进入公共导出。标准库和第三方异常仍使用原来源，不在本包重复包装或定义。

所有异常保持原 Exception 家族，不适用 BaseModel/纯类型模型迁移；不改变构造参数、字段、异常链、抛出/捕获、异常组分类、取消、HTTP 映射与快速失败语义。`ToolInterrupted` 和 Agentspace 连接级控制信号虽属于内部流程，也遵循唯一定义位置。`SessionExportError` 只定义一次，全部公共导出子类都继承这个基类，保证 entry 捕获、system 服务和 Gateway 转换边界使用同一类型族。

`system/agentspace/errors.py` 已删除，纯转发 `system/lifecycle_errors.py` 已删除，不作为兼容入口。`system/lifecycle.py`、`system/cleanup_errors.py` 等继续承载原分类与聚合函数，异常类型本身来自统一包；util 的两种异常定义也移至 `entity/error/util.py`，不再按历史路径导入。本节覆盖前文业务模块分散定义和 util 同定义说明。

本次不新增 System、实例、Agent Loop protected 字段、跨类私有访问或装配依赖；异常不登记于 easysave/typeref，持久化模型与存储 key 未变。用户须停机完整部署本包及所有调用方并重启，注意合并复制及 fast仓库 force_init 的旧文件残留，保护本地进化内容后定向处理；开发助手AI不操作 workspace。仅完成源码迁移、文档同步与只读文本审阅，未运行测试、实际导入、构建、校验或应用。

### 对象工具与四阶段执行迁移（2026-10-15，权威）

> 本节按 `.tasks/2026-10-14_3_oop-tool-lifecycle.md` 的计划 v8 记录当前源码契约；本节与文末顺序均为追加，未改写本文件其余历史章节。前文继承关系图、字段归属表 `_toolsets` 行与 S10/S20 两节描述迁移前实现，已在该节顶部统一标注。

**运行时类与四阶段**

- `abstract/tools/tool.py` 的工具与执行对象不进入 easysave；其中 `ToolHandlerResult[S]` 为带校验的BaseModel，其他运行类按职责使用普通类：
  - `BaseTool`（ABC）：持有共同声明、`ensure_arguments()` 与抽象执行工厂；`TypedTool[S]` 关联具体状态及 before/handle/after 三阶段，handle返回 `ToolHandlerResult[S]`。
  - `BaseToolSet`：工具集对象，持有 `tools: tuple[BaseTool, ...]`、`description`、`usage_guide`、`loaded_by_default`、`check_fn`、`requires_env`；构造时校验每个工具的 `toolset` 与集合名一致；`preheat()` 在注册时对每个声明执行一次可用性检查，不启动浏览器/语言服务器等重量资源。
  - `ToolExecution`：公开共同调用材料与invoke接口；具体state仅由 `TypedToolExecution[S]` 持有，材料不进入共享对象或持久化存储。
  - `ToolHandlerResult[S](output=ToolOutput(...), state=...)`；`ToolPostprocessEffect.replacement_result` 也使用ToolOutput，其余调度效果保持。
- `entity/puretype/tool.py::ToolBatchDecision`（消息前纯类型）承载 `accepted`、`discarded`、`cutoff_tool_call_id`；由 `ToolRegistry.plan_tool_batch()` 生成，声明边界在审批与执行前确定。
- `entity/puretype/tool.py::ToolsetCatalogEntry`（消息前纯类型，frozen）承载系统提示词的一行工具集目录：`name`、`description`（未加载为简述、已加载为 `usage_guide`）、`loaded`、`tools`（当前 scope 下可见成员名）；由 `ToolRegistry.get_toolset_catalog()` 生成并经 `IToolRegistry` 声明为 `list[ToolsetCatalogEntry]`，调用方按属性读取而不再按下标取 dict。

**注册表与发现**

- `abstract/tools/registry.py::ToolRegistry`（依赖 RuntimeSystem 的 AsyncSystem）：`_tools: dict[str, BaseTool]` 直接保存对象，`_toolsets: dict[str, BaseToolSet]` 直接保存工具集对象，`_tool_names_by_toolset: dict[str, set[str]]` 是运行期成员唯一索引（不从声明 `tuple` 猜测 MCP 当前成员），`_preheated_toolsets` 保证每个声明对象只预热一次。
- 写入入口：`register_toolset(toolset: BaseToolSet, *, merge: bool = False)` 装载或合并声明（分布式声明传 `merge=True` 合并描述/usage_guide/check_fn/requires_env），`register_tool(tool: BaseTool, *, replace: bool = False)` 供 MCP 动态刷新传 `replace=True` 原子替换同名工具；跨工具集名称冲突快速失败。查询入口为 `get_tool`/`get_toolset`，不存在 `get_entry`/`get_toolset_entry` 或函数式 `register`。
- `abstract/tools/toolsets_meta.py`：固定 `BaseToolSet` 对象元数据（`BUILTIN_TOOLSETS`），经 `register_builtin_toolset_descriptions(registry)` 以 `register_toolset(toolset, merge=True)` 合并。
- `abstract/tools/discover.py::ToolDiscoverySystem`（依赖 Runtime、ToolRegistry、Sandbox、ShellManager、AgentspaceService、SessionMetadataService、ApprovalSystem、LSPManager、BrowserSystem、ModalityCapabilitySystem、CronRouter、SessionManager、SubAgentOrchestrator、DynamicEndpointSystem、MCPSystem）：AST 只识别顶层固定名称 `TOOLSET`（常量 `entity/constant/tools.py::TOOLSET_DECLARATION_NAME`），显式拒绝 `register_tools` 函数、`abstract.tools.ui_event_router` 导入、`registry` 全局导入与导入期 `register`/`register_tool`/`register_toolset` 调用；扫描顺序为内置五包→可选 custom_tools→MCP 管理模块→工具集元数据。

**阶段执行链与跨模块访问**

- `entry/tool_execution.py::accept_tool_batch(response, registry, sink, session_id, stream_id)` 在 assistant 消息提交前调用 `registry.plan_tool_batch()`，只保留接受前缀，被丢弃项经 `sink.emit_tool_calls_discarded(...)` 发送 `tool_calls_discarded`（携带 `session_id`/`stream_id`/`tool_call_ids`），返回只含 accepted 的 `LLMResponse` 副本。
- `ToolRegistry.async_dispatch(execution)` 只执行 before/handle，写回 `body_executed`/`body_completed_normally`/`result`/`state`；主体业务异常转为 error 且保持 `body_completed_normally=False`，after 不执行；生命周期异常传播。`ToolRegistry.async_postprocess(execution)` 在结果提交后托管 after，与 dispatch 复用同一 TaskOwner、ThreadPoolExecutor 与真实同步 Future。
- `entry/tool_post_dispatch.py`：`PreparedToolResult`（`BaseModel`）持有 `execution`、`message`、`update_result_payload()`、`mark_appended`/`mark_persisted`/`abort`/`emit(sink)`；`ToolPostprocessor.after_committed(prepared, sink)` 仅在 `execution` 非空且 `body_completed_normally=True` 时请求 `registry.async_postprocess(execution)`，校验已提交身份、要求 suppress 必须显式 discard、要求 replacement 仍在 History 中并保留耗时/输入预订元信息。主会话 `ToolExecutor` 与子会话 Loop 各持一个实例。
- `entry/tool_pairing.py` 是共享中断配对辅助，只导入 `entity.messages`、`entity.puretype.llm.ToolCallRequest` 与 `entity.puretype.Role`，不导入 `entry.tool_executor` 或 `entry.base_agent_loop`，提供 `interrupted_tool_result()` 与 `collect_unexecuted_tool_results()`，避免 BaseAgentLoop↔ToolExecutor 循环。`tool_executor.py` 的中断结果构造改为从该模块导入。
- Loop 写回：`store_tool_result()` 在 History add/save 成功后把返回索引写入 `execution.history_index`、把真实 `PreparedToolResult.message` 写入 `execution.result_message`；`stop_current_round=True` 的四类 Loop 使用 `ToolBatchDecision.accepted` 计算已执行 ID、写入未执行 accepted 调用的中断配对结果后保存并结束本轮；被 discarded 的 `tool_call_id` 永不补齐。

**MCP 对象化**

- `abstract/mcp/client.py`：`MCPToolSet(BaseToolSet)` 只声明 `mcp-{server}` 元数据、不持有连接；`MCPTool(BaseTool)` 把远端操作桥接进统一四阶段，`handle()` 调用无状态 `_make_tool_handler()` factory。参数剥离（`TOOL_INTERNAL_ARG_KEYS`）、schema 规范化、断路器、连接与原生资源仍由 `MCPCore` 持有。
- `_register_server_tools()` 用 `registry.register_tool(MCPTool(...), replace=True)` 注册远程工具与资源/提示词辅助工具，跨 toolset 名称冲突快速失败，`mcp-{server}` 与裸 server 名别名保留。刷新在同名同集锁内替换，只注销新集合中已消失的名称（含 utility），在途 `execution` 继续持有原实例。
- `component/mcp_tools.py::MCPRefreshTool`（`toolset="mcp"`、`is_async=True`、`safe`、`MAIN`）经 `execution.context.app.get_system(IMCPSystem).refresh()` 刷新；顶层 `TOOLSET = BaseToolSet(name="mcp", tools=(MCPRefreshTool(),))`。对外工具名 `MCPRefresh` 不变。

**System 拓扑**

- `system/application.py::_build_system_manifest()` 删除 `UIEventRouter` 后为 **20 个 System**：RuntimeSystem、SubprocessRunner、Sandbox、ShellManager、AgentspaceService、LLMProfileStore、SessionMetadataService、ApprovalSystem、FrontendSink、ToolRegistry、LSPManager、BrowserSystem、ModalityCapabilitySystem、CronRouter、SessionManager、SubAgentOrchestrator、DynamicEndpointSystem、MCPSystem、ToolDiscoverySystem、GatewaySystem；除该拆除外依赖与关闭顺序不变。`abstract/tools/ui_event_router.py`、`HandlerToolAdapter`、`finalize_tool_result`、`get_toolset_entry` 均已从源码移除。

**状态边界**

- 上述为源码实施与定向静态复核结果；本轮未运行测试、校验、类型检查、构建、导入或应用，未读取或修改 `workspace/`，Git 仅使用 `diff`/`log`。完整任务复核与用户验收仍待完成，不得据此宣称可启动或已通过运行验证。前端压缩后的 History 结构交接存在待批准的偏差（主流程已返回 PLAN 记录），不属于本节已定契约。

### 独立历史更新指令（2026-10-15，批准后的局部修订）

本次合并保留远程重新生成的局部截断与请求归属，同时保留本地历史更新完整重载。前节关于“重连恢复问题延期”的描述属于远程改动当时的边界；合并后由本节记录的onOpen首次同步完整重载处理，不删除或替换局部regenerate_trim路径。以上为静态合并结果，尚未运行验证。

前节“待批准”的历史状态由本节及任务文件19:42:55/19:52:42局部修订覆盖。`entity.puretype.ws.HistoryUpdatedEvent`是仅含固定`history_updated`与非空session_id的strict/frozen消息前纯类型，经puretype显式导出；`AgentSink.emit_history_updated(session_id)`由FrontendSink沿现有TaskOwner发送边界投递，ParentAgentSink不向父主会话投递子History变化。无新System、持久化字段或存储版本。

`ToolExecution`新增调用级`history_updated`及同步`mark_history_updated()`；两压缩工具必要保存成功后无await登记该事实。`ToolPostprocessEffect.system_message`保存原系统完成通知，不与assistant`completion_message`混用。ToolPostprocessor在正常返回后的结果回填保存之后、普通结果/新索引关联之前发送更新指令，再发系统完成通知；取消或后续失败也根据已提交事实尝试通知并传播原异常，通知失败并组保留。内部移除ID仅校验suppress，不再由Postprocessor发tool_calls_discarded；批次后缀仍由accept_tool_batch单独发。

前端Controller新增重载请求记录，Store新增historyReloadRequired、invalidateHistory及applyHistoryReload。旧请求/缓存/链接在指令边界失效，新快照原子安装不删除后到实时行/链接；草稿/排队输入/会话业务状态保留。initialize、history_sync和页/资源入口复用当前重载，失败重试不二次清新流；onOpen记录首次同步边界，使同session重连也完整加载历史。网络不承诺可靠通知，重连不恢复未提交流片段。本修订已实施源码，尚未运行校验、构建或用户验收。

### 会话 Tab 能力探测（2026-10-17）

`SessionTabCapabilities` 是 `entity/puretype/session.py` 中的非持久化纯响应模型，由 Gateway 返回媒体实例计数和变量 Tab 可见内容标志。`BaseAgentLoop.get_session_media_count()` 通过 `entry/history_media.py::count_history_media()` 只读遍历 History；Gateway 通过公开方法访问，不读取 protected 字段，不改变 `IMainSessionLoop` 或 Application/System 拓扑。`SessionVariableService.has_visible_content()` 是 `AgentspaceService` 持有的无缓存叶服务公开入口，复用变量扫描预算并按值文件、`.json.meta`、节点/顶层问题和 `scan_complete` 判定可见内容；Gateway 通过 `get_system(IAgentspaceService).session_variables` 在线程池调用。

前端 `useSessionTabCapabilities` 通过 `GET /api/sessions/{id}/tab-capabilities` 获取轻量状态，按 sessionId/generation 丢弃迟到响应，使用 History 低频信号和变量 Agentspace 事件去抖刷新。首次未知、会话切换和失败时禁用目标 Tab；同会话后台 refreshing 保留已确认快照，成功确认空内容后由 `useTabSystem` 触发现有 active-tab 回退。`fetchJsonWithTimeout` 的可选 `createHttpError` 只被新能力 API 使用，既有调用方未传该选项时保持原行为。无新增 protected 字段、持久化版本、System 或测试源。

### 会话文件修改记录（2026-10-17）

本节记录文件修改 Tab 的当前所有权；对象工具迁移章节删除UIEventRouter后的20个System仍为权威拓扑，早期章节的21个System仅属历史阶段，本次不改写那些历史段落。

| 归属 | 新字段/公开接口 | 生命周期与外部访问 |
|---|---|---|
| AgentspaceService | `_file_changes: SessionFileChangeStore`、只读 `file_changes` | virtual_awake只构造一个无后台任务的Store；工具与Gateway通过公开属性取得 |
| SessionFileChangeStore | `_cache`、`_locks`、`_registry_lock`、`_closed_sessions`；record_success/get_summary/get_page/block_session/unblock_session/forget_session | 每主会话RLock保护候选保存与缓存发布；删除封闭与缓存/锁不通过外部protected访问修改 |
| ToolExecution | `_cancel_requested: threading.Event`；mark_cancelled/cancel_requested | 单次非持久化取消事实；ToolRegistry取消出口登记，记录器只读公开属性，不改变真实Future所有权 |
| FileChangeRecorder | 固定工具调用的主会话、修改者与Store引用 | 只通过ToolContext.resource_session_id/session_id/character_name及公开Loop角色接口，迟到工作不重查旋转后的ID |
| Sandbox | copy/copy_folder/move返回ResolvedPath | 文件工具消费真实shutil返回目的，调用者可忽略新增返回值；权限和命名空间装配不变 |
| Gateway | 两条文件修改只读GET、受现有TaskOwner管理的删除REQUEST与删除scope | GET不创建Loop；删除先封闭再拆除，取消仍观察真实线程并按会话是否已删解封/保留封闭 |

六个纯模型位于 `entity/puretype/session_file_changes.py`，不依赖正式消息类；仅Data/Entry/Actor进入typeref稳定映射，独立 `file_changes.es` 保存BaseModel根，UTC时间为字符串。非持久化Operation不加入History。必要记录失败沿LifecycleFailure触发应用级失败关闭；GET错误不主动上报应用失败。不增加Loop字段、跨类protected访问、AsyncSystem、watcher或WebSocket类型。

前端新状态唯一持有者为 `useTabSystem` 内的 `useSessionFileChanges`，正式Tab与预览经同一渲染上下文读取；既有TabDataProvider四类Hook仍各自唯一。注册表十项，摘要串行轮询与分页分别维护请求代际，切会话同步隐藏旧快照。当前只完成源码和定向只读复核，尚无运行验收结论。

### 文件修改目录树状态修订（2026-10-18）

`SessionFileChangeEntry.display_state`是持久化当前生命周期状态：`created`、`modified`或`deleted`。Store保留deleted条目但摘要/分页只投影可见文件，父目录由前端纯函数合成。首次创建/复制目的/移动目的为created；created文件继续修改保持created；删除隐藏；删除后同路径再次创建/复制目的/移动目的为modified。Move源隐藏、目的按是否有历史决定颜色状态。最后操作仍单独由`last_operation`徽章显示，不能用它替代display_state。

一次激活的文件修改Tab在完整可见分页全部到达且revision一致后才替换目录树；目录节点只读可折叠，文件节点按display_state使用绿色/黄色/隐藏规则。目录目标不产生可见条目，操作总数仍包括隐藏删除；无可见文件时Tab禁用或显示空态。

### 会话离线导出基础纯类型（2026-10-15，尚未接入）

`entity/puretype/session_export.py` 新增消息前的导出请求/响应、预算、视觉状态和资源校验凭据；`entity/puretype_after/session_export.py::SessionExportHistorySource` 持有 `tuple[BaseMessage, ...]`，属于消息后纯类型，由后期包单独导出，不反向导入前期包。常量集中在 `entity/constant/session_export.py`，无运行时实例、方法、持久化或 typeref 变化。

当前已接入完整源码链路：`BaseAgentLoop` 的导出身份/epoch、公开只读guard和协作捕获入口；`entry/session_export.py` 的隔离复制及线程摘要/投影；`GatewaySystem` 新增 `_session_exports: SessionExportService | None` 和公开 `session_exports`，叶服务通过`IRuntimeSystem`、`ISessionManager`、`ISandbox`接口取得运行时依赖，并读取视觉解析器，不新增AsyncSystem或Application镜像。导出请求登记在Gateway的TaskOwner，HTTP断开取消等待方，实际线程结束后才释放容量；叶服务的有界线程池在Gateway退出时关闭。没有新History存储格式或恢复Loop副作用。

前端 `MessageRenderEnvironment` 为默认live提供原有行为、为offline提供表内资源/隔离HTML适配；`EmbeddedToolMessages` 的显示偏好由 `MessageItem` 经工具卡片显式传入，离线默认全显示，独立阅读器不导入聊天store。`scopeSessionChatCss` 共享作用域规则；独立viewer构建和前后端接口已接通，尚未运行构建/应用/断网验收，不能以静态阅读替代用户验收。服务端保证不同工具请求 ID 绝对唯一，未增加重复ID拒绝策略。

### System 接口槽位关系（2026-10-20）

20 个 framework System 的稳定依赖节点是 `origin_agent/interface/` 中的 `I...` 接口，而不是具体实现类。Application 保存接口槽位顺序，并以配对的具体实例注册到对应槽位；依赖图校验、`has_system()`、`unregister()` 和关闭路径都以接口类型为准。具体实现必须继承其接口，接口层不得反向导入具体 System。

System 对应关系为：RuntimeSystem/IRuntimeSystem、SubprocessRunner/ISubprocessRunner、Sandbox/ISandbox、ShellManager/IShellManager、AgentspaceService/IAgentspaceService、LLMProfileStore/ILLMProfileStore、SessionMetadataService/ISessionMetadataService、ApprovalSystem/IApprovalSystem、FrontendSink/IFrontendSink、ToolRegistry/IToolRegistry、LSPManager/ILSPManager、BrowserSystem/IBrowserSystem、ModalityCapabilitySystem/IModalityCapabilitySystem、CronRouter/ICronRouter、SessionManager/ISessionManager、SubAgentOrchestrator/ISubAgentOrchestrator、DynamicEndpointSystem/IDynamicEndpointSystem、MCPSystem/IMCPSystem、ToolDiscoverySystem/IToolDiscoverySystem、GatewaySystem/IGatewaySystem。`FrontendSink` 只实现 `IFrontendSink`，该接口继承 `IAgentSink`（详见下节）；`IAgentSink` 不是 System 槽位。

### 事件契约分层（2026-10-21）

`interface/agent_sink.py::IAgentSink` 是向上通信事件契约的唯一声明处，共 14 个方法（`ask_question`、`request_approval`、`emit_tool_call`、`emit_tool_result`、`emit_tool_calls_discarded`、`emit_history_updated`、`emit_user_message`、`emit_assistant_message`、`emit_stream_delta`、`emit_stream_done`、`emit_usage_update`、`emit_progress`、`emit_subagent_update`、`emit_system_message`）。`IFrontendSink(AsyncSystem, IAgentSink)` 只追加前端专有的 16 个连接、广播与交互解析成员，不复述事件方法；`FrontendSink` 单一继承 `IFrontendSink`，`ParentAgentSink` 直接实现 `IAgentSink`。`entry/agent_sink.py` 不再定义 `AgentSink`。

此前的方案让 `IFrontendSink` 与 `entry.AgentSink` 各自独立声明同一批事件方法，两者之间没有类型关系：`FrontendSink` 必须多重继承两个不相干的 ABC，且从 System 槽位取出的 `IFrontendSink` 实例在静态类型上不能传给任何声明 `AgentSink` 的参数，只能靠 `cast` 压制，两份契约还会各自漂移。改为接口层单一声明后，`IFrontendSink` 是 `IAgentSink` 的子类型，槽位实例可直接向下传递，所有 `cast` 已移除；新增事件方法只需修改 `IAgentSink` 一处。

所有 sink 参数与返回类型统一为 `IAgentSink`（`BaseAgentLoop.sink`、`BaseAgentLoop.get_sink`、`ParentAgentLoop`、`MultiAgentLoop`、`MultiAgentWorker`、`StreamConsumer`、`StreamHistoryLink`、`ToolExecution.accept_tool_batch`、`ToolPostprocessor`、`execute_with_approval`），只有 System 槽位查询使用 `IFrontendSink`。

### 前置辅助模块迁移（2026-10-22）

`pathutils`、`templates`、`text_codec`、`text_preview`、`convert`、`error_utils`、`file_metadata`、`local_fonts`、`pkgmgr`、`atomic_io` 十个整文件由 system 移至同级 `origin_agent/util/`，原路径不保留兼容转发。准入标准是无需 Application 装配、没有具体业务实现依赖；模块可带专用异常和平台绑定，不等于无 I/O 纯函数。System、叶服务、生命周期工具类及业务提示词组装不在本次迁移范围。

消息层依赖改为 `entity.messages → util.templates → util.pathutils`；模板渲染函数内部只再引用 `entity.constant`，常量包不反向依赖消息类或业务实现。`util/__init__.py` 保持为空，避免聚合导入扩大初始化范围；`atomic_io` 在 Windows 的显式模块导入仍会绑定 kernel32 DLL。调用方直接依赖 `util.pathutils.get_templates_dir`，不经模板读取模块间接取得路径函数。

函数签名、默认值、返回值、专用异常继承和业务错误策略保持不变；异常生产方与捕获方同批引用 util 中同一个定义。日志对象名自然随定义模块变化。没有新增 System、运行时类、Agent Loop protected 字段或跨类私有访问，不改 20 个接口槽位、装配与资源所有权；正式持久化模型、typeref 映射和 easysave key 均不变。

完整部署后应由用户重启对应进程再验收，避免旧模块/异常类对象残留；运行时副本合并复制及已生成技能不由本次源码编辑自动清理或覆盖。当前仅源码实施与只读静态审阅，未运行校验、实际导入、构建或应用，运行验收由用户执行。

### 单次强制调用工具的状态归属（2026-10-23）

- 前端ChatRuntimeState新增 `requireToolCall` 和set/同会话clear动作，唯一Store持有；beginSession同非空ID原子保留当前值，不同ID/reset关闭，不持久化。Controller同会话历史重建复用此入口，不另存快照。
- Message、SessionRegenerateRequest、QueuedMessage追加默认false的StrictBool控制字段，仅请求/输入投递材料持有，不进入正式消息图、History、Profile、typeref或easysave。
- ParentAgentLoop/MultiAgentWorker通过方法参数和局部first_request_pending控制首次调用；MultiAgentLoop._cascade通过局部pending_required_characters跟踪初始角色各一次。无新增Loop protected字段、AgentProfile字段或跨类私有状态读写。
- InputDeliveryBuffer.reserve_pending增加可选isolate/stop_before同步纯谓词；SessionMessageQueue仅传前者，ToolInputReservation仅传后者。后者在ACCEPTED/RESERVED状态跳过前检查，不越过未提交强制输入；候选全部选好后才提交预订，异常不遗留部分状态。默认无谓词及关闭接口保持。
- StreamConsumer、BaseLLMClient、EmptyResponseRetryClient公开接口增加默认false的keyword-only参数。客户端持有者/工厂、Application的20个System接口槽位和连接所有权不变，参数不保存到共享客户端。resume与工具链续轮默认false，辅助模型/子会话不启用。

上述为源码及文档实施记录，未运行校验、构建或应用验收。服务原生工具选择前提、活动快照延迟与既有重新生成并发风险仍保留。

### Logger System 与活动事件关系

新增 `LoggerSystem/ILoggerSystem` 为进程级 System 节点，无其他 System 依赖，不持有或暴露 `IRuntimeSystem`；需要运行时能力的调用方直接经 `app.get_system(IRuntimeSystem)` 获取。`LoggerSystem` 持有 `ActivityLoggerComponent`，该组件同时实现第三方 `BaseLoggerComponent` 与异步 framework `Component`，初始化时自行绑定所属事件循环。`ActivityEventDraft`/`ActivityEvent` 为消息前纯类型，跨字段业务校验由 `system/logger.py` 承担。

`MessageRouter` 发布主会话消息接收事实事件；`ParentAgentLoop`、`MultiAgentWorker` 发布每个 stream 的 Agent 响应生命周期事件；`ToolExecutor` 发布主会话工具调用生命周期事件。活动事件不进入 History、不替代 FrontendSink WebSocket、不持久化；Gateway 通过 Logger System 提供只读 overview/SSE，前端 Activity Dashboard 使用唯一 EventSource。

活动事件记录调用于2026-10-30迁移到 `ILoggableSystem` 间接接口：`BaseAgentLoop.record_activity_event()` 经现有 `app.get_system(IRuntimeSystem).record_activity(draft)` 发布，保留事件构造与返回值；MessageRouter经 `IGatewaySystem.record_activity()` 发布输入接收事实。两者仍为非System对象，不增加继承或Logger缓存；ParentAgentLoop、MultiAgentWorker、ToolExecutor及IMainSessionLoop的上层委托保持不变。GatewaySystem的Logger依赖只由能力基类声明，SSE订阅仍经 `ILoggerSystem` 公开契约。无新增字段、System槽位、跨类protected访问或持久化变化；未运行校验或应用。

### 全局工具循环配置关系（2026-10-26，权威）

| 归属 | 新字段/公共契约 | 跨模块访问与生命周期 |
|---|---|---|
| RuntimeSystem | `_agent_loop_settings: AgentLoopSettingsStore | None` | 构造无I/O，virtual_awake创建/初始化唯一叶Store；Application经既有Runtime槽位间接持有，无新System |
| IRuntimeSystem / RuntimeSystem | `max_tool_turns`只读property、`get_agent_loop_settings()`、`set_max_tool_turns(value)` | 接口仅依赖消息前纯类型，不暴露具体Store；更新先require_running，磁盘操作不持Runtime接收锁 |
| AgentLoopSettingsStore | `_path`、唯一`_lock`、`_data`；initialize/get_state/set_max_tool_turns/max_tool_turns | 全局根类型保留存储；外层临时准备、正式原子替换后立即发布，无后台/关闭时刷盘 |
| BaseAgentLoop | `max_tool_turns`只读property | 所有真实Loop继承，经app.get_system(IRuntimeSystem)实时取内存值，无配置副本 |
| MultiAgentWorker | 既有`_loop.loop.max_tool_turns` | 每次下一循环检查读取，不新增字段或protected访问 |
| SubAgentLoop / TaskAgentLoop | **移除`_max_turns`字段及构造参数`max_turns`** | 两处编排构造同步；旧图中的固定上限字段自此退役，改用继承的公开属性 |

消息前纯模型 `AgentLoopSettingsData/UpdateRequest/State` 位于entity/puretype/agent_settings.py并独立导出，只有Data进入typeref（v1::AgentLoopSettingsData），新文件 `RuntimeContext.workspace/agent_loop_settings.es` 使用独立v1 key。MAX_TOOL_TURNS=90仅默认，null恢复默认，不改History/Profile存储版本与不可变RuntimeContext。

主/随意聊聊/多Agent/普通子Agent/临时Agent各循环在下一迭代前读取新值；保留原计数周期和工具重置，不取消当前模型/审批/整批工具。普通子Agent纯文本后等待期间仍累计原run计数，不因设置变化唤醒。主会话超限文本经正式模板读取并校验唯一数字占位符。

前端独立agentLoopSettings功能hook管理权威快照、草稿基线、单请求代际与不确定保存，SettingsPage唯一注册beforeunload；LlmTab新增runtime二级分页，Profile hook保持挂载，不增加聊天Store字段/广播/轮询。共享损坏配置或正式备份会使新fast/fallback均严格失败，恢复由用户停机后人工处理。仅源码实施与只读审阅，未运行校验、构建、导入或应用，用户人工验收待完成。

### 初始引导前端状态归属（2026-10-27）

`Layout` 内唯一 `features/onboarding/useOnboardingTour` 持有当前运行、步骤临时展示、准备取消、资源租约及退出后恢复任务；`OnboardingTour` 只适配 Joyride、隔离自有Portal与准备期退出。`App` 只提供开屏退场完成和标签编辑器阻挡状态，不再直接读写引导完成标记。`useOnboardingBlockers` 是仅候选/运行期间启用的局部可见模态检测，不新增全局模态注册框架。

`OnboardingRun`、`OnboardingPresentation` 和环境/适配器接口仅为前端内存TypeScript类型。控制器公开 `requestReplay`、`prepareStep`、`finish`、`reportFailure`，公开回调绑定运行及渲染代际，防止旧实例影响下一次重看。准备共享有限截止，run/prepare/lease核对异步所有权；终结先失效后取消，StrictMode资源重建不标记用户完成。`TabRenderContext.inputTourPinned` 经 `ChatTab` 传至 `InputBar.forceExpanded`，只复用 `useEdgeDrawer.pinned`。导航栏展开采用临时渲染覆盖，不更新持久化偏好。

唯一持久化仍是原浏览器 `evolve_onboarding_completed` 布尔标记；旧用户不自动弹出，命令菜单提供主动重看。无后端类图、System、Loop protected字段、跨类私有访问、History模型、easysave key或协议变化。已完成源码与定向只读审阅，未运行类型检查、构建或应用，用户人工验收待完成。

### 同步子进程与最终关闭所有权（2026-10-28，当前约定）

| 归属 | 新字段/运行时对象 | 外部契约与生命周期 |
|---|---|---|
| SubprocessRunner | `_operations`、`_active_procs`、`_retained_operations`、`_settled_operations`、`_spawning` | 唯一Runner锁维护执行/释放双向终局；未登记成功的真实进程也必须保留。公开run/async/kill接口签名不变，同步run限普通线程 |
| SubprocessOperation | 新运行时类；真实process/identity、reservation、io_tasks/io_join_task、cleanup_submission/handle、资源完成事实 | 有方法、不持久化、不进入entity纯类型；Runner持有，独立对象锁保护一次性交接，Future通知锁外完成 |
| CleanupReservation / CleanupProducer | UNUSED/BOUND/RETURNED状态、唯一handle绑定、空闲Future | 创建前reserve；只有无资源失败可直接release，消费后由所属handle归还；封闭不取消已有释放 |
| ResourceCleanupHandle | `owns_cleanup`、`terminal_error`、`release_observed` | 区分自有清理错误和adopted业务错误；物理释放通知不表示业务成功；其他System只通过公开入口交接 |
| ResourceCleanupRegistry | `_sealed`、`_terminal_failures`；close_producers/drain | 所有者安排释放后最终封闭；确定失败立即上报，最终等待其他真实工作，不扫描进程或全局task |
| RuntimeSystem | `_reported_failure_objects`；锁内关闭转换/锁外安全诊断 | 原输入异常按身份去重，首次完整栈即时输出；无新增System/持久化字段 |
| Application | `_failed_owner_refs`、`_shutdown_failures` | 唤醒Runtime即保存引用；非Runtime先注销，最终封闭/drain，Runtime最后；未安全结束则保留依赖与loop到硬截止 |
| FrontendSink | `_connection_close_tasks` | 全应用关闭按连接实例保存唯一真实close task；观察超时不取消它，运行期close_session不变 |

创建状态与预约状态枚举分别位于constant/subprocess.py和constant/resource_cleanup.py，显式导出，不进入typeref。现有21槽位与依赖图不变；新增模块不创建Application或后台单例。registry内部的预约/handle协作属于同一生命周期实现边界，业务模块不跨类修改其内部表。Watcher.wait_stopped、Browser最终退出观察和Gateway真实serve等待只补全最终注销，不引入业务重试或新协议。本轮未运行校验、导入或应用，等待用户人工验收。

### Application 注册校验收窄（2026-10-29）

`Application._validate_system_graph()` 移除依赖必须排在注册清单前面的检查；`start()` 移除单次注册后当前实例必须立即唤醒的检查。重复槽位、实现类型、依赖缺失和循环依赖检查保留，framework 继续负责依赖就绪后的唤醒。本轮未新增字段或外部 protected 访问，未改变继承关系、依赖声明、Runtime 引用获取及关闭编排；其他注册顺序适配尚未实施。未运行校验或应用。

### Application 关闭约束移除（2026-10-29，后续修订）

`_unregister_systems()` 移除注销返回值校验及 Runtime 专属的最后注销分支；Runtime 与其他 System 一样进入注册清单倒序遍历。循环后仍使用 `_runtime_ref` 封闭并等待资源清理，实际注销/清理异常维持既有失败处理。本节替代前文 Runtime 必须在最终 drain 后注销的约定；未新增字段、继承关系或跨类 protected 访问，不修改 framework 的依赖拒绝语义，也未新增拓扑排序或级联注销。现有清单仍将 Runtime 放在首位，返回 False 不再转为 Application 异常，其他注册顺序适配尚未实施。未运行校验或应用。

### Application Runtime 引用移除（2026-10-29，后续修订）

移除 `Application._runtime_ref` 与 `Application.disarm_shutdown_deadline()`。正常启动在注册循环结束后通过 `get_system(IRuntimeSystem)` 获取已唤醒实例；正常关闭与注销流程在函数内提前取得局部引用，注销后的 drain、失败记录及失败关闭保留路径只使用该引用，`_hold_failed_shutdown(error, runtime)` 显式接收它，不重新查询注册表。

启动失败使用 `has_system(IRuntimeSystem)` 区分未注册与已注册但可能未唤醒的实例：未注册时不使用 Runtime，部分初始化时仍执行其内存级关闭与清理契约，不把未唤醒实例交给 `get_system()`。注销函数仅在实例已唤醒时再通过 `get_system()` 取得它。

`App` 新增 `_shutdown_callbacks: ExitStack`，经 `Application.start(shutdown_callbacks=...)` 交入；Application 在正常启动完成或启动失败清理前，登记 Runtime 的 `disarm_shutdown_deadline` 绑定方法。回调按必要生命周期保留所属实例，但不提供 Runtime 服务查询入口，也不在 App 增加 Runtime 服务镜像字段。`__main__` 仍在 `asyncio.run()` 与默认线程池结束后调用 `App.disarm_watchdog()`，由它关闭回调栈，保持硬截止覆盖范围；注册前失败时栈为空。既有 `App.run()` 函数内的 Runtime 局部引用继续用于信号处理及注销后的退出码读取。

本节覆盖前节对 `_runtime_ref` 的描述；不改变 System 清单、framework 注销返回值语义、资源所有权或持久化格式，保留用户已有的 `_wake_task: asyncio.Task[bool] | None` 修改。仅完成源码与只读差异审阅，未运行校验、构建、导入或应用。

### 注销失败实例保留字段移除（2026-10-30）

移除 `Application._failed_owner_refs: list[AsyncSystem]` 与注销异常时唯一的追加操作；该列表没有读取、重试或业务调用方。原字段归属记录以本节为准。`_shutdown_failures` 及 `_hold_failed_shutdown(error, runtime)` 保持原样，不改变 System 依赖、持久化或资源清理顺序。未运行校验或应用。

### 日志能力继承与根节点级联注销（2026-10-30，当前约定）

现有20个业务 System 的接口均从直接继承 `AsyncSystem` 改为继承 `ILoggableSystem`、`ABC`；`IFrontendSink` 的基类为 `ILoggableSystem`、`IAgentSink`、`ABC`。具体实现继续继承原接口，无新增构造、业务方法或日志调用。`ILoggableSystem` 定义于 `interface/logger_system.py` 并经 `interface/__init__.py` 显式导出，构造自动并入 `ILoggerSystem` 依赖，保留原业务依赖；重复 Logger 声明由 framework 的依赖集合去重。

`ILoggerSystem` 和 `ILoggableSystem` 仍直接继承 framework `AsyncSystem`；前者是服务槽位，后者是能力基类、不是注册节点。LoggerSystem 保持无 Runtime 依赖，其余20个节点都依赖 Logger，现有21个槽位与具体实现配对不变。接口模块直接从 `.logger_system` 导入基类，不反向依赖具体 Logger 实现。本文前面的2026-10-20槽位关系和2026-10-21事件契约记录中涉及直接 AsyncSystem 基类的历史描述由本节更新。

Application 删除 `_registered_types` 字段与 start 中的维护操作，`_unregister_systems()` 只调用一次 `shoudown_system(ILoggerSystem)`，由 framework 递归关闭依赖方后再关闭根。两条调用路径（启动失败回收、普通关闭）共用此入口；不再维护逆拓扑清单、逐个 unregister 或二次重试。原业务停止失败仍使用 `_hold_failed_shutdown`，根级联失败则直接进入外层异常边界；级联失败不继续最终 drain，且不表示资源已完整回收。本节覆盖前面逆清单注销及相关异常保留路径的旧约定。

Runtime 只以现有函数局部引用参与根注销后的清理，drain 失败只保留异常组，不再经 `record_failure` 补打诊断。`ILoggerSystem` 开始自身注销后日志能力终止，禁止使用缓存、备用出口或直接终端输出延长日志生命周期；未迁移的标准日志调用仍由后续任务处理。未新增服务镜像、外部 protected 访问、模型、存储版本或业务资源所有者；ExitStack 与5秒硬截止不变。仅完成源码及只读审阅，未运行校验、导入、构建或应用。

### Runtime 依赖继承收敛（2026-10-30，后续修订）

继承关系为 `AsyncSystem → ILoggableSystem → IDPRuntimeSystem → 19个 Runtime 依赖接口 → 对应具体实现`；`IRuntimeSystem` 仍直接继承 `ILoggableSystem`，`ILoggerSystem` 仍直接继承 `AsyncSystem`。`IDPRuntimeSystem` 只自动合并 `IRuntimeSystem` 依赖并提供只读 `runtime` 属性，不继承运行时服务契约、不注册新槽位；Logger 依赖继续来自 `ILoggableSystem`。接口直接从 `.runtime_system` 导入公共基类，包入口显式导出，不反向依赖具体实现。

19个接口为 `IAgentspaceService`、`IApprovalSystem`、`IBrowserSystem`、`ICronRouter`、`IDynamicEndpointSystem`、`IFrontendSink`、`IGatewaySystem`、`ILLMProfileStore`、`ILSPManager`、`IMCPSystem`、`IModalityCapabilitySystem`、`ISandbox`、`ISessionManager`、`ISessionMetadataService`、`IShellManager`、`ISubAgentOrchestrator`、`ISubprocessRunner`、`IToolDiscoverySystem`、`IToolRegistry`。`IFrontendSink` 保留 `IAgentSink` 和 `ABC`，其他接口保留 `ABC`；具体实现不重复继承公共基类。构造移除重复 Runtime 声明，最终依赖集合与21个注册槽位不变。

其中 Browser、Cron、DynamicEndpoint、Gateway、LSP、MCP、Modality、SessionMetadata、Shell、SubAgentOrchestrator、SubprocessRunner、ToolRegistry 对应的12个接口移除重复抽象 `runtime` 声明；具体实现的同名缓存属性覆写全部保留。已有 `_runtime` 字段归属、唤醒赋值、任务回调绑定和关闭清空均不变：framework 在 `virtual_shotdown()` 前解绑架构，关闭期继续使用已有引用，不依赖公共属性的动态查询。其他7个接口继承默认属性，但不据此改写其现有业务访问。

本节覆盖前文20个业务接口直接继承 `ILoggableSystem` 的当前描述；历史段落保留。Application、Logger 根级联、非 System 对象、资源所有权、持久化和5秒硬截止不改。仅完成源码及只读审阅，未运行校验、构建、实际导入或应用。

### Runtime 无缓存与关闭动作归属（2026-10-30，当前约定）

19个 Runtime 依赖实现统一继承公共 `runtime` 查询，15个 `_runtime` 字段、12个具体同名属性覆写及编排器的Runtime清空动作移除。此前“缓存保留”的表述由本节覆盖；继承链、接口槽位、依赖集合和非System显式Runtime注入不变。

| 归属 | 字段/契约 | 生命周期 |
|---|---|---|
| IDPRuntimeSystem | `_shutdown_preparation_task`、`_startup_cleanup_task` | 两个非持久化唯一动作task，不是Runtime、Logger或架构镜像；shield保护真实工作，创建时绑定失败能力观察 |
| IDPRuntimeSystem | `prepare_shutdown` / `virtual_prepare_shutdown` | 首次只允许已唤醒节点在所属loop准备；18个具体关闭主体前移到后者；重复等待不再查询Runtime |
| IDPRuntimeSystem | `prepare_failed_startup` / `virtual_prepare_failed_startup` | 只为已绑定但awake失败节点收尾；Gateway/MCP/Agentspace明确处理部分初始化，普通无外部资源初始化默认空处理 |
| IDPRuntimeSystem | `virtual_shotdown` | framework解绑后只核对已完成准备的真实结果，不重新查询服务或执行释放 |
| Application | `_prepare_system_shutdown`、失败awake函数局部元组 | 失败awake清理→真实工具工作屏障→继承的依赖栈局部逆序准备→原Logger根级联；不维护第二份注册清单字段 |
| AgentspaceService | `_recovery_task` | 持有同一真实恢复线程包装task，成功或实际清理完成后才清空；watcher真实结束后才close EventHub |

观察回调的`on_failure`是创建时捕获的受限能力，不是执行回调时再查询System的lambda。ToolRegistry._settle_sync另显式接收所属loop，_release_sync在发布request_released之前取得这两项能力；SubprocessRunner的跨线程提交和晚创建native清理回调同样显式绑定登记器/失败能力，不往SubprocessOperation搬Runtime。

LSP准备增加物理终局检查；Shell只允许已释放或可靠交给登记器的状态完成必要交接；Runner使用原wait_idle预算确认I/O消费者和交接退出。准备期间保留绑定只保证依赖查询，不表示已关闭的业务资源仍可使用。纯资源仍由原所有者/登记器承接，ToolRegistry线程池软观察pending不被宣称为Runtime drain已覆盖；既存退出错误和日志边界限制保留。

未新增System、持久化字段或type token，不修改third、前端、业务History/反馈顺序和5秒硬截止。本轮仅源码、文档及只读差异审阅，未运行校验、测试、导入、构建或应用。

### 内置工具包迁移（2026-10-30）

原 `component/` 的 tools、extools、multiagenttools、automation、browser 五个子包整体迁入同级 `buildin_tools/`，共61个Python文件。本文当前有效的工具调用位置已更新；此前设计变更记录及明确保留的历史章节中的旧路径仍表示当时位置，当前对应关系以本节为准，不全局改写历史。

`BrowserSystem` 的实现路径成为 `buildin_tools/browser/system.py`，Application 的具体实现导入同步更新，仍通过原 `IBrowserSystem` 槽位装配。其 Runtime 依赖、资源所有权、关闭准备与 Logger 根级联不变。`buildin_tools/multiagenttools/profile_builder.py` 继续提供共享 Profile 构造；`EnterMultiAgent`、`gateway/session_manager.py::_create_multi_loop()`、`entry/multi_agent_loop.py::set_profile()` 保留原调用和延迟导入位置，仅改模块前缀。`FileChangeRecorder`、两种压缩工具和自动化/浏览器共享辅助模块也随包迁移，不创建新的服务或对象所有权层。

本次不新增、删除或改名类、业务方法或字段，不增加跨类 protected 访问；既有共享函数依赖仅更新位置。五个发现前缀保序切换，MCP 管理入口继续为 `component.mcp_tools`，审批、Cron 和动态端点服务保留在 component。运行时工具、BrowserSystem 与调用级材料不进入 easysave，正式持久化类仍在 entity，type token、存储key和数据语义保持不变。

完整工具契约、无旧包兼容转发及用户停机部署/旧五包残留处理边界见 [buildin_tools/DEV-README.md](origin_agent/buildin_tools/DEV-README.md)。此次仅实施源码和开发文档并只读审阅，未运行校验、测试、实际导入、构建或应用；不宣称字节级换行一致或运行验收通过。

### API端点组件的持有与调用关系（2026-10-31，当前约定）

继承为`framework.AsyncComponent → interface.api_component.APIComponent → gateway/apis/具体端点类`。APIComponent不是System槽位或BaseModel；父System通过framework的公开parent_system提供，gateway只读属性显式核对IGatewaySystem，get_system委托所属Gateway，不缓存Application/Runtime/Logger。GatewaySystem通过add_component持有91个具体组件，工厂接收现有Gateway参数并按92条路由显式登记绑定handler；不在未awake阶段经Application查询自身槽位，不新增System或后台Owner。

server不再定义端点、全局router或通知兼容函数。子Agent编排器的`_push_subagent_ws`只从`gateway.notifications`导入原签名push_subagent_update；HTTP附带通知共享send_optional_ws_message，序列化/断线边界保持。共享会话前置条件、Profile投影、专属错误和导出HTTP责任位于gateway/api_support，不读取Loop protected字段。连接/请求局部sid、ws、订阅和活动标识仍留在调用局部；Gateway/FrontendSink/Agentspace/导出叶服务拥有原真实资源。

新增HTTPErrorDetail为entity/puretype/http.py的消息前纯类型，仅在传输边界编码，不持久化。HTTP专用ASGI准入/Request/APIRoute不改变真实handler同步/异步性质；ApplicationStoppingError只在HTTP路由边界转换，不注册为会捕获WS的全局处理器。BaseAgentLoop.merge_sessions仅把缺失session_manager/_session_store两项内部依赖直接抛RuntimeError；其他已识别拒绝与成功结果类型不改。

前端唯一SessionStore持有Confirm/Ask提交记录（kind+request_id、payload、scope、phase、detached），不是第二份待办真相或持久化。资源页复用原scope/token与三秒轮询，useWebSocket仅暴露作用域判断/通知能力；无新轮询或成功外壳。所有持久化类型/key、21槽位、资源关闭与History交接保持。仅源码实施和只读审阅，未运行校验、导入、构建或应用，人工验收仍待用户。

### API端点实例发现与System统一display（2026-10-31，后续装配修订）

本节覆盖前一节“中央显式创建/登记”的当前装配约定，其HTTP协议、处理签名和真实资源所有权保持。继承链仍为`framework.AsyncComponent → APIComponent → 具体端点类`；91个具体模块在类定义后创建实例，`gateway/apis/__init__.py`不再持有具体类型清单或register_apis。

`StrictDiscovery`定义于`abstract/discovery.py`，继承只读framework.Discovery，替换会跳过错误的遍历路径，继承模块对象类型收集及id去重。常规源包按确定性目录顺序逐层准备全部候选，在该层导入前拒绝模块文件/包目录的同名导入歧义；不修改缓存、重载或取得Application。按类型枚举属于动态发现边界，业务字段仍显式访问。

`IGatewaySystem.display_apis(router: APIRouter) -> None`为同步公开装配契约，接口不反向导入APIComponent。GatewaySystem实现收集、优先级检查/稳定排序，先全部add_component绑定，再逐个调用display并检查重复路由；server工厂仅委托该接口，再按原位置include_router和挂载assets。Gateway尚未awake的阶段继续使用现有self，不反查自身槽位或fastapi_app。

| 归属 | 新字段/公开契约 | 访问与生命周期 |
|---|---|---|
| APIComponent | `priority: ClassVar[int]`，默认0 | 共享协议元数据，不属于单次请求；数值小者先，同值保持发现顺序 |
| SpaFallbackAPI | priority=1000 | 唯一末尾优先级声明；普通组件须小于1000；检查不证明handler的SPA语义 |
| GatewaySystem | `_api_assembly_started: bool`、`display_apis` | 同一Gateway一次性装配，失败不复位/重试；具体组件由framework父关系持有 |
| StrictDiscovery | 无新增共享字段，复用局部seen | 全部候选、导入名索引和收集列表仅为调用局部，不持有第二个业务注册表 |
| gateway/api_routes.py | `validate_api_routes(router)` | 局部检查同文本路径的HTTP方法/WS重复，不捕获业务请求，不猜测模板重叠 |

Python模块级实例保留正常缓存引用，已有父System时framework拒绝再次绑定；本应用不支持同进程原地重新装配，不增加detach/clone/reload或启动回滚。模块实例禁止保存当前Request、WebSocket、会话ID、订阅与结果，原TaskOwner/服务继续负责真实资源。文件GET/HEAD内部顺序、同步文件和ZIP线程池、WS/SSE关闭顺序全部保持。

无新System、模型、持久化版本或easysave key，第三方和工具发现不改。部署合并复制可能遗留旧端点文件，须用户保护本地修改并定向处理后重启；开发助手AI不读取或操作运行时代码。仅完成源码/文档与只读审阅，未运行测试、实际导入、校验、构建或应用，用户人工验收见本任务P11/V12。

### custom_mods固定只读命名空间与Move权限（2026-11-02）

`Namespace.CUSTOM_MODS` 对应项目根 `custom_mods/`，经现有 `_PERMISSIONS` 和 `_static_namespace_bases()` 在 fast/fallback 均提供 READ 权限；所有消费者仍复用唯一 Sandbox，不新增 System、字段、继承关系、接口或跨类 protected 访问。ShellManager 的既有环境构造表加入 `EVOLVE_CUSTOM_MODS`，仅新 Shell 生效，不建立新服务或 OS 级隔离。

`Sandbox.move()` 改为源和目标均需写权限；文件工具入口在目标父目录创建前同样核对源写权限，因而不能移出或重命名任何只读源。Copy 保持源可读、目的可写，允许复制而不修改源。函数签名、返回 ResolvedPath、修改记录归属及错误边界不变。

普通 `custom_mods:` 文件读取不产生 ModTextBlock，不渲染模板或递归关联，不参与固着器去重；正式 mod 加载器与权限无变化。没有持久化字段、对象图、typeref 或 easysave key 变更。新增静态表项会沿原规则拒绝已有同名/目录重叠动态配置，部署前由用户处理，不自动迁移。本次仅源码、文档和只读审阅，未运行测试、校验、导入、构建或应用。

### LSP启动控制流与锁归属修复（2026-11-08）

`LSPManager.start(root_logical)` 删除没有归属或创建路径的 `_closing_handle` 读取，不新增同名字段或清理所有者。原 `_operation_lock` 现在覆盖完整准入/根目录/pyright检查、可选旧实例释放、公共创建与初始化、失败收尾及成功返回，与工作线程中的 `_cleanup` 串行。首次启动和替换共用创建流程，旧实例释放False或抛错时不覆盖旧资源、不创建新进程；`previous_root` 仍为旧URI。

原 `_lock` 只承担短时共享状态访问，不跨Event等待、进程等待、跨线程协程等待或thread.join，也不由释放方法重入取得操作锁。reader/stderr、pending、响应等待、原生清理task和进程句柄仍由同一LSPManager持有，`ILSPManager`槽位、继承关系、Runtime/Sandbox/FileSystem依赖和生命周期编排保持。初始化异常与清理双失败仍保留原异常组；清理False而不抛错时仍设置IDLE并重抛原初始化异常、保留未释放引用。未扩大关闭准入与创建/返回之间的原子性保证。

本次无新模型、持久化字段、easysave key或跨类protected访问；仅源码/文档实施与只读审阅，未运行测试、导入、校验、构建或应用。部署与待用户验收场景见任务2026-11-08_3及system开发文档。











