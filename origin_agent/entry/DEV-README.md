# entry/ — Agent 主循环

本包协调输入、History、逻辑模型请求、工具审批/执行、反馈和回复收尾。长期服务由 Application 的接口槽位提供；Loop、Worker、执行器及 Sink 分别拥有自己的调用状态，不建立第二份全局服务。

## 模块与继承

| 模块/类 | 当前职责 |
|---|---|
| `base_agent_loop.py::BaseAgentLoop` | History、Inbox、取消、工具集、媒体、导出 guard、消息钩子和回复文件锁 |
| `BasePrivateChatAgentLoop` | 一对一循环的配置/提示词/工具模板，供 Parent/Sub 继承 |
| `IMainSessionLoop` | 主会话接口及共享轮次、中断、身份、接续实现；不继承 BaseAgentLoop |
| `parent_agent_loop.py` | 普通主会话，继承 BasePrivateChatAgentLoop 并实现 IMainSessionLoop |
| `colloquy_loop.py` | Parent 派生的随意聊聊，固定会话与工具集白名单 |
| `multi_agent_loop.py` | BaseAgentLoop + IMainSessionLoop，共享 History、参与档案和串行级联 |
| `multi_agent_worker.py` | 单参与者一次完整工具循环，局部客户端 Scope、StreamConsumer、ToolExecutor |
| `session_message_queue.py` | SessionMessageQueue，输入消费、轮次任务与 Loop handoff |
| `tool_executor.py` / 工具提交与后处理模块 | 审批、Registry 调用、正式结果、预订和 after 协调 |
| `stream_consumer.py` / `stream_history_link.py` | 流聚合/取消/计时和实时到正典行关联 |
| `session_manager.py` | Parent 持有的 LoopSessionManager，恢复、终结、旋转和用量交接 |
| `context_budget.py` | 主会话共用的同步超限检测，按当前参与角色或指定请求检查，不修改历史 |
| `context_compression.py` | 主会话共享自动滑窗压缩，局部候选准备、guard复核和提交后通知 |
| `agent_sink.py` | FrontendSink 与 ParentAgentSink 实现；抽象契约在 interface |
| `agent_support/`、`mod_context.py`、`input_routing.py`、`session_export.py` | 消息、媒体、摘要、投影、mod、定向输入和只读导出捕获 |

实际 Loop 类型通过只读 loop_type 返回 parent/multi/colloquy，不依赖索引。标题/标签/摘要模型调用归 SessionMetadataService，Loop 不自行选择另一套元数据客户端。

## 输入与 History 提交

InputDeliveryBuffer 是唯一输入登记表。同步准入先保存原 payload、sequence，再安排唤醒/准备；消费者在取得回复锁后预订 ready 输入，不提前承诺等锁批次。原始消息追加即标 APPENDED，严格保存后标 PERSISTED，再回显；APPENDED 失败不能退回重放。关闭按全局 sequence 串行只落 History，不执行模型或新钩子采集。

Loop 构造正式消息时使用 `util.message_content.text_content_blocks()` 写入纯文本：非空文本为单个 `TextBlock`，空正文为空列表。输入和编辑接口仍可接收原有字符串或多模态传输块；多媒体编辑继续复用同位置、同载荷的媒体实例。普通正文中的空块列表或单个普通文本块在展示时投影为字符串，保留 Markdown 渲染；结构化数据块只在展示时过滤以 `_` 开头的顶层字段。

子会话 Inbox 保存有序正式正文块。启动与父 Agent 文本输入用 `TextBlock`，用户直投可含图片、音频和视频；正常消费与关闭时的 History 追加共用同一块提交路径。正常追加以正式索引回显子会话用户行；只落历史关闭不发送新回显。

Base._persist_input_deliveries 在回复锁内按 sequence 同步保存整批并返回局部回显材料，_emit_persisted_input_deliveries 只发送已保存消息；_commit_input_deliveries 先完成整批保存再 await 通知。回显被取消不会将批次重新入队，必要保存失败不承诺整批回滚。入轮超限处理被用户取消时，仍运行且未退役的 Parent 同步保存本批再传播取消；关闭时由原关闭刷新处理，不重复写入。

