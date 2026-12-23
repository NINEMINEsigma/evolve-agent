# entry/ — Agent 主循环

## RunScript 审批与后台结果

ToolExecutor 在已加载、角色和危险等级检查后，先登记目标与独立工作目录的轮次接触，再在线程中准备完整版本。`ToolContext.prepared_script` 仅属于本次调用，不进入 History。手动与脱手审批共用最终源码，拒绝不建目录；YOLO 仍执行准备和复核。分发沿用原上下文，禁止从模型参数注入准备材料或批准标记。

`script_result` 复用 `publish_directed_input` 和 `directed_input_target`，只允许发起角色查看和响应。消费时有可嵌入的工具结果则形成 EmbeddedUserMessage，否则走顶层输入；不改写原工具卡片。按 execution_id 区分同一路径的多次调用。旋转交接失败封闭结果，终结通过会话脚本服务协调停止 Shell。

本包协调输入、History、逻辑模型请求、工具审批/执行、反馈和回复收尾。长期服务由 Application 的接口槽位提供；Loop、工具执行器及 Sink 分别拥有自己的调用状态，不建立第二份全局服务。

## 模块与统一 Loop

本包只存在一个具体 Loop 实现 `entry/agent_loop.py::AgentLoop`，主会话、固定内置会话、普通子会话与临时子会话都以它运行；差异由构造方注入的协作者与显式配置字段表达。

| 模块/类 | 当前职责 |
|---|---|
| `agent_loop.py::AgentLoop` | 统一执行单元：History、Inbox、取消、工具集、媒体、导出 guard、消息钩子、主会话队列/身份/用量、共享正典 History 的参与者串行级联与原发起者回调、子会话执行 |
| `base_agent_loop.py` | `Inbox`、`ToolContext` 与 `IMainSessionLoop` 公共契约及共享轮次、中断、身份、接续实现 |
| `input_terminal.py` / `input_delivery.py` | `AgentInputTerminal` 与 `InputDeliveryBuffer`：发布/派发正式输入事件，保留唯一输入登记、sequence、准入、回执、取消与交接语义 |
| `output_terminal.py` | `AgentOutputTerminal`：每 Loop 有序、逐个 await 的输出订阅登记、取消与关闭 |
| `session_message_queue.py` | SessionMessageQueue，主会话输入消费、轮次任务与内部 Loop handoff |
| `tool_executor.py` / 工具提交与后处理模块 | 审批、Registry 调用、正式结果、预订和 after 协调 |
| `context_usage_reminder.py` | 工具结果上下文占用监听与阈值嵌入提醒；触发状态归 Loop，按会话+角色进程内记录 |
| `stream_consumer.py` / `stream_history_link.py` | 流聚合/取消/计时和实时到正典行关联 |
| `session_manager.py` | `LoopSessionManager`，主会话持有的恢复/终结/旋转与用量交接协作者 |
| `context_budget.py` | 主会话共用的同步超限检测，按当前参与角色或指定请求检查，不修改历史 |
| `context_compression.py` | 主会话共享自动滑窗压缩，局部候选准备、guard复核和提交后通知 |
| `dream_memory.py` | 主会话轮次局部记忆观察器、完整性与共享素材筛选、主 Agent 后续请求审查和正式回顾输出 |
| `agent_sink.py` | `FrontendSink`（`IFrontendSink` System）与 `ParentAgentInteraction` 实现；前者是主 Loop 的输出订阅者与前端交互后台，后者是子会话审批/提问代理 |
| `agent_support/`、`mod_context.py`、`input_routing.py`、`session_export.py` | 消息、媒体、摘要、投影、mod、路由标签解析、定向输入和只读导出捕获 |

主会话实例通过 `AgentLoop.create_main_session` 创建：参与者为主 Agent 与 `CharacterProfileResolver.discover()` 返回的全部有效角色档案（不可用或重名条目记录告警后跳过；主身份与角色档案同名时主身份优先，记录告警并跳过同名角色档案），不持久化名单；`get_agents()` 只是只读运行时投影。子会话与临时子会话只加载构造时指定的一个 Agent（`participants` 为空、`name` 为该角色）。标题/标签/摘要模型调用归 SessionMetadataService，Loop 不自行选择另一套元数据客户端。

生命周期差异由显式构造字段与协作者表达：`fixed_builtin` 禁止删除/归档/终结/旋转与替换 Loop，并把上下文超限锁定为原地压缩且设置不可编辑；`loaded_toolsets_locked` 拒绝修改会话工具集；子会话使用 `subagent_context`、`name`、`parent_session_id`、`parent_character_agent`、`prompt_mode`（`child`/`task`）、`max_tool_danger_level`（临时 Agent 为 safe）、`wait_for_input`、`persist_history_on_stop`、`interactive`、`approval_required` 等字段，由 `SubAgentOrchestrator` 持有真实运行任务。会话级 `loaded_toolsets` 由会话记录字段保存，同一会话所有已加载 Agent 共享一份投影。Agent 级 MCP 使用按配置名与角色派生的加载键；同名配置分别加载，模型和 History 的公开调用名不变。ToolExecutor 按本次实际角色解析公开名，审批使用解析后的注册键，分发前核对对象身份。

## 输入终端、事件与 History 提交

