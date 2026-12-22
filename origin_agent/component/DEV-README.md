# component/ — MCP、Cron 与动态端点服务

本包包含 MCP 管理工具、Cron 路由/模型和动态端点服务。目录名不意味着其中每个类都是 framework Component：CronRouter、DynamicEndpointSystem 都是按接口槽位注册的 System。审批在 [system/approval](../system/approval/DEV-README.md)，内置工具在 [buildin_tools](../buildin_tools/DEV-README.md)。

## 模块地图

| 模块 | 职责 |
|---|---|
| `mcp_tools.py` | MCPRefreshTool 与独立 TOOLSET 声明 |
| `cron_router.py` | Cron 唯一任务表、路由、Timer、执行与关闭 |
| `cron_tasks.py` | Cron 任务模型和时间解析 |
| `dynamic_endpoints.py` | 动态端点唯一注册表、归属、JSON 存储与迁移 |

自定义异常从 entity.error 导入，纯数据/常量留在相应 entity 包。业务实现不缓存 Runtime，使用 IDPRuntimeSystem 的 runtime 属性；绑定期间完成关闭准备，解绑后只核对结果。

## MCP 管理入口

`MCPRefreshTool(TypedTool[None])` 是 safe 异步工具，以 `TOOLSET = BaseToolSet(name="mcp", tools=(MCPRefreshTool(),))` 独立注册。handle 将刷新数据包装为 ToolOutput，调用状态固定 None；导入不连接、不安装回调、不持有 MCP 状态。

连接、OAuth、stdio 进程、请求与清理归 MCPSystem/MCPCore。刷新仍应用整份配置，工具从实际 `ToolContext.character_name` 传入角色名，报告只显示该角色可见的服务器；不接受模型指定身份。远端工具和资源/提示词辅助操作使用同一 Registry 和正式内容映射，保留 isError、媒体及独立元信息，不把二进制降为文字，不在本模块重复清理。当前 MCP 客户端的 JSON 配置以服务器名称为键，值为单个配置对象或按 Agent 归属区分的同名配置数组。配置位于 RuntimeContext 指定的 MCP 路径，默认在工作空间内。保存不会连接服务器；同名配置分别按角色刷新状态，刷新不改会话加载意图。详细协议见 [abstract](../abstract/DEV-README.md)。

## Cron 生命周期

`CronRouter` 经 ICronRouter 查询，依赖 Runtime、Sandbox、SubprocessRunner、FileSystem。工具层只调用公开 schedule/reschedule/list/trigger/cancel 等方法，不读任务内部字段。

awake 严格加载并验证 JSON，缺文件可初始化，损坏/非法任务失败；直到应用 RUNNING 的 activate 才安排 Timer。所有真实 Timer（包括取消但未退出的）由实例持有，join 确认后移除。替换/取消的 Timer 不得再执行另一轮，任务删除不丢失在途命令所有权。

命令经 Runner 的独立 Cron 前缀执行，Timer 线程通过线程安全提交交给 Runtime loop 清理，不直接 create_task；wait 任务不创建进程。非零退出是任务结果，不自动重试。迟到创建会复查 Runtime 停止状态。

接收锁序为 Runtime→Cron，任务快照和同路径原子写在 Cron 事务锁中完成，Runtime admission 不做 I/O。freeze 取消 Timer 但保留 should_schedule 和真实引用；关闭先终止命令，再在线程 join Timer，超时仍持有资源且汇总错误。停止后的迟到结果保留结局/日志，不再唤醒模型。关闭准备与真实工具屏障见 [system](../system/DEV-README.md)。

## Cron 存储、通知与展示

FileSystem 只执行物理 I/O，Cron 保有锁和业务顺序：Sandbox 授权日志路径，UTF-8 追加并关闭流，保存任务状态，再投递结果。计数/结束状态仅由真实执行提交；全局冻结不改持久 should_schedule。必要保存与内部错误报告生命周期失败；附加诊断只含 session_id/task_id/is_wait，不覆盖原错误或额外记录命令正文。

