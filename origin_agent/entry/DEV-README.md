# entry/ — Agent 主循环

## 用户初始响应角色失效反馈（2026-11-09）

MultiAgentLoop.run_pending_round在选择本轮最后非None响应字段时保留来源；仅实际采用普通ws初始名单时为_cascade开启report_unavailable_initial。过滤后部分失效明确报告跳过项，全部无效写正式SystemStatusMessage引导用户选择主Agent后沿原空级联返回，不自动转交原消息。状态模板集中entity/constant/input_targets.py。

默认空数组、全体引用、模型DSL后续级联、动态端点专有失效处理、Parent输入消费、工具预订、模式切换接续及关闭落历史保持。无History/easysave版本变化。当前仅源码实施和只读审阅，未运行导入、校验、构建或应用；配套部署与人工验收见任务2026-11-09_4。

## 钩子系统提示词契约（2026-11-09）

合法消息hook新增可选同步`hook_system_prompt(session_id="", workspace="", **kwargs)`，与消息扩展走两条独立管线。`load_message_hooks`按原文件排序和合法消息条件发现，将文件名及tag/message/fixator/system_prompt回调保存为`entity.puretype.MessageHookDefinition`；`BaseAgentLoop._message_hooks_cache`持有`list[MessageHookDefinition] | None`，首次消息或说明收集时加载，后续仅复用声明。动态发现允许探测外部可选导出，业务阶段固定字段显式访问，不保存说明文本、请求或服务实例。

`collect_hook_system_prompts(hooks, session_id, workspace, runtime_ctx=None) -> list[str]`只调用可选说明回调，完全不执行tag/message/fixator。沿既有关键字优先、仅参数绑定TypeError才回退两位置参数的调用规则；内部TypeError不重试。None/空白略过，非空str去首尾空白后各是一个system段落；不套用户后缀标签、不合并去重。非法返回抛含文件名的TypeError，原生coroutine拒绝前关闭；异步定义或存在但不可调用的新属性沿原ERROR加载边界跳过模块。说明执行异常不捕获或伪装空结果；旧消息收集的WARNING后跳过策略保持。

Base新增`_collect_hook_system_prompts()`复用缓存，显式提供当前Loop的session_id、RuntimeContext.workspace及runtime_ctx。Parent在mod目录后、目标状态前追加；Colloquy继承，不增加覆写。Multi在每次`_run_single_agent`的request_provider中、主/非主分支合流且动态空间之后、最终轮说明之前追加；所有参与者使用当前主会话sid，Worker不重复收集，不写回AgentProfile，也不改变首次主请求的身份/Profile快照。普通子Agent在自己的组装入口使用自身sid，临时Agent保留空system覆写。通用模板构造、build_full_history_messages和Profile构造器均不承担注入。

说明是每次组装的局部材料，不写入History；只读get_full_history等入口也可能组装，Provider/SDK重试则复用原请求。因此说明函数须无副作用，不更新时间、首次门控或外部状态。普通主会话说明异常沿现有预处理错误展示，多Agent异常从request_provider传播并终止该次级联，普通子Agent沿原run异常与finally收尾，不统一改造错误界面；停止和生命周期异常保持原边界。

消息扩展继续只在既定前端顶层输入、重新生成及新建压缩/旋转/继承user摘要收集。动态端点、Cron等自动输入、工具结果内嵌输入、恢复及工具续轮不因本能力新增message/fixator调用。动态后缀可见性和多Agent既有发送缺口保持，摘要收集不重复。宿主time hook将时间间隔解释为上次记录的调用间隔，不能据此推断对话停顿。

成组部署新纯类型/导出、messages辅助、Base/Parent/Multi、普通子Loop和宿主扩展后完整重启；无新System、前端协议或存储key。仅源码/文档实施及只读审阅，未运行校验、测试、实际导入、构建或应用；用户验收与部署/回滚见任务2026-11-09_3的V01—V18及R1。

## 主会话运行期接口导入（2026-11-09）

base_agent_loop.py、session_manager.py、multi_agent_loop.py和parent_agent_loop.py的运行期interface导入合并到模块顶层，删除函数内重复绑定和TYPE_CHECKING中的重复项。仅供注解的IAgentSink及LoopSessionManager模块的ISessionManager继续TYPE_CHECKING；具体实现类、Application的既有延迟导入和实际架构查询位置保持。目标、身份、旋转、终结及模式切换流程未改。仅源码/文档与只读差异审阅，未运行实际导入、校验、测试、构建或应用。

## 工具元信息的单次采样与读取副本（2026-11-06，适配类型化结果）

ToolExecutor在原审批前位置只捕获一次绝对整数毫秒application_time_ms，经util.time_format.format_unix_milliseconds派生带三位毫秒与UTC偏移的本地application_time。审批等待、调用耗时及相对偏移继续由原单调时钟计量；safe／拒绝／早退等已有分支仍按原管线准备元信息，不改变审批决定或补造计时。

prepare_tool_result、PreparedToolResult.update_result_payload及emit保持完整机器ToolCallMeta：权威ToolResultMessage.call_meta、通知及前端tool_call_meta仍含数值绝对毫秒；after只替换正文/is_error，保留call_meta与embedded_messages，不再向正文重附_meta。正式消息get_content从call_meta生成模型副本，以可读application_time代替重复绝对毫秒；有序正式content、媒体、ModTextBlock、嵌入消息与预订材料不改，不从正文dict／完整JSON／媒体尾部TextBlock猜测框架字段。

正式Provider经get_content／as_content读取模型副本。辅助摘要沿message_to_plain_text读取正式正文及嵌入消息，默认不包含调用元信息；工具链体积估算显式计入原始call_meta及媒体载荷长度，不经get_content，保留类型化结果改造后的计量策略。时间投影不改变该元信息计量，业务正文的日期文本仍按实际长度计入，阈值、配对及压缩算法保持。旧History v1/v2先经加载器在内存迁移为v3，再通过call_meta投影；既有业务正文不回填，未知缺源时刻不猜测。时间展示不额外改变存储版本及前端协议，合并版本的正式结果字段、History v3及独立传输契约以下节为准。用户须配套部署两个util模块、messages及全部调用方，并按类型化结果要求完整部署后重启；未运行导入、测试、校验、构建或应用，人工验收见任务2026-11-06_3的V29—V42。

## 模式切换接续与取消收尾（2026-11-09）

SessionMessageQueue增加共享LoopContinuationState的入向/出向槽位，目标activity_id沿现有resume来源登记。transfer_after_round只交接原sequence输入，Manager完成用量交接后显式release_handoff。consumer优先处理ready或cancelled接续，再处理真实输入；cancelled走零业务返回，绝不伪造用户消息。正式中断取消state但不删除输入，旧Loop退休的mark_stopped只冻结来源。

接续child复用_round_tasks；consumer等待真实child结束后finish、结束匹配活动、notify_round_done。finish/abort返回bool领取一次通知；只有当前注册Loop且Runtime运行时通知。关闭复用唯一_stop_task，覆盖consumer尚未启动/未进while的残留；consumer二次取消时真实child继续归集合与停止协调者。超时不得假装清理完成；应用停止/删除仅结算，不恢复业务或发送过期会话通知。

Parent/Multi的resume委托各自_resume_from_history，手动行为保持。自动run_loop_continuation先核对队列门禁、当前注册实例及会话状态，再登记task/claim，使用最新已提交Profile和既有身份快照。Multi自动仅先运行主Agent，手动仍全体；不重复强制工具调用，沿原全局工具上限和目标模式规则。当前接续再次切换时，旧state结算不能清除新state/活动。

Parent成功loop_replaced出口在返回前严格保存已执行前缀follow_up_messages，保留Read强制user媒体；保存失败传播，不启动新Loop模型。普通错误或其他stop不因此扩大提交范围。Multi process_message、run_pending_round、resume级联返回后只允许当前注册Loop执行超限旋转或历史回复汇总，退役者仍完成原资源和通知收尾。

BaseAgentLoop提供回调getter和同会话adopt_token_usage；IMainSessionLoop提供notify_round_done、is_current_session_loop。is_active包含尚未结算接续，request_interrupt保留expected task防误伤，异常不使待接续复活。新状态不持久化，无History/key变更。仅源码实施与只读审阅，未运行校验或应用，验收见任务2026-11-09_1的V01—V32。

## 主身份请求边界（2026-11-09）

IMainSessionLoop共同持有主身份快照、待刷新标记和通知revision。Parent恢复Profile后初始化，Multi显式主槽位同步维护；Runtime名称接口已移除。输入启动前先选Profile并准备身份，再落新消息；已识别选择失败仍保存输入并报告，不假装存在跨文件事务。忙碌补充不应用新身份，原输入提交协议保持。

Multi的process_message、run_pending_round和resume保存prepare_main_agent_request返回的MainAgentRequestSnapshot，通过_cascade和_run_single_agent的keyword-only initial_main_request局部传递。级联在首个主槽位分发前清空待用值，非主参与者不消费；主request_provider只在首次调用消费传入快照，之后重新准备最新选择。即使输入提交或非主参与者先执行期间配置改变，首次主请求仍使用入口的同一Profile与身份；快照中Profile为None不等于未提供快照，不重新捕获回退。未调度主槽位不留下跨级联状态，不修改统一Worker协议、稳定主槽位事实或轮次额度。

IMainSessionLoop.identity_refresh_pending是只读属性，直接返回已有待刷新标记；登记继续使用request_identity_refresh。SessionManager.replace_loop在队列handoff及发布前按OR交接意图，模式切换本身不应用刷新，新Loop下一请求按最新已提交Profile读取；不清旧Loop标记、不覆盖新owner/revision、不携带工具旧预览。

Parent与Worker每个逻辑请求固定名称/完整Profile，流式consume显式传角色。角色变化在前一请求及整批工具收尾后结束旧round，再开始新round；finally按实际owner释放。Worker统一request_provider，主槽位事实不由变化后的名称重新推断；Multi先严格写候选名单再发布，冲突拒绝。级联按实际完成角色处理，不把退役目标当作成功回调或转交新角色。

不同名称沿History原有可见性隔离，同名保持原语义；无历史改写或新存储。身份沿唯一IFrontendSink的SYSTEM结构化content发布，握手/替换/旋转同步归属。旧全局名称及构造期StreamConsumer名称描述由本节覆盖。普通消息显式旧角色目标缺少不可用提示的RV3按用户要求暂缓，动态回调原有防误投递保持。未运行校验、测试、构建或应用，验收见任务2026-11-08_5，首快照与模式刷新补充场景为V35—V43。

## Loop剩余文件操作与FileSystem（2026-11-08，阶段13）

69—70及细分项已完成实际I/O迁移或原调用核对。BaseAgentLoop.clear_session通过原app属性查询IFileSystem，保留无Store直接返回、存在检查和ignore_errors=True删除政策。MultiAgentLoop最终轮模板用同一架构查询打开UTF-8文本流，保留完整正文、纯render_multi_agent_prompt、原全局缓存及渲染时点；未改为会strip/缺失返回空串的共享reader。