普通输入可合批，批次最后非 None 的 Profile/响应字段按各自规则使用。require_tool_call=true、goal ticket、动态定向回调有独立批次/屏障，不能被普通工具注入越过。reserve_pending 先无副作用选择全部候选再统一改状态，谓词异常不留部分预订；未 ready 停止，硬屏障在跳过 RESERVED 前检查。

动态回调有三条接收路径：目标角色工具结果、既有级联中该角色执行前、空闲新轮次。预订捕获真实 character_name，不匹配的 ready 回调保留且可继续找本角色消息；同目标 sequence 顺序保持。级联先严格提交回调再构造 Worker，await 后复查取消/Runtime/目标，不重排角色、不新增步骤。入队后失效保存原消息并写正式状态，不自动改投。

互联投递的发送方角色名和来源说明沿现有队列内容进入顶层消息或 EmbeddedUserMessage，受众和响应仍定向接收方。SessionManager在所属循环按需恢复主会话；归档冷加载只恢复读取能力，冻结新输入并跳过Cron、goal绑定和Multi名单写回。互联ReadSession同步投影当前History，展开嵌入输入并纳入已保存SystemStatusMessage（role=system、character_name=null），保留对话适用后缀，媒体仅投影占位文本；不公开SystemPromptMessage的模型提示词，不改变状态消息对模型不可见的规则。

run_pending_round(reservation_id=...) 的 bool 表示是否取得输入，不表示模型一定运行；空批不建立活动。consumer 先清唤醒再查记录，False 后不再次清除新事件。

Parent 队列通过 _check_over_limit_before_process 多态入口处理超限，不直接调用旋转。业务阻断仍提交本批输入，进入公共收尾。处理状态、回复锁、活动与轮次登记结束后，当前 Loop 且 Runtime RUNNING 才从唯一出口通知完成；用户取消且本批全部 PERSISTED 也尽力通知后传播取消，停止、退役和必要失败不伪发正常完成。

普通 WS 初始响应名单部分失效会报告跳过项，全部失效写正式 SystemStatusMessage，引导选择主Agent，不转交原正文。空数组/全体引用、模型后续 DSL 和动态回调使用各自规则。

## 回复、中断与活动

重新生成按目标索引读取 History 中的正式 `UserMessage`，不使用 Inbox 的同名输入类。无效索引或非用户消息按既有方式拒绝，不截断 History。重新生成的主 Agent 和 Multi 将模型失败或会话中断交回 Gateway。已经提交的工具结果和 History 截断由原提交方保有。普通聊天与工具续轮沿各自入口收尾。

reply_scope 在等待处理锁前登记回复请求，覆盖消息、队列轮次和 resume。活动轮次注册只包含已取得处理锁的单次 task，不包含长期 consumer/等锁 child；重叠为生命周期错误。

`request_interrupt` 捕获目标 task，设置取消、终止所属活动子进程，先协作等待，超时只取消该轮；返回 idle/cancelled/timeout/failed/not_found。finally 在 task 完成前清旧取消，后续输入不继承。`interrupt_for_termination` 复用 expected task 身份，确认 idle/cancelled 且无另一活动轮，不自等；失败不以目标 cancelled 状态替代真实停止。

主会话活动快照覆盖排队、预处理、模型、工具与接续，is_active 不等同 `_processing`。全局工具循环值每次条件检查读取，保留计数周期/重置规则，目标活跃时主会话豁免；在途请求/整批工具正常收尾。

## Profile 与会话身份

set_profile 只保存/发布根选择，None 是明确无配置。每个逻辑请求在 mod 准备后同步固定完整 Profile 与身份，提示词、媒体、SDK、普通工具和额度使用同一副本；await、重试/续传期间不换值。ToolContext.llm_profile 不回退全局。临时Agent启动是显式例外，在工具执行时捕获父主会话最新选择。

