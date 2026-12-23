# system/ — 基础设施与异步生命周期

本包承载 Application、运行时服务和业务叶对象。长期服务由唯一 Application 的 framework 注册表直接持有，叶对象由所属 System 持有；模块导入不创建运行实例、连接或后台任务。接口与查询统一使用 `I...` 槽位，完整配对见[类关系文档](../../DEV-class_relationships.md)。

## Application 装配

`Application(AsyncArchitecture)` 一个进程只能创建一次。`current()` / `get()` 取得同一已创建实例，不使用惰性工厂；FAILED/CLOSED 后拒绝查询。

`start(shutdown_callbacks=...)` 调用 `util.system_manifest.build_system_manifest(context)` 构造 22 个接口/实现配对，校验重复槽位、实现类型、依赖缺失及循环依赖，然后串行注册。清单顺序不必是拓扑顺序，也不要求每次 register 返回时该节点已唤醒；framework 按依赖就绪唤醒。全部注册并确认网关就绪后取得 Runtime、标记 RUNNING，激活 Cron 并调用 `IMCPSystem.activate()`。MCP 首次连接由 MCPSystem 后台持有，不阻塞业务准入或 Application.start 返回。

清单首部为 FileSystem、Runtime 与 HistoryPersistenceSystem。FileSystem 无 System 依赖；Runtime 依赖 FileSystem；其余 20 个接口经 `IDPRuntimeSystem` 自动获得 Runtime 依赖。具体 System 另显式声明业务依赖。运行诊断使用 Python 标准库 `logging`，控制台和文件输出继续由启动入口配置。

Application 不维护服务镜像、Runtime 缓存或第二份注册清单字段。装配清单与失败唤醒筛选是 util 函数，生命周期决策仍在 Application。

## 关闭与失败启动

`shutdown()` 只有一个 shield 保护的协调任务，重复请求等待同一任务。

1. Runtime 原子封闭新输入，记录关闭原因；失败优先于进化，跨线程通过所属事件循环发信号。
2. Gateway 停止接收，SessionManager 冻结输入并关闭活动目标，子Agent冻结 Inbox，Cron 停止安排 Timer，Sink 和 MCP 关闭新交互/调用准入。既有输出连接保留。
3. 停止主/子回复，取消工具、MCP、子进程、元数据、审批、媒体与 Gateway 后台工作，解除待审批/提问等待。
4. 子Agent未消费输入先落各自 History，反馈一次性交给主会话；主会话按投递顺序提交到内存 History。临时Agent不持久化；此阶段不调用模型、标题、摘要或旋转。
5. 停止业务后调用 HistoryPersistenceSystem 的全量刷盘，逐个尝试仍脏的 History 并聚合报告失败。
6. 刷盘完成后关闭 WS/SSE 与服务器。
7. 等待失败唤醒实例准备、真实工具工作屏障，再按 framework 依赖栈局部逆序等待 `prepare_shutdown()`。
8. 一次调用 `shoudown_system(IFileSystem)`，由 framework 从根级联关闭依赖方。成功后用函数局部 Runtime 引用关闭清理生产者并 drain；根级联失败不继续最终 drain。

注册/唤醒失败先进入 STOPPING，通过 `collect_failed_awake_systems` 筛出同槽位仍绑定且未唤醒的 Runtime 依赖实例。全部准备完成后才进入 FAILED 并执行根级联，确保准备期间非 System 文件入口仍可查询 FileSystem；Runtime 仍拒绝新业务。准备失败/取消保留依赖与主循环到硬截止，不在 finally 提前写终态。尚无 Runtime 时不创建备用实例。纯端口占用拒绝可正常退出，混合启动/清理失败保留异常组并按失败退出。

`IDPRuntimeSystem` 持有唯一关闭准备和失败启动清理 task；真正 `virtual_shotdown()` 在解绑后只核对准备结果，不重新查询服务或执行依赖型释放。具体实现不缓存 Runtime 或覆写公共 `runtime` 查询属性。

Runtime 的 daemon watchdog 硬截止为 5 秒，超时 `os._exit(1)`。App 持有 ExitStack，经 start 登记解除回调，在 `asyncio.run` 和默认线程池结束后才解除。必要业务/持久化失败不能当作进化成功。

