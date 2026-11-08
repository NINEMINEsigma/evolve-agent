# system/session_goals/ — 会话待办与目标

## 物理存取委托FileSystem（2026-11-08，阶段4）

SessionGoalStore保持原sessions_dir构造参数，不接收或缓存IFileSystem；私有只读_filesystem属性及_checked_path(path, *, directory)在I/O时内部查询Application.current().get_system(IFileSystem)，Gateway SessionManager保留显式FS依赖。路径检查继续只对真正缺失返回False，拒绝符号链接、Windows reparse和错误类型；实际lstat、列举、删除与easysave交给FileSystem。目标与转移记录继续先contains再按原版本读取，直接保存BaseModel，业务验证、错误族与状态提交顺序不变。

保存使用IFileSystem.save_model_atomic(key, make_config(path), candidate)，沿原共享删除读取、其他key保留、唯一同目录临时文件及嵌套easysave完成后发布的策略。Store在使用时查询架构；SessionGoalService仍持有状态、准入和序列化，不把业务移入底层，其自动继续模板使用system.templates运行期入口，保持原调用位置与空闲准入边界。旧util.easysave_io与util.atomic_io已退役，完整接口/例外见[FileSystem文档](../filesystem/DEV-README.md)。key/模型未变，未运行任何验证或应用。

## 等待与目标页修订（2026-11-05，当前约定）

空闲检查被Cron或其他输入拒绝时直接结束，只由Cron完成/取消/迁移、真实轮次收尾、队列交接与Loop绑定等事件重新合并检查；不再用call_soon持续自调度等待，模板读取仍在Cron锁外。原Runtime→Cron→InputBuffer准入顺序、ticket及单活动目标规则不变。

手动终结先在termination_scope内调用主会话公开interrupt_for_termination，按捕获轮次确认停止，再等待子Agent、摘要和归档；HTTP在耗时边界核对Loop身份。此保护不等于整个摘要期对普通输入提供排他事务。

目标页读取分summary与todos/history/detail/goalTodos/journal五通道；累计TODO保持offset=0及连续前缀，版本冲突仅一次summary核对及0页重读。日志独立默认全会话，包含独立TODO事件；覆盖上界及未读区间显式保存，不从已显示条目的最大序号猜完整性。历史分页的首屏身份和遍历前沿分开，保留缓存不代表中间区间已读。取消仍按goal ID，分别展示目标终态和轮次中断事实。

前端全量四状态图只使用服务端summary计数，取消不冒充完成，Markdown日志和报告不执行原始HTML。独立视觉实现只采用数据诚实、灰阶、清晰排版原则，不复制Lieflat Charts受限模板/token/CSS、不新增图表或字体依赖。以上覆盖下文前端早期实现的简略描述；服务持久化模型、easysave key、typeref、审批/History版本及parents恢复证据均未改。R5＋R5a＋R6源码/文档实施与文本核对不代表运行通过，用户人工验收见任务V57—V76。

## 当前约定（2026-11-04）

`SessionGoalService` 由唯一 SessionManager 持有，不是新 System；Application 拓扑不变。服务与 SessionGoalStore 共同维护每会话根，所有读写/提交在 Runtime 主事件循环执行。工具通过 ISessionManager.goals 取得同一服务，不能导入模块级单例、创建独立 Agent 循环或使用浏览器定时器驱动业务执行。

`SessionGoalsData` 持久保存有序单层 TODO、至多一个未关闭目标、目标报告及只追加日志。修订号与日志序号一致，写工具以 expected_revision 拒绝陈旧提交。TODO 可脱离目标独立维护；目标保留关联 ID，历史冻结快照不因后续独立修改而变化。所有状态/关联变更与 Agent 进展说明留痕，系统强制结束明确作者与原因，不伪造 Agent 报告。

普通成功关闭要求非空报告、所有关联 TODO 已完成或有原因取消；Agent 失败关闭同样要求报告但允许未完成 TODO。用户取消、程序退出、明确整轮故障不要求模型补报告。关闭不恢复审批模式、不取消无关后台资源。独立子/临时 Agent 不继承管理权限；多Agent仅主Agent可管理。

## 工具和提交时序

七个 core 工具为 ReadTodos、UpdateTodos、StartGoal、UpdateGoal、AppendGoalLog、CloseGoal、ReadGoal；StartGoal critical，其他写工具 write，读取 safe，全部 MAIN|MULTI_AGENT 并 main_agent_only。StartGoal/CloseGoal 拒绝同批后续调用。main_agent_only 在定义过滤、审批前、Registry 执行和服务提交前一致校验。