load_message_hooks保持原hooks_dir/logger签名，在函数内部查询Application架构，用FS检查目录并按原排序glob。根仍由Sandbox选择，原custom_hooks父包/sys.modules身份、下划线过滤、动态接口发现、逐模块导入异常处理和回调保存保持；importlib内部源码加载归标准库。实际I/O需要运行期架构，模块导入与纯消息/文字构造不查询服务，不向Loop、消息或钩子参数传播FS。

ParentAgentLoop、MultiAgentWorker、会话辅助、摘要及媒体占位模板在阶段7已改用system.templates，本轮核对全部相关调用仍匹配；History继续经SessionStore委托，业务版本、输入提交、保存时点和资源退出顺序保持。没有新增System、服务缓存、模型字段或持久化key，未运行钩子、模型、History保存、导入、校验、构建或应用。

## 技能目录与mod加载（2026-11-08，阶段9）

collect_skill_prompts保持原skills_dir参数和默认Sandbox技能根选择，调用内部查FS的list_skills，既有错误与名称简介清单保持，不给主Loop/Profile构造传播服务参数。mod_context与BaseAgentLoop继续按原参数调用discover_mods/read_mod_documents，文件操作由loader内部查FS；只有实际读文档需要运行期架构，文字提取、可见性/去重与候选构造仍按原职责执行。模块说明不再把包含文件读取的准备流程称为纯函数，History提交、预算、消息身份与失败边界保持。入口层剩余自有文件操作现已按69—70处理，未运行技能、mod、导入、校验或应用。

## 共享模板运行期入口（2026-11-08，阶段7）

主/多Agent Loop、MultiAgentWorker、会话组装、agent_support的摘要与媒体等共享模板读取改用system.templates.read_template；需要模板目录的路径函数改用system.paths。这些入口内部查询IFileSystem，模块导入不查架构、不向Loop或消息传FS。纯render_multi_agent_prompt继续使用util.templates。此前直接open读取多Agent最终轮模板已在69.3改由架构查询FS.open_text，保持完整正文、读取失败和纯渲染口径；其他共享模板入口本轮核对保持。未运行导入、构建、校验或应用。

## SessionStore文件能力查询（2026-11-08，P3修正）

ParentAgentLoop与MultiAgentLoop在既有history_store_dir分支按原业务签名构造SessionStore，不传递IFileSystem。Store在实际I/O时通过私有只读属性查询Application.current().get_system(IFileSystem)。Loop公开构造参数、Profile选择、History/辅助JSON的业务流程及保存失败边界不变；SessionStore不再自行执行物理Path/easysave/旧原子辅助调用。

当前已完成存储委托、P3架构查询修正、共享模板入口及69—70的目录清理、直接模板打开与钩子扫描迁移；全量迁移与后续遗漏审阅仍以任务清单为准。未运行导入、校验、测试、构建或应用。

## 动态回调目标与级联交替接收（2026-11-07，当前约定）

`input_routing.py`集中动态来源的单目标匹配及既有强制调用工具/目标续行屏障。InputDeliveryBuffer.reserve_pending增加include；未ready停止，硬屏障连同RESERVED记录先检查，匹配者选完后才统一预订。不匹配的就绪动态回调原样保留，允许当前角色继续寻找自己的回调，保持同目标sequence顺序。

ToolInputReservation捕获实际character_name，IMain/Parent/Multi的get_tool_input_injector要求该关键字，ToolExecutor传本次实际角色；其他Agent工具不会承接定向回调。ToolInputInjector协议与EmbeddedUserMessage/ToolResultMessage正式结构不变。

run_pending_round改为`(*, reservation_id: str) -> bool`，Parent/Multi在reply_scope取得处理锁后通过reserve_round_inputs选批，动态回调单条隔离。空批False不建立activity/模型；True仅表示取得过输入，保存后因失效等跳过模型也返回True。consumer先清唤醒事件再检查记录；False后不重新clear，等待原push/mark_ready事件，关闭/交接沿原任务所有权收尾。resume期间普通WS补充可能更早进入当前工具结果，这是统一推迟预订的可观察差异，普通来源路由和保存协议保持。

Multi._consume_character_inputs为async方法；_cascade轮到原队列里的角色时，先await其定向回调正式提交，再创建Worker并合并活动sequence。提交/回显await后复检中断、Runtime和目标能力；不调整级联顺序、不添加重复角色或额外步骤。未在当前队列中的目标仍等待原队列空闲机会，工具链已消费的输入不会在边界重放。三条路径均沿APPENDED→严格保存→PERSISTED确认，失败不重放APPENDED记录。

can_respond_as核对实际角色，入队后目标失效时原消息保留，公共report_unavailable_dynamic_target写正式SystemStatusMessage并通知，不改投。Parent动态消息保留原visible/response，模式替换后也不把其他目标正文交给主Agent。顶层USER继续按原请求准备处理mod；工具嵌入不触发关键词。无History/Profile/easysave版本或System变化，未运行校验、导入、测试或应用；人工验收见任务2026-11-07_2。

## 正式工具结果、嵌入媒体与History v3（2026-11-07，当前约定）

本节覆盖早期 `_meta`/`_queued_messages` 尾部解析、`result_text_blocks` 和媒体字典约定。ToolInputReservation无参返回ReservedToolInputs，将排队wire内容严格转为EmbeddedUserMessage；正文仍嵌入当前工具结果，不另开顶层user。PreparedToolResult持有正式消息、调用元信息、输入预订、通知及Read follow-up，after替换只更新正文/is_error，保持来源和提交绑定，禁止after新增follow-up。APPENDED之后不退回重放，必要保存先于通知，消费回执仍恰好一次。

`util.message_content` 提供两层块位置、隔离复制/替换和无载荷纯文本投影。主会话请求同步捕获媒体身份与last_user_message，再按固定Profile处理正文及嵌入内容；嵌入媒体使用Role.TOOL能力，不能拆成user规避不支持。子入口只处理正式工具媒体，普通子/临时Agent均使用对应请求副本的末用户引用，描述只在当前匹配History中提交内存。原转发失败、取消及生命周期异常边界保持。

展示直接读取正式call_meta/embedded_messages/is_error，明确TextBlock原样呈现，仅StructuredDataBlock沿既有内部字段隐藏政策投影；嵌入输入不在卡片正文重复。历史卡片、孤立结果、旧get_session_messages序列化、资源索引和离线导出均保留独立嵌入/错误字段与工具调用ID；导出显式隔离可变JSON/受众/正文并计预算，digest包含新字段。摘要和元数据输入只使用媒体引用；工具链体积仍计原载荷长度，不把Base64交给摘要模型。mod去重从tool.content读取ModTextBlock，嵌入输入不触发顶层mod准备。

主存储和子会话共享版本化加载器：只在内存将冻结v1/v2转换为v3，正常保存前验证并直接保存模型。Read的user_blocks仍是单独后续用户投递，在原批次出口追加，不与队列嵌入混用。未运行导入、校验、构建、应用或用户场景验收。

## 主会话实际Loop类型（2026-11-06）

`IMainSessionLoop.loop_type -> Loop` 为只读抽象属性，ParentAgentLoop返回parent，MultiAgentLoop返回multi，ColloquyLoop显式覆写为colloquy。该契约表达实际运行实例，不读取会话索引，也不保存类型镜像字段。多Agent恢复回退为普通Loop时，实际类型可能与索引登记类型不同；本次仅准确提供查询事实，不改写索引或调整恢复流程。

SessionManager的只读列表查询通过此属性、is_active与get_main_session_activity获取当前页概况；没有新增外部protected访问、主轮次状态或生命周期所有者。普通子Agent和临时Agent不实现该主会话契约。调用者自身正在执行列表工具时可以被报告为忙碌／等待工具，不机械排除。

三个实现与新增抽象属性须配套部署并重启；未知IMainSessionLoop扩展须实现该属性，不提供空兼容。未运行实际导入、测试、校验、构建或应用，人工验收见任务2026-11-06_1的V01—V27及根开发文档部署边界。

## 终结中断共享入口（2026-11-05，当前约定）

`IMainSessionLoop.interrupt_for_termination(self) -> None`同步捕获活动回复任务，复用request_interrupt的expected_round_task匹配；只接受idle/cancelled且没有另一活动轮次，内部当前任务不自等，超时/失败按LifecycleFailure传播。普通LoopSessionManager和MultiAgentLoop的公共终结在termination_scope内委托同一能力，消除两份复制逻辑。

HTTP终结先await这一入口，再停止子Agent、生成摘要和归档，并在耗时边界核对原Loop身份。不把目标状态cancelled当作实际工具已停止，不对迟到的新轮次取消进行无身份匹配降级；取消API仍保持按goal ID及原轮次的独立规则。普通输入接收/关闭保存责任不变，不承诺摘要期排他事务。目标空闲检查等待Cron时不自调度，由既有队列/Cron真实事件重新唤醒。无新增System/异常/持久化版本；仅源码与文本核对，未运行导入、校验、构建或应用，验收见目标任务V57—V59。

## 请求配置一致性与局部客户端（2026-11-05）

Parent/Colloquy及Multi主参与者每次逻辑请求在mod准备后同步capture当前已提交Profile，之后提示词、媒体、SDK请求、普通工具及响应额度共用该完整副本；媒体等待/重试/续传期间不换值。BaseAgentLoop.set_profile只保存并发布根选择，capture_active_llm_profile只读完整捕获。Parent不再保存_llm或StreamConsumer客户端setter，_run_tool_loop局部Scope在同一工具循环内复用客户端，finally独立尝试退役、metrics和文件锁收尾，单失败原样、多失败异常组。

AgentProfile迁入entity/puretype，移除AgentConfig/config/tools/client镜像。MultiAgentWorker只通过调用局部profile_provider/system_prompts_provider取得配置与提示词，run内持有Scope；主参与者每请求取最新，非主参与者使用创建档案时完整副本。目标状态提示词在取得本次配置、构造角色提示词和mod目录后，同步追加到本次请求消息中；保留snapshot.can_manage控制的主Agent管理说明，不恢复旧_system_prompts字段或重复组装消息。原最终轮、动态空间、mod目录、工具过滤、级联与各自额度公式保持。StreamConsumer.consume必需传入ManagedLLMClient，退出只观察Registry唯一流关闭，不直接取消真实关闭。

ToolContext.llm_profile明确是请求/实例副本，None不回退。Task工具是显式例外：执行时查询当前父主会话最新选择并固定临时实例。退出作用域不意味着物理释放，迟到资源归Runtime Registry。原History/摘要扩展/输入队列/旋转业务保持，未运行校验、构建或应用；详细验收见2026-11-05_1。

## 归档只更新状态（2026-11-05，当前约定）

BaseAgentLoop.merge_sessions、LoopSessionManager.terminate_session、terminate_and_rotate_session及MultiAgentLoop.terminate_session统一调用不带continuation_sid的archive(session_id, *, strict=False)，目标自动延续保留strict=True提交边界，其余调用沿用默认值。延续关系只由新会话创建时的parents表达；同一父的多次分支/合并不相互覆盖，完整延续列表由公开会话关系投影提供。