## 任务与真实资源所有权

`TaskOwner` 只管理所属 System 显式登记的 task，不扫描 `asyncio.all_tasks()`。后台意外异常/无来源取消上报 System；`run_request(factory, admission=...)` 将普通请求异常交还等待方，`LifecycleFailure` 及含它的异常组始终上报。启动屏障保证工厂执行前完成登记并复查准入。

预期错误边界由 Owner 构造时的 `expected_error` 谓词声明；`ApplicationStoppingError` 是默认的准入拒绝。`system.expected_errors.split_expected_errors` 逐叶拆分异常组，保留未知成员的 traceback/结构，不跟随 cause 推断，不接受 `LifecycleFailure`。请求等待方仍收到原结果/异常；后台及取消后迟到结果先按预期类型分类，再执行取消清理失败升级。`ManagedTaskRecord.terminal_observed` 保证一次终局分类，属于非持久化字段，不变更存储 key。Runtime 的最后上报入口也仅拆除明确 `ApplicationStoppingError`，不全局豁免网络错误、`OSError` 或业务异常。

`system.asyncio_connections` 是 CPython Windows Proactor 的窄兼容边界，主循环与 MCP 循环共用：仅匹配真实 `_call_connection_lost` 方法、最内层标准库栈帧及明确断连类型；完成被 `shutdown()` 异常打断的 socket close/server detach/终局标记后，仅记录 DEBUG 诊断。协议回调内部异常、未知回调与恢复失败保持原失败策略。访问标准库私有字段与版本化 `_detach` 签名只限此模块，不 monkey patch 标准库。

`cancel(task)` 先标记预期取消，再取消一次；重复取消不能打断必要 finally。调用方可退出等待，Owner 仍持有真实任务和结果交接。`pending` 是活任务，`is_idle` 还要求结果交接完成。`mark_expected_failure` 只豁免已知后台连接失败，须在首次结算前登记，不豁免生命周期失败。

`close_resources()` 尝试各独立必要释放动作并用异常组保留失败，不是继续业务的通用降级器。

`ResourceCleanupRegistry` 由 Runtime 持有。资源创建前预约，释放登记唯一真实任务；预约区分 UNUSED/BOUND/RETURNED，观察超时仅返回 `complete=false`，不取消实际清理、不丢引用、不按异常文本分类。已知纯资源清理待完成不单独触发全应用失败；必要交接、内部错误和持久化失败仍失败。无法证明进程原始身份时不按裸 PID 查杀。

## RunScript 执行与命令状态

`script_execution.py` 由 SessionManager 持有，TaskOwner 跟踪真实执行任务。同会话上限 4 个，规范物理路径独占，先预留 Shell 再写文件。`script_runtime.py` 生成子环境和固定 Python 引导参数，按审批摘要核对同次读取的入口字节，不冻结依赖。Sandbox.run_bounded 复核目录和脚本后委托 SubprocessRunner，关闭 stdin，两路各保留前 32768 字节并持续排空，超时冻结部分输出并沿既有路径清理。

`shell_protocol.py` 使用带随机标识和序号的 EV1 控制帧，启动、提交至 START、END 至 READY 各限 5 秒。END 固定结果，READY 才开放下一条命令。Shell 合并输出保留前 32768 字符；协议不确定时封闭提交，帧不是操作系统安全边界。后台任务不随回复结束停止。关闭时先冻结结果与提交，再协调 Shell 和执行任务收尾。

## 物理文件、Sandbox 与辅助入口

`IFileSystem/FileSystem` 提供同步物理 I/O，不拥有线程池、业务锁、后台任务或返回流。调用方关闭流/fd/扫描上下文，并在依赖解绑前等待实际文件工作。业务版本、权限、预算、锁、恢复和候选发布仍由原服务负责。详细能力见 [filesystem](filesystem/DEV-README.md)。

System 用自身 `get_system(IFileSystem)`；非 System Store、Watcher、发现器和运行期函数在实际入口查询 Application，不传递或缓存服务。运行期路径/模板/包管理器入口分别在 `system.paths`、`system.templates`、`system.pkgmgr`；启动前/离线版本在 util，双方显式选择，不动态回退。消息模型以 `template_reader` 回调保持独立。