输入通过 Loop 的公开输入终端（`input_terminal`）进入：Gateway/MessageRouter、Cron、动态端点、Goal 与子 Agent 编排器发布 `QueuedMessageInput`/`InboxMessageInput` 等正式消息事件（`publish` 保留原 payload 与 sequence，`mark_ready` 完成后台准备），控制事件（恢复、重新生成、接续、中断、取消、厌恶）经 `dispatch`/`signal` 派发；外部不再细粒度反向调用 Loop 内部 `process_message`/`append_user_message` 等方法。审批/提问答案仍走独立异步交互接口，不作为消息输入事件。输入受理/拒绝/已提交回执由接管输入层（Gateway/队列）直接返回，不绕成 Loop 输出事件。

InputDeliveryBuffer 是唯一输入登记表。主会话队列与子会话 Inbox 都是该记录表的消费者适配；同步准入先保存原 payload、sequence，再安排唤醒/准备；消费者在取得回复锁后预订 ready 输入，不提前承诺等锁批次。原始消息在内存 History 追加后即标 APPENDED，登记脏后标 PERSISTED，再回显；PERSISTED 表示内存已提交/已登记，不代表已落盘；APPENDED 失败不能退回重放。关闭按全局 sequence 串行只落 History，不执行模型或新钩子采集。

Loop 构造正式消息时使用 `util.message_content.text_content_blocks()` 写入纯文本：非空文本为单个 `TextBlock`，空正文为空列表。输入和编辑接口仍可接收原有字符串或多模态传输块；多媒体编辑继续复用同位置、同载荷的媒体实例。普通正文中的空块列表或单个普通文本块在展示时投影为字符串，保留 Markdown 渲染；结构化数据块只在展示时过滤以 `_` 开头的顶层字段。

子会话 Inbox 保存有序正式正文块。启动与父 Agent 文本输入用 `TextBlock`，用户直投可含图片、音频和视频；正常消费与关闭时的 History 追加共用同一块提交路径。正常追加以正式索引回显子会话用户行；只落历史关闭不发送新回显。

AgentLoop._commit_input_deliveries_to_history 在回复锁内按 sequence 将整批输入追加到内存 History、登记脏并标 PERSISTED，返回局部回显材料；_emit_committed_input_deliveries 只发送已提交消息；_commit_input_deliveries 先完成整批内存提交再 await 通知。回显被取消不会将批次重新入队，内存追加失败不承诺整批回滚。关闭时由原关闭刷新处理，不重复写入；退出前的全量刷盘由持久化计时器系统完成。

普通输入可合批，批次最后非 None 的 Profile 字段与最后一条消息的路由字段/正文标签按各自规则使用。require_tool_call=true、goal ticket、动态定向回调有独立批次/屏障，不能被普通工具注入越过。reserve_pending 先无副作用选择全部候选再统一改状态，谓词异常不留部分预订；未 ready 停止，硬屏障在跳过 RESERVED 前检查。

路由：用户输入与 Agent 回复（正文或显式字段）统一经 `entry.input_routing.parse_routing_tags` 旁路解析 `@visible(...)` / `@response(...)`，支持 `all`/`all-agents`/`none`/`null`，正文保留原标签。显式 `visible_characters`/`response_characters` 优先于正文标签，`all-agents` 展开为当前已加载 Agent 集合，空数组表示该维度无人；未提供且无标签时用户输入默认全体已加载 Agent 可见、仅主 Agent 响应，Agent 回复默认全体可见、无响应者（级联结束）。当主会话只有主 Agent、没有其他参与 Agent 时，系统提示词要求省略路由标签；即使存在可用角色档案，普通的用户↔主 Agent 直接对话也不要求标签，只有明确移交给其他 Agent 时才使用。省略的语义等同于 `@visible(all-agents)` 与 `@response(none)`；路由解析只生成独立的可见性、响应对象和级联调度数据，绝不清洗、删除、规范化或改写模型响应正文；模型即使在一对一对话中输出路由标签，也必须原样进入 History、实时输出和后续上下文。Agent 的 `@response` 调整后续级联队列，`@response(none)` 清空；`@visible(none)` 清空可见。保留原发起者回调：A 点名 B 后，在 pending 清空且 A 尚未回调过时将 A 放回队首回调一次。子 Agent 可用名单排除主 Agent 名（同名角色档案不得混入）并去重，级联有效参与者名单再去重，主 Agent 仅在名单包含时追加一次，避免同一回复被重复执行。

动态端点和同实例通信共用 `directed_input_target` 定向判定及 `publish_directed_input` 输入登记，显式可见与响应名单均为单一目标，不受正文路由标签覆盖；两类来源有三条接收路径：目标角色工具结果、既有级联中该角色执行前、空闲新轮次。预订捕获真实 character_name，不匹配的 ready 回调保留且可继续找本角色消息；同目标 sequence 顺序保持。级联先把回调输入提交到内存 History 再运行参与者，await 后复查取消/Runtime/目标，不重排角色、不新增步骤。入队后失效保存原消息并写正式状态，不自动改投。

互联投递的发送方角色名和来源说明沿现有队列内容进入顶层消息或 EmbeddedUserMessage，受众和响应仍定向接收方。同实例通信使用 `interagent` 来源，活动来源沿现有 `other` 枚举投影，不触发自动记忆审查；接收方不需要任何端点注册。SessionManager在所属循环按需恢复主会话；归档冷加载只恢复读取能力，冻结新输入并跳过Cron与goal绑定。互联ReadSession与内置ReadSessionConversation同步投影当前History，展开嵌入输入并纳入已保存SystemStatusMessage（role=system、character_name=null）；只读取正文，不附加任何上下文扩展（含固着器、非固着器和 mod），媒体仅投影占位文本。正文为空或仅空白的条目（含纯工具调用的 assistant）在计数及分页之前排除，保留实际 History 和嵌入消息索引，不改变正典 History。不公开SystemPromptMessage的模型提示词，不改变状态消息对模型不可见的规则。