本次只更新四处归档调用，保留以new_sid扩展摘要、Profile/变量/History初始化、初始保存成功后归档来源、资源迁移及运行Loop切换的原顺序；失败清理/取消、元数据警告和Shell收尾不变。不新增Loop字段、关系缓存或跨文件事务；索引实际写失败从存储层传播，现有上层捕获边界保持。用户须配套部署接口/manager/Loop与前端及宿主消费者，保护进化内容并备份；未运行测试、校验、导入、构建或应用，验收见任务2026-11-04_2 V14/V15及完整矩阵。

## 会话目标调度与循环上限（2026-11-04）

主会话的 `IMainSessionLoop` 提供主Agent身份、待回复任务及捕获轮次中断接口。`BaseTool.main_agent_only` 在定义过滤、Executor与Registry阻止非主Agent管理TODO/goal。`ToolContext.goal_guard` 在审批前捕获当前Loop/generation/round，七个core目标工具在after提交，防止取消后迟到批准启动。

`SessionMessageQueue` 使用 `InputDeliveryBuffer.accept_if_empty` 接收单条Role.USER/system角色续行输入，source=goal，携带goal_ticket，独立批次且不能嵌入工具结果。Parent/Multi在真正模型执行前验证ticket，过期输入保存说明但不调用模型。`reply_scope`、队列轮次结束/交接及Loop绑定触发目标服务合并空闲检查，回复中的审批、工具与未ready输入不算空闲。服务与Cron协调无待通知任务条件，浏览器不参与业务唤醒。

`BaseAgentLoop.is_tool_turn_limit_reached` 在目标活跃时动态豁免主会话工具轮次上限，普通/随意聊聊和多Agent参与者共享会话规则，独立子Agent仍受限。多Agent自动续行仅主Agent初始响应，CloseGoal成功经WorkerResult.stop_cascade结束级联。审批模型基础设施失败有显式标记，提交拒绝工具结果后关闭goal并配对未执行项，普通拒绝不机械等同整轮故障。

用户中断在第一个await前取消goal；目标取消绑定捕获轮次，不误伤后续轮。普通/多Agent手动终结使用termination_scope。自动延续经`terminate_and_rotate_session`接入目标提交记录，仍调用必需summary_context_extender并保留最近摘要扩展、Profile/变量复制及History责任；S4后目标缓存先发布但handoff blocked，实际Loop/Cron接管才恢复。失败按target/goal关闭，不回写旧来源。

`WorkerResult`和`AgentResponse`已迁entity/puretype/multi_agent.py并公开导出，不属于持久存储迁移。仅源码/文档修改与静态审阅，未运行校验、导入、测试、构建或应用；完整服务说明见[目标包文档](../system/session_goals/DEV-README.md)。

## 摘要上下文扩展（2026-11-04，含旋转与继承补充）

`BaseAgentLoop.extend_summary_message_context(message: CharacterConversationMessage, session_id: str) -> CharacterConversationMessage` 为新构造的主会话Role.USER摘要收集一次两类钩子，通过model_copy仅设置已有message_suffix/dynamic_message_suffix；保留原role、character_name、正文、可见性、响应角色和mod字段，不修改原对象、History、token或钩子外部状态，不保存、不发送事件。空结果用None，有自身首次门控的钩子仍可返回空，不保证恢复旧全文。

原 `build_compression_summary_message(summary: str, *, session_id: str)` 保留签名，先构造system角色、当前Agent可见的摘要，再委托上述方法一次。自动滑窗在摘要生成成功、离开原except后且首次截断前调用；CompressHistory在链摘要准备和中断检查成功后、首次History变更前调用。旧两处调用没有重复收集。

单源和多源继承共用 `merge_sessions`：new_sid创建、变量安装及Profile复制后，使用new_sid扩展唯一system角色初始摘要，再写入新History；不逐父调用、不提前创建目标运行Loop。超限旋转的 `terminate_and_rotate_session` 新增必需 `summary_context_extender: Callable[[CharacterConversationMessage, str], CharacterConversationMessage]` 参数，普通LoopSessionManager和MultiAgentLoop分别传入来源Loop的公开绑定方法。函数在原初始摘要构造后、保存前以new_sid调用，保留原USER_CHARACTER_NAME及可见性；来源Loop的session_id/History不提前切换，初始化成功后才归档父会话并沿原顺序迁移资源。

固定后缀随可见摘要发送；动态后缀仍只在该摘要是最后用户消息时发送。新会话只有摘要时可满足该条件，后续输入或旋转移动触发消息会改变最后用户消息，不固化或转移。多Agent既有动态后缀发送缺口未修复。mod仍在实际请求前仅匹配原正文，创建继承时不运行mod准备或模型。Role.TOOL链摘要、其他输入、旧摘要加载不新增收集，显式重新生成维持原刷新行为。

沿用原字段、保存管线、History v2 key和type token，不回填旧摘要，不承诺动态字段物理不落盘。新增逻辑不捕获错误或重试，原单hook日志跳过保持；初始化try和变量安装内的构造/保存失败继续原清理与传播，父归档不提前，钩子外部状态与History不构成跨文件事务。

自动滑窗既有truncate_to方向及本函数不直接发history_updated的边界未修改，验收须用备份后的可丢弃会话。用户应配套部署最终五个后端文件（base_agent_loop、session_manager、multi_agent_loop、colloquy_loop及compress_history）并重启，无前端变更；仅源码/文档实施与只读审阅，未运行测试、校验、导入、构建或应用。人工验收见 `.tasks/2026-11-04_1_compression-summary-context.md` V01—V30及R2.1覆盖说明。

## 请求内媒体描述并发（2026-11-02，当前约定）

`prepare_main_multimodal_request` 保留首个 await 前的媒体开关/消息快照和必要能力探测，再通过请求级 `asyncio.TaskGroup` 一次登记所有可见消息的媒体处理任务。图片、音频、视频跨消息并发，无固定并发上限；支持直传或命中可信描述的项不额外请求模型。任务结果按原消息/块位置组装，原 `messages/full_messages` 与最后用户消息副本关联保持，普通主会话、随意聊聊和多Agent参与者共用；独立子会话与临时子会话不在本次范围。

每项描述返回并完成结构校验后，仍同步调用 `commit_media_description` 保存候选再更新现存实例缓存。提交按完成顺序在同一事件循环逐项执行，不在并发线程写 History，不覆盖用户最新开关；已保存成功项不随批次失败回滚。每项全 History 同步写盘成本保持，不承诺总时延等于最慢单项。关闭媒体仍优先可信描述、可用转发、明确不可用占位，其他错误失败；全关闭不探测主模型。

同组事件任务直接等待公开 `cancel_event`，父协程通过 `FIRST_COMPLETED` 观察中断和单项取消，任一取消终止批次；正常/失败退出都收尾事件等待。普通失败仅由 TaskGroup 收集并取消兄弟，不从父协程重复抛出。`_raise_media_preparation_error` 优先原样传播生命周期/停止/取消异常组，保留单叶原类型、全不可用专用配置指引和混合普通错误的完整树及实际原因。真实描述请求仍归现有 System TaskOwner，不因包装任务退出宣称连接已释放。

无新增接口、持久化字段、key或前端协议；不新增重试、跨请求去重或自动降并发。大批媒体的瞬时请求量、Provider限流和既有保存成本须由用户验收。仅源码与文档实施、只读差异审阅，未运行测试、校验、实际导入、构建或应用；人工验收见 `.tasks/2026-11-02_4_media-description-concurrency.md` V01–V19。

## 审批业务包来源（2026-11-02）

ToolExecutor与ParentAgentSink复用的公共审批入口已迁至`system.approval`，仍在原函数体内延迟导入；主会话与普通子会话分流、调用参数、结果提交与中断等待保持不变。完整审批规范见[审批系统开发文档](../system/approval/DEV-README.md)。本次仅来源更新及文档同步，未运行实际导入、校验、测试、构建或应用。

## 工具结果实时媒体展示（2026-11-02，当前约定）

`prepare_tool_result` 与 `PreparedToolResult.update_result_payload` 直接使用 `project_message_display_content` 生成 `ToolResultNotification.display_content: MessageContent`，不再通过 `content_to_text` 把图片、音频、视频降为占位文本。`IAgentSink.emit_tool_result`、`FrontendSink` 与 `ParentAgentSink` 统一接收字符串或媒体块数组。主会话直接构造 `Message(type=TOOL_RESULT, result=content)`，复用原发送请求所有权、停止期输出准入及发送截止；旧 `_send_msg` 的工具结果字符串分支移除，其他分支不变。

展示投影对所有 `ToolResultMessage` 的文本块统一过滤内部字段、保留媒体顺序，并追加 `result_text_blocks`；非工具消息和 Provider 原内容不变。`_tool_result_metadata_fields` 只读识别原生 dict 或 `_blocks` 转换后追加的末尾 `TextBlock` JSON 对象，供 `extract_tool_call_meta` / `extract_tool_embedded_messages` 共用；不扫描媒体载荷或前部文本。历史页因此能在隐藏内部 JSON 的同时独立保留耗时与嵌入消息，兼容旧 `queued_messages` 包装。普通非 JSON 尾块仅表示没有该元数据来源，未知内部异常继续传播。

日志与摘要继续使用纯文本媒体占位；原始 `History`、存储 key、审批、媒体开关、提交后通知顺序及 `_user_blocks` follow-up 时机不变。需要前后端同步部署。本次仅源码实施与只读差异审阅，未运行测试、校验、构建、实际导入或应用；人工验收见 `.tasks/2026-11-02_1_read-live-media-display.md` V01–V20。

## mod请求前准备（2026-11-01，当前约定）

BaseAgentLoop.prepare_mod_context在实际模型请求前处理正式顶层Role.USER且mod_keywords_processed=false的消息。原输入先按既有投递流程保存，关闭刷新不加载文档；后续显式恢复才处理未完成输入。辅助模型和工具结果嵌入用户输入不触发，真实顶层follow-up会触发。

entry/mod_context.py只产生调用级候选，不修改正式History。主会话候选History先保存、成功后按身份发布；子会话只发布内存，维持原停止保存责任。每条消息的processed仅表示该条输入评估完成，不表示mod仍已加载。自动去重只查当前可见消息的ModTextBlock元信息及真实资源归属，不全文匹配、不维护永久名单。编辑/重新生成重置目标标志但保留原mod固着器；压缩删除原消息时加载依据同时失效；旋转移动user使用副本重置标志，不改源会话对象。

主/多/子/临时Loop均接入请求前准备。普通/随意聊聊/多Agent参与者/普通子Agent有动态名称简介目录，Task仍无system。四种会话功能详细块与tools_subagent全文已移出，旧build_session_*_block删除；保留动态沙盒事实、角色/工具目录、路由/身份/拒绝及fallback必需协议。本节覆盖下文旧模板注入描述。

工具正常结果的附加文本通过通用result_text_blocks保存；Provider get_content与UI project_message_display_content分离，内部_meta/_queued_messages不重复显示。主聊天复用suffix与history_updated；子会话沿原快照/回放展示。错误沿既有失败边界，坏mod可能使主队列请求应用FAILURE关闭；不新增catch后继续模型。History升级v2，见util及system文档。仅源码实施，未运行校验、构建或应用。

`entry/` 包含 Evolve Agent 的核心消息处理循环与相关抽象。它是用户消息进入系统后，经过 LLM、工具、审批、前端事件往返的主战场。