Sandbox 在唤醒时取得 RuntimeContext、SubprocessRunner 并加载 fast 模式动态空间；fallback 不启用动态空间。权限与逻辑解析归 Sandbox，物理操作委托 FileSystem，子进程委托 Runner。`bind_read` 同次固定授权目标和根，后续操作不重新解析动态映射；目录项只提供元信息，正文读取仍需独立授权。`real` 只用于展示/第三方适配，工具不借它绕过 Sandbox。

Move 要求源、目标均可写，工具在创建目标父目录前检查源权限；Copy 要求源可读、目标可写。静态 `custom_mods:` 在两模式均只读，普通读取不执行正式 mod 加载。动态空间名称/根重叠冲突严格拒绝；目录暂时不可用不删除配置。逻辑路径规则与映射见根文档，标准 API 权限不是 OS ACL。

`Sandbox.write_bytes_atomic` 在同次写授权内通过 FileSystem 创建唯一同级 `.agentspace.tmp`，完整写入、flush/fsync 并关闭借用流和唯一 fd 后发布；默认复用 `move_file_no_replace` 拒绝覆盖，显式 overwrite 才 `replace_atomic`。临时文件在失败时清理，父目录不回滚。方法同步执行，不拥有后台任务；工具调用方负责预算、中断与路径接触登记，不能直接拿 real 写入。

### 搜索引擎

`SearchFiles` 与 `Grep` 由 `system.search_engine` 执行。`Grep` 保持按原始完整行匹配；内置 ripgrep 的 JSON 命中正文在进入结果集合前生成预览，二次读取的上下文也先生成预览再加入缓冲区。Python 回退以原行做字面或正则匹配，命中和上下文共用每行预览；非 exhaustive 达到结果条数上限后的尾随上下文也执行同一限制。溢出日志直接使用已生成的预览。该限制不改变实际引擎的匹配与计数，不限制进程读取、解码或扫描阶段的峰值内存。

ripgrep stdout 的 JSON 事件可能在生成预览前超过 `StreamReader.readline()` 的流限制。`Grep` 将直接的 `LimitOverrunError`，以及没有显式原因且直接隐式异常上下文为 `LimitOverrunError` 的 `ValueError`，识别为可回退的流超限。无关 `ValueError`、取消和包含清理失败的异常组不因此降级。共享子进程流限制不变；回退采用 Python 的匹配及文件遍历规则，不承诺与 ripgrep 结果完全相同。

## 子进程、Shell、LSP 与浏览器

| 服务 | 资源与关键约束 |
|---|---|
| `SubprocessRunner` | 同步入口限普通线程，异步入口限 Runtime loop。操作创建前登记，持有进程、身份、消费者和唯一清理 handle；执行调用离开与物理释放分别结算。迟到创建也复查停止状态。先终止自有进程，再等消费者交接，排空输出并 wait；同步超时复用同一 `communicate`，不创建竞争 reader。`wait_idle` 包含创建中和结果交接。 |
| `ShellManager` | 唯一 ConPTY 注册表；创建中的 PTY 也有所有者。停止先封闭业务并等待原生操作交接，再把纯释放交给登记器。唯一关闭任务终止进程树、在原生锁内 close PTY、等待 reader；超时仍持有任务，不并发第二次 close。`stopped == cleanup.complete`。断线不停止，旋转迁移，终结/删除/退出停止。 |
| `LSPManager` | pyright 按需启动；启动、替换和最终清理共用 `_operation_lock`，状态 `_lock` 不跨 Event/进程/线程等待。先验证根和 pyright，再释放旧实例；释放 False 返回 cleanup_pending，异常不创建新进程。stdout reader 统一完成握手和响应。初始化与清理双失败保留异常组，未释放引用保留；全部进程/线程/管道确认终局才移除句柄。 |
| `BrowserSystem` | 实现在 `buildin_tools/browser/system.py`；持有 CDP、Playwright 和应用自有无头进程。按需启动，仅停止已登记自有进程；连接用户浏览器时只断开。原生回收独立持有到实际结束。 |

