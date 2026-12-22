# subagent/ — 子Agent编排

本包实现主Agent与独立子会话的编排。普通子Agent拥有独立 History、Inbox 和工具循环；临时Agent执行一次任务。多Agent协作共享主会话 History，由 [entry](../entry/DEV-README.md) 的统一 `AgentLoop` 参与者级联实现；主会话、普通子会话与临时子会话是同一个 `AgentLoop` 类的不同构造配置。

## 模块与所有权

| 模块 | 职责 |
|---|---|
| `orchestrator.py` | SubAgentOrchestrator System、按父会话隔离的 _OrchestratorContext、启动/停止/反馈交接；以显式字段构造统一 `AgentLoop`；为每个活跃子 Loop 注入 `ParentAgentInteraction` 并订阅其输出事件 |
| `context.py` | 从角色或完整 Profile 构造 SubRuntimeContext；纯模型定义在 entity/puretype |
| `profile.py` | CharacterProfileResolver，动态解析角色档案 |
| `../entry/agent_loop.py::AgentLoop` | 统一执行单元；子会话通过 `prompt_mode="child"`/`"task"`、`subagent_context`、`max_tool_danger_level`、`wait_for_input`、`persist_history_on_stop`、`interactive`、`approval_required` 等字段表达差异 |
| `../buildin_tools/multiagenttools/` | 启动、聊天、审批、停止子 Agent 的工具 |

SubAgentOrchestrator 注册在 ISubAgentOrchestrator 槽位，继承公共 Runtime 查询能力，不缓存 Runtime。依赖包含 SessionManager、FileSystem 等业务接口。_OrchestratorContext 和 Loop 不是 System，不加入全局槽位。编排器在仍绑定架构的 virtual_prepare_shutdown 中完成 shutdown_all、后台任务和依赖引用收尾。

每个 parent_session_id 对应一个上下文，持有活跃 Loop、真实 run task、启动 task、waiter 和状态推送任务的强引用。launch/chat/approve/stop/get_snapshot 跨层只传正式 BaseModel；序列化在工具或网络边界执行。快照包括 status、feedback、pending_approvals、interactive；运行状态为 running/completed/terminated，无数量上限和等待队列。

## 角色档案与配置

CharacterProfileResolver 每次扫描 `ws:characters/roleplay/` 和 `ws:characters/task/`，不维护持久注册表或缓存。每个角色需要 profile.md 和 profile.md.meta，名称跨两类全局唯一。列表保留无效条目及错误，启动拒绝无效角色。

| 元数据 | 语义 |
|---|---|
| `[description]` | 可选简介，去首尾空白，保留内部换行，不截断；用于发现目录 |
| `[llm_profile]` | 引用已有 LLM Profile，缺失或失效拒绝启动 |
| `[profile]` | 按行列出附加提示词逻辑路径，按顺序各成为独立 system 段落 |
| `[avatar]` | 可选头像逻辑路径，首行非空值；展示扫描独立于角色可运行性检查 |

profile.md 是第一个自定义 system 段落。附加文件不存在、类型或权限错误均拒绝启动；重复名称也不可启动。角色目录枚举、附加提示词和头像检查通过 Sandbox.bind_read，同一目标的检查与读取使用同一绑定，不直接访问物理路径。CharacterProfileError 集中定义于 entity/error/subagent.py。

SubRuntimeContext 保存完整 llm_profile、system_prompts 和 tool_timeout。普通子Agent在同步构造时完整捕获角色引用的 Profile；主会话非主参与者也同样使用实例固定快照。源配置后续修改、删除或改名不重绑定已有实例，新建时重新解析。RunSubAgent 不接受 temperature 覆盖。

TaskAgent 在工具执行时通过父主会话公开接口捕获最新完整 Profile，父会话无配置则失败。完整图复制保留共享引用与环；不降级为模型标量。Read 和模型均读取该实例 Profile，包括 force_read_media_as_user。显式多模态引用固定，全局回退在每次转发时读取。

客户端在 run 的局部 Scope 内创建并持有，普通子Agent的空闲等待也属于该 Scope；退出 finally 登记退役，独立执行文件锁、Cron 和状态清理。Loop 不保存重复 _llm/_llm_profile。

## 启动、输入与反馈

子会话反馈、刷新快照和存档回放复用正式回复部件的公开展示投影，按位置呈现正文和思考。快照和存档回放通过 `message_body_text()` 提取助手正文：原有字符串投影原样保留，块列表转成可读文本，不显示块对象的 Python 表示。

用户行的固定与动态上下文扩展独立于正文投影；实时回显在正式追加后发送，mod 评估完成以同一 History 索引更新该行。恢复回放与快照共用该投影。模型等待是非持久化状态，只覆盖实际模型请求及其准备，不等同于运行状态、父 Agent 投递限制、工具执行、审批或空闲。编排器为显示更新分配进程内序号；每个父会话按登记顺序发送，快照包含同次捕获的序号。已失效连接不接收旧更新；移除仍按真实清理结果发布。临时 Agent 自然完成后同连接可见完成态，后续权威快照不再列出已回收实例。