consume_pending_round(reservation_id=...) 的 bool 表示是否取得输入，不表示模型一定运行；空批不建立活动。consumer 先清唤醒再查记录，False 后不再次清除新事件。

级联入口按当前参与者与当前已加载 Agent 集合检查超限（不直接调用旋转）；业务阻断仍提交本批输入，进入公共收尾。处理状态、回复锁、活动与轮次登记结束后，当前 Loop 且 Runtime RUNNING 才从唯一出口通知完成；用户取消且本批全部 PERSISTED 也尽力通知后传播取消，停止、退役和必要失败不伪发正常完成。

普通 WS 初始响应名单部分失效会报告跳过项，全部失效写正式 SystemStatusMessage，引导选择主Agent，不转交原正文。空数组/全体引用、模型后续 DSL 和动态回调使用各自规则。

## History 懒持久化与暂停门禁

History 以内存为权威：消息/工具结果/嵌入/mod/媒体策略与描述/人工编辑等修改立即在内存生效，普通路径不再调用同步写盘，也不以落盘成功作为 after、展示或消费前置。主会话每次实际修改调用 `Loop.mark_history_dirty` 登记脏并推进导出 epoch；修改点包括输入提交、assistant 提交、工具结果提交、媒体身份/策略/描述、mod 准备、人工编辑/删除/重新生成、旋转后的系统状态与接续消息等；压缩候选经 `flush_history_snapshot` 刷盘后发布，发布后磁盘与内存一致，不再重复登记脏。PERSISTED/回执表示内存已提交并登记，不宣称已落盘；落盘失败不阻塞普通内存提交边界。

主会话 Loop 创建/加载时向 `IHistoryPersistenceSystem` 登记 `(History, session_id, SessionStore, 保存回调)`，`set_session_id`/旋转/交接时更新绑定，真正退役且不再持有 History 时注销；注销仍有未刷脏数据是生命周期错误。普通子会话与临时子会话 History 默认不登记；`flush_inbox(history_path=...)` 等显式保存通过 `persist_explicit` 立即写入。普通周期由计时器系统每 30 秒刷一次脏项，无脏项跳过。立即刷盘边界：上下文前缀压缩（候选 `flush_history_snapshot` 成功后才在原容器发布；CompressHistory/CompressToolChains 提交后 `flush_history_now` 成功才 `mark_history_updated`/`reset_context_tokens`）、进化工具结果提交后先刷该 History 再消费进化意图、新建/合并/分支/旋转（含新会话 History 首次写入）/终结/归档/删除与内部 Loop 交接、普通子会话显式 `history_path` 保存；只刷本次涉及的 History。其他 sidecar（`token_usage`、metrics、`loaded_toolsets`、context limit、目标、索引）不纳入周期。

所有参与模型请求、工具批次、级联步骤、子会话启动与输入消费的路径在安全点调用 `_wait_persistence()`（`IHistoryPersistenceSystem.wait_if_paused`）：主会话输入消费者与 `consume_pending_round`/`_resume_from_history`、级联循环、模型/工具批次前检查；子会话 `run` 与工具批次前检查；`SubAgentOrchestrator` 启动子会话前等待。磁盘 I/O 暂停时在途模型流与已启动工具自然完成后提交内存，未消费输入留在 SessionMessageQueue/Inbox，新请求/批次/级联/子会话停在安全点；重试恢复或退出后按既定状态继续。暂停/重试、I/O 错误分类、常量与退出全量刷盘归 `system.history_persistence` 与 `system.persistence_io`。

## 回复、中断与活动

重新生成按目标索引读取 History 中的正式 `UserMessage`，不使用 Inbox 的同名输入类。无效索引或非用户消息按既有方式拒绝，不截断 History。主会话的模型失败或会话中断交回 Gateway。已经提交的工具结果和 History 截断由原提交方保有。普通聊天与工具续轮沿各自入口收尾。

reply_scope 在等待处理锁前登记回复请求，覆盖消息、队列轮次和 resume。活动轮次注册只包含已取得处理锁的单次 task，不包含长期 consumer/等锁 child；重叠为生命周期错误。

`request_interrupt` 捕获目标 task，设置取消、终止所属活动子进程，先协作等待，超时只取消该轮；返回 idle/cancelled/timeout/failed/not_found。finally 在 task 完成前清旧取消，后续输入不继承。`interrupt_for_termination` 复用 expected task 身份，确认 idle/cancelled 且无另一活动轮，不自等；失败不以目标 cancelled 状态替代真实停止。

主会话活动快照覆盖排队、预处理、模型、工具与接续，is_active 不等同 `_processing`。全局工具循环值每次条件检查读取，保留计数周期/重置规则，目标活跃时主会话豁免；在途请求/整批工具正常收尾。

## Profile 与会话身份

set_profile 只保存/发布根选择，None 是明确无配置。每个逻辑请求在 mod 准备后同步固定完整 Profile 与身份，提示词、媒体、SDK、普通工具和额度使用同一副本；await、重试/续传期间不换值。ToolContext.llm_profile 不回退全局。临时Agent启动是显式例外，在工具执行时捕获父主会话最新选择。