取消异步包装不等于原生线程或进程结束。LSP reader 的明确连接重置/中止/断管只结束该 reader，沿原路径把 pending 请求唤醒为进程退出；其他 reader 内部错误仍上报。清理线程不得临时重新查询已解绑 System；在创建回调时绑定必要登记/失败能力。工具线程池软观察 pending 由原 task/线程退出阶段持有，不宣称 Runtime drain 覆盖所有线程。

## Profile、客户端与媒体

`LLMProfileStore` 唯一持有根对象及共享 RLock，通过 `locked()` 暴露同一事务边界。候选准备、磁盘保存成功、原实例内存提交依次完成；根成员与引用图身份保持。`snapshot_profile` 校验根身份后用 `util.llm_profile_graph` 复制完整图；运行副本不重新要求根身份。

`session_profile_selection.resolve_saved_session_profile`在同一Profile锁下读取会话/全局名称，仅对ProfileNotFoundError返回None并记录warning，保留失效名；真正存储/类型错误传播。统一主会话及参与者的配置恢复复用它，显式选择仍精确拒绝不存在名称。已加载Loop不自动采用后来出现的同名配置；冷加载/重启按名称正常重解析，无自动补跑回复。

`llm_profiles.es` 写 v2.2，根稳定名 `v2.2::LLMProfileData`。按 contains 依次选择 v2.2、v2.1、v2，所选版本损坏即失败。旧配置按版本补齐缺省的 force_read_media_as_user 和 SDK 选项。load 后和 save 前检查字段类型、JSON/有限数字和根引用归属。按所选版本检查新增字段确实写入。保存直接写模型并保留旧 key 的冻结快照，内存迁移在下一次正常保存时写入新版。

Store在投影、创建和候选/最终提交前隔离可变选项；update在写盘前准备commit_payload及全部原根引用，成功后仅赋值，不再深复制或查找。default_headers是字符串字典，client_kwargs是SDK初始化JSON对象；只校验结构，不校验SDK关键字或重名。工厂向SDK传独立深副本，图比较使用严格JSON语义，bool不同于number。Scope及请求/实例生命周期不变；模态缓存仍按model+base_url，不随选项另建缓存。

保存临时路径使用内部 `.agentspace.tmp` 标记，Watcher 在读内容前忽略其嵌套产物，不忽略普通 `.tmp/.bak/.es`。失败仅清理自己的临时路径，主失败和清理失败并组；不扫描备份或重放提交。Windows 共享删除读取只减少本读者阻挡替换，不解除外部独占句柄，也不保证最新路径事务快照。

`LLMClientScope` 按执行作用域复用完整配置对应的 `ManagedLLMClient/ManagedLLMStream`，不建立进程级客户端池。预处理调用 `prepare_context` 时，托管层和空响应重试层都将准备工作交给同一个具体客户端；由它提供协议所需的回复来源。真实 chat/stream 操作受跟踪并 shield；退役同步封闭新读取，等读操作结束、迭代器关闭和活动操作清空后调用 SDK `aclose`。Runtime 唯一 `llm_cleanup_producer` 提供资源预约，退役不等于物理释放；普通模型错误与关闭失败分开，必要收尾相互不能跳过。SDK的aclose若真实抛出异常且无法证明资源释放完成，继续保持清理失败，不以重复调用可能空操作的aclose返回值伪造成功；底层Windows关闭回调的窄恢复与此独立。

主会话每逻辑请求固定完整配置；普通子Agent和非主参与者固定实例配置；临时Agent在工具执行时捕获父主会话最新配置。显式多模态引用随快照固定且失败不回退全局；未显式引用时每次转发读取当前全局回退。

`ModalityCapabilitySystem` 唯一拥有六路 user/tool × image/audio/video 能力探测锁、探针和缓存。完整探测/描述经 TaskOwner，六路探针由 TaskGroup 收尾；只将归一化的模态拒绝 400 作为不支持事实，认证/限流/服务端错误传播且不写缓存。不同模型保存前合并最新缓存。媒体策略与真实能力分开，关闭时不新建模型请求。

## SOUL、身份与提示词