Parent及Multi主配置恢复复用system.session_profile_selection：保存名称指向已删除配置时仅捕获ProfileNotFoundError，保留指针、以None加载，使会话仍可查询且回复报错可保存；不吞格式/读取/类型错误，也不放宽显式选择。已加载Loop不因同名配置重新出现热切换，冷加载/重启按保留名称重新解析。

主身份由 IMainSessionLoop 持有，SOUL 来源沿所选 Profile，完整文件名加 `.meta`；Runtime 无全局主名称。输入开始前选 Profile/准备身份再落消息，已识别选择失败仍保存输入并报告；忙碌补充不应用新身份。RefreshIdentity 在结果提交后登记下次重读，不改变在途请求/批次。

Multi 入口把 MainAgentRequestSnapshot 作为局部 initial_main_request 传到首个主槽位，非主不消费，即使其他参与者或输入回显先 await 也保持入口快照；Profile=None 不是“未提供”。消费一次后后续主请求重准备，未运行主槽位不缓存到下一次级联。非主角色使用创建时完整实例配置，主槽位身份不由改名后名称推断。

改名在上一请求和工具批次完整收尾后结束旧 round、开始新 round，按实际 owner 释放资源。Multi 先严格保存候选名单再发布身份，冲突拒绝保留原表。不同名按 History 可见性隔离，不改历史/建别名/转交旧私有资源；同名沿原规则。身份 owner/revision 通过唯一 Sink 发布。

## 工具执行与结果

Responses 客户端对本轮未声明的本地函数标记 dispatch_error。ToolExecutor 在查找工具与审批前为已接受的该调用准备错误结果，沿原 History 提交和通知路径交付。即使注册表中恰好存在同名工具也不会执行。

ToolExecutor 负责取消、参数解析、权限、审批、Registry、工具通知与 postprocess。handler 的真实异步 task/同步 Future 归 Registry，取消等待不代表执行停止；超过前台清理窗口的任务仍有强引用和异常观察。

流程为 prepare_tool_result → store_tool_result → after_committed/必要回填 → emit。PreparedToolResult 持正式 ToolResultMessage、call_meta、输入预订、通知及 Read follow-up。排队补充转 EmbeddedUserMessage，绑定真实结果后提交；它属于工具结果，不另开顶层 user。after 只替换正文/is_error，保留元信息/嵌入/预订，不新增 follow-up。只有未 APPENDED 预订可释放，消费回执恰好一次。

ToolCallMeta 绝对毫秒在主审批前采一次，本地文本从同值派生；耗时/相对偏移用单调时钟。正式正文不再携带框架暗字段，模型 get_content 生成时间副本，前端/History 保留数值事实。展示 TextBlock 原样，StructuredDataBlock 按显示规则过滤内部字段；媒体、mod、嵌入与错误标志独立保留。

Read user_blocks 是批次末尾独立顶层 user follow-up，和嵌入输入不同。进入/退出模式的旧 Loop 在返回前严格保存已执行前缀 follow-up，失败不启动新模型。工具结构更新保存成功后才标 history_updated；前端据此整体失效，不自行按工具 ID 拼历史。

## 模式切换与接续

EnterMultiAgent/ExitMultiAgent 在结果保存后的 after 请求 replace_loop(continue_reply=True)，旧轮次停止，SessionManager 保留退役 Loop 与真实 handoff task。新队列接受输入但封闭消费，旧回复、工具结果、媒体、用量和资源完成后转移原 sequence 输入、交接最终完整用量快照，再 release_handoff。

LoopContinuationState 只有 phase/activity_id，来源/目标队列共享，非持久化。consumer 优先结算 ready/cancelled 接续，再处理真实输入；正式中断取消接续但保留输入，来源 mark_stopped 只冻结。接续使用已提交 History，不追加用户、不重放工具、不重复强制工具要求。自动 Multi 先主Agent再级联，手动 resume 仍以全体初始响应。