启动先等待持久化暂停解除（HistoryPersistenceSystem.wait_if_paused），再准备配置、显式恢复与回放；登记实例和全部回放在同一个不等待的阶段完成，再创建真实 run 与 waiter。启动状态不产生伪聊天行，失败回滚登记和任务，不降级为历史为空。用户投递回执仍只证明 Inbox 接收，忙碌期间要等输入真正追加后才出现在消息列表。

Inbox 使用 InputDeliveryBuffer：初始 prompt、父消息和人类直投均作为 `InboxMessageInput` 事件经子 Loop 的公开输入终端发布并登记 sequence，再把有序正式块追加到内存 History；正常消费和关闭刷新走同一块提交路径。`_OrchestratorContext` 在登记活跃子 Loop 时注入 `ParentAgentInteraction` 并订阅其输出终端（`_ChildOutputSubscriber`），在停止、清理和启动回滚时解除订阅并关闭终端。人类直投对文字、图片、音频和视频保留原顺序，身份说明以文本包装，不把媒体序列化成正文；每个接收方持有独立块。父 Agent 消息仍为文本；发送者使用实际父角色，省略时用构造记录的 _parent_character_agent 或默认角色，不读取 Runtime 全局主名称。注入同时唤醒 Inbox 与 Loop 的 _wake_event，纯文本回复后仍可继续接收。

user_direct_unavailable_reason 只查询已有上下文；启动中、缺失、临时Agent、完成/终止、Inbox 冻结均拒绝。chat_user_direct 在真正注入前复检，中间无 await。accepted 只证明进入 Inbox；注入成功后的 WebSocket 不可达不改称拒绝，回执缺失也不能推断未投递。Gateway 将结果关联原 client_message_id。

反馈由 append_feedback 登记并唤醒 waiter，或由待审批变化唤醒。运行期 waiter 用 SessionManager.ensure_session_loop(writable=True) 按需恢复父会话，将未交接反馈一次性作为 `[subagent-result]` 入队。会话缺失、删除中、归档或旋转的访问拒绝记为未投递，不改投或自动重试。关闭先冻结 waiter，改由 SessionManager.accept_shutdown_feedback 交给已持有的父Loop，只处理关闭批次，不加载会话或重新启动父模型。

## 工具权限与审批

每个子会话 Loop 默认从 core 开始，拥有独立的内存已加载集合；加载状态不持久化。本地工具表、ShowTool 和执行授权必须一致：普通子Agent使用已加载工具集 ∩ check_fn ∩ 通用角色约束，临时Agent在此基础上由构造字段 `max_tool_danger_level=ToolDangerLevel.safe` 限制危险等级。构造期不再生成独立的静态授权清单，启动日志的工具数来自 `get_effective_visible_tool_names()`。

LoadToolset 只改变已加载集合，不扩大权限或危险等级上限。临时Agent不进入审批（`approval_required=False`），伪造/陈旧越权调用返回失败工具结果。普通子Agent使用父主会话模式：YOLO、safe 或白名单命中直接执行；手动模式其余调用进入 _pending_approvals，由父Agent调用 ApprovalSubAgent；脱手模式经审批模型。白名单匹配工具及规范化参数。

SUB_SESSION_POLICY 将 write/dangerous/critical 都列为需审批。自定义 critical 若开放给普通子Agent，仍走父Agent或审批模型路径，不能套用主会话 critical 强制用户弹窗规则。主会话多Agent参与者使用主会话策略。共享策略见 [approval](../system/approval/DEV-README.md)。

工具均为对象 TOOLSET，按 before → handle → History commit → after 执行。批次声明先截断，再保存 assistant；丢弃调用不审批、不执行、不补结果。子Loop使用 Registry 与 ToolPostprocessor，不调用主会话 ToolExecutor.execute。主体异常产生错误结果并跳过 after，正常返回的业务错误仍运行 after；after 内部异常继续传播。

普通子 Agent 与临时 Agent 在审批或工具授权前处理请求级 dispatch_error，将错误与接受的 function_call 按 call_id 配对后继续工具循环。

正式 ToolOutput/ToolResultMessage 将正文、call_meta、embedded_messages 分开。子/临时Agent在审批后执行前采一次 application_time_ms，本地时间由同值生成；不能称为父Agent审批申请时间。耗时与偏移使用单调时钟。Read user_blocks 在原批次末尾交付一次；取消只配对已接受但未执行的调用。

Registry 持有真实异步任务、同步 Future 与线程池，取消等待不等于 handler 结束。停止、持久化和生命周期失败不得改写成普通工具错误或正常完成。