`LLMProfileStore.list_soul_files()` 每次通过 FileSystem 扫描工作空间根目录，只列真实普通文件 `SOUL.md`（默认，存在时固定首项）和大小写精确匹配的 `SOUL_<非空名称>.md`；不含子目录、链接/reparse、元数据文件或路径分隔符/控制字符。POST/PUT 新建、复制和编辑配置在持久化前重新检查所选完整文件名是否在当前列表中，不存在或不合规则明确拒绝，不自动改投默认项。列表不缓存、不读正文。既有任意路径或缺失文件引用不改写，运行仍按既有解析规则读取；编辑旧配置时须重新选择有效文件。字段与持久化语义不变，Profile key 仍为 v2.2。

`soul.resolve_soul_files` 沿 Profile.soul_file 选择正文，空值使用 SOUL.md，完整文件名追加 `.meta` 得同级元数据。可选元数据读取只在明确缺失、I/O、解码和格式边界记录诊断，不读取另一个 SOUL 的 meta。主角色名由各主会话 Loop 的身份快照持有，Runtime 不维护进程全局名称。

头像服务接收已应用 `MainAgentIdentity` 和必需 session_id，线程不回查 Loop；通过 Sandbox 绑定读取并执行 5 MiB 上限。身份在请求准备边界更新，头像按会话 owner/revision 发布。详细交接规则见 entry。

`prompt.py` 组装主会话系统提示，包含 GENE、所选 SOUL、运行时基础说明、命名空间、模态信息和本地工具目录。本地工具目录使用本次主身份的角色名过滤 Agent 级 MCP，缺身份时不展示限定角色的服务器。fallback 模式保留修复任务指令。History 的角色可见性、媒体准备和实际可执行的工具由原有执行路径控制。

## History、元数据与目标

SessionStore的read_context_limit/write_context_limit管理每会话context_limit.es，key为v1，正式根SessionContextLimitData含必需mode/revision，模式枚举与根均登记v1类型稳定名。缺文件返回rotate/0且不写盘；正式.bak、未知key、损坏、缺字段、非法枚举或非安全整数revision均失败。load前contains，恢复后显式检查字段与真实类型；保存直接传BaseModel给save_model_atomic，不降级dict、不建已删除会话目录。SessionContextLimitStorageError继承LifecycleFailure，保留read/write及cause，不自动恢复备份或伪默认。原History/Profile key不变。

主会话设置服务归既有SessionManager；通过公开接口在Runtime所属循环内无await完成索引准入、读取、修订比较和保存，不建立缓存/Loop字段/新System。GET归档只读，`fixed_builtin` 固定compress/0且不可修改；活动普通会话可修改，每次成功PUT包括同值写均递增revision。新会话不复制设置，同sid重启保留；`loaded_toolsets` 随会话索引记录管理（无独立文件），`loaded_toolsets_locked` 会话拒绝修改。已有clear_session内部接口删除全目录，不作为新增的保设置清空功能。传输与默认行为见[gateway](../gateway/DEV-README.md)。

`SessionGoalStore` 的读取入口（`load`、`load_transfer`、`list_transfers`）使用 `retry_persistence_read`，启动恢复时目标状态与转移文件的 I/O 错误同样有限重试后异常退出；会话索引构造在 SessionManager 启动时同样有限重试。非 I/O 结构与版本错误立即失败。

SessionStore 管理 token_usage.json v2（JSON，非easysave）：根字段version/revision/token_usage/agents必须完整，角色值为最近请求的prompt_tokens/max_context_tokens/model或null。计数严格为非负JavaScript安全整数，拒绝bool/字符串/浮点，保存前重验嵌套模型；未知版本、坏文件、缺字段与混合格式为TokenUsageStorageError。缺文件只返回空记录，不创建文件；合法无版本旧格式只在内存保留累计，不猜旧占用归属，下一正式提交才写新版。写入继续原子替换并保留null，不自动恢复备份或降级为空。计数候选保存后才发布，History与用量并非跨文件事务。

`SessionStore.read_history` 先做共享的版本化读取及内存迁移，再清理未配对的 `ReplyToolCallPart`。读取依次选择 `A1V2`、`A1V1`、`v3`、`v2`、`v1`；所选结构不合约即失败，不回退。保存直接写当前 A1V2 模型，核对消息、媒体身份与策略及工具配对。已存在的旧 key 只读保留，不同步更新。