接续 child 由现有 round_tasks 和 stop task 持有，真实结束后 finish/abort 领取一次最终结算，再结束匹配活动/通知。只有当前注册 Loop 且 Runtime 运行时通知；连续切换的旧结算不能清新活动。关闭覆盖 consumer 尚未启动的残留，超时不伪完成。退役 Multi 不执行超限旋转或回复汇总，但仍收尾资源/通知。

replace_loop 在发布前同步交接最新主选择及 identity_refresh_pending 的 OR 意图，不带旧预览、owner/revision，不在切换时读 meta。新 Loop 下一请求再准备身份，轮次回调沿公开接口继承并在重连时重绑。

## 流与 Sink

主会话用量统一由 BaseAgentLoop 持 TokenUsageRecord 和明确 loaded 标志，get_usage_snapshot 返回深复制，get_context_tokens(character_name=None) 默认取实际主角色、未知兼容返回0。流自然结束、清理成功且收到明确 usage 时，Parent 与 Multi Worker 在下一await及取消收尾前用固定角色/Profile调用 record_request_usage，再顺序推送。真实全零也登记；提前中断或缺少 usage 时保留最近测量、累计消耗与用量修订号。候选严格保存后发布，失败为 TokenUsageStorageError，不吞成普通模型错误；Worker 结束不重复汇总。Worker 局部统计在登记成功后更新，当次超限判断只使用该请求的有效测量，Multi 兜底分别检查每个当前角色的预算。

null 表示没有有效最近请求测量；压缩、人工编辑/删除/重新生成成功改变History后失效全部角色，累计保留且revision递增，普通追加不失效。同sid清空不重置累计或修订号。主身份改名不移动旧角色记录，退出名单不删除统计。模式切换来源完全停止后交接完整快照；旋转封存来源，新sid独立空记录。get_usage_snapshot补当前名单的null仅发生在返回副本，不写盘。

IAgentSink.emit_usage_update(session_id, usage: TokenUsageRecord) 传正式模型，FrontendSink在发送边界序列化SYSTEM.content.usage，HISTORY_SYNC也带usage；ParentAgentSink保持原子会话ID，不把独立子用量改投父会话。独立子/临时Agent本次不增加统计或持久化。

`IMainSessionLoop.get_context_limits()` 给出当前参与者配置的上限及模型。主Agent按当前已提交 Profile 选择，非主Multi参与者按实例 Profile；查询不覆盖最近请求的持久化测量。互联工具同时返回两个口径。

StreamConsumer 每次 consume 显式接收 ManagedLLMClient/当前角色，不持共享客户端 setter。聚合 content/reasoning/tool_calls/usage，返回响应及用量是否可登记。首个请求和每次后续请求有独立 stream_id；300秒无任何数据触发明确 idle-timeout，数据到达重置计时。同时观察到取消和迭代结束时，仍可登记已消费的用量；普通数据块与取消同时就绪时优先取消。每次清空 partial 快照，强制取消时该快照仅用于回复收尾，未完成的工具调用不会进入快照。流自然结束但缺少 usage 时记录告警，正文仍可交付。

每条回复的 `tokens_per_second` 使用 Provider 的 `completion_tokens` 除以本次流首末有效输出的单调时钟间隔（秒），保留两位小数。思考、正文、工具名与参数共用一个连续区间，阶段间隔计入，交错不重复累加。工具按流内位置记录，未绑定 ID 的增量也参与计时；完整调用首次提供工具名或非空参数时才补计。仅有重复快照、结束通知或 usage 的事件不延长计时，不计首个输出前的等待和工具执行。无正时间跨度或无输出 token 数时速度为 0，前端不显示。思考与正文各自的毫秒计时独立保留。该速度反映客户端收到输出的节奏，历史已保存的指标不重算。