---

## 文件结构

```
entry/
├── base_agent_loop.py            ← BaseAgentLoop + BasePrivateChatAgentLoop + IMainSessionLoop
├── parent_agent_loop.py          ← 主 Agent 循环实现
├── colloquy_loop.py              ← ColloquyLoop（闲聊循环，继承 ParentAgentLoop）
├── multi_agent_loop.py           ← 多 Agent 广播协作循环
├── multi_agent_worker.py         ← 单 Agent tool loop 执行器
├── agent_sink.py                 ← FrontendSink / ParentAgentSink（契约见 interface/agent_sink.py）
├── history_projection.py       ← History 到前端骨架/内容页/资源索引的唯一投影层
├── session_message_queue.py      ← 主会话输入批次消费队列（普通输入保留合批与工具结果注入；强制调用工具输入独立成批）
├── session_manager.py            ← LoopSessionManager（session 生命周期）
├── stream_consumer.py            ← StreamConsumer（LLM 流式响应消费器）
├── tool_executor.py              ← ToolExecutor（统一工具调用执行器）
├── tool_execution.py             ← accept_tool_batch（工具批次接收声明）
├── tool_pairing.py               ← 共享中断配对辅助（不反向导入 Loop/ToolExecutor）
├── tool_post_dispatch.py         ← PreparedToolResult + ToolPostprocessor（提交后工具后处理）
└── agent_support/
    ├── messages.py               ← 消息组装：system prompt + hooks + history
    ├── history_summary.py        ← 会话历史摘要与文本转换
    ├── tool_chain_compress.py    ← 两个压缩工具共用的工具链检测与重打包纯函数层
    └── multimodal.py             ← 多模态处理与 content block 清洗
                                       NOTE: content_to_text 会自动过滤 JSON 中所有 _ 前缀字段（_image/_meta/_queued_messages/_note），
                                       避免 base64 或工具链嵌入消息载荷泄露到前端/日志。_meta 与 _queued_messages 等内部字段通过 emit_tool_result 的独立参数传递，分别由工具卡片元信息和嵌入消息区域渲染。
```

---

## 异常定义包（2026-10-30）

本层 `IncompatibleHistoryError`、`ToolInterrupted`、`HistoryMediaNotFoundError`、`HistoryMediaConflictError`、`HistoryMediaPreviewError`、`ModalityForwardUnavailableError` 统一定义于 `entity/error/entry.py`；业务模块不再是异常定义或导入入口，调用方统一 `from entity.error import X`。`HistoryPersistenceError` 等生命周期异常也从该公共入口取得。标准库/第三方异常保留原来源。

History 捕获使用 `entity/error/session_export.py` 中唯一 `SessionExportError` 及其子类，与 system 导出服务和 Gateway 的捕获类型保持同一族；私有 `_SourceUnavailable` 只允许从 `entity.error.session_export` 显式导入，不公开。内部 `ToolInterrupted` 仍是原 Exception 控制信号，不改 BaseModel；History 提交失败、媒体冲突、工具中断配对、普通工具错误转换与快速失败语义均不改变。

完整定义、显式导出及部署规则见 [异常定义包文档](../entity/error/DEV-README.md)。异常不加入 easysave/typeref，存储 key 未变。本次仅源码迁移与文档同步，未运行测试、实际导入、构建、校验或应用；用户须完整部署全部调用方并重启，注意合并复制残留，开发助手AI不操作 workspace。

## 工具对象与四阶段执行（2026-10-15）

工具来源为 `BaseTool` 子类与顶层 `TOOLSET`，`ToolRegistry` 只持有对象；来源迁移与静态复核仍在收尾，完整任务复核与用户验收待完成，不能启动中间源码。`prepare_tool_result()` 为明确函数定义；`PreparedToolResult.execution` 关联本次工具调用，只有 `store_tool_result()` 成功提交后才写回 `history_index`/`result_message`。拒绝、中断结果不持有 execution，不进入专属 after，但仍按已有通知路径回显。

`ToolPostprocessor`（`tool_post_dispatch.py`）由主会话 ToolExecutor 和子会话 Loop 分别持有唯一实例。主体正常返回（含业务错误）且结果已提交后，通过 ToolRegistry 的 `async_postprocess(execution)` 请求托管执行 after；等待期间与取消信号竞速，超出短清理窗口仍保留真实任务强引用。`replacement_result` 同时更新正式消息和通知投影，并保留耗时、输入预订元信息；禁止更新已经离开 History 的结果。抑制工具结果事件时必须显式丢弃自身 ID，避免卡片永远等待。after 失败在工具循环内明确重新传播，不降级为普通工具错误。

ParentAgentLoop/MultiAgentWorker 在 assistant tool_calls 写入前通过 `accept_tool_batch()` 保留声明接受前缀，对后续项发送 `tool_calls_discarded`（携带 `session_id`/`stream_id`/`tool_call_ids`），中断补齐只针对接受前缀；已提交后被压缩移除的调用仍视为已执行，不能补回。工具上下文携带非持久化 `stream_id`。MultiAgentWorker 在下次请求前从共享 History 重建上下文。公共中断配对构造位于 `tool_pairing.py`，只依赖 `entity.messages`/`entity.puretype`，不反向导入 Loop/ToolExecutor。

EvolveCode 的关闭请求在专属 after 中唯一消费；`PreparedToolResult` 不再有 `evolution_requested`，ToolExecutor 提前消费和 `store_tool_result()` 关闭分支已移除。停止效果先配对本批未执行接受项，再追加完成文本并结束当前轮。普通子Agent仍内存提交、停止时保存，临时Agent仍不保存。`abstract/tools/ui_event_router.py`、`HandlerToolAdapter` 与函数注册发现均已从源码移除。

## 历史更新指令（2026-10-15）

两种压缩工具在实际结构替换并严格保存后同步调用 `ToolExecution.mark_history_updated()`，保存与标记之间没有 await。该调用级事实独立于 after 是否成功返回；`ToolPostprocessor` 成功路径在结果回填保存后发送 typed `history_updated`，再发送 `ToolPostprocessEffect.system_message` 和未抑制的工具结果。取消/后续失败时仍根据已提交标记尝试发送失效通知，然后传播原异常；通知失败与原错误以异常组保留，不发送压缩成功系统消息。完成系统通知不再在压缩 after 内等待，也不复用进化的 assistant `completion_message`。

压缩返回的 `discarded_tool_call_ids` 只用于内部移除事实/suppress 校验，Postprocessor不再发送 `tool_calls_discarded`；后者只由 `accept_tool_batch` 为从未被接受的批次后缀发送。suppress同时要求已提交结构更新标记及自身ID在移除集合中。`IAgentSink.emit_history_updated(session_id)` 不依赖 stream_id，FrontendSink沿既有TaskOwner/发送截止统一序列化 `HistoryUpdatedEvent`；ParentAgentSink不向父主会话投递子会话History更新。当前实际触发方仅为两种主会话压缩工具，普通追加、业务拒绝和零链结果回填不触发。源码已接入，尚未运行验证。

## 关键抽象

### `BaseAgentLoop` / `BasePrivateChatAgentLoop` / `IMainSessionLoop`

`base_agent_loop.py` 提供三层抽象：

- **`BaseAgentLoop`**：最基础的循环抽象，包含：
  - `Inbox` 带类型消息队列（`UserMessage`；SubAgentLoop 父→子通道使用，主会话已切 SessionMessageQueue）。
  - 取消控制（`interrupt()`、`is_interrupted()`）。
  - `ToolContext` 注入到工具 handler，替代旧的全局 `get_runtime_context()`；上下文携带必填 `round_id`，明确 `ws:` 文件接触通过 `agentspace_access()` fail-closed 登记。`request_evolution()` 仅登记本次调用的进化意图标记；结果提交 History 后由工具实例的 `after_handle()` 通过 `consume_evolution_request()` 唯一消费并在其中请求关闭，不再由所属 Loop 读取。
  - `ToolContext.resource_session_id`：长期资源归属的主会话 ID；主Agent/参与Agent使用当前主会话，子Agent/临时Agent使用公开 `parent_session_id`。
  - 回复轮次文件锁：`begin_agentspace_round()` / `current_agentspace_round()` / `end_agentspace_round()` 按角色管理唯一 round ID，并在完整回复收尾后幂等释放。
  - 通用持久化方法：`save_history()`、`load_history()`；压缩工具通过公开 `reset_context_tokens()` 将上一请求的 prompt token 计数置零，不直接访问 `_token_record`，累计 token 消耗保持不变。
  - 前端 History 只读投影：`get_session_history_skeleton(start_index)`、`get_session_history_page(start_index, limit)`、`get_session_history_resources()`；媒体能力探测使用无副作用的 `get_session_media_count()`，只统计当前 History 中的媒体实例，不补身份、不写盘。普通模式、多Agent模式与随意聊聊会话共享实现。子Agent虽继承该能力，但 Gateway 不为子会话暴露对应 REST。
  - 会话操作结果：`edit_session_message()`、`delete_session_messages()`、`delete_single_message()`、`regenerate_response()`、`get_tool_resources()`、`merge_sessions()` 均返回 `entity.puretype.session` 中的稳定 `BaseModel`；调用方通过属性访问；Gateway 普通 HTTP 返回值保留模型，由 FastAPI 自动序列化，显式 Response 则在发送边界编码。`LoopSessionManager._transfer_session_runtime_resources()` 同样返回 `SessionRuntimeResourceTransferResult`，不再通过字典键读取迁移状态。
  - Hooks 加载与上下文收集：`_load_message_hooks()`、`_collect_hooks_context()`。
  - 工具集加载状态：`_loaded_toolsets`（会话级已加载工具集名称集合）、`get_loaded_toolsets()`、`is_toolset_loaded()`、`load_toolsets()`、`_restore_loaded_toolsets()`、`_get_effective_tool_definitions()`（按已加载工具集 × scope 动态计算工具 schema）。
  - `get_tool_availability_scope()`：返回当前 Loop 的 `ToolAvailability`（默认 `EVERY`，子类覆写）。

- **`IMainSessionLoop`**：主会话专属接口，除历史/Profile/轮次能力外，还提供**强制中断**所需的公共实现：
  - `_init_round_registry()`：由主会话实现类在构造时调用，初始化 `_interrupt_lock`、`_active_round_task`。
  - `register_round_task(task)` / `unregister_round_task(task)`：登记/注销已经取得 `_process_lock` 的单次回复 task；长期队列 consumer 和等待锁的 child 不登记，重叠 task 被视为生命周期错误。
  - `has_active_round()`：以是否存在登记的单次回复 task 判定主会话是否忙碌，不以 `_processing` 为准。
  - `request_interrupt(reason, timeout)`：强制中断权威入口——设置当前轮次取消事件、终止本会话活动子进程、等待协作式收尾，超时后只强制取消该轮 task；返回 `MainSessionInterruptResult`（idle / cancelled / timeout / failed / not_found）。轮次 finally 在 task 完成前清除取消事件，后续消息不继承旧中断状态。