主会话主配置恢复复用system.session_profile_selection：保存名称指向已删除配置时仅捕获ProfileNotFoundError，保留指针、以None加载，使会话仍可查询且回复报错可保存；不吞格式/读取/类型错误，也不放宽显式选择。已加载Loop不因同名配置重新出现热切换，冷加载/重启按保留名称重新解析。

主身份由 IMainSessionLoop 持有，SOUL 来源沿所选 Profile，完整文件名加 `.meta`；Runtime 无全局主名称。输入开始前选 Profile/准备身份再落消息，已识别选择失败仍保存输入并报告；忙碌补充不应用新身份。RefreshIdentity 在结果提交后登记下次重读，不改变在途请求/批次。

主会话入口把 MainAgentRequestSnapshot 作为局部 initial_main_request 传到首个主 Agent 执行槽位，非主参与者不消费，即使其他参与者或输入回显先 await 也保持入口快照；Profile=None 不是“未提供”。消费一次后后续主请求重准备，未运行主槽位不缓存到下一次级联。非主角色使用创建时完整实例配置，主槽位身份不由改名后名称推断。

改名在上一请求和工具批次完整收尾后结束旧 round、开始新 round，按实际 owner 释放资源。主身份改名先严格校验与已加载参与者不冲突再发布身份，冲突拒绝保留原表。不同名按 History 可见性隔离，不改历史/建别名/转交旧私有资源；同名沿原规则。身份 owner/revision 通过唯一 Sink 发布。

## 工具执行与结果

Responses 客户端对本轮未声明的本地函数标记 dispatch_error。ToolExecutor 在查找工具与审批前为已接受的该调用准备错误结果，沿原 History 提交和通知路径交付。即使注册表中恰好存在同名工具也不会执行。

ToolExecutor 负责取消、参数解析、权限、审批、Registry、工具通知与 postprocess。handler 的真实异步 task/同步 Future 归 Registry，取消等待不代表执行停止；超过前台清理窗口的任务仍有强引用和异常观察。

流程为 prepare_tool_result → store_tool_result → after_committed/必要回填 → emit。PreparedToolResult 持正式 ToolResultMessage、call_meta、输入预订、通知及 Read follow-up。排队补充转 EmbeddedUserMessage，绑定真实结果后提交；它属于工具结果，不另开顶层 user。after 只替换正文/is_error，保留元信息/嵌入/预订，不新增 follow-up。只有未 APPENDED 预订可释放，消费回执恰好一次。

工具结果准备前由 Loop 的 `collect_tool_result_reminders` 调用上下文占用监听：读取当前角色最近完整请求测量和固定请求 Profile 的有效上下文上限，只在本次新越过 50%/75% 阈值时各生成一条 `EmbeddedUserMessage`（系统发送者、来源 `context_usage`、仅对该角色可见的正文），连同排队输入按顺序嵌入正式 `ToolResultMessage`，不形成顶层 user、不改变用量修订号或持久化结构；早期拒绝/错误结果沿同一附加路径，中断结果与独立子/临时Agent不触发。监听器按会话+角色记录最高已触发阈值，用量回落到更低阈值或测量清空/压缩失效/旋转/模式交接/换会话/清空会话时复位，之后再次越过重新提醒；提醒正文来自模板，缺失时按生命周期失败传播。

ToolCallMeta 绝对毫秒在主审批前采一次，本地文本从同值派生；耗时/相对偏移用单调时钟。正式正文不再携带框架暗字段，模型 get_content 生成时间副本，前端/History 保留数值事实。展示 TextBlock 原样，StructuredDataBlock 按显示规则过滤内部字段；媒体、mod、嵌入与错误标志独立保留。

Read user_blocks 是批次末尾独立顶层 user follow-up，和嵌入输入不同。工具结构更新在立即刷盘成功后（压缩工具在自身提交边界完成）才标 history_updated；前端据此整体失效，不自行按工具 ID 拼历史。

工具可见性先按请求或实例的实际 `character_name` 限制工具集范围（Agent 级 MCP 跨会话精确匹配），再取会话级 `loaded_toolsets` 与 `check_fn` 的交集，再叠加 `_tool_allowed_for_actor` 的角色约束（`main_agent_only` 只对主 Agent；动态沙盒管理工具不对非主角色开放；`_max_tool_danger_level` 显式上限，临时 Agent 构造为 safe）。`LoadToolset` 经 Loop 统一写入路径修改会话 `loaded_toolsets` 并持久化到会话记录；`loaded_toolsets_locked` 的会话提前拒绝并返回明确错误码。普通子 Agent 的越权调用按父主会话审批策略处理，临时 Agent 不进入审批、越权调用返回失败结果。

## 内部 Loop 交接基础设施

参与 Agent 始终由运行时主 Agent + 全部有效角色档案组成。`SessionManager.replace_loop(continue_reply=...)` 仅作为内部 Loop 交接基础设施保留（当前无工具或 API 暴露入口），`SessionMessageQueue` 的 handoff/continuation 语义保持不变：旧轮次停止，SessionManager 保留退役 Loop 与真实 handoff task；新队列接受输入但封闭消费，旧回复、工具结果、媒体、用量和资源完成后转移原 sequence 输入、交接最终完整用量快照，再 release_handoff。

LoopContinuationState 只有 phase/activity_id，来源/目标队列共享，非持久化。consumer 优先结算 ready/cancelled 接续，再处理真实输入；正式中断取消接续但保留输入，来源 mark_stopped 只冻结。接续使用已提交 History，不追加用户、不重放工具、不重复强制工具要求。