工具展示增量只在调用 ID 已确认且未与完整 History 或本流已有绑定冲突时发布。尚无绑定的展示片段直接略过，不暂存或补发；完整工具调用仍以原有 `tool_call` 事件交付。失败或续传只撤销本流实际发布、尚未提交的卡片，不影响已有 History。

Parent在每条带metrics的assistant保存后、下一await前立即交付计时；Multi工具assistant同样即时提交，最终纯文本由级联正式保存后提交last_metrics，不保留collected_metrics或在异常收尾回写旧索引。普通merge_message_metrics仍为best-effort。Base.commit_prefix_compression保存新History并在原容器发布后，按保留消息新索引严格重映射现存metrics、失效用量，再由共享函数通知重载；重映射失败属于必要失败。

读取与取消竞速，Managed 流负责真实读取结束后的唯一关闭，外部不能并发 aclose 或取消登记器关闭 task。逻辑请求 Scope 在 finally 独立尝试退役、metrics、文件锁释放，单失败原样，多失败并组。

内置客户端抛出的流式失败沿读取路径传递，不重建为通用错误。普通主会话（含随意聊聊）和多Agent模式对单独的 `LLMAPIStatusError` 记录会话、角色、流、HTTP 状态以及可用的请求 ID、错误类型、错误码、Provider 的 `message` 与 `param`。后两项允许自由文本，日志转义换行，每个字段最多保留 4096 个字符并标记截断；不输出整个原始 SDK 响应或异常链。该诊断只进入运行日志，前端和已保存的系统状态仍只显示 HTTP 状态。其他流失败仍记录异常堆栈，生命周期失败和组合清理错误沿既有边界处理。

FrontendSink 是 IFrontendSink System，持 WS、确认/提问 Future 和 TaskOwner；ParentAgentSink 是普通 IAgentSink 实现，转发子反馈/审批。新交互仅 RUNNING，STOPPING 保留旧输出直到关闭发送，关闭发送观察限1秒。网络断线/明确超时可放弃网络输出，不回滚 History；明确断线包括ConnectionResetError、ConnectionAbortedError、BrokenPipeError及框架WebSocketDisconnect；发送/关闭和终局观察按异常组逐叶拆分，FrontendSink的请求Owner声明相同预期类型，避免取消交接后再次升级。构造/序列化错误传播。

主会话与 Multi 遇到强制取消或普通工具异常时，统一只补齐当前开放批次中已接受且未提交的工具调用；已被后处理移出 History 的已提交结果不补回。补写沿 `store_tool_result` 提交，只有保存成功的结果才发布历史行关联。

StreamDeltaEvent/StreamDoneEvent 只在发送边界一次 JSON 序列化，工具增量是顶层模型字段，不在 content 内嵌 JSON；None 与空串语义区分，finish_reason 开放。流结束前刷新增量。永久删除关闭4004，应用退出1001；等待真实发送交接后关连接，不让同一 Owner 任务等待自己。

## 钩子与功能指导

合法消息钩子提供至少一个 `hook_message` 或 `hook_fixator`，可选同步 `hook_system_prompt`。回调返回一个带标签和正文的 `ContextExtensionBlock` 或 `None`。收集按文件顺序，同模块先动态后固定；块通过检查后立即复制，Loop 只缓存 `MessageHookDefinition` 回调声明。调用优先关键字 session_id/workspace/runtime_ctx，仅参数绑定 TypeError 回退两位置参数；workspace 是运行时根，不是 agentspace。消息收集失败只记录文件、回调与静态错误分类，跳过同模块剩余回调，继续下一模块，不记录异常内容或正文。

消息扩展在前端顶层输入、显式重新生成、新建压缩/旋转/继承 user 摘要的既有入口收集。固定、动态和 mod 扩展同存在 `UserMessage.context_extensions`，按 `mode` 区分；动态块仅从适用的最后用户消息路径发给模型。实时回显、历史页、重新生成及离线导出继续使用文本。Cron/动态端点/恢复/工具续轮/嵌入输入不因此采集。`agent_support.messages.extend_summary_message_context` 对新摘要只收集一次，保留正文、角色及可见性；Loop 传自己的回调声明，Gateway 继承使用新会话 ID，不逐父重复，链摘要不收集。