- **`BasePrivateChatAgentLoop`**：在基类之上增加 1-on-1 私聊循环模板，包含：
  - 历史管理（`History` 实例）。
  - LLM 调用抽象（`_get_llm_client()`、`_build_system_prompt()`）。
  - 会话级约定块注入：`ParentAgentLoop` 和 `MultiAgentLoop` 在 `_build_system_prompt()` 中注入 `build_session_site_block()`（会话网页 `site/`）和 `build_session_stage_block()`（Agent 舞台层 `stage/`）；`SubAgentLoop` 注入父会话的 site 和 stage block（`owner="parent"`）。
  - 工具执行与结果回环（`_execute_tool()`、`_get_tool_definitions()`）。
  - 上下文超限处理（`_on_context_over_limit()`）。

`ParentAgentLoop` 与 `SubAgentLoop` 均继承 `BasePrivateChatAgentLoop`。

- **`IMainSessionLoop`**：主会话 loop 接口（C#-style interface），不继承 `BaseAgentLoop` 以避免菱形继承。声明主会话特有的能力：`current_character_agent`、`set_profile()`、`pop_session_rotated()`、`get_token_usage()`、`get_context_tokens()`和强制中断生命周期。标题、标签、摘要不再属于 Loop 接口，统一由 `SessionMetadataService`承担。`ParentAgentLoop` 和 `MultiAgentLoop` 实现此接口。

### `ParentAgentLoop`

`parent_agent_loop.py` 中的 `ParentAgentLoop` 是面向用户的主循环实现，负责：

- 处理用户消息：`process_message()`。
- 流式 LLM 调用与实时前端推送（通过 `StreamConsumer`）。
- 工具审批：复用 `ToolExecutor` + `execute_with_approval`；safe 始终免审批，手动模式 write 也免审批；其余按模式分流到用户或审批模型，非 critical 可命中白名单，critical 在手动/脱手模式均由用户审批，YOLO 全部免审批。
- 会话旋转：当上下文接近上限时，通过 `LoopSessionManager` 在摘要保障成功后创建延续会话，最后才归档旧会话；摘要失败时保留当前会话与触发消息，追加系统状态并中断本轮。
- 标题、标签与摘要生成：统一委托 `Application.current().get_system(ISessionMetadataService)`；全局元数据 Profile优先，未配置时按目标会话活动 Profile回退。
- 子Agent编排：通过 `SubAgentOrchestrator` 启动/管理子 Agent。
- LLM Profile：活动配置始终是 `Application.current().get_system(ILLMProfileStore)` 根对象中的实例；`set_profile(None)` 表示明确无配置。主会话队列按sequence选取连续ready输入，普通消息可以合批，执行前使用批次最后一个非 `None` 的 `llm_profile_name` 选择；强制调用工具输入单独成批，避免被更晚消息覆盖请求归属。`resume()` 是从现有历史继续执行工具链的恢复操作，不追加用户消息、不截断历史，也不接收或更新 `llm_profile_name`；它使用当前 `ParentAgentLoop` 已持有的活动 Profile。需要切换 Profile 后重新生成时，应使用 `/regenerate`。

### `MultiAgentLoop` / `MultiAgentWorker`

`multi_agent_loop.py` + `multi_agent_worker.py` 实现多 Agent 广播协作模式：

- **`MultiAgentLoop`**：继承 `BaseAgentLoop` + 实现 `IMainSessionLoop`，管理共享 `History` 和多 Agent 并发调度。自身不直接调用 LLM，将每个 Agent 的执行委托给 `MultiAgentWorker`。
  - 持有 `dict[str, AgentProfile]` 配置档案；进入模式和会话恢复时由 `CharacterProfileResolver` 动态读取角色目录，运行中的 Loop 使用本次构造的快照。
  - 串行动态队列级联调度（`_cascade()`）：每步弹出一个 Agent，等待完全完成后启动下一个。
  - Agent 可通过 `response_characters` DSL 标签指定下一轮响应者。
  - 最大级联深度：`len(agents) * MULTI_AGENT_MAX_CASCADE_DEPTH`。
  - 聚合各 worker 的 token 统计（`_aggregate_worker_usage()`）。

- **`MultiAgentWorker`**：单个 Agent 的 tool loop 执行器，在独立上下文中执行完整的 LLM → tool_calls → 工具执行 → 循环。
  - 内部创建独立的 `StreamConsumer` 和 `ToolExecutor` 实例。
  - 每轮 LLM 调用使用独立 `stream_id`，确保前端固化为独立消息。
  - 输出自然语言 + DSL 路由标签（`@visible(...)` / `@response(...)`）。
  - 返回 `WorkerResult`（含 `AgentResponse` 解析结果）。

### `IAgentSink` / `IFrontendSink` / `FrontendSink` / `ParentAgentSink`

向上通信的抽象契约位于 `interface/`，`agent_sink.py` 只保留实现：

- **`IAgentSink`**（`interface/agent_sink.py`，ABC）：事件出口的唯一抽象类型，声明 `ask_question`（多问题表单，`questions: list[dict]` 参数）、`request_approval`、`emit_tool_call`、`emit_tool_result`、`emit_stream_delta`、`emit_stream_done`、`emit_usage_update`、`emit_progress`、`emit_subagent_update`、`emit_system_message` 等方法。
- **`IFrontendSink`**（`interface/frontend_sink.py`）：`AsyncSystem` System 槽位，同时继承 `IAgentSink`；只追加前端专有的连接、广播与交互解析契约，不重复声明事件方法。
- **`FrontendSink`**：主 Agent 使用，单一继承 `IFrontendSink`，依赖 `RuntimeSystem`。无参构造只创建内存字段；`virtual_awake` 取得 `RuntimeSystem` 并创建 `TaskOwner`。持有 `_ws_sinks`（session_id → WebSocket 映射）、`_pending_confirms` / `_pending_asks`（Future 映射），管理审批和提问的异步等待。提问为多问题表单：`ask_question(questions, session_id)` 下行 ask_request 携带 questions 数组，`resolve_ask(request_id, answers)` 接收按题回答列表（`AskAnswerItem`，None=整表跳过），Future 结果含 answers 与整表 answered_any。发送与交互属有调用方等待的请求级操作，经 `TaskOwner.run_request` 登记：新交互（审批/提问）只在 `RUNNING` 接收（`_admit_interaction` 经 `RuntimeSystem.require_running`）；既有结果与 History 回显在 `STOPPING` 仍允许到关闭输出（`_admit_send` 只检查 `_send_closed`），关闭发送期限不超过 `SHUTDOWN_SEND_TIMEOUT_SECONDS`（1 秒）。网络断线/明确发送超时只跳过网络输出，不回滚 History；模型构造/序列化错误与其他内部错误传播。`cancel_pending_interactions` 同步解除所有待审批/提问 Future；`close_all_connections` 以标准 1001 关闭所有连接，结束连接前等待/取消真实发送任务及交接，不把自身登记进同一 Owner 再等待。`close_session` 保留永久删除 4004 语义，与应用退出 1001 分开。流式事件单独构造 `StreamDeltaEvent` / `StreamDoneEvent`，只经 `_send_stream_event(StreamEvent)` 序列化发送；不再经过接收字符串的 `_send_msg()`。`virtual_shotdown` 关闭接收、取消在途请求并关闭连接，资源/内部错误传播。协议类型直接从 `entity.puretype` 导入，不依赖 `gateway.chat` 的兼容导出。
- **`ParentAgentSink`**：子 Agent 使用，实现 `IAgentSink`，通过 `SubAgentLoop` 的公开反馈记录接口与编排器通信；不作为 System。审批请求放入子 Agent 的 `_pending_approvals` 队列；事件转发通过 `Application.current().get_system(IFrontendSink)` 推送到父会话前端。

### 流式事件类型与传输边界

- `IAgentSink.emit_stream_delta()` 接收 `ToolCallRequest` / `ToolCallDelta` 实例，`StreamConsumer` 直接传递 `StreamChunk` 内的模型，不提前 `.model_dump()` 或手工拆成字典；`emit_stream_done()` 同样保留 `MessageMetrics` 实例。
- 两种纯数据模型定义在 `entity/puretype/ws.py`，以固定 `type` 构成 `StreamEvent` 判别联合；`session_id` / `stream_id` 必填且非空，拒绝额外字段，事件本身采用 frozen/strict 配置。工具动态参数仍是开放字典，参数片段仍是未闭合 JSON 文本，不逐片解析。
- `_send_stream_event()` 只在实际 WebSocket发送边界执行一次 `model_dump_json(exclude_none=True)`；模型构造/序列化错误与传输异常分开，后者记录脱敏定位信息，不额外按中断状态丢弃结束事件。`stream_delta.tool_call` / `tool_call_delta` 为顶层对象，前端不再解析 `content` 中的内嵌 JSON。
- `StreamDoneEvent.content=None` 在传输中省略，显式 `""` 与缺失具有不同意义。现有 `emit_stream_done(content="")` 调用仍按旧行为省略正文，保留前端累计的部分输出；`finish_reason` 保持开放字符串，兼容 Provider 结束原因及 `error` / `cancelled`。流结束前刷新前端增量缓冲，History 和实时行映射的顺序不变。
- `ParentAgentSink` 同步收紧参数类型，但子会话增量仍按模型属性适配到原有反馈通道，不引入新的子会话协议。
- 未使用的 `_tool_event_callback`、`set_tool_event_callback()`、启动注册及 Gateway `_send_tool_event()` 已移除。其他非流式消息继续使用原有协议与发送路径，本次不迁移其所有动态载荷。

### `LoopSessionManager`

`session_manager.py` 中的 `LoopSessionManager` 管理单个 `ParentAgentLoop` 实例的 session 生命周期（`ParentAgentLoop` 以 `self._lifecycle` 持有）：

- `initialize()`：从磁盘加载已有历史。
- `is_context_over_limit()`：判断 token 数是否接近配置上限。
- `rotate_session_for_continuation()`：先保障旧会话摘要，再初始化延续 History并归档旧会话；失败时完整恢复临时分离的用户消息。
- `terminate_session()`：摘要与标签均为 best-effort；失败以 `metadata_warnings`返回但仍归档，并在归档完成后停止该主会话全部 Shell。
- `pop_session_rotated()`：取出旋转通知（old_sid → new_sid）。

> `MultiAgentLoop` 不使用 `LoopSessionManager`，但复用 `terminate_and_rotate_session()`与同一个 `get_system(ISessionMetadataService)`完成多Agent自动旋转；元数据失败语义与普通模式一致。

### 流式消息与 History 行的权威关联

`ParentAgentLoop` 每次将流式 assistant 回复写入 History 后，在对应轮次的 `history_sync` 前通过现有 `system.stream_meta` 发送 `stream_id`、History 整数索引和工具行 `live_history_links`；用户消息复用 `USER_MESSAGE.index`，工具结果复用 `History.add_message()`返回索引。`MultiAgentWorker` 为共享 History 中的 assistant/tool_calls 和工具结果发送关联；`MultiAgentLoop._cascade()` 为最终 assistant 回复在既有可见性元数据中加入索引。`entry/stream_history_link.py` 统一构造关联事件，映射异常可诊断且不清空实时行；子Agent独立 History 不映射到主会话。前端只有在 skeleton 正典目标存在并完成交接后才清理实时行。