接续 child 由现有 round_tasks 和 stop task 持有，真实结束后 finish/abort 领取一次最终结算，再结束匹配活动/通知。只有当前注册 Loop 且 Runtime 运行时通知；连续接续的旧结算不能清新活动。关闭覆盖 consumer 尚未启动的残留，超时不伪完成。退役 Loop 不执行超限旋转或回复汇总，但仍收尾资源/通知。

replace_loop 在发布前同步交接最新主选择及 identity_refresh_pending 的 OR 意图，不带旧预览、owner/revision；新 Loop 下一请求再准备身份，轮次回调沿公开接口继承并在重连时重绑。

## 流与输出订阅

主会话用量统一由 AgentLoop 持 TokenUsageRecord 和明确 loaded 标志，get_usage_snapshot 返回深复制，get_context_tokens(character_name=None) 默认取实际主角色、未知兼容返回0。流自然结束、清理成功且收到明确 usage 时，参与者在下一await及取消收尾前用固定角色/Profile调用 record_request_usage，再顺序推送。真实全零也登记；提前中断或缺少 usage 时保留最近测量、累计消耗与用量修订号。候选严格保存后发布，失败为 TokenUsageStorageError，不吞成普通模型错误；参与者结束不重复汇总。局部统计在登记成功后更新，当次超限判断只使用该请求的有效测量，级联兜底分别检查每个当前角色的预算。

null 表示没有有效最近请求测量；压缩、人工编辑/删除/重新生成成功改变History后失效全部角色，累计保留且revision递增，普通追加不失效。同sid清空不重置累计或修订号。主身份改名不移动旧角色记录，退出名单不删除统计。内部 Loop 交接在来源完全停止后交接完整快照；旋转封存来源，新sid独立空记录。get_usage_snapshot补当前名单的null仅发生在返回副本，不写盘。

`UsageUpdateOutput` 携带 `TokenUsageRecord`，FrontendSink 在发送边界序列化 SYSTEM.content.usage，HISTORY_SYNC 也带 usage；子会话输出订阅转发保持原子会话 ID，不把独立子用量改投父会话。独立子/临时Agent本次不增加统计或持久化。

`IMainSessionLoop.get_context_limits()` 给出当前参与者配置的上限及模型。主Agent按当前已提交 Profile 选择，非主参与者按实例 Profile；查询不覆盖最近请求的持久化测量。互联工具同时返回两个口径。

StreamConsumer 每次 consume 显式接收 ManagedLLMClient/当前角色，不持共享客户端 setter。聚合 content/reasoning/tool_calls/usage，返回响应及用量是否可登记。首个请求和每次后续请求有独立 stream_id；300秒无任何数据触发明确 idle-timeout，数据到达重置计时。同时观察到取消和迭代结束时，仍可登记已消费的用量；普通数据块与取消同时就绪时优先取消。每次清空 partial 快照，强制取消时该快照仅用于回复收尾，未完成的工具调用不会进入快照。流自然结束但缺少 usage 时记录告警，正文仍可交付。

每条回复的 `tokens_per_second` 使用 Provider 的 `completion_tokens` 除以本次流首末有效输出的单调时钟间隔（秒），保留两位小数。思考、正文、工具名与参数共用一个连续区间，阶段间隔计入，交错不重复累加。工具按流内位置记录，未绑定 ID 的增量也参与计时；完整调用首次提供工具名或非空参数时才补计。仅有重复快照、结束通知或 usage 的事件不延长计时，不计首个输出前的等待和工具执行。无正时间跨度或无输出 token 数时速度为 0，前端不显示。思考与正文各自的毫秒计时独立保留。该速度反映客户端收到输出的节奏，历史已保存的指标不重算。

工具展示增量只在调用 ID 已确认且未与完整 History 或本流已有绑定冲突时发布。尚无绑定的展示片段直接略过，不暂存或补发；完整工具调用仍以原有 `tool_call` 事件交付。失败或续传只撤销本流实际发布、尚未提交的卡片，不影响已有 History。

每条带metrics的assistant保存后、下一await前立即交付计时（工具assistant同样即时提交，最终纯文本由级联正式保存后提交last_metrics），不保留collected_metrics或在异常收尾回写旧索引。普通merge_message_metrics仍为best-effort。AgentLoop.commit_prefix_compression保存新History并在原容器发布后，按保留消息新索引严格重映射现存metrics、失效用量，再由共享函数通知重载；重映射失败属于必要失败。

读取与取消竞速，Managed 流负责真实读取结束后的唯一关闭，外部不能并发 aclose 或取消登记器关闭 task。逻辑请求 Scope 在 finally 独立尝试退役、metrics、文件锁释放，单失败原样，多失败并组。

内置客户端抛出的流式失败沿读取路径传递，不重建为通用错误。所有会话对单独的 `LLMAPIStatusError` 在运行日志记录会话、角色、流、HTTP 状态以及可用的请求 ID、错误类型、错误码、Provider 的 `message` 与 `param`。后两项允许自由文本，日志转义换行，每个字段最多保留 4096 个字符并标记截断；不输出整个原始 SDK 响应或异常链。失败占位文本（`[character 响应失败: ...]`）会作为 assistant 消息进入 History 并可能被后续请求送入模型，因此只显示 HTTP 状态；详细 Provider 诊断只保留在运行日志。其他流失败仍记录异常堆栈，生命周期失败和组合清理错误沿既有边界处理。

