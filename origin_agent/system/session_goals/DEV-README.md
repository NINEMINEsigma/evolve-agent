# system/session_goals/ — 会话待办与目标

## 所有权与模型

唯一 SessionManager 持有 `SessionGoalService`，通过 `ISessionManager.goals` 访问，不新增 System。服务与 `SessionGoalStore` 在 Runtime 主事件循环维护每会话根、准入、序列化和提交；不用独立 Agent 循环或浏览器定时器驱动业务。

`SessionGoalsData` 保存有序单层 TODO、至多一个未关闭目标、报告及只追加日志。修订号与日志序号一致，写工具用 expected_revision 拒绝陈旧提交。TODO 可独立维护；目标关联 ID，关闭后的历史快照不随独立修改变化。状态、关联、进展说明及系统强制结束均记录真实作者/原因，不伪造 Agent 报告。

成功关闭要求非空报告，关联 TODO 全部完成或有原因取消；Agent 失败关闭也要求报告，但允许未完成 TODO。用户取消、退出、明确整轮故障不要求模型补报告。关闭不恢复审批模式、不取消无关 Cron/子Agent/Shell。只有主会话主Agent可管理，独立子/临时Agent及其他多Agent参与者不继承权限。

## 工具与提交

core 提供 ReadTodos、UpdateTodos、StartGoal、UpdateGoal、AppendGoalLog、CloseGoal、ReadGoal。StartGoal 为 critical，其他写为 write，读取为 safe；全部属于 core 工具集且 `main_agent_only`，仅主会话主 Agent 可用。StartGoal/CloseGoal 拒绝同批后续调用，权限在定义过滤、审批前、Registry 和服务提交前一致校验。

handle 校验并准备调用材料，after_handle 在 History 提交后复核 goal_guard 的 Loop、generation、round 和中断事实，再执行真实提交与结果回填。非 YOLO 启动要求审批 Profile，手动先 strict 切脱手再保存目标；保存失败显式补偿，双失败并组，不承诺跨文件事务。审批模式通过既有 HANDSFREE_MODE 发布，critical 仍按原规则审批。审批基础设施失败在拒绝结果提交后停止本轮并关闭活动目标，正常 deny 与普通工具失败不自动扩大成整轮失败。

## 自动继续、等待与取消

主会话冷加载成功时绑定目标服务。若 Loop 注册失败，`unbind_loop(session_id, *, expected_loop)` 仅撤销匹配实例的运行期绑定，失效当前代际和空闲检查，保留已存目标、TODO 与转移数据；归档冷加载不绑定。

目标活跃且真正空闲、无待通知 Cron 时，经现有 SessionMessageQueue 登记一条 Role.USER、角色名 system、带 goal_ticket 的输入。排队、未 ready 投递、审批、工具和回复任务都不是空闲；一次只接收一个，失效 ticket 保留说明但不重执行。

`InputDeliveryBuffer.accept_if_empty` 与 `CronRouter.try_when_no_agent_notification` 按 Runtime→Cron→InputBuffer 锁序进行内存准入，覆盖执行完成到结果交接窗口。模板读取在 Cron 锁外。准入被阻止即结束，等待 Cron 完成/取消/迁移、真实轮次收尾、队列 handoff 或 Loop 绑定事件重新合并检查，不用 call_soon 自旋或模型轮询。

目标活跃时主会话动态豁免工具轮次上限；多Agent级联边界保留，自动继续只初始唤醒主Agent。没有总 token、总时长或无进展预算，普通文字回复不会自行结束目标。

用户取消按 goal_id 及捕获回复任务处理，重复取消不影响后来目标。手动终结在 termination_scope 内先 `interrupt_for_termination` 确认捕获轮次停止，再等子Agent、摘要、归档，耗时边界复核 Loop 身份；不等于摘要期间普通输入的排他事务。目标终态与真实轮次中断结果分别返回。

## 存储与错误

目标根 `goals.es` 和 `_goal_transfers/<ID>.es` 使用独立 v1 与稳定类型名。Store 保持 sessions_dir 业务构造参数，在实际 I/O 查询 Application 的 FileSystem，不传播或缓存服务。路径拒绝链接、Windows reparse、错误类型及保留目录大小写别名，只有真正缺失才返回空根且不创建文件。

contains 后按版本读取，未知 key、损坏、非法嵌套对象直接失败。保存把 BaseModel 交给 `IFileSystem.save_model_atomic`，保留其他 key，唯一同目录候选和内层保存/清理全部完成后原子发布。必要保存失败为 SessionGoalsPersistenceFailure，并封闭该会话写入。

日志验证开始/变更/关闭顺序，不允许同时两个活动目标、先关后开或关闭后继续修改。日志 before 倒序、after 固定闭区间正序，分页不截断持久日志。退出逐会话严格保存 interrupted，单个失败仍尝试其他会话并保留异常组。

## 恢复与自动延续

启动先只读检查 prepared 转移。存在时 strict_startup 只读原主索引，禁止先恢复备份、重建目录或创建随意聊聊；全部恢复完成才继续初始化，不补跑父子关系修复。

prepared 提交证据为原主索引来源归档、目标存在且 parents 含来源、两端目标根转移 ID 一致；来源仍 active 走回滚，缺失/矛盾证据失败，不从反向展示列表推断。

延续依次保存 prepared、目标候选、来源只读根并严格归档，随后迁移动态端点。索引提交后，无论端点处理成功或抛出提交后专用异常，都先发布权威缓存及交接记录，handoff 仍封闭。成功时保存 committed 并继续迁移 Cron/Shell，Loop/Cron 真正改挂才解除；端点失败时保留 prepared，按 target/goal 严格保存失败关闭，允许在 STOPPING 内完成必要收尾，不回写旧来源。启动按索引判定 prepared 是否已提交，已保存的 failed 不重开，仍运行的目标按恢复规则中断。普通分支/合并为空目标，不自动继承。

合法永久删除前给相关 committed 记录写删除授权。恢复依记录、端点身份和授权识别合法删除；历史链接只读展示，不请求恢复已删除会话。

## 查询与目标 Tab

七路 REST 为 summary、todos、goals、goal detail、goal todos、journal、cancel；没有用户创建/编辑 API。目标 Tab 统一只读展示并提供取消，执行由服务状态决定。

`useSessionGoals` 是前端唯一会话数据源：summary 串行轮询与 todos/history/detail/goalTodos/journal 通道独立，按会话/请求代际隔离。TODO 累计连续前缀，版本冲突只恢复一次；历史首屏和遍历前沿分开，日志维护真实覆盖区间与未读缺口。取消 POST 30 秒超时不重发，不把目标 cancelled 等同于工具已停止。

页面紧凑单列，运行目标及其关联 TODO 同组；历史条目默认折叠，内含说明、关联快照、报告和目标日志，全会话日志另有折叠入口。四状态图使用服务端全量计数与项目语义颜色，取消和完成分开；Markdown 不执行原始 HTML。独立预览仅内存模拟。具体 UI 契约见[前端文档](../../frontend/DEV-README.md)。

## 开发要求

修改恢复流程必须保留原证据、提交点和失败归属，不增加启动自动修复；修改工具须同步 guard、权限与 after 提交。数据结构/语义变化升级 key，并明确旧版本处理。源码完成不等于运行通过，开发助手AI不代跑校验、构建或应用。