`hook_system_prompt` 每次适用 Loop 组装时独立调用，不调用消息回调、不落 History、不更新首次/计时状态；None/空白略过，非空 str 独立注入。不可调用/异步声明在加载边界 ERROR 后跳过模块，非法返回/执行异常真实失败。只读历史组装也可能调用说明，SDK 重试复用请求，说明函数必须无副作用。Task 无 system。具体契约见 [custom_hooks](../../custom_hooks/README.md)。

工具准备仍按原边界提交候选。`prepare_mod_context()` 返回本次实际替换的正式用户消息索引（含仅更新评估标志）；独立子会话用同一索引更新已回显用户行，主会话仍用既有历史失效路径，不消费返回值。

mod 在请求前处理未评估的顶层 Role.USER 消息，只匹配正文中的 `TextBlock`，不扫描结构化数据、媒体或后缀。原输入先保存；候选正文和 `History.mod_load` 一并提交，主会话成功保存后发布，子会话按原有内存提交边界发布。关联加载按角色登记去重，不比较全文；编辑或重新生成重置关键词评估标志，扩大用户消息受众时清除原 mod 扩展。嵌入输入不触发关键词处理，顶层后续输入可以触发。详情见 custom_mods 文档。

## 自动记忆审查

fast 仓库运行且安装 DreamMemory 功能指导时，只有由前端发送的用户消息启动的普通主会话、随意聊聊及多Agent主会话轮次才可审查。以取得回复锁后实际预订的输入批次为准，批次必须全部来自前端；动态端点、Cron、目标自动续行、子会话反馈、其他投递、混合来源批次、重新生成和恢复接续均不触发。符合来源要求的轮次在回复正式保存后，若进入过工具调用且未明确接触 `ws:dream-memory`，使用主会话已提交的 Profile 最多审查一次；多Agent整次级联共用一次判定。失败/中断、退役、关闭、无有效来源或跨会话旋转的轮次不写入；共享路径接触依据标准文件工具的显式路径和同轮文件访问登记，不猜测 Shell 或外部进程的 I/O。

审查仍由原回复任务持有，回复正文先交付；不新建队列、System、子会话或模型工具循环。审查只交付有界的本轮可用对话文字、工具名和五个记忆摘要，不扫描其他会话，不发送参数、工具结果或原始媒体。每次最多维护一个区域：优先原位更新或合并与本轮相关的既有条目，仅独立新事实才追加。模型只能选中已提供行号的独立条目，最多把八条合成一条；标题、引用路径、复杂 Markdown 与未选中内容不改。工作空间版本比较仍阻止覆盖并发变更。话题和事件由程序写入带时区的记录时间与来源主会话 ID，合并保留原有来源；旧条目缺失时间不回填，已知事件日期与截止日期仍保留在正文。辅助调用不会替换主回复的上下文用量快照。

系统提示词从 `templates/dream_memory_review.txt` 读取；可合并条数和正文长度通过模板占位符取自与校验共用的常量。模板缺失、为空或缺少所需占位符时，本次审查失败并且不发模型请求、不写记忆。部署时与调用代码一并同步。

审查期间活动阶段为 `reviewing_memory`。未中断地结算时，已保存的 `SystemStatusMessage` 报告新增、更新、合并的内容，或无更新、未能确认写入，模型不可见；无新 History 类型或存储 key。记忆文件和系统状态不是跨文件事务，History 必要保存错误保持原失败边界。关闭不恢复或重放审查。

## 媒体准备与历史视图

history_media 遍历正式消息正文、嵌入输入正文、助手回复部件正文与 `presentation` 块列表，不扫描 Markdown 或业务 JSON。身份补齐、开关、描述先保存候选再更新原块，保留 live 引用；编辑仅同位置同载荷沿用实例。迟到描述复核 sid/History/实例，采用最新开关，成功缓存 first-success-wins，不恢复已删实例。