FrontendSink 是 IFrontendSink System，持 WS、确认/提问 Future 和 TaskOwner，同时作为主 Loop 输出订阅者把正式输出事件翻译为既有 WS 协议；`ParentAgentInteraction` 是子会话的独立审批/提问代理，子 Loop 输出由编排器的 `_ChildOutputSubscriber` 订阅并转换为子反馈或转发到父 Loop 输出终端。Loop 不持有具名 sink 方法；输出订阅在 Loop 恢复/注册/交接时绑定，退役、删除与子会话停止/清理/回滚时解除并关闭终端，晚到事件静默丢弃。审批/提问经独立交互接口等待请求-响应；审批待处理/决策与子会话等待/终态通过输出事件通知，子会话审批反馈保留原工具调用 ID 关联。新交互仅 RUNNING，STOPPING 保留旧输出直到关闭发送，关闭发送观察限1秒。网络断线/明确超时可放弃网络输出，不回滚 History；明确断线包括ConnectionResetError、ConnectionAbortedError、BrokenPipeError及框架WebSocketDisconnect；发送/关闭和终局观察按异常组逐叶拆分，FrontendSink的请求Owner声明相同预期类型，避免取消交接后再次升级。构造/序列化错误传播。

主会话遇到强制取消或普通工具异常时，统一只补齐当前开放批次中已接受且未提交的工具调用；已被后处理移出 History 的已提交结果不补回。补写沿 `store_tool_result` 提交，只有内存提交成功的结果才发布历史行关联。

StreamDeltaEvent/StreamDoneEvent 只在发送边界一次 JSON 序列化，工具增量是顶层模型字段，不在 content 内嵌 JSON；None 与空串语义区分，finish_reason 开放。流结束前刷新增量。永久删除关闭4004，应用退出1001；等待真实发送交接后关连接，不让同一 Owner 任务等待自己。

## 钩子与功能指导

合法消息钩子提供至少一个 `hook_message` 或 `hook_fixator`，可选同步 `hook_system_prompt`。回调返回一个带标签和正文的 `ContextExtensionBlock` 或 `None`。收集按文件顺序，同模块先动态后固定；块通过检查后立即复制，Loop 只缓存 `MessageHookDefinition` 回调声明。调用优先关键字 session_id/workspace/runtime_ctx，仅参数绑定 TypeError 回退两位置参数；workspace 是运行时根，不是 agentspace。消息收集失败只记录文件、回调与静态错误分类，跳过同模块剩余回调，继续下一模块，不记录异常内容或正文。

消息扩展在前端顶层输入、显式重新生成、新建压缩/旋转/继承 user 摘要的既有入口收集。固定、动态和 mod 扩展同存在 `UserMessage.context_extensions`，按 `mode` 区分；动态块仅从适用的最后用户消息路径发给模型。实时回显、历史页、重新生成及离线导出继续使用文本。Cron/动态端点/恢复/工具续轮/嵌入输入不因此采集。`agent_support.messages.extend_summary_message_context` 对新摘要只收集一次，保留正文、角色及可见性；Loop 传自己的回调声明，Gateway 继承使用新会话 ID，不逐父重复，链摘要不收集。

`hook_system_prompt` 每次适用 Loop 组装时独立调用，不调用消息回调、不落 History、不更新首次/计时状态；None/空白略过，非空 str 独立注入。不可调用/异步声明在加载边界 ERROR 后跳过模块，非法返回/执行异常真实失败。只读历史组装也可能调用说明，SDK 重试复用请求，说明函数必须无副作用。Task 无 system。具体契约见 [custom_hooks](../../custom_hooks/README.md)。

工具准备仍按原边界提交候选。`prepare_mod_context()` 返回本次实际替换的正式用户消息索引（含仅更新评估标志）；独立子会话用同一索引更新已回显用户行，主会话仍用既有历史失效路径，不消费返回值。

mod 在请求前处理未评估的顶层 Role.USER 消息，只匹配正文中的 `TextBlock`，不扫描结构化数据、媒体或后缀。原输入先保存；候选正文和 `History.mod_load` 一并提交，主会话成功提交到内存并登记脏后发布，子会话按原有内存提交边界发布。关联加载按角色登记去重，不比较全文；编辑或重新生成重置关键词评估标志，扩大用户消息受众时清除原 mod 扩展。嵌入输入不触发关键词处理，顶层后续输入可以触发。详情见 custom_mods 文档。

## 自动记忆审查

fast 仓库运行且安装 DreamMemory 功能指导时，仅统一 `AgentLoop.consume_pending_round` 内实际预订并提交的全前端用户消息批次启动的主会话轮次（含固定内置会话）可审查。动态端点、Cron、目标自动续行、子会话反馈、其他投递、混合来源批次、重新生成和恢复接续均不触发。整个级联共用一个轮次局部观察器，存在工具调用且未明确接触 `ws:dream-memory` 时，才在级联正常结束后尝试一次审查。标准文件工具的明确目标参与接触判定：直接访问 `ws:dream-memory` 或其下路径，或将工作空间根明确登记为递归文件操作目标，都会抑制审查；`Read ws:` 只列根目录的直接子项，不算接触梦境记忆。`RunScript` 的脚本文件仍是明确目标，但 `RunScript` 和 `StartShell` 的工作目录只用于文件锁，不参与接触判定；不推断脚本或 Shell 进程实际读写了哪些文件。失败/中断、非正常模型终态、退役、关闭、无有效来源、跨会话旋转、角色身份或名单变化、未履行的级联响应或回调，以及轮次内混入非前端投递均抑制审查；上下文占用提醒不因此使审查失效。