## 提示词、功能指导与媒体

普通子Agent每次从 _ctx.system_prompts 的局部副本组装角色、身份/投递协议、动态沙盒空间事实、工具集及 mod 名称简介目录；功能细则按 mod 读取，不把旧 site/stage/variables/chat-style 全文重复固定注入。主Agent的可运行角色目录动态扫描，无效角色只在 ListSubAgents 显示错误。

普通子Agent的客户端请求上下文通过 collect_system_prompt_extensions 取得本实例的系统说明，使用自身 session_id、RuntimeContext.workspace 和 runtime_ctx。Loop 只缓存回调声明，非空 str 独立注入，执行异常/非法返回真实失败。TaskAgent 始终 system=[]。

实际请求前 `prepare_mod_context` 处理未评估的正式顶层 user 原文，父 Agent 或人类来源均适用；工具内嵌输入不触发。`get_resource_session_id` 返回真实 `parent_session_id`。关联加载按自己的 `History.mod_load` 去重，不继承父 History 的已加载登记或正文。

子会话用户直投、工具正文与嵌入媒体使用实例固定配置，复用隔离视图、能力探测和 20/10 MiB 自动媒体预算。临时 Agent 的非工具媒体也按同一能力与预算策略处理。身份及可信描述只提交匹配的子 History 内存，不调用主会话保存；普通子 Agent 停止时保存，临时 Agent 不保存。

子 Loop 输出订阅事件（`_ChildOutputSubscriber`）→ SubAgentFeedback → subagent_update 保留正式媒体内容与 is_error；快照/恢复回放共用展示投影。审批待处理/决策与子会话等待/终态同样以正式输出事件产生，子会话审批保留原工具调用 ID。前端按角色和调用 ID 幂等合并工具请求/结果及错误标志，非工具实时反馈仍追加。外层 result 是 JSON 字符串，feedback.content 可为块数组；父Agent纯文本反馈与子界面媒体展示是不同边界。success=false 只从 StructuredDataBlock 读取，不解析展示文本。历史工具参数须为合法 JSON 对象，非法数据不能伪装空字典。

主会话媒体输入控制不枚举或修改独立子 History；主会话多Agent参与者共享主 History，因而遵守其媒体发送策略。子会话加载 filesystem 工具集即可使用 `Read`；原始媒体按实例 Profile 的能力和 `force_read_media_as_user` 通过工具结果或批次末尾的后续用户消息送给模型，也可由引用 Profile 转文字。后续用户消息在子会话快照及回放投影中保留原媒体，不新增实时通知。

## 资源、停止与持久化

普通子Agent每次初始/唤醒回复建立 round_id，连续工具回环沿用，纯文本完成进入等待前释放；异常/停止 finally 幂等释放。TaskAgent 整个任务一个 round_id。文件工具登记明确 ws: 路径，失败关闭授权；文件锁不提供跨Agent读改写事务。

Shell 所有权为父主会话 ID + 自身角色名，不是子会话 ID。回复完成不自动关闭持久 Shell；手动终结、永久删除和应用退出停止关联资源。自动旋转的 Shell 迁移保留旧父 ID 临时解析别名，不能因此允许跨角色访问。

共享变量使用父会话 `ws:sessions/<parent_session_id>/variables/`，ReadSessionVariables 仍受已加载工具集与角色约束。自动旋转复制变量但不改已有子Agent的父 ID，晚写不会同步到新会话；需要主Agent协调完成任务或显式整理/重启角色。

停止先等真实 run/tool 收尾，再按顺序把未消费 Inbox 落内存 History，最后按显式 `history_path` 立即保存普通子Agent到 `ws:tmp/<session_id>.es`（经 IHistoryPersistenceSystem.persist_explicit 的显式保存边界，失败触发 I/O 暂停/重试或快速失败）。长期保留由Agent自行移动。只有显式 history_path 才恢复，失败拒绝启动。保存通过 IFileSystem，验证正式 History 后直接保存 BaseModel，不 model_dump，不额外声称跨文件原子性。普通子会话 History 不登记周期脏表；每次 Inbox/模型/工具修改只更新内存。

History 写 A1V2。普通子Agent和TaskAgent把自身 History 和实例 Profile 对应的请求上下文交给客户端。客户端按角色构造上下文并交付正式回复，只有本地调用进入权限与配对流程。普通子Agent停止时保存，TaskAgent 只保留本次运行内存。全局 max_tool_turns 每次条件检查读取，默认90。

## 开发要求

运行期 I/O 使用 Sandbox/FileSystem 与 system.templates；辅助对象自行查询架构，不接收或缓存 FileSystem。通知从 gateway.notifications 导入，明确断线可跳过，构造/编码错误传播。保持输入、真实任务、反馈和 History 的独立所有权；更新设计时改写所属主题，不追加日期覆盖段。开发助手AI不运行校验、构建或应用。