主请求首个 await 前捕获开关、媒体身份和末用户引用，必要能力探测后用请求级 TaskGroup 并发处理全部可见媒体，无固定并发上限；按原位置组装，不把文字副本写回正典。直传/可信缓存不额外请求，关闭媒体优先可信描述、单跳转发或明确不可用占位；全关闭不探测主模型，嵌入媒体按 TOOL 能力，不改 user 规避。

描述按完成顺序逐项同步保存，已保存项不随兄弟失败回滚；取消/失败收尾全部任务，生命周期/停止优先传播，普通模型失败按原错误界面处理。实际请求归 ModalityCapabilitySystem，原始媒体前端保持。独立子会话不提供主会话媒体开关 REST，也不扩展本并发控制范围。

history_projection 生成轻量全历史骨架、按索引内容页、资源索引，tool_call_id 聚合本地请求和结果，支持跨页配对，孤立结果降级。正文与思考从正式回复部件投影为带位置的展示片段，随所属 assistant 行传输。实时流应用增量，StreamConsumer 自然结束并完成关闭后发送同一投影的终态。密文及签名留在内部回复部件。主会话保存有流的assistant正式消息时绑定进程内display_stream_id。BaseAgentLoop从同一份消息列表投影骨架及其live_history_links，只为本次返回且身份明确的行输出关联。工具卡复用正式调用ID，流标识不写入History、不进入模型请求或离线导出。assistant保存后通过stream_meta发权威关联，user/system回显使用实际追加索引。

## 终结、旋转、继承与导出

普通和多Agent主会话从ISessionManager读取独立的ContextLimitMode，默认rotate；Colloquy固定compress，固定ID永不旋转或归档。同sid模式切换保留设置，新会话不继承。回复期间可保存新选择，一次超限处理在首次await前固定动作，已开始的旋转/压缩不改道。

普通主会话、多 Agent 主会话及随意聊聊使用两个独立入口：`is_session_context_over_limit` 同步读取各当前角色的配置和最近用量，只返回是否超限；指定角色和请求固定配置时只复核该角色。没有配置或没有正数测量的角色跳过。`compress_main_session_history` 只执行原地压缩，不重做预算判定，也不选择旋转。检测规则：仅当 `已用 + min(200000, 有效输出上限 × 10%) + 5000 < 有效上下文上限` 时预算充足，等于上限也触发超限处理。Profile 中任一上限为 0 时，该字段取 `LLMProfile` 的对应默认值。缺少有效测量或已用为 0 时保持跳过检查。预留量只用于超限判定，不修改模型请求的输出上限。

Parent 在入口和完整工具批次后检查；_check_over_limit_after_response 只在 compress 时于纯文本保存/计时/关联后检查，默认 rotate 不增加该触发时机。Colloquy 继承此路径。

Multi 级联入口检查当前参与者；Worker完整工具批次与after/follow-up后，经on_context_limit(actual_character, request_profile)复核当前正式有效测量，缺失/null不使用旧prompt_tokens。纯文本真实响应先保存/计时/关联再处理仍有效的超限事实。共享历史被工具压缩而测量失效后，不重复自动压缩/旋转；在途Profile沿请求固定，处理方式在判定时取最新设置。_cascade返回CONTINUE/ROTATE/STOP：压缩成功继续原Worker或DSL响应队列，ROTATE在Worker Scope/round收尾后由外层一次执行，STOP不触发末尾旋转兜底。已提交输入与工具不重放，业务阻断仍完成公共收尾通知。

entry/context_compression自动滑窗以最早约30%为目标，选取完整顶层user边界，保护最后user及其后消息，不切工具配对、不摘要未完成调用、不清洗保留区。无净减少安全前缀时阻断。隔离前缀经generate_summary生成摘要，不复用summary.txt；等待后复核取消、停止、当前Loop、History对象/guard/消息身份。摘要收集一次钩子，普通/随意聊聊仅主Agent可见，Multi使用all-agents标记全体可见；保留尾部受众不改。Base.commit_prefix_compression严格保存候选后在原History容器发布、保留尾部身份，严格重映射metrics并失效全部角色测量、保留累计，再通知history_updated/usage/成功提示。公共build_compression_summary_message的既有工具受众契约不变。