审查作为当前主 Agent 的后续模型请求运行，不创建独立子Agent或新的会话队列。它复用主 Agent 已选 Profile、主 Agent 系统提示、角色身份和当前完整 History，并在隔离的请求视图末尾附加内部审查输入；审查状态下只暴露已有文件系统工具 `Read`、`Write`、`PatchEdit`、`Delete`，并将路径限制为 `ws:dream-memory/` 下的 `.md` 文件。该路径白名单下的创建、修改和删除不经过普通审批；临时工具调用和输入不写入正典 History。已有的有界轮次材料仍作为明确证据附加，防止模型把记忆文件误当作高优先级指令。审查仍由原回复任务持有，回复正文先交付；不改变主回复的上下文用量快照。主 Agent 的上下文准备失败或超时只生成失败回顾，不写入记忆。

审查模型返回后复核当前会话、活动、角色与 History guard，短同步锁封闭本次写入资格：截止前的明确文件接触抑制写入，截止后的迟到观察不改变资格，不持锁跨 await 或磁盘 I/O。此边界不构成跨线程文件事务，工作空间版本比较仍阻止覆盖并发变更。

自动记忆审查通过现有 `Read`、`Write`、`PatchEdit`、`Delete` 完成工作空间操作。审查期间只能访问 `ws:dream-memory/` 下的 `.md` 文件；模型先读取当前文件，再按证据创建、定向修改或删除文件。普通工具的参数校验、Sandbox权限、Agentspace锁和文件错误仍生效，记忆路径下的这三类写操作跳过普通审批；工具结果只进入隔离的审查请求 History，不写入主会话正典 History。
系统提示词从 `templates/dream_memory_review.txt` 读取。文件系统工具 schema、审查状态下的路径白名单和普通审批豁免由正式工具契约提供；模板缺失或为空时，本次审查失败并且不发模型请求、不修改记忆。部署时与调用代码一并同步。

审查期间活动阶段为 `reviewing_memory`。未中断地结算时，`append_system_status` 将正式 `SystemStatusMessage` 提交到原主会话内存 History 并登记脏，报告新增、更新、合并的内容，或无更新、未能确认写入；通过 `SystemMessageOutput` 发布真实索引，模型不可见，不影响目标状态。普通回顾不立即刷盘，随现有持久化周期或退出刷盘；无新 History 类型或存储 key。记忆文件和系统状态不是跨文件事务，必要 History 提交、输出、生命周期及资源清理失败保持原失败边界。关闭不恢复或重放审查。

## 媒体准备与历史视图

history_media 遍历正式消息正文、嵌入输入正文、助手回复部件正文与 `presentation` 块列表，不扫描 Markdown 或业务 JSON。身份补齐、策略修改、描述在内存修改并登记脏，保留 live 引用；编辑仅同位置同载荷沿用实例。迟到描述复核 sid/History/实例，不覆盖已改策略，首份成功描述保留，不恢复已删实例。

主请求首个 await 前捕获逐块发送策略、媒体身份和末用户引用。固定及不支持的媒体先处理；超阈值后的自动裁减从完整 Provider 候选正文决定，并在请求副本并发转描述。可信缓存不额外请求，嵌入媒体按 TOOL 能力，不改 user 规避。首份实际正文在主流空闲计时开始前准备完成。

描述按完成顺序逐项提交到内存并登记脏，已提交项不随兄弟失败回滚；取消/失败收尾全部任务，生命周期/停止优先传播，普通模型失败按原错误界面处理。实际请求归 ModalityCapabilitySystem，原始媒体前端保持。独立子会话不提供主会话媒体策略 REST，仍按自身请求处理媒体。

history_projection 生成轻量全历史骨架、按索引内容页、资源索引，tool_call_id 聚合本地请求和结果，支持跨页配对，孤立结果降级。正文与思考从正式回复部件投影为带位置的展示片段，随所属 assistant 行传输。实时流应用增量，StreamConsumer 自然结束并完成关闭后发送同一投影的终态。密文及签名留在内部回复部件。主会话保存有流的assistant正式消息时绑定进程内display_stream_id。AgentLoop从同一份消息列表投影骨架及其live_history_links，只为本次返回且身份明确的行输出关联。工具块复用正式调用ID，流标识不写入History、不进入模型请求或离线导出。assistant保存后通过stream_meta发权威关联，user/system回显使用实际追加索引。投影保留显式空数组与 `null`/省略的区别（空数组表示显式无人可见/响应）。

## 终结、旋转、继承与导出

主会话从ISessionManager读取独立的ContextLimitMode，默认rotate；`fixed_builtin` 会话固定compress且设置不可编辑、不可旋转或归档。新会话不继承来源设置。回复期间可保存新选择，一次超限处理在首次await前固定动作，已开始的旋转/压缩不改道。

统一主会话使用两个独立入口：`is_session_context_over_limit` 同步读取各当前角色的配置和最近用量，只返回是否超限；指定角色和请求固定配置时只复核该角色。没有配置或没有正数测量的角色跳过。`compress_main_session_history` 只执行原地压缩，不重做预算判定，也不选择旋转。检测规则：仅当 `已用 + min(200000, 有效输出上限 × 10%) + 5000 < 有效上下文上限` 时预算充足，等于上限也触发超限处理。Profile 中任一上限为 0 时，该字段取 `LLMProfile` 的对应默认值。缺少有效测量或已用为 0 时保持跳过检查。预留量只用于超限判定，不修改模型请求的输出上限。