### `StreamConsumer`

`stream_consumer.py` 中的 `StreamConsumer` 封装 LLM 流式响应的增量消费：

- 接收独立依赖（`llm`、`sink`、`character_name`、`cancel_event`），不绑定任何 loop 类型。
- `consume(session_id, messages, tools, stream_id) -> LLMResponse`：消费完整流式响应，聚合 content/reasoning/tool_calls，推送增量到前端，返回结构化结果。
- **流式空闲超时**：使用独立 next 任务 + `asyncio.wait` 实现，连续 `LLM_STREAM_IDLE_TIMEOUT`（300 秒）未收到任何流式数据（content/reasoning/tool_call/usage）时自动停止本轮，产生明确的 idle-timeout 错误；任一有效数据到达即重置计时。超时与用户取消不共享 `CancelledError` 边界。
- **部分结果快照**：`partial_result(finish_reason="cancelled")` 只返回当前 stream 正常结束或强制取消前保存的本轮快照；每次 `consume()` 开始时重置，不会复用上一轮内容，也不伪造未完成的工具调用。
- **单一关闭者**：`consume()` 将共享取消事件与当前 `__anext__()` task 竞速；读取取消后由消费侧 finally 统一关闭异步迭代器。读取未在清理窗口内结束时延迟到读取真正结束再关闭，外部不并发调用 `aclose()`。
- 检测 LLM provider 是否返回了 token usage（若未返回则抛异常）。

> 由 `ParentAgentLoop` 持有；`MultiAgentWorker` 内部也创建独立实例使用。

### 主会话输入投递与关闭（S16进行中）

`InputDeliveryBuffer`是输入唯一登记表。`push/accept`在同步接收边界内先登记原始payload并返回sequence，再安排主loop唤醒；回调不重新登记，也不在关闭时丢掉已接受记录。消费者按sequence取得连续ready前缀，向Parent/Multi传递InputDelivery列表。每条消息复用所属Loop的角色、多模态与hook构造，同步追加后立即标APPENDED，严格保存成功才标PERSISTED，随后回显。已成功记录可释放但累计统计保留；保存失败由Loop持有HistoryPersistenceError并报告Runtime，不重试或重放APPENDED记录。

主会话回复用`reply_scope`在等待处理锁之前登记请求任务，覆盖普通消息、队列轮次与resume；应用关闭等待consumer、排队/活动回复和Loop交接，而用户中断仍只针对当前回复。SessionManager保留退出中Loop，替换时新队列接受输入但暂停消费，旧回复及工具结果提交结束后原sequence记录转交新队列；共享History在关闭时按全局sequence串行刷新。永久删除不借刷新重建会话。

工具结果使用`prepare_tool_result → store_tool_result → PreparedToolResult.emit`。ToolInputReservation只预订，不移除消息；绑定真实ToolResultMessage实例，提交实际消息后确认输入状态。普通子会话提交内存History，停止时由`SubAgentOrchestrator`等待任务收尾后刷新Inbox并严格保存；TaskAgent只完成内存交接，不新增持久化。准备失败或轮次中断释放未APPENDED预订，保存失败不可退回重放；通知/预订对象不写入easysave。

Gateway在创建后台任务前的多目标接收与ready准备已由 S21 完成，Application 激活/关闭编排已由 P22 接通；以上为源码实施与静态审阅结果，尚未运行验证。

### `ToolExecutor`

`tool_executor.py` 中的 `ToolExecutor` 是统一工具调用执行器：

- 封装单个工具调用的完整流程：取消检查、parse error 处理、审批（复用 `execute_with_approval`）、registry 分发、异常转换、前端事件推送，以及结果提交后交给 `ToolPostprocessor.after_committed()` 的专属后处理。
- `execute(tc, session_id, *, round_id, ...) -> ToolResultMessage`：执行单个工具调用；`round_id` 传入每个 `ToolContext`。
- `get_tool_stats()`：返回工具调用统计。
- 审批或 dispatch 等待与主会话取消事件竞速；handler task 取消只等待正式清理窗口，超时 task 由 `_cancel_cleanup_tasks` 强引用并在最终结束时观察异常，禁止无限阻塞主轮次。
- 工具 handler 的真实执行归 `get_system(IToolRegistry)`：异步请求由注册表的 TaskOwner.run_request 持有；异步 handler 内的同步历史扫描、磁盘读取或 CPU 密集计算必须改为同步 handler 并交给 ToolRegistry 的专用线程池，不能仅因声明为 async 就在事件循环线程执行阻塞逻辑。同步线程由注册表登记原生 Future。ToolExecutor 只持有本次审批/分发等待包装及中断清理；取消包装不表示底层线程已经退出。`cancel_tool_wait` 由主/子Agent共用，一秒窗口仅用于及时结束调用方等待，超出后保留包装 Future，真实取消期限由所属 System 的 TaskOwner 管理；不能在内层十秒清理期限尚未到达时误报失败。取消请求只发一次，迟到回调使用预先取得的 Runtime 引用；停止拒绝及预期取消不报告失败。停止、生命周期与 History 持久化失败（包括异常组）继续传播，取消收尾失败报告 Runtime；普通工具错误保持既有结果协议。
- 通过 `IMainSessionLoop.loop` 访问 `cancel_event`、`get_sink()` 等公开接口。审批路径不再调用上下文钩子或传递上下文扩展；仅供该路径使用的 `BaseAgentLoop.get_hooks_context()` 已删除，用户消息与重新生成使用的 `_collect_hooks_context()` 保留（2026-11-03）。

> 由 `ParentAgentLoop` 和 `MultiAgentWorker` 分别持有独立实例。

---

## 全局动态沙盒空间

- `ParentAgentLoop._build_system_prompt()` 每次构建上下文时从 Application 的唯一 Sandbox 取得 fast 模式动态空间块；`ColloquyLoop` 继承该提示词和空间使用能力。
- `MultiAgentLoop._run_single_agent()` 在每个参与Agent Worker 启动前刷新同一动态空间块。`sandbox` 管理工具在多Agent模式只向主Agent提供，非主参与Agent的有效工具定义会被过滤。
- 动态空间解析能力由 Sandbox 全局共享，不属于会话或 LLM Profile。临时Agent保持无系统提示词，但已知动态逻辑路径仍可通过 Sandbox 解析。

## Agentspace 回复轮次文件锁

- `ParentAgentLoop._run_tool_loop()` 为主Agent的一次完整 LLM→工具→最终回复创建 round ID，metrics 与事件收尾后释放。
- `MultiAgentLoop._run_single_agent()` 为每个参与Agent worker 独立创建 round ID，worker 结果和 token/metrics 聚合后释放。
- `ToolExecutor.execute()` 必须接收当前 round ID；任何明确 `ws:` 路径登记失败都会阻止对应工具执行。
- 锁只限制命中的工作空间路径，不把整个 Agentspace 设为只读；`custom_tools`、MCP 与绕过应用的外部进程属于不可预锁通道，由 watcher 和内容版本冲突处理。

---

## 消息处理流程

```mermaid
sequenceDiagram
    participant GW as gateway
    participant PAL as ParentAgentLoop
    participant MS as agent_support/messages.py
    participant LLM as abstract/llm/ (BaseLLMClient)
    participant SC as StreamConsumer
    participant TE as ToolExecutor
    participant TR as ToolRegistry
    participant APP as system/approval/
    participant FS as FrontendSink

    GW->>PAL: process_message(user_message)
    PAL->>PAL: append_user_message, persist history
    PAL->>MS: build_full_history_messages()
    MS->>MS: load custom_hooks, system prompt
    MS-->>PAL: messages list
    PAL->>SC: consume(session_id, messages, tools, stream_id)
    SC->>LLM: chat_stream(messages)
    loop until finish_reason == stop
        LLM-->>SC: StreamChunk (text delta / tool_calls)
        SC-->>FS: stream_delta / tool_call
        alt tool_call
            PAL->>TE: execute(tc, session_id)
            TE->>APP: execute_with_approval()
            APP-->>TE: approval decision
            TE->>TR: async_dispatch(execution)
            TR-->>TE: tool result
            TE-->>FS: tool_result event
            TE-->>PAL: ToolResultMessage
        end
    end
    SC-->>PAL: LLMResponse (aggregated)
    PAL-->>FS: stream_done
```

主要步骤：

1. `process_message()` 获取锁（主会话消息经 SessionMessageQueue 入队，由 `run_pending_round` 消费驱动轮次）。
2. `append_user_message()` 将用户消息追加到 `History` 并回显前端。
3. 检查上下文是否超限，超限则 `LoopSessionManager.rotate_session_for_continuation()`。
4. `_build_history_messages()` 组装 system prompt + hooks + 历史。
5. `StreamConsumer.consume()` 调用 `BaseLLMClient.chat_stream()` 流式生成。
6. 解析流中的文本 / tool_call，通过 `FrontendSink` 实时推送。
7. 对 tool_call 执行 `ToolExecutor.execute()`：按主会话策略检查审批模式、危险等级与白名单；手动模式 safe/write 直接执行，critical 在手动/脱手模式由用户审批，YOLO 全部免审批。该流程也适用于多Agent模式中的所有参与Agent，不使用独立子会话策略。
8. 工具结果加入历史，循环直到 `finish_reason=stop` 或达到 `BaseAgentLoop.max_tool_turns` 返回的全局有效上限（未配置时默认 `MAX_TOOL_TURNS`）。

> **延迟渲染与消费确认**：前端发送后先显示已排队徽章，空闲消费通过emit_user_message回显；工具链期间由ToolInputReservation把普通补充输入预订进结果的 `_queued_messages`，提交后通过 `embedded_messages` 和 `consumed_client_message_ids`展示并移除对应徽章。长期consumer为每批输入创建单次回复task，中断不销毁consumer。输入状态以InputDeliveryBuffer为唯一真相，预订不代表已追加或已保存，不重放已APPENDED输入。强制调用工具记录不进入工具结果，具体边界见本文件“单次强制调用工具与输入批次”一节。

---

### 主会话活动快照与首字前流式气泡

`BaseAgentLoop` 持有不写入 History 的主会话活动快照，覆盖队列排队、准备、等待首字、流式生成、等待审批和等待工具。`activity_id` 标识一次主会话活动；一次活动可包含多个 `stream_id`，每个 `stream_id` 对应一条前端实时流式气泡。用户消息、动态端点、子会话反馈和 Cron 通过 `SessionMessageQueue` 在实际入队时登记活动；恢复、重新生成和多Agent级联复用同一活动生命周期。

Gateway 的会话状态 REST 返回当前活动快照。前端在用户发送、恢复或重新生成时先创建乐观空 assistant 流式气泡，并在 WebSocket连接期间每秒轮询活动状态；连接恢复或页面重新可见时立即查询。首个 `stream_delta` 与轮询共用同一实时行收敛逻辑，换键到实际 `stream_id` 后继续复用已有气泡。WebSocket断开不等于 Loop空闲，重连后由活动快照恢复状态；空流在终态确定性清理。

## 会话旋转与上下文压缩

当单一会话的总 token 接近模型窗口上限时：