变更工具 handle 只校验并准备调用材料，after_handle 在 History 提交后再次核对 goal_guard 的 Loop 身份、generation、round 和中断事实，执行真实提交与结果回填。StartGoal 在非 YOLO 下要求审批 Profile，手动模式先 strict 切脱手再保存目标；失败显式补偿，保留非跨文件事务边界。成功后使用既有 HANDSFREE_MODE 发送模式，其他危险等级仍按原规则审批。

## 自动继续与工具轮次

目标活跃且真实空闲、没有待通知 Cron 时，服务使用既有 SessionMessageQueue 登记一条 Role.USER、角色名 system 的输入，携带 goal_ticket，回到正常主会话回复。排队输入、审批、工具、未 ready 投递和回复任务均不是空闲；一次只接收一个，失效输入保留说明但不重新执行。

InputDeliveryBuffer.accept_if_empty 和 CronRouter.try_when_no_agent_notification 在同一接收边界判断，覆盖 should_schedule 结束到结果交接的窗口。Cron 完成/取消/迁移与回复收尾、Loop 绑定和启动都合并触发检查，不轮询模型，不因普通文字回复关闭目标。

目标活跃时主会话的 is_tool_turn_limit_reached 动态豁免工具轮次上限，其他子会话不受影响；多Agent角色级联边界保留，续行只初始唤醒主Agent。不增加总 token、总时长或无进展预算。

## 持久化、恢复和延续

目标根 `goals.es` 与 `_goal_transfers/<ID>.es` 使用独立 v1，模型/枚举登记稳定名。保存直接 BaseModel 经 `util.easysave_io.save_model_atomic`，先写同目录临时副本，内层保存/清理完成后原子替换；必要保存失败继承 LifecycleFailure 并封闭该会话写入。缺目标文件仅返回空根，不创建文件；未知 key、损坏或非法嵌套对象失败，不伪空。Windows 保留目录大小写别名也拒绝，提交记录目录拒绝链接/reparse。

日志逐项验证目标开始、变更、关闭顺序，不允许两个目标同时未关闭、先关闭后启动或关闭后继续修改。分页读取目标和 TODO；日志 before 倒序与 after 固定闭区间正向读取，支持提示未读缺口，绝不截断持久日志。

启动时先只读检查 prepared 转移，存在时 strict_startup 只读主索引，禁止备份恢复、目录重建和随意聊聊创建；全部转移/遗留恢复成功后才允许随意聊聊初始化。父子关系修复保持移除，不在恢复之后补跑；连续失败启动或中途强杀不会把恢复副本洗成原始证据。prepared提交判定使用来源在原主索引中的归档状态、目标存在且parents包含来源，以及两端目标根的转移ID；来源仍active则沿原回滚路径处理。缺失或矛盾证据明确失败，不读取已退役的SessionInfo.continuation，不根据反向展示列表推断。

自动延续逐次记录 incoming/outgoing ID。保存 prepared 记录、目标候选与来源只读根后严格归档；S4 成功立即发布权威缓存但保持 handoff blocked，随后保存 committed 记录并迁移资源，Loop/Cron 真正改挂才解除。失败始终按 target/goal 精确关闭，不回写旧来源；一个会话保存失败不影响其他会话必要关闭尝试。普通分支/合并保持空目标，不自动继承。

合法永久删除前对关联 committed 记录写入删除授权。恢复只依据记录、端点身份与授权识别合法删除，不依赖会被普通分支修改的 continuation 指针。历史链接删除后只读展示，不请求恢复已删除会话。

## 查询与目标 Tab

七路 REST 为 summary、todos、goals、goal detail、goal todos、journal、cancel；无用户创建或编辑 TODO/目标 API，取消以 goal_id 为准并绑定捕获的回复任务，重复取消不影响后来目标。目标 Tab 是唯一整合只读视图，只额外提供取消；服务端状态而非浏览器状态决定持续执行。

前端 useSessionGoals 为单份会话数据源，串行 summary 轮询、会话/请求代际隔离；TODO 和快照分页，日志 before/after 去重及有限自动补齐；取消 POST 30 秒超时不自动重发，真实中断结果与目标终态分别显示。Markdown 不启用原始 HTML 执行。独立预览仅内存模拟，不调用模型/真实服务。

## 实施和验收

P1＋R1—R4.1 已实施主要源码，具体进度与偏差记录以任务 `.tasks/2026-11-03_4_session-todo-goal-mode.md` 为准。保留新摘要扩展回调及审批 hooks 移除边界，不恢复已退役参数。无 History key、Profile 存储或现有审批模式版本变更；新增 goal 文件首次写 v1。

仅完成源码/文档修改与只读差异审阅，未运行实际导入、测试、校验、构建或应用。用户须停止应用、备份数据与本地进化修改，配套部署完整后端前端并自行在运行时前端目录构建/刷新；不操作运行时副本。人工验收按任务 V01—V56，源码完成不等于运行通过。