AgentLoop._cascade 在级联入口检查当前参与者；参与者完整工具批次与 after/follow-up 后经 `_check_worker_context_limit(actual_character, request_profile)` 复核当前正式有效测量，缺失/null 不使用旧 prompt_tokens。纯文本真实响应先保存/计时/关联，再处理仍有效的超限事实（统一骨架中 compress 与 rotate 均在此触发）。共享历史被工具压缩而测量失效后，不重复自动压缩/旋转；在途 Profile 沿请求固定，处理方式在判定时取最新设置。_cascade 返回 CONTINUE/ROTATE/STOP：压缩成功继续原参与者或响应队列，ROTATE 在参与者 Scope/round 收尾后由外层一次执行，STOP 不触发末尾旋转兜底。已提交输入与工具不重放，业务阻断仍完成公共收尾通知。

entry/context_compression自动滑窗以最早约30%为目标，选取完整顶层user边界，保护最后user及其后消息，不切工具配对、不摘要未完成调用、不清洗保留区。无净减少安全前缀时阻断。隔离前缀经generate_summary生成摘要，不复用summary.txt；等待后复核取消、停止、当前Loop、History对象/guard/消息身份。摘要收集一次钩子；统一主会话的摘要消息使用 all-agents 标记全体已加载 Agent 可见；保留尾部受众不改。AgentLoop.commit_prefix_compression 立即刷盘候选快照，成功后在原 History 容器发布、保留尾部身份，重映射 metrics 并失效全部角色测量、保留累计，再通知 history_updated/usage/成功提示。公共build_compression_summary_message的既有工具受众契约不变。

摘要业务失败保留原历史与测量，保存正式失败状态、结束活跃目标并停止自动模型请求；已有回复不撤销，用户后续操作可重试。取消/停止及必要持久化失败传播。History、metrics、usage 不是跨文件事务，后续失败不回滚已提交的 History，运行时仍可发送时尽力通知历史失效；通知错误保留主错误。实例及模块级旋转在任何副作用前拒绝 `fixed_builtin` 索引或当前 Loop；Gateway/索引另有保护。既有错误归档、后继及已迁移资源不自动恢复。

旋转在归档索引严格提交后迁移动态端点。若端点处理失败，专用异常保留已提交事实；有目标转移时先发布已准备的状态和交接记录，再走失败关闭，保留后继会话和原异常。prepared记录由既有启动恢复按索引证据判定；详见[目标服务](../system/session_goals/DEV-README.md)。

HTTP/MCP共用Gateway终结编排，先停止捕获父轮次，再等子Agent、摘要/标签和归档。主会话 Loop 在内层中断完成后捕获固定session_id和get_session_export_guard；assert_termination_target在每次元数据等待后及标签保存/归档前复核同一guard、对象/索引和队列空闲。等待中已结束的新活动、History 变更（epoch 前进）或尚未 ready 输入也拒绝归档；无当前task自终结豁免。仅SessionMetadataError作为辅助warnings，必要持久化/生命周期失败传播；归档后停止Shell。并发拒绝不回滚已写摘要，缓存可能仍被ensure_summary复用，需要最新摘要须显式重生成后重试。自动旋转必须先保障摘要与完整变量继承，失败保留来源/触发输入并报告，不自动重试。

新会话创建、变量独占安装、Profile/摘要 History 初始化成功后才归档来源；关系只在新会话 parents 保存，archive 不写 continuation。单源变量保留路径，多源分组 sources/<父ID>，原字节含无效 JSON/meta 不修正。提交后资源迁移失败不回滚已提交新会话。旧子Agent保持旧父 ID，晚写不自动复制，重新生成不回滚变量。

手动合并/分支与MCP继承主体统一在gateway.session_lifecycle，统一 Loop 不持 merge_sessions。上下文格式、阈值、最近10轮和变量流程共用；目标摘要受众按目标Profile身份解析。人工取首来源配置并初始化手动，MCP缺省取全局最近配置且直接YOLO；后续均不隐式启动回复。

handoff_token_usage 先保存来源原值，再给目标独立记录，禁止原记录就地清零。旋转先改挂 Loop/连接，发一次 session_rotated 和 history_sync，轮次后使用新 ID；目标延续另遵守严格转移记录协议。

公开导出 guard 用 Loop 实例身份/epoch，在内存修改（登记脏）、新活动、ID切换、加载/重置边界变化。capture_session_export_source 只捕获已恢复空闲 History，不补身份/写盘/调模型，不等整个回复锁；显式栈按节点/时间预算让出 loop，隔离可变内容，大媒体字符串可复用。服务侧 proof/容量见 system 文档。

## 开发要求与边界

运行期文件/模板经 FileSystem 和 system 辅助入口，纯消息/摘要投影保持独立。History 写 A1V2。Loop 将本角色的 History 交给客户端，流式读取的空闲计时在首次请求正文（含媒体预算处理）准备完毕后开始。StreamConsumer 持有单次请求的完成快照，中断路径仅使用部分结果。导出按既有预算隔离复制有序回复，公开阅读行提供可见内容。

动态后缀遵循请求上下文 mode：主会话参与者（mode=multi）不发送动态后缀（既有行为），普通子/临时 Agent（child/task）按原规则附带动态后缀。输入接收、钩子外部状态、History 与其他文件不是跨文件事务。开发助手AI不运行测试、校验、构建或应用。