摘要业务失败保留原历史与测量，保存正式失败状态、结束活跃目标并停止自动模型请求；已有回复不撤销，用户后续操作可重试。取消/停止及必要持久化失败传播。History、metrics、usage 不是跨文件事务，后续失败不回滚已保存 History，运行时仍可发送时尽力通知历史失效；通知错误保留主错误。实例及模块级旋转在任何副作用前拒绝固定 ID、实际或索引 colloquy 类型，Gateway/索引另有保护。既有错误归档、后继及已迁移资源不自动恢复。

旋转在归档索引严格提交后迁移动态端点。若端点处理失败，专用异常保留已提交事实；有目标转移时先发布已准备的状态和交接记录，再走失败关闭，保留后继会话和原异常。prepared记录由既有启动恢复按索引证据判定；详见[目标服务](../system/session_goals/DEV-README.md)。

HTTP/MCP共用Gateway终结编排，先停止捕获父轮次，再等子Agent、摘要/标签和归档。Parent/Multi在内层中断完成后捕获固定session_id和get_session_export_guard；assert_termination_target在每次元数据等待后及标签保存/归档前复核同一guard、对象/索引和队列空闲。等待中已结束的新活动、History保存或尚未ready输入也拒绝归档；无当前task自终结豁免。仅SessionMetadataError作为辅助warnings，必要持久化/生命周期失败传播；归档后停止Shell。并发拒绝不回滚已写摘要，缓存可能仍被ensure_summary复用，需要最新摘要须显式重生成后重试。自动旋转必须先保障摘要与完整变量继承，失败保留来源/触发输入并报告，不自动重试。

新会话创建、变量独占安装、Profile/摘要 History 初始化成功后才归档来源；关系只在新会话 parents 保存，archive 不写 continuation。单源变量保留路径，多源分组 sources/<父ID>，原字节含无效 JSON/meta 不修正。提交后资源迁移失败不回滚已提交新会话。旧子Agent保持旧父 ID，晚写不自动复制，重新生成不回滚变量。

手动合并/分支与MCP继承主体统一在gateway.session_lifecycle，Base不再持merge_sessions。上下文格式、阈值、最近10轮和变量流程共用；目标摘要受众按目标Profile身份解析。人工取首来源配置并初始化手动，MCP缺省取全局最近配置且直接YOLO；后续均不隐式启动回复。

handoff_token_usage 先保存来源原值，再给目标独立记录，禁止原记录就地清零。旋转先改挂 Loop/连接，发一次 session_rotated 和 history_sync，轮次后使用新 ID；目标延续另遵守严格转移记录协议。

公开导出 guard 用 Loop 实例身份/epoch，在保存、新活动、ID切换、加载/重置边界变化。capture_session_export_source 只捕获已恢复空闲 History，不补身份/写盘/调模型，不等整个回复锁；显式栈按节点/时间预算让出 loop，隔离可变内容，大媒体字符串可复用。服务侧 proof/容量见 system 文档。

## 开发要求与边界

运行期文件/模板经 FileSystem 和 system 辅助入口，纯消息/摘要投影保持独立。History 写 A1V1。Loop 将本角色的 History 交给客户端，流式读取的空闲计时在上下文预备完毕后开始。StreamConsumer 持有单次请求的完成快照，中断路径仅使用部分结果。导出按既有预算隔离复制有序回复，公开阅读行提供可见内容。

动态后缀仍遵守各 Loop 的实际最后用户消息路径，Multi 的既有发送缺口不能宣称已补齐。输入接收、钩子外部状态、History 与其他文件不是跨文件事务。开发助手AI不运行测试、校验、构建或应用。