1. `LoopSessionManager.is_context_over_limit()` 检测超限。
2. `rotate_session_for_continuation()`先调用 `get_system(ISessionMetadataService).ensure_summary()`。开始生成摘要前，当前页面收到一条不写入 History 的系统状态：「上下文已达到上限，正在终结当前会话并创建延续会话。」摘要失败时不归档、不创建延续会话，保留触发消息并追加对 LLM 不可见的系统状态。
3. 摘要成功后创建新的延续会话，保留历史摘要与近期完整消息（`INHERIT_LAST_ROUNDS` 轮）；新会话创建后、旧会话归档前，由 `ApprovalModeStore.inherit_session()` 继承旧主会话当前的审批模式；完成 History 初始化后才归档旧会话。原会话 History 只追加一条终结说明，不替换原文。
4. `handoff_token_usage()`先把当前用量原样写回原会话，再为延续会话换上独立的空记录。禁止就地清零原记录，否则下一次写盘会把原会话的上下文用量写成 0。
5. 延续 History 载入当前 Loop 后，`SessionManager.rotate_session()`把 Loop 改挂到延续会话。随后把现有 WebSocket 改挂过去，发送 `session_rotated` 并立刻带上 `history_sync`。页面这时才路由到延续会话并读取历史。轮次结束时的再次同步只沿用已经切换的会话 ID，不再发送第二次旋转通知。
6. 迁移其余运行态资源（工具副作用、cron 任务）。手动延续和合并不走这条自动旋转路径。

上下文压缩模板仍位于 `compress.txt` / `compress_input.txt`，低层文本转换在 `agent_support/history_summary.py`；Profile选择、模型调用、失败分类与摘要持久化由 `system/session_metadata.py`统一管理。`CompressHistory` 工具在轮次级截断之外，还会对保留轮次内的完整工具链执行链压缩；独立 `CompressToolChains` 则仅扫描全部历史中的完整工具链，不截断轮次、不插入会话摘要。两者共用 `buildin_tools/tools/_history_compression.py` 的替换准备入口，纯检测与构造仍位于 `agent_support/tool_chain_compress.py`，链摘要使用 `toolchain_summary.txt` / `toolchain_summary_input.txt` 及工具链摘要 Profile。未完成链和纯压缩占位链不参与；含新增真实调用的混合链仍可压缩。

`ParentAgentLoop._run_tool_loop()` 在本批工具结果提交后通过 `_get_full_history()` 重建下一请求上下文，压缩不需要修改循环内的旧请求列表。所有链摘要生成成功后才逆序替换、严格保存 History，再调用公开 `reset_context_tokens()`；保存失败传播，不保证共享内存自动回滚。此次保留原 `MAIN` 可用范围，不改多Agent或子会话请求路径。

---

## 会话变量提示词与继承

`build_session_variables_block`只注入目录/文件/meta/工具协议，不扫描或自动注入变量值。ParentAgentLoop（含Colloquy继承）每次构建时使用当前session_id，MultiAgentLoop在每个参与Agent启动前动态追加，不写入角色Profile；普通子Agent使用父会话ID，临时Agent继续空系统提示词。

自动旋转公共函数`terminate_and_rotate_session`及BaseAgentLoop.merge_sessions在保障摘要后捕获完整变量材料，再同步创建新会话、独占安装variables和初始化History，提交前复查来源/目标存在且非删除中；成功退出安装scope后才归档来源。单来源保留路径、多来源放sources/<父ID>/。来源文件原bytes保留，包括无效JSON/meta及其他普通文件，不自动修正。

已知无法完整继承时，自动旋转经MetadataGenerationError与既有report_context_limit_rotation_blocked报告修复路径并保留旧会话/触发消息，本轮停止、不自动重试；分支/合并返回merged=false。初始化发生取消、History写失败或意外错误时必要回收新索引/审批缓存和本次变量目标，并传播原异常；必要清理失败以LifecycleFailure/异常组保留。提交后的归档/资源迁移失败不回滚已提交的新会话。索引已有持久化策略并非跨文件事务。

读改写非原子，主Agent统一共享结算；旧子Agent在旋转后保留旧parent_session_id，晚到写入不自动同步。重新生成/删除History消息不回滚变量，永久删除会话保留工作空间变量文件，与stage清理规则一致。

## 会话离线导出：History 捕获基础

`BaseAgentLoop` 持有非持久化 `_session_export_instance_id` 与 `_session_export_epoch`。保存成功、新活动、会话 ID 变更，以及普通模式的历史加载/重置更新代际；多Agent旋转复用公开 `set_session_id`。公开 `get_session_export_guard()` 与异步 `capture_session_export_source()` 只读取当前已恢复且空闲的 History，不补媒体身份、不写盘、不调用模型，不等待整轮回复锁。

`entry/session_export.py` 通过显式迭代栈按节点/时间软预算让出主事件循环，隔离消息正文、角色列表和工具请求可变结构；不可变大媒体字符串保留引用。消息后 `SessionExportHistorySource` 供线程侧 `export_history_digest` / `project_export_history` 计算摘要和既有完整投影，未知模型/超预算明确拒绝，错误通过业务边界处理。不同工具请求 ID 的唯一性由服务端保证，导出不另建重复 ID 策略，不改变在线配对口径。该节描述已实施基础；完整服务/前端接入与运行验收状态见任务文件，未运行校验。


## `agent_support/` 子模块

### `messages.py`

- `build_full_history_messages()`：组装 system prompt + hooks 上下文 + 历史消息。
- `collect_all_hooks_context()`：收集所有 custom_hooks 的上下文块。
- `load_message_hooks()`：加载 hooks 定义。hook 以 `spec_from_file_location` 动态加载，能否成功取决于加载时 `sys.path` 是否已含 agent 根目录；失败以 ERROR 级别记录文件路径，结果按 loop 实例缓存到进程结束。
- `_call_hook_with_runtime_ctx()`：优先以 `session_id` / `workspace` / `runtime_ctx` 关键字调用；只有参数绑定失败（TypeError 无更深帧）才回退两参数调用，hook 内部自抛的 TypeError 直接上抛，避免重复执行并重复推进缓存/计时状态。
- 单轮收集失败以 WARNING 级别记录对应 `tag`；`workspace` 参数是 `RuntimeContext.workspace`（`workspace/` 根目录），不是 agentspace。
- `build_agent_system_prompt()`：为子 Agent / 多 Agent 构建系统提示词。

### `history_summary.py`

- `summarize_history(history, llm) -> str`：用 LLM 对完整历史做压缩生成摘要。
- `messages_to_text(messages) -> str`：把 `BaseMessage` 列表转换为适合 LLM 阅读的纯文本。
- `extract_last_rounds(history, rounds) -> list[BaseMessage]`：提取最后 N 轮消息的原始对象。

### `tool_chain_compress.py`

- `detect_compressible_chains(messages, min_chars) -> list[ToolChainSpan]`：检测可压缩工具链（链内 tool_call 全部已配对结果、含真实调用、原始体积达 `TOOL_CHAIN_COMPRESS_MIN_CHARS`）；进行中的本轮链因缺少结果天然排除，纯压缩占位链跳过。
- `chain_to_summary_input(chain_messages) -> str`：链文本化（复用 `messages_to_text`，不设全局截断）。
- `build_compressed_chain_messages(chain_messages, summary) -> list[BaseMessage]`：把整链重打包为「伪造的 `CompressedToolChain` 调用（不可调用，参数携带调用数与工具名清单）+ 携带链摘要的配对 ToolResultMessage」。
- 纯函数层，不访问运行时服务；链摘要由 `CompressHistory` / `CompressToolChains` 通过 `buildin_tools/tools/_history_compression.py::prepare_tool_chain_replacements()` 共用 `SessionMetadataService.generate_tool_chain_summary()` 预生成，返回 `entity.puretype_after` 显式导出的 `ToolChainReplacement`，全部成功后调用方才通过 `History.replace_range()` 应用替换。`ToolChainSpan` 仅含索引，继续定义于消息前纯类型 `entity/puretype/session.py`；`ToolChainReplacement` 持有正式消息实例，定义于消息后纯类型 `entity/puretype_after/session.py` 并直接导入 `BaseMessage`，不再由业务模块补装配。两者因类型依赖不同分属两个时期，检测与重打包职责保持不变。

### `history_media.py` 媒体能力投影

`count_history_media(history)` 是无副作用的媒体实例计数入口，复用 `iter_history_media()`，与完整媒体 REST 的 `total_count` 同源但不调用身份补齐或写盘。`BaseAgentLoop.get_session_media_count()` 通过公开方法供 Gateway 的会话 Tab 能力探测调用；完整媒体清单仍由 `get_session_media()` 负责身份迁移和分页投影。

### `history_projection.py`

- `history_row_id()`：按 History 索引和工具调用子索引生成一个骨架代际内稳定的前端行 ID；工具行是以 `tool_call_id` 聚合请求与结果的工具调用卡片。
- `project_history_skeleton()`：扫描完整 History 建立请求—结果配对，生成不含正文和富媒体的全历史骨架或后缀；匹配的 ToolResultMessage 不再产生独立视觉行。
- `project_history_content_rows()`：按完整 History 的请求/结果范围返回普通消息、工具调用卡片和孤立结果降级行，支持结果跨 History 内容页配对。
- `project_history_resources()`：从完整 History 提取去重后的图片和下载资源索引。

投影是只读视图，不改变 `History` 类型、消息实例或 easysave 存储。工具结果 `_meta` 与 `_queued_messages` 分别通过 `agent_support.multimodal.extract_tool_call_meta()` / `extract_tool_embedded_messages()` 与旧序列化路径共用口径。

### 多模态能力生命周期（S14）

预处理消息的探测/转发与系统提示词的缓存读取通过ModalityCapabilitySystem实例。完整请求由System的TaskOwner持有，六路子探针使用TaskGroup收尾；主/参与Agent的模型错误转换边界明确透传停止、取消及生命周期异常组，不把关闭清理失败变成普通LLM错误回复。`ParentAgentLoop._run_tool_loop` 与 `MultiAgentWorker` 的多模态预检调用同样纳入模型错误转换边界：无法转发（`ModalityForwardUnavailableError`，无引用Profile）时终止本轮并把配置指引作为持久化系统状态展示给前端；探针/转发途中的provider错误降级为用户可见错误，不再穿透炸轮次。纯内容块构造、文本转换与显式Profile引用解析仍为独立函数。

### `multimodal.py`

- `wrap_forwarded_description()`：用特殊标签包裹转发描述文本。
- 工具结果由 `util.tool_results.make_tool_result_message()` 直接构造正式消息，不再二次解释传输字典。
- `content_to_text()`：将 content blocks 提取为纯文本摘要（用于日志或前端展示）。
- `extract_tool_call_meta(message)`：直接投影ToolResultMessage.call_meta。
- `extract_tool_embedded_messages(message)`：直接投影正式embedded_messages，保留媒体与来源；旧字段识别只在History迁移器中执行。
- `summarize_message_for_log()`：独立的日志安全视图，支持内存态/序列化态块及单个 dict 块；图片、音频、视频替换为占位符，未知块不输出载荷。默认预览上限为 300 字符；原本不限长的日志入口可传 `max_text_len=None`。不修改 `content_to_text()` 的前端展示行为。