`SessionStore.write_session_profile_name`只原子写会话名称；write_active_profile_name继续同时更新全局最近名称。Gateway创建/继承用前者固定本次缺省选择，无配置写空字符串；显式选择在初始化完成后更新全局。指针JSON结构、审批模式存储、History及Profile key均不变；这些分步写入无跨文件回滚保证。

### History 懒持久化与 I/O 恢复

`HistoryPersistenceSystem` 是唯一全局持久化协调者（`IHistoryPersistenceSystem` 槽位，依赖 Runtime）。主会话 Loop 创建时登记待保存 History 引用、目标 `session_id`、`SessionStore` 与保存回调，换 `session_id`（旋转/交接）时换绑，真正退役且不再持有 History 时注销；注销时仍有未刷脏数据属于生命周期错误。子会话 History 默认不登记，仅显式 `history_path` 保存走 `persist_explicit`。

生产者对普通内存修改调用 `mark_history_dirty`（记录版本，只登记脏，不写盘）。唯一计时器按 `HISTORY_PERSISTENCE_INTERVAL_SECONDS`（30 秒）运行，每轮只保存有脏版本的登记项，无脏项跳过；保存成功后仅在版本未前进时清脏，保存期间的新修改不会丢失。立即刷盘边界通过 `flush_history`（本次 History）、`flush_history_snapshot`（严格验证后的压缩候选，成功后调用方才在内存发布）与 `persist_explicit`（新建/旋转新会话 History、子会话显式保存等显式写入）执行，只处理本次涉及的 History。`token_usage`、metrics、`loaded_toolsets`、context limit、目标与索引保持各自写入策略，不纳入周期。

`system.persistence_io` 集中 I/O 错误分类与启动读重试：`contains_persistence_os_error` 沿 `BaseExceptionGroup`、`__cause__` 与 `__context__` 判断异常链是否含 `OSError`；序列化/校验/未知格式等非 I/O 错误立即快速失败，不触发暂停。`retry_persistence_read` 对会话持久化层启动期读取（主 History、会话索引、目标状态/转移）按 `HISTORY_PERSISTENCE_MAX_ATTEMPTS`（合计 4 次）与 `HISTORY_PERSISTENCE_RETRY_DELAY_SECONDS`（2 秒）有限重试，耗尽后保留原异常使启动失败退出。常量集中定义在 `entity/constant/persistence.py`。

刷盘时任一登记项失败且属于 I/O 分类：立即进入全局暂停（所有 Loop 在 `wait_if_paused` 处等待新模型请求、新工具批次、新级联、新子会话启动与输入消费；在途流/工具自然完成并提交内存，未消费输入保留在内存队列），随后按固定间隔逐轮重试保存当前全部脏登记项（含暂停期间在途完成的新脏项）。任一轮全部成功即解除暂停并恢复；耗尽后记录 Runtime 失败、保留异常并以非零退出码异常退出，交由 run.py 回退。暂停状态不是关闭；关闭流程会在 `_stop_business` 停止业务后调用 `flush_all_for_shutdown` 逐个尝试所有脏项并聚合报告失败，且 `virtual_prepare_shutdown` 停止计时器与解除暂停。Sandbox 工具自身文件操作错误不经过此门禁。

`SessionMetadataService` 的标题、标签、摘要、重生成摘要与确保摘要五个入口登记完整请求，覆盖读取到必要写盘；内部调用不嵌套请求包装。共享 Profile 锁与局部客户端 Scope，不另建锁/客户端池。停止后不新建模型；普通元数据失败由业务边界处理，生命周期与取消传播。首条标题任务按会话防重，明确辅助失败可用 30 字符截取回退，关闭竞态不再写标题。

`SessionGoalService` 由 SessionManager 持有，主循环负责 TODO、目标、自动继续、取消与延续。prepared 转移存在时先严格只读主索引恢复证据，再允许固定内置会话初始化；不做父子关系修复。关闭逐会话严格保存 interrupted，失败封闭该会话并继续其他必要尝试，错误并组。详见 [session_goals](session_goals/DEV-README.md)。