结果持久化后，Timer 在 Runtime/Cron 锁外通过 Future 等待运行时循环交接。主会话通过 SessionManager 绑定的回调检查写入资格并按需恢复，独立子Agent只复用已有 Inbox。加载前后复查准入、取消和目标，归档不接收。等待超时可撤销未开始的回调；已开始则报告失败，仍保留 Timer 和运行记录直到实际结束。关闭后的迟到结果不加载会话。`CronTaskInfo.is_wait/wait_message` 从真实任务字段映射，不根据名称或命令猜测。REST 保持 `/api/sessions/{id}/cron-tasks/...`。

内部为数值 Unix 秒，服务 next_run/last_run 为带时区 ISO，REST 与前端按原精度解析。Cron 工具在 ToolOutput 包装前复制并格式化本地秒级文本，null 保留、message 使用同一值；格式化若在创建副作用之后失败，不承诺回滚或自动重试。

## 目标自动继续的 Cron 准入

`has_pending_agent_notification` / `try_when_no_agent_notification` 包含待调度且通知 Agent 的任务，以及执行结局尚未交接的 `_running` 任务；不通知 Agent 的任务不阻止目标续行。不能只看 should_schedule。

action 在 Runtime→Cron→InputBuffer 锁序内只执行内存准入，禁止 I/O、await 或反向服务查询。调度、取消、清理、完成与迁移后，在锁外通过现有主队列请求空闲检查，不引入 Cron→SessionManager 依赖或跨线程目标修改。关闭目标不取消无关后台资源，后台结果不会重开旧目标。

## 动态端点归属与提交

`DynamicEndpointSystem` 经 IDynamicEndpointSystem 查询，依赖 Runtime、SessionManager、FileSystem。唯一 `_records` 以 `(session_id, agent_name, name)` 为键，保存合法不可变记录；lookup 和列表过滤归档、缺失及删除中会话并返回副本。普通注册要求未归档主会话，重复报冲突；取得沟通端点按当前主Agent角色和固定名称幂等取得或注册。注销必须指定完整自身归属，同名跨会话/Agent不互相覆盖。

注册/迁移在写入前验证完整身份和 URL；迁移先验证全部候选并拒绝目标冲突。无变化不写盘，候选原子保存成功后才发布内存，不把旧磁盘条目重新合并回来。close_admission 阻止新注册/迁移/显式注销，不删除配置；永久删除会话使用独立清理入口。

端点服务在启动时清理归档/缺失会话的残留并严格保存，再向 SessionManager 绑定归档效果；关闭时解除。归档索引先严格提交，普通归档删源记录，旋转在同一端点候选中移除源身份并迁移到后继。索引已提交后端点保存失败上报 Runtime，不能回滚后继；归档过滤立即生效。

## 动态端点 JSON 与地址

`dynamic_endpoints.v2.json` 根含真正整数 `schema_version=2` 与稳定排序 endpoints 列表；拒绝未知字段、重复身份及非法记录。只有 v2 不存在才读 legacy `dynamic_endpoints.json`，逐条核对键/name与路径；首次真实变更（包括启动清理）写 v2，legacy 冻结。坏 v2 不回退、不伪空，不悄悄改旧身份。冻结文件不是最新备份，回滚需对应数据备份。

注册/列表共用 util.dynamic_endpoint_urls，三个身份路径段分别编码，保留中文逻辑名，调用方不重复编码。相对 URL 用于浏览器；监听 0.0.0.0 时生成的绝对地址为 127.0.0.1，并注明仅同机，远端按实际部署入口调用。监听配置不因此改变。

输入的空内容拒绝、目标复检、202 接收语义及三条消费路径见 [gateway](../gateway/DEV-README.md) 与 [entry](../entry/DEV-README.md)。工具适配位于 buildin_tools/extools，不持有第二份端点/任务状态。

## 开发要求

保持真实 Timer、进程与请求的所有权，观察超时不能等同释放；必要 JSON 写入失败不能伪成功。新增端点字段/存储语义须设计明确版本和缺失版本处理，不能借启动自动修复隐藏问题。文档直接更新当前主题，部署和运行验收由用户执行。