---

## 主会话媒体输入与每请求准备

`history_media.py`提供媒体实例遍历、缺身份归一化、稳定ID定位、轻量分页、候选History及按需预览解析，无Application查询或I/O。控制对象仅为list正文的ImageBlock/AudioBlock/VideoBlock，不扫描Markdown或原工具dict中的文本载荷，不按文件内容去重。

BaseAgentLoop公开 `ensure_media_identity`、`get_session_media`、`get_session_media_block`、`set_session_media_enabled`、`commit_media_description`。身份补齐先保存；开关/成功描述用 `_persist_history_value` 保存候选后更新权威原块，不替换live消息引用，不在处理锁外等整次回复，不在线程池改live History。失败沿已有HistoryPersistenceError上报。正文编辑只有同位置同载荷媒体沿用原实例，否则新实例默认开启。

`multimodal.py::PreparedMultimodalRequest.capture` 在首个await前浅复制消息/块，固定send_multimodal和可信缓存；`prepare_main_multimodal_request`对开启块按tool/user能力直传或转发，对关闭块优先可信描述、可用单跳转发、明确不可用占位，其他错误继续失败。全关闭不做主模型探针。源视图一直保留原媒体，不能把准备后的文字视图赋回循环messages/full_messages。

ParentAgentLoop将最后用户消息按对象身份重连到请求副本，保留动态后缀；MultiAgentWorker仍传None，保持现有后缀语义。描述迟到提交先验证sid/History/实例仍有效，使用最新开关，仅更新成功缓存；不能重建被删除的实例。旧未证明成功的描述不作为可信缓存，已验证描述按实例first-success-wins。

不含子Agent或临时Agent独立历史，不改变原工具结果配对、History整体存储、压缩与旋转策略。原始媒体和前端展示保持，媒体输入Tab的开关从保存后的下一模型请求生效。源码已实施，人工验收/构建尚未运行。

---

## 与子代理的关系

`ParentAgentLoop` 通过 `main.py` 中挂载的 `SubAgentOrchestrator` 创建子 Agent。子 Agent 本身也是 `BasePrivateChatAgentLoop` 的实现（`SubAgentLoop`），但通过 `ParentAgentSink` 将事件路由回父会话的前端。详见 `../subagent/DEV-README.md`。

## System 接口槽位约定（2026-10-20）

`FrontendSink` 单一继承 `IFrontendSink`；`IFrontendSink` 是 Application 的 System 注册槽位和跨模块查询类型，并继承接口层的 `IAgentSink` 获得全部事件出口契约。`ParentAgentSink` 不是 System，直接实现 `IAgentSink`。entry 目录内所有对前端出口的 Application 查询均使用 `IFrontendSink`，不再以 `FrontendSink` 作为槽位类型。

## 事件契约分层（2026-10-21）

向上通信的事件契约只在 `interface/agent_sink.py::IAgentSink` 声明一次：

- `IAgentSink(ABC)`：15 个事件与交互方法（`ask_question`、`request_approval`、`emit_*`），是主会话与子 Agent 出口的唯一抽象类型。
- `IFrontendSink(AsyncSystem, IAgentSink)`：只追加前端专有的连接与广播契约（`register_ws`、`close_session`、`broadcast_*_profile_change`、`resolve_*` 等），不重复声明事件方法。
- `FrontendSink(IFrontendSink)` 与 `ParentAgentSink(IAgentSink)` 分别实现各自契约；`entry/agent_sink.py` 不再定义 `AgentSink`。

因为 `IFrontendSink` 是 `IAgentSink` 的子类型，从 System 槽位取出的 sink 可以直接传给任何声明 `IAgentSink` 的 Loop、StreamConsumer 或审批执行器，不需要 `cast`。新增事件方法只改 `IAgentSink` 一处，两个实现和所有调用方同时生效。

WebSocket 关闭观察超时保留原连接引用并记录资源清理待完成。`StreamConsumer` 接收 Runtime 持有的清理登记器，用于跟踪既有延迟关闭任务；Provider 自身的非超时关闭错误仍按原日志策略处理。

## 单次强制调用工具与输入批次（2026-10-23）

ParentAgentLoop.process_message/_run_tool_loop与MultiAgentLoop.process_message/_cascade显式接收默认false的 `require_tool_call`。Parent与MultiAgentWorker.run以局部first_request_pending在首次consume之前取值并清除，不依赖可被工具重置的计数器；后续工具请求自主选择。多Agent级联在有效初始响应者过滤后建立局部集合，每角色首次实际启动前移除，动态提前仍保留一次，后续回调/新加入角色不强制。resume沿默认false路径，不从历史重建选择。随意聊聊通过继承生效，辅助模型/子会话默认false。

QueuedMessage持有非持久StrictBool字段。普通消息仍可合批和进入工具结果；只有已固定为true的输入通过 `reserve_pending(isolate=...)` 单条成批，Parent/Multi在消费前断言该批次只有一条。ToolInputReservation使用 `stop_before`：对ACCEPTED或RESERVED记录在状态跳过、ready检查前识别强制屏障，禁止越过等锁的强制消息吸收更晚输入；已APPENDED记录不阻挡，普通RESERVED仍可跳过。忙碌补充发送固定false，不因此改为独立轮次。

InputDeliveryBuffer在同一锁内先完成所有候选选择/同步无副作用谓词判断，再统一修改state与reservation_id；谓词异常不留下部分预订。新可选参数默认None，其他Inbox及关闭预订行为不变。控制字段不进入 `_queued_messages`、CharacterConversationMessage或History持久化，输入移交直接保留payload。只做源码及文档实施，未运行校验、构建或应用。

## 主会话结构化活动事件

主会话活动观察通过 `ILoggerSystem` 发布，不写入History。MessageRouter在主会话输入记录成功后发布单条 `message_received` observed事件；ParentAgentLoop/MultiAgentWorker为每个LLM `stream_id`发布response started/completed；ToolExecutor为每个工具调用发布tool_call started/completed。事件只携带安全元数据，`activity_id`复用既有主会话活动快照，`input_sequences`用于输入关联，工具事件必须携带非空stream_id。

事件不替代既有FrontendSink WebSocket消息，也不把标准 Python logging正文转发到前端。普通子Agent不通过主会话ToolExecutor发布首版全局工具事件；ColloquyLoop沿ParentAgentLoop路径复用活动生命周期。

活动事件记录经 `ILoggableSystem.record_activity()` 间接转发：`BaseAgentLoop.record_activity_event()` 保留统一事件构造与会话归属，通过 `app.get_system(IRuntimeSystem)` 发布；ParentAgentLoop、MultiAgentWorker、ToolExecutor及IMainSessionLoop的上层调用保持不变。MessageRouter通过 `IGatewaySystem` 发布输入接收事件。Loop与MessageRouter不继承System，也不缓存Logger。事件字段、发布时序、返回类型与History行为不变；本次未运行校验或应用。

## 全局工具循环配置（2026-10-26）

`BaseAgentLoop.max_tool_turns` 是所有真实Loop共用的公开只读入口，通过 `IRuntimeSystem.max_tool_turns` 读取服务端内存值，不复制配置到Loop。`ParentAgentLoop`（含随意聊聊）与 `MultiAgentWorker` 每次进入下一迭代前捕获有效上限，和原计数器比较；超限日志/提示使用导致退出的同一个局部值，保存期间已发模型请求、审批和整批工具继续提交收尾。旧 `_MAX_TOOL_TURNS` 模块别名已删除。

只改变上限来源：保留每轮计数增加位置、`resets_turn_counter` 工具重置、取消/配对/History/旋转与多Agent级联深度；循环轮次不是同批工具条数。提高额度不自动恢复已结束回复。主会话在执行工具循环前通过 `read_template('messages/tool_turn_limit.txt')` 读取并严格校验唯一 `{{MAX_TOOL_TURNS}}` 占位符，超限时显式替换；缺失/空模板直接失败，不输出空状态或硬编码中文兜底。

配置不进入History、LLM Profile或客户端参数；存储/默认/恢复语义见system文档。仅源码实施与只读审阅，未运行校验、构建或应用，动态边界与原计数兼容性待用户人工验收。

## 全应用连接最终关闭（2026-10-28）

FrontendSink的close_all_connections继续由唯一_close_task持有；每条连接实例的实际ws.close另由_connection_close_tasks强引用。软观察超时只记录pending，不用asyncio.timeout取消真实close，最终等待同一task终结再删除匹配连接。不同连接实例以身份区分，旧连接清理不能删除已替换项。明确网络断开仍按既有规则处理；非网络清理错误立即交Runtime记录，应用不会提前结束loop并取消剩余释放。单会话close_session、消息协议和History提交顺序不变。本次未运行校验或应用，等待用户人工验收。

## FrontendSink 的 Runtime 依赖继承（2026-10-30）

`IFrontendSink` 的直接基类改为 `IDPRuntimeSystem`、`IAgentSink`、`ABC`；`FrontendSink` 仍只继承 `IFrontendSink`，显式调用该接口的无参构造。Runtime 依赖及日志能力由公共基类链自动提供，事件契约仍唯一来自 `IAgentSink`，最终依赖集合和注册槽位不变。

FrontendSink 现有 `_runtime` 赋值、发送/交互任务、关闭连接及错误处理不改，关闭期继续使用已有引用，不依赖解绑后不可用的默认 `runtime` 动态查询。`ParentAgentSink`、各 Loop、工具执行器和消息队列均不加入 System 继承，保留原有引用与查询方式。无消息协议、History 或持久化变化；未运行校验、构建、实际导入或应用。

## FrontendSink 无 Runtime 缓存（2026-10-30，当前约定）

FrontendSink删除`_runtime`，发送/交互及初始化通过继承`runtime`访问。原关闭主体移至绑定期间执行的`virtual_prepare_shutdown`；真正解绑钩子由公共基类核对准备结果。本节覆盖前节缓存保留约定。每连接close完成观察在注册时绑定`on_failure`，不在迟到回调执行时查询System；仍等待真实close与请求交接，保持1秒发送期限、1001应用关闭和4004删除语义。

ParentAgentSink、各Loop、工具执行器和消息队列不是本次System迁移对象，原显式Runtime引用/注入保持。History、事件协议、审批及21个System槽位不变；未运行校验、导入、测试、构建或应用，需用户部署后验收。

## Gateway组件化的合并前置条件（2026-10-31）

BaseAgentLoop.merge_sessions保持原成功/已识别摘要或变量继承拒绝的SessionMergeResult，以及初始化清理、History提交和归档顺序。仅将缺失session_manager、缺失_session_store两项内部依赖破坏直接抛RuntimeError，不能让HTTP把它们伪装成普通业务拒绝。entry不依赖HTTPErrorDetail、APIComponent或Gateway HTTP异常，不改持久化模型/key。

HTTP端点已迁至gateway/apis，聊天连接由ChatWebSocketAPI交给原MessageRouter；Loop不新增当前请求/端点状态，输入投递、工具/History提交、活动登记与关闭反馈所有权保持。源码修改尚未运行导入、校验、构建或应用，用户需完整部署后按网关任务人工验收。