`ApprovalSystem` 持有模式 Store、白名单和审批后端，完整约定见 [approval](approval/DEV-README.md)。FrontendSink、ToolRegistry、Cron、动态端点与 Gateway 的具体协议分别在 entry、abstract、component、gateway 文档维护，Application 只协调其生命周期。

## Agentspace 与叶服务

`AgentspaceService.virtual_awake` 构造锁、垃圾桶、Watcher、事件总线和叶服务，绑定 loop，恢复垃圾桶，再启动 Watcher。初始化失败同样等待真实恢复线程和 Observer 收尾；Watcher 启动失败不伪装成功。停止封闭 debounce，取消并 join Timer/Observer，实际停止后才关 EventHub。

规范逻辑路径用于锁、父子匹配、事件和文件记录，不自动修复反斜杠、尾斜杠、空段或 `.`/`..`。编辑保存保持内容版本和路径身份双复核、操作锁、flush/fsync 后替换；新建使用独占创建，用户删除进入事务垃圾桶。Agent 文件接触登记回复轮次锁，真实收尾后释放；这不是多个 Agent 间的写事务。

| 叶服务 | 当前契约 |
|---|---|
| `SessionVisualResourceService` | 由 AgentspaceService 持有；只解释源目录同级 meta 一层 redirect，不持久化。entry HEAD 确认可用，site/chat_style 的目录签名独立；目录失败不撤销有效入口。目录扫描跳过任意层级 `.git`，不改变文件权限或 ZIP。 |
| `SessionVariableService` | 文件为唯一真相，无缓存/后台复制。数字或字符串 JSON + 同级 meta；保留真实值并报告配置/约束问题。512 变量、4096 节点、16 层、单文件 64 KiB、逻辑 512 KiB、响应 1 MiB、2 秒软预算；拒绝链接/reparse。继承捕获原字节与空目录并复核，独占安装，不完整则拒绝。分支/旋转独立复制，多父合并分组；重新生成不回滚，删除会话不清理变量文件。 |
| `SessionFileChangeStore` | 每会话 RLock 保护严格惰性加载、候选、必要保存和缓存发布；`file_changes.es` v2 包含 RunScript 的 create/modify；先 contains v2，仅在不存在时检查并验证 v1 的旧工具名，下次成功记录写 v2。未知 key 或损坏不回退。成功目标操作计数，Move 一次 revision 两行；创建后修改仍 created，删除新建项隐藏但计数保留，删除后重建为 modified。读取不创建文件，不继承到派生会话。删除先 block，保留锁/封闭标记防止旧线程重建。 |
| `SessionExportService` | 由 GatewaySystem 持有。重操作 1 路、资源读取 2 路，满额 429；真实线程结束才释放容量。捕获 Loop 公开输入、严格 metrics、视觉来源和资源 proof；路径前后与句柄前后分开复核，Windows 不跨来源全量比较 stat/fstat。验证变化整体 409；只有明确初始缺失/拒绝/单资源超限可资源级降级。资源与在线响应统一经 `guess_file_media_type` 推断 MIME。独立预算和最终 guard，不保证跨文件事务。 |

变量和文件修改记录的资源主会话归属不会因旧子Agent仍在运行自动改变。直接写入与聚合记录、History 不是跨文件事务；必要记录保存失败仍承担生命周期失败责任。

## 全局工具循环配置

Runtime 持有 `AgentLoopSettingsStore`，存储 `workspace/agent_loop_settings.es` v1；`max_tool_turns=null` 使用 `MAX_TOOL_TURNS`（90），允许 1 至 JavaScript 安全整数上界，严格拒绝 bool/字符串/小数。GET 查缓存，缺文件不创建；未知 key、损坏或正式备份冲突失败。唯一锁内候选保存/替换成功后发布缓存，失败只清理本次资源，不自动恢复。每次循环条件检查读有效内存值，不中断在途请求/批次。

## 开发要求

资源创建、真实工作、取消、结果交接与释放都必须明确所有者；不靠清表、观察超时或 task 包装结束宣称释放。新增 System 同步接口槽位、清单、依赖与关闭准备；叶对象优先归已有服务持有。纯数据、异常、常量按根文档集中组织。源码和文档审阅不能代替用户运行验收；开发助手AI不代跑校验、构建或应用。
