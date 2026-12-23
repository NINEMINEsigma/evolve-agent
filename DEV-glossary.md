# Evolve Agent — 项目术语表

统一用户/开发者、开发助手AI与Evolve Agent三方口径。新增概念先登记再用于文档、对话和prompt；中文称谓与英文/代码锚点共同锁定。Agent一律大写，源码标识按原样。本文只定义当前含义，执行细则见[总体文档](DEV-README.md)及所属包，不追加日期记录。

## 协作角色与原则

Responses 输出项（Responses output item）是 Provider 按生成顺序返回的消息、推理或函数调用。项目本地工具通过 function_call / function_call_output 关联到现有工具循环。

回复展示片段（`ReplyDisplayPart`）是附带位置的公开正文或思考，供实时聊天、History 与离线阅读器使用。摘要思考链是 Responses API 推理摘要按同一输出项内的摘要段落顺序组成的可见思考展示；有摘要时不展示同项的原始 reasoning。


| 规范称谓 | 定义 | 英文/代码锚点 |
|---|---|---|
| 用户（场景别名：开发者） | 人类使用者或开发者 | user / developer |
| 开发助手AI | 开发侧AI，不是项目运行时Agent | dev assistant AI |
| Cursor AI / Codex | 承担开发助手AI角色的具体实例；交互模式与RIPER-5独立 | Cursor AI / Codex |
| Evolve Agent / 项目Agent | 本项目运行时 | Evolve Agent |
| 主Agent | 主会话中使用所选SOUL的主角色，统一主会话保留主槽位 | main Agent |
| 角色术语与实例名分层 | 默认用角色称谓，实例名仅特指部署 | role terminology / instance name |
| 术语双锁定 | 中文规范称谓与英文锚点配对，prompt使用规范英文 | terminology alignment |
| 快速失败 | 已知拒绝明确返回，未知错误传播，不伪空/成功 | Fail-Fast |
| 只崩溃软件 | 失败终止当前执行单元，由其运行边界处理；不意味着副作用回滚 | Crash-only software |

## 仓库、工作空间与文件

默认路径只是部署示例，除.fallback外可受启动配置影响。“副本”为角色描述，“回退”为fallback中文译法。

| 规范称谓 | 定义/默认位置 | 英文/逻辑锚点 |
|---|---|---|
| origin仓库 | origin_agent，正式源码真相源 | origin repository |
| fast仓库 | workspace/fast_agent_space，当前运行体 | fast repository，无self: |
| slow仓库 | workspace/slow_agent_space，进化目标 | slow repository，fork: |
| fallback仓库 | workspace/.fallback，备份运行体，负责修复fast | fallback repository |
| 工作空间 | workspace/agentspace，Agent通用I/O | agentspace，ws: |
| 修复目标 | fallback通过--fix_fork取得的待修fast；不同于fallback自身 | RuntimeContext.fix_path，fix: |
| 沙盒命名空间 | 固定或动态逻辑前缀到授权根的映射 | sandbox namespace / Namespace |
| 动态沙盒空间 | fast模式全局共享的用户授权路径映射，标准API权限不是OS ACL | global dynamic sandbox space |
| 逻辑路径 / 物理路径 | 前缀:相对路径 / 真实文件路径；逻辑路径段用/，不带首尾斜杠、反斜杠或.. | logical / physical path |
| 元数据文件 | 目标完整名称追加.meta的同级文本，[key]分段为字符串；Read只读数据，视觉服务解释redirect | metadata file |
| 安全写入 / 原子写 | 完整临时文件准备后原子替换，非多文件事务或绝对断电保证 | safe write / atomic write |
| 备份冲突 | 既有.bak阻止继续保存，需明确人工处理策略 | backup conflict |
| .docs/ | 项目示例与引用资料 | reference materials |
| History辅助读取 | dev_helpers/read_history.py还原可信正式模型后以媒体占位输出，不写盘/启动/清工具配对 | History diagnostic reader |

## Application与资源生命周期

| 规范称谓 | 定义 | 英文/代码锚点 |
|---|---|---|
| 启动入口 | 根run.py，复制/运行fast并管理进化与回退 | launch entry |
| 进化 / 进化循环 | slow修改通过正式工具检查并请求退出，备份fast、提升slow、重启 | evolution / evolution loop |
| 热交换 | run.py合并复制slow到fast并重启进程，不是同进程代码热加载 | hot swap |
| 回退 | 运行fallback修复fast再启动fast | fallback |
| 进化状态 | logs/evolution.status中的备份/交换/完成等状态 | evolution status |
| Application | 进程唯一AsyncArchitecture，持接口注册表并协调生命周期 | Application |
| 运行时系统 | 配置、状态、准入同步边界、关闭信号/失败/清理登记器，不代替业务资源Owner | RuntimeSystem |
| Runtime依赖公共基类 | 自动依赖Runtime，绑定期间动态查询runtime，持关闭准备task | IDPRuntimeSystem |
| 关闭准备 | 解绑前完成依赖型工作与必要释放/纯资源交接，成功不等于允许pending资源均已释放 | shutdown preparation |
| 只落历史关闭 | 停止模型/新业务，按顺序提交已接受输入；重启不自动补跑，Task不新增持久化 | history-only shutdown |
| 历史懒持久化 | History 以内存为权威，普通修改只登记脏，由唯一 30 秒周期统一刷盘；压缩、进化、会话生命周期与显式保存边界立即刷本次涉及的 History | lazy History persistence |
| 持久化计时器系统 | `IHistoryPersistenceSystem` / `HistoryPersistenceSystem`，持唯一全局周期、脏登记表与磁盘 I/O 暂停/重试门禁 | History persistence timer system |
| 脏登记 | 对已登记持久 History 的内存变更版本记录；周期与退出只保存脏项，保存后按版本清脏，保存期间的新修改不丢失 | dirty History registration |
| 持久化暂停 | 会话持久化层 OSError 时冻结全部 Loop 新模型请求、新工具批次、新级联、新子会话启动与输入消费的全局状态；在途工作完成后停在安全点，合计最多 4 次尝试、间隔 2 秒，耗尽则记录失败并异常退出 | persistence pause |
| 预期错误边界 | 业务Owner按明确异常类型声明已知拒绝/断连；请求仍获原异常，后台/取消交接不因此触发全局失败；未知错误及LifecycleFailure保持传播 | expected error boundary / expected_error |
| 资源清理待完成 | 观察期限到但真实资源未证释放，继续持有并跟踪；不降级内部/持久化/必要交接失败，最终硬截止5秒 | resource cleanup pending |
| 原生PTY访问串行化 | 同ConPTY写、中断、关闭和查询共用生命周期同步边界 | native PTY access serialization |
| 物理文件系统 | 同步通用物理I/O System，无其他 System 依赖，不解释逻辑路径或拥有返回流 | FileSystem / IFileSystem |
| 沙盒文件接口 | 逻辑授权与命名空间边界，物理访问委托FileSystem | Sandbox file API |
| 前置辅助模块 | util中可在装配前导入的辅助模块；运行I/O仍需函数内查询FS。system_manifest是显式延迟构造System例外 | pre-runtime utility module |
| 异常定义包 | entity/error唯一集中定义origin自定义异常/控制信号，公共显式导出，保留Exception家族 | exception definitions package |
| API端点组件 | Gateway持有的无请求状态组件，模块实例按类型发现，显式display路径/优先级；不是System/工具 | API endpoint component |
| 结构化HTTP业务错误 | 非2xx的detail:{code,message,...}；校验422；只有明确前置拒绝可带request_accepted=false | HTTP business error detail |
| 桌面托管Python环境 | 桌面随包uv在安装目录runtime准备的独立Python与唯一venv，不回退开发/系统/Conda | desktop-managed Python environment |
| 环境准备 | 点击启动后、run.py前的资源核对/安装/诊断，不等于后端启动或健康等待 | environment preparation |

## 会话、Loop与操作

| 规范称谓 | 定义 | 英文/代码锚点 |
|---|---|---|
| 主会话 | 统一 `AgentLoop` 承载的顶层会话 | main session |
| 统一 Loop | 唯一具体 Loop 实现 `entry/agent_loop.py::AgentLoop`，主会话与子会话按字段与协作者配置 | AgentLoop |
| 已加载主会话Loop | SessionManager当前映射中的实例，含空闲/已加载归档，不等于连接或活动；排除退役/独立子Agent | loaded main-session Loop |
| 全量 Agent 主会话 | 主会话运行时加载主 Agent 与全部有效角色档案；标签/名单决定可见与响应 | main session roster |
| 固定内置会话 / 随意聊聊会话 | `fixed_builtin=true` 的内置固定 ID 主会话，超限原地滑窗压缩，不旋转、不删除、不归档、不终结 | fixed_builtin / COLLOQUY_SESSION_ID |
| 路由标签 | 正文旁路解析的 `@visible(...)`/`@response(...)`，决定可见与响应名单，正文保留原标签；输入框 `@` 菜单二级多选后以不可编辑富文本 chip 插入 | routing tags / visible_characters / response_characters |
| 会话策略字段 | `fixed_builtin`、`loaded_toolsets_locked`、`loaded_toolsets` 显式配置会话保护与工具可见性 | session policy fields |
| 子会话 / 子Agent | 统一 `AgentLoop` 的单 Agent 实例，独立 History/Inbox；“子Agent”也可指主会话中的非主参与者 | sub-session / subagent |
| 临时子会话 / 临时Agent | 统一 `AgentLoop` 的 `prompt_mode=task` 配置：一次任务，无system/持久化，危险等级上限safe | taskagent |
| 子Agent编排器 | 按父会话组织独立子/临时Agent启动、停止、反馈与资源 | SubAgentOrchestrator |
| 角色档案 / 子Agent的档案 | characters/roleplay或task角色目录的profile.md/meta，含简介、提示词路径和Profile引用 | character profile / prompts |
| 动态角色档案解析器 | 每次扫描并解析档案，不维护独立注册表缓存 | CharacterProfileResolver |
| 角色类型 | roleplay/task分类，名称跨类型全局唯一 | character type |
| 运行时Profile | 主会话参与者的精简运行档案，包含完整LLMProfile，不持SDK | AgentProfile |
| 参与Agent | 主会话已加载的参与角色，含主槽位 | participating Agent |
| 工具循环 | 模型→工具→结果→模型循环，非同批工具条数 | tool loop |
| 全局工具循环配置 | 默认90，可持久化覆盖，下一条件检查生效，不中断在途批次 | global tool-loop settings |
| 强制调用工具 | 单次空闲主发送/重生成的初始请求至少调用一个工具；非审批/成功保证，忙碌补充/resume不消费 | require_tool_call |
| 级联 | response_characters驱动的串行响应队列 | cascade |
| 归档 | status=archived，只读，可参与合并 | archive |
| 终结 | 先停止父轮次及子Agent，再摘要/标签与归档；按固定History/活动代际及队列复核并发变更，辅助元数据警告可保留；归档后停止Shell，不永久删除 | terminate |
| 摘要 | 会话总结文本summary.txt | session summary |
| 旋转 | 上下文超限自动终结来源并建立延续会话 | rotation |
| 会话超限处理方式 | 主会话超限时采用旋转或原地压缩的持久选择，与审批模式独立；新会话默认旋转，`fixed_builtin` 固定原地压缩且设置不可编辑 | session context-limit mode / ContextLimitMode |
| 延续 | 继承一个或多个已终结父会话建立新会话的动作 | continuation |
| 延续会话 | 延续产生的主会话，不与独立子Agent会话混称 | continuation session |
| 父会话 | parents记录的来源会话，允许多父；子Agent语境另指资源所属主会话 | parent session |
| 会话关系投影 | parents唯一持久事实派生全部现存continuations，按创建时间/ID排序，不缓存反向事实 | session relation projection |
| 合并 / 分支 | 多父延续 / 从会话派生新主会话 | merge / branch |
| 置顶 | pinned显示优先标记 | pin |

## Profile与身份

| 规范称谓 | 定义 | 英文/代码锚点 |
|---|---|---|
| LLM Profile根对象 | llm_profiles.es的v2.2::LLMProfileData，持全部配置及实例引用，兼容v2.1/v2 | LLM Profile root |
| 自定义 Header | 每个Profile的SDK初始化default_headers字符串字典，不是模型请求正文 | default_headers |
| SDK 初始化额外参数 | 每个Profile的client_kwargs JSON对象，直接作为SDK构造关键字，不是每次模型请求参数 | client_kwargs |
| Profile名称指针 | 会话或全局最近使用名称，不复制配置/密钥 | Profile name pointer |
| Profile实例引用 | 指向根列表中另一Profile对象，保存保留身份 | Profile object reference |
| 会话待用Profile选择 | 浏览器每主会话待发送名称，本身不更新后端 | pending session Profile selection |
| 已选配置 | 服务端已提交的主会话根配置引用 | selected LLM Profile |
| 请求固定配置 | 主Agent每逻辑请求完整独立副本，提示词/媒体/重试/普通工具批次共用 | request Profile snapshot |
| 实例固定配置 | 普通子/非主参与者创建时固定；Task在工具执行时取父最新固定，源删除不终止实例 | instance Profile snapshot |
| 客户端作用域 | 执行范围内持有/复用客户端，退出退役并跟踪真实关闭，非全局池/System | LLM client scope |
| SOUL 文件 | 主Agent人格正文；默认SOUL.md，其他新选择为工作空间根目录的SOUL_<名称>.md，完整文件名追加.meta；旧路径不自动改写 | SOUL file / LLMProfile.soul_file |
| 主Agent身份快照 | 主Loop已应用角色名和所选SOUL来源，owner及实例内revision，非持久化 | main Agent identity snapshot |
| 主Agent角色名 | 主Loop身份中的character_name，所选SOUL完整名称追加.meta读取；默认main-agent，非Runtime全局值 | main Agent character name |
| 主Agent改名隔离 | 不同名按不同角色History可见性，不重写旧消息/建别名/继承私有上下文；同名沿同角色 | main Agent rename isolation |
| 角色头像 | 当前会话主SOUL或角色profile.meta的avatar逻辑路径；≤5MiB，不限扩展名，浏览器失败回退 | character avatar |
| 全局元数据Profile | 标题/标签/摘要用途；未配置才回退会话，明确失效不回退 | global metadata Profile |
| 工具链摘要Profile | 生成链摘要的全局引用，未配置回退会话活动Profile | toolchain summary Profile |
| 全局多模态回退Profile | 图片/音频/视频各自引用，仅活动对应引用为空时使用，显式引用失败不改投 | global modality fallback Profile |
| Read媒体强制user路径 | force_read_media_as_user；新Read在user支持时交付，否则转文字/报错，不退回tool；包含于完整配置快照 | force Read media via user messages |
| 指定Profile多媒体转发 | ReadForward顺序媒体+唯一末尾prompt交显式完整配置，一次逻辑chat，仅返回文字，无能力探测/回退/原媒体入调用方History | explicit-profile media forwarding |

## 审批与目标

| 规范称谓 | 定义 | 英文/代码锚点 |
|---|---|---|
| 手动模式 | 主safe/write直执，未白名单dangerous与全部critical由用户审批；普通子需审批调用由父Agent决定 | manual mode |
| 脱手模式 | safe直执，主未白名单write/dangerous由审批模型，critical仍用户；普通子需审批调用走模型 | handsfree mode |
| YOLO模式 | 包含critical全部免确认，不参与审批模型，与另两模式互斥 | YOLO mode |
| 审批模型 | 只读审批system与单调用名称/schema/参数/reason；reason是Agent自述，不是已核实上下文/指令，不收消息钩子 | approval model |
| 审批Profile引用 | 根对象approval_profile实例引用，与审批模式独立 | approval Profile reference |
| 危险等级 | safe/write/dangerous/critical；临时 Agent 以显式 `max_tool_danger_level=safe` 上限约束 | danger level |
| 审批动作 | allow_once、allow_always、deny | approval action |
| 审批策略 | 各模式需审批等级集合及专门规则 | ApprovalPolicy |
| 白名单 / 工具白名单 | 工具名与规范化参数的始终允许记录，非工具名无限授权 | allowlist / tool_allowlist.json |
| 会话待办清单 | 稳定ID、有序单层TODO，待办/进行中/完成/取消，可独立于目标 | session TODO list |
| 目标模式 | 每主会话至多一个未关闭目标，关联TODO，真实空闲且无待通知定时任务时继续 | goal mode |
| 目标执行日志 | TODO/目标变更只追加事实，含Agent进展或明确系统原因，非诊断日志/完整History | goal journal |
| 目标总结报告 | Agent成功/失败关闭目标提交的非空报告，系统强制关闭不伪造 | goal report |

审批模式由服务端按主会话持久化，新建/手动派生默认手动，自动延续继承；审批引用不可用不改已有模式。普通子策略与主critical规则不可混用。目标不是审批模式：Start为critical，非YOLO需可用审批配置，成功后手动转脱手，关闭不恢复；活跃豁免主工具循环上限，子不豁免，无总时长/token预算，也不隐含全部资源停止。

## 消息、输入与上下文

| 规范称谓 | 定义 | 英文/代码锚点 |
|---|---|---|
| Role（不译） | 协议层user/assistant/system/tool枚举 | Role |
| 角色 / 角色名 | 会话参与者标识，与Role不同 | character / character_name |
| 消息体系 | entity.history_type 导出的当前正式消息和 History；当前 `A1V2` 按顺序保存助手回复的正文、推理和工具调用部件，`A1V1` 等旧格式仅兼容只读迁移 | message model / History |
| 消息前纯类型 | 不依赖正式消息或后期包，含TYPE_CHECKING也不得反向依赖 | pre-message pure types / entity.puretype |
| 消息后纯类型 | 可依赖messages及前期类型，独立导出，不由前期或messages反向引入 | post-message pure types / entity.puretype_after |
| 结构化数据块 | 保存JSON对象，到模型/传输边界编码，不猜媒体或重复存字符串 | StructuredDataBlock |
| 嵌入用户消息 | 工具期间输入的正式正文/媒体与来源，由结果承载；前端以详情外的小型气泡展示完整有序多模态内容，不形成顶层user轮次 | EmbeddedUserMessage |
| 上下文占用提醒 | 工具结果准备时监听最近完成请求测量越过50%/75%阈值并附加一次的内嵌用户消息；按会话+角色进程内记录，测量失效或交接后复位，非持久设置/提示词钩子 | context usage reminder / ContextUsageReminderListener |
| 入站缓冲 / 出站缓冲 | 异步输入与输出/反馈缓冲概念，具体实现使用正式登记表 | inbox / outbox |
| 输入投递记录 | 进程内sequence、原payload、准备/提交状态，不是可重启执行的持久队列 | InputDelivery |
| APPENDED / PERSISTED | 输入已进入内存 History / 内存提交并登记脏、可回显；PERSISTED 不表示已落盘，落盘由懒持久化周期或立即边界完成 | InputDeliveryState |
| 输入投递回执 | client_message_id逐目标accepted/rejected；主仅队列登记，子仅Inbox注入，不保证持久化/回复 | user message delivery receipt |
| 输入终端 | Loop 的公开输入事件边界：消息事件进入投递缓冲并保留 payload/sequence，控制事件由终端派发；回执归接管输入层 | IAgentInputTerminal / AgentInputEvent |
| 输出事件订阅 | Loop 发布正式输出事件，订阅者按注册顺序收到逐个 await 的交付；FrontendSink 与子会话转发器是两类订阅者 | AgentOutputEvent / IAgentOutputTerminal |
| 交互接口 | 审批与提问的独立异步请求-响应接口，等待结果不经输入队列或输出事件 | IAgentInteraction |
| 流式增量 | Provider到消费器的content/reasoning增量 | StreamChunk |
| 流式事件 | 消费器到前端的正式delta/done，到WS发送才序列化 | StreamDeltaEvent / StreamDoneEvent |
| 系统状态消息 | 已保存的错误/中断等状态，对模型不可见；互联ReadSession投影为system且角色名为null，不等同模型系统提示词 | SystemStatusMessage |
| 思考内容 | 模型思考文本或增量 | reasoning_content / reasoning_delta |
| 空响应 | 正常返回但正文零长度且无工具调用，思考不算完成；有界最多3次，残缺工具增量无正文不重试 | empty LLM response |
| 主会话活动快照 | 非持久化来源/phase/activity_id/stream_id，覆盖排队准备与回复 | main session activity snapshot |
| 活动标识 / 流标识 | 一次活动可先后含多个流；一次流对应其输出和History关联 | activity ID / stream ID |
| 历史更新指令 | 已保存非追加History变更后要求前端整体失效重载，不刷新页面/重放工具 | history_updated |
| 客户端传输诊断 | 关键REST超时的脱敏诊断，仅本地通知与Gateway warning，无正文/History | client transport diagnostic |
| Agentspace事件 | 文件/锁/resync元数据，聊天走已有WS，独立编辑器走SSE | AgentspaceEvent |
| 媒体实例 | 每次进入 History 的独立媒体身份和发送策略，不与源文件绑定 | History media instance |
| 媒体发送策略 | 自动、不转发、固定转发；仅影响后续请求视图，不删除原载荷 | media_policy / auto / no_forward / fixed_forward |
| 自动媒体预算 | 完整请求超过 20 MiB 时，只保留不超过 10 MiB 的自动原媒体最新连续后缀 | automatic media budget |
| 压缩 | 摘要替换早期上下文并保留当前会话；固定内置会话固定原地压缩 | compression |
| Agent上下文用量快照 | 按会话和实际角色名保存最近请求的占用、模型及上限；null表示尚无有效测量，0表示已测零；会话累计消耗独立保留 | Agent context usage snapshot |
| 用量修订号 | 同一会话用量提交/失效时递增，用于拒绝迟到快照；新会话独立计数 | usage revision |
| 工具链 | 连续带调用assistant与工具结果段，user/纯文本assistant/system终止链 | tool chain |
| 工具链压缩 | 完整可压链替换成不可调用CompressedToolChain与摘要结果；共享候选准备，不截会话轮次 | tool chain compression |

CompressHistory排除当前链，CompressToolChains可在自身结果提交后处理已完整链；纯占位链跳过。消息前/后表示依赖顺序，不是启动生命周期。压缩保会话、旋转换会话、摘要作载体。

## 扩展与工具

| 规范称谓 | 定义 | 英文/代码锚点 |
|---|---|---|
| RunScript | 一次调用里保存、局部修改或重跑脚本的工具；执行 ID 区分同一路径的多次运行 | RunScript / execution_id |
| Shell 命令状态 | 当前命令的准入及执行阶段，区别于 Shell 进程存活与输出静默 | command_state |
| 脚本后台结果 | 由 RunScript 定向发给发起角色的后台执行终态，按输入消费时机嵌入或作为顶层消息 | script_result |
| 自动记忆审查 | 统一主会话中仅由前端用户消息启动、有工具调用、未明确接触梦境记忆且完整结束的级联收尾；排除混入其他投递、身份变化等，作为当前主 Agent 的后续请求复用完整会话上下文，并以共享可见素材决定是否新增、更新或合并工作空间记忆 | Dream Memory review / reviewing_memory |
| 记忆审查工具 | 自动记忆审查状态下复用的 `Read`、`Write`、`PatchEdit` 与 `Delete` 文件系统工具，只允许操作 `ws:dream-memory/` 下的 `.md` 文件，创建、修改和删除不经过普通审批 | memory review filesystem tools / Read / Write / PatchEdit / Delete |
| 记忆回顾 | 自动审查结算后的正式系统状态，提交到原主会话内存 History，随懒持久化周期或退出刷盘；报告本次记忆更新结果，不进入模型上下文 | Dream Memory recap |
| 钩子 | custom_hooks 声明 message/fixator 回调，可选独立 system 说明 | hook |
| 上下文扩展块 | 带标签与正文的正式钩子结果；指定输入及新建摘要收集，请求与展示按边界渲染 | ContextExtensionBlock |
| 固着器 | `hook_fixator` 的返回值转为 `ExtensionMode.Fixator`，随用户消息持久化 | fixator |
| 非固着器 | `hook_message` 的返回值转为 `ExtensionMode.Lastest`，仅适用的最后用户消息路径发给模型 | dynamic context hook |
| 钩子系统提示词 | hook_system_prompt适用Loop组装时独立system段，不写History/触发消息回调/刷新门控，Task无system | hook system prompt |
| 技能 | skills中的SKILL.md，按正式加载接口读取 | skill |
| mod | custom_mods/<name>/MOD.md功能指导，meta供简介/关联/关键词；读取不执行功能/授权工具 | mod |
| mod关联 | related按名称机械递归，环/自关联允许但单次去重，非普通正文交叉引用 | related mod |
| mod关键词触发 | 未评估正式顶层user原文区分大小写子串匹配，不扫描嵌入/媒体/扩展 | mod keyword trigger |
| mod固着器 | 用户消息中以 `ExtensionMode.Mod` 保存的功能指导扩展；请求时按可见性投影 | mod fixator |
| mod 加载登记 | `History.mod_load` 按角色记录已交付的名称；显式加载和关键词直接命中可重复读取，关联加载去重 | loaded mod registry |
| 插件 | abstract/plugins扫描及plugin.yaml元数据 | plugin |
| 内置工具 | buildin_tools五子包中的正式TOOLSET；随包BrowserSystem/共享模块不因此成为工具 | built-in tool |
| 自定义工具 | custom_tools中同协议对象工具 | custom tool |
| 工具集对象声明 | 顶层固定TOOLSET:BaseToolSet，无导入期连接/注册 | TOOLSET object declaration |
| 类型化工具执行 | TypedToolExecution[S]关联单调用工具/结果/状态，状态不进共享工具或History | typed tool execution |
| 工具调用前 / 工具主体 / 工具调用后处理 | 审批后before_handle、handle实际业务、History提交后after_handle | before handle / handle / after handle |
| 同批后续调用接收声明 | accepts_following_calls=false在审批执行前截断其后调用 | accepts-following-calls declaration |
| 工具集预热 | 注册时一次preheat，不替代运行check_fn | toolset preheat |
| 工具集加载意图 | 会话记录字段 `loaded_toolsets`（同一会话所有已加载 Agent 共享）；独立子实例不持久化；`loaded_toolsets_locked` 锁定 | loaded toolsets |
| 有效工具集合 | 已加载工具集与 check_fn 的交集，叠加显式角色约束、危险等级上限与审批规则；临时 Agent 上限为 safe | effective tools |
| filesystem工具集 | 面向Agent的Sandbox文件工具，不是物理FileSystem | filesystem toolset |
| 内置 LLM 客户端 | origin 仓库的 History 客户端、协议编解码器及固定工厂目录 | built-in LLM client |
| 自定义模型 | custom_models保留gguf目录，无自动运行接入 | custom model |
| MCP桥接 | 正式MCP客户端、工具适配与component/mcp_tools管理入口 | MCP bridge |
| Agent 级 MCP | MCP 客户端服务器项用 `agent_name` 指定唯一可见、可加载和可调用的角色名，跨会话精确匹配；省略即全局 MCP，仍遵循工具集加载与审批规则 | Agent-scoped MCP / agent_name |
| 同名 MCP 配置 | 同一服务器名称下使用数组分别声明不同角色的连接。公开名称一致，连接、工具注册及加载意图按服务器名和角色名区分 | same-name MCP configurations / MCPServerSpec |
| 同实例通信 | `interagent` 内置工具集直接向另一主会话的主 Agent 定向入队，并复用会话生命周期和读取投影；不需要 MCP 客户端或动态端点，来源取自真实工具上下文 | local interagent communication / SendSessionMessage |
| 互联MCP | 同一可信内网的对外MCP服务，动态发现查询、沟通端点取得、固定YOLO主会话创建/归档继承及终结工具；查询可读已保存系统状态 | interagent MCP |
| 发送方角色名 | 动态端点调用者自述的角色名，由接收端追加观察到的IP及声明服务端口；不改变协议Role | sender_character_name |
| 发送方会话ID | 调用者自述的来源会话ID，与投递URL中的接收方会话ID分开 | sender_session_id |
| 发送方服务端口 | 发送方声明的服务监听端口，与HTTP连接的临时来源端口不同 | sender_port |
| 接收方Agent | 动态端点注册三元身份中的目标Agent，不由发送方角色名决定 | agent_name |
| 动态端点 | 会话+执行Agent+名称三元归属POST回调，202仅入队 | dynamic endpoint |
| 动态端点调用地址 | 逐段编码的返回URL；浏览器用相对URL，通配监听产生回环地址仅供同机 | dynamic endpoint callback URL |

## 前端区域与功能

“导航栏”仅指左侧Sidebar，Agentspace文件树、Header与TabRail不使用该简称。Tab外层保挂载、单项可见，锁定替换主区域/Tab栏；Site正文首次激活才加载，HEAD不等于浏览器渲染。

| 规范称谓 | 定义/位置 | 英文/代码锚点 |
|---|---|---|
| 应用根组件 / 错误边界 | 路由组合与渲染故障兜底 | App/ChatApp / ErrorBoundary |
| 启动屏 / 骨架屏 | 开屏动画 / 首次连接布局占位 | SplashScreen / SkeletonScreen |
| 连接诊断上下文 | 低频连接/接收/交互诊断，不持聊天高频状态 | ConnectionDiagnosticsContext |
| 左侧导航栏 / 侧栏 | 会话搜索、新建、列表与关系 | Sidebar |
| 侧栏头部 / 侧栏工具栏 | 导航栏顶部及搜索/合并/新建操作行 | sidebar-header / sidebar-toolbar |
| 搜索框 / 标签云 | 文本搜索及标签快捷筛选 | search-input / search-tag-cloud |
| 多选合并按钮 / 合并操作栏 | 归档会话多选与提交 | mergeMode / merge-bar |
| 新建会话按钮 | 创建主会话入口 | onNewChat |
| 会话列表 / 会话项 / 会话簇 | 导航列表、单条、关系分组 | SessionListItem / ClusterItem |
| 关联会话快捷入口 | 全部有效父/延续导航 | RelatedSessionShortcut |
| 侧栏遮罩 / 抽屉热区 | 移动背景遮罩 / 桌面边缘触发 | sidebar-backdrop / sidebar-hotzone |
| 抽屉状态 / 抽屉状态机 | hidden/peek/open，弹出交互可pinned | useEdgeDrawer |
| 顶部栏 / 页头 | 28px结构性常驻Header；顶部上下文仅主Agent长条/百分比，多Agent列表位于tooltip内部 | Header |
| 主徽章（别名：状态胶囊） | 顶部待用模型入口 | HeaderPill |
| 侧栏开关按钮 / 会话身份区域 | 折叠导航 / 标题与ID复制 | sidebar-toggle / SessionIdentity |
| 连接健康灯 / 上下文进度徽章 | 连接状态 / 上下文及用量 | ConnectionStatusLight / ContextProgressBadge |
| 模型选择菜单 | body浮层，只改浏览器待用值 | ModelProfileMenu |
| 主内容区 / 主界面区域 | Header下主体 / 常驻Tab层容器 | main-content / TabStage |
| 右侧Tab栏 / Tab注册表 | 右缘图标与固定footer / 声明id、标题、render、能力、预览 | TabRail / TAB_REGISTRY |
| Tab顶部安全区 | Header已结构占位，内容不额外加旧56px空白 | tab top safe area |
| 会话Tab能力探测 | 轻量媒体数/变量可展示状态，未知失败不伪空 | session tab capability probe |
| 右侧Tab预览小窗 | 非当前启用图标的只读已有快照摘要，无请求/导航 | TabHoverPreview |
| 只读已有数据 | null未知、[]已空，读中/旧值/错误分别表达 | read-only loaded data |
| 聊天Tab / 聊天区 | 消息、倒计时与输入 / 虚拟消息列表 | ChatTab / ChatArea |
| 目标Tab | 当前目标/关联TODO、全量概览、折叠历史/日志，只提供取消写操作 | GoalsTab |
| 资源Tab | History资源、Shell、Cron、动态端点 | ResourcesTab |
| 文件修改Tab | 成功文件操作的可见路径目录树，无正文/diff/撤销 | FileChangesTab |
| 操作次数 | 所有成功目标操作，含隐藏删除；Move全局一次 | operation_count |
| 逻辑路径条目数 | 当前可见文件/实际目录条目，包含可见deleted，排除合成父目录 | file_count / directory_count |
| 媒体输入Tab | 独立媒体相册、详情与下一请求的三态发送策略 | MediaInputTab |
| 会话变量池 / 会话变量Tab | ws:sessions/<id>/variables的标量/meta事实 / 只读卡片 | SessionVariableService / VariablesTab |
| 子会话Tab / 子会话卡片 | 顶层Tab内切独立子会话；底部输入栏只向当前子会话直投 / 单流与轮次导航 | SubagentsTab / SubagentCard |
| 角色档案Tab | 全部角色只读配置，包含错误/提示词 | CharactersTab |
| 会话网页Tab | 首次激活挂site iframe，底部四操作按钮 | SiteTab |
| 模型配置Tab / 分页按钮 | 去模态配置面板 / 模型、全局引用、全局运行三页 | LlmTab / profile tabs |
| MCP 配置Tab | 查看 MCP 服务器列表及全局或指定角色的范围并编辑客户端配置文件；右侧Tab预览小窗仅显示已确认的配置计数和读取状态；保存不刷新连接 | McpConfigTab |
| 全局运行配置页 | 全局工具循环值读取/保存/默认 | global runtime settings page |
| 动态沙盒空间Tab | 全局映射用户管理，删除配置不删目录 | SandboxTab |
| 命令菜单 | Tab栏底部，遥测/显示/视觉开关/导出/引导等 | CommandMenu |
| 初始引导 / 重新查看引导 | 可取消界面介绍 / 主动重看，不修改业务或持久布局偏好 | onboarding tour / replay onboarding |
| system角色用户消息显示开关 | 只隐藏user且角色system的展示，非History/上下文删除 | showSystemUserMessages |

## 聊天渲染与编辑器

| 规范称谓 | 定义 | 英文/代码锚点 |
|---|---|---|
| 消息项 / 消息体 / 消息编辑器 / 消息附件 | 单行容器、正文、内联历史编辑、媒体/附件 | MessageItem / MessageBody / MessageEditor / MessageAttachments |
| 工具调用卡片 | 按tool_call_id聚合请求/状态/结果；嵌入消息在可折叠详情之外直接展示，每条最大240px、整组最大640px分别滚动，不改变History顺序 | ToolCallCard |
| 代码块 / Mermaid渲染器 / 安全HTML | 高亮与复制 / 图表 / iframe隔离HTML | CodeBlock / MermaidRenderer / SafeHtml |
| 等高线背景 | 聊天Canvas背景 | ContourBackground |
| 轮次导航条 | user展示行导航，参考线高亮/跳转，非旧小地图 | RoundNavRail |
| 等待占位气泡 | 等待模型回复时展示的提示，不属于 History 或轮次导航 | ChatWaitingBubble |
| 回到底部按钮 | ChatArea挂载即常驻的主动回底入口 | scroll-to-bottom |
| 全历史骨架 / 历史内容页 | 全顺序轻量行 / 按索引正文投影，非History磁盘分页 | full history skeleton / history content page |
| 实时行映射 / 正典交接 | 权威live→History关联 / 稳定renderId行接收正典位置与正文 | live History row link / canonical handoff |
| 本地性能遥测 | 默认关，浏览器技术指标，不上传正文/参数/密钥 | local performance telemetry |
| 输入栏 / 富文本输入 | 底部抽屉/触摸完整输入区 / contenteditable | InputBar / RichInput |
| 提及菜单 / 待上传图片预览 | `@` 路由标签两级智能填充（标签选择→Agent 多选）与 `/` 技能/工作空间文件引用 / 未发送附件 | MentionMenu / RouteAgentMenu / pendingImages |
| 角色可见性控制 | 主会话通过 `@visible(...)`/`@response(...)` 路由标签 chip 或正文标签设置受众与响应角色；未使用标签时默认全体可见、仅主 Agent 响应；独立子会话的发送目标由打开的子会话决定 | visibleCharacters / responseCharacters / 路由标签 |
| 审批模式切换 / 输入栏功能组 / 功能组菜单 | 三态入口 / 左侧操作 / 超宽折叠菜单 | ApprovalModeBadge / input-bar-actions-left / input-actions-menu |
| 审批/Ask变形卡片 | 输入栏中的非模态审批或多问题分页回答 | InputMorph |
| 确认对话框 / 询问对话框 | 审批/提问交互称谓，当前聊天采用InputMorph承载 | confirmation / question dialog |
| 图片灯箱 / 任务进度面板 | 图片放大 / 输入抽屉内进度 | Lightbox / TaskProgressPanel |
| 聊天右键菜单 / 标签编辑器 | 会话操作 / 标签草稿与提交 | ChatContextMenu / TagEditor |
| 子会话倒计时 / Cron倒计时 | 聊天Tab中的相应提醒条 | SubagentCountdown / CronCountdown |
| 播放列表播放器 | 资源Tab音频列表 | PlaylistPlayer |
| Agentspace编辑器 | 独立工作空间文件浏览、文本编辑与只读媒体预览 | Agentspace editor |
| Agentspace文件树 | 编辑器左侧目录树，不称导航栏 | Agentspace file tree |
| Agentspace垃圾桶 | ws:.trash，用户可恢复删除，不改变工具Delete | Agentspace trash |
| 文件锁 | 单回复round明确接触ws路径持有，收尾释放，非跨Agent读改写事务 | AgentspaceLockRegistry |
| 独立前端预览 | preview/frontend_page复用正式UI、内存模拟通信，不读真实工作空间 | standalone frontend preview |

## 会话视觉与离线导出

| 规范称谓 | 定义 | 英文/代码锚点 |
|---|---|---|
| Agent舞台层 | ws:sessions/<id>/stage透明穿透iframe背景，index.html为部署入口 | Agent stage layer |
| 会话网页 | ws:sessions/<id>/site完整网页，与stage分离 | session site |
| 会话聊天区自定义样式 | chat-style/index.css，普通规则以 `.chat-area` 为根；符合公开契约的正文播放器叶子规则也作用于独立子会话；共用作用域转换与URL重写 | Session Chat Style |
| 会话视觉资源重定向 | 源stage/site/chat-style.meta的redirect单层目标目录，非法回原源，Read不跟随 | session visual resource redirect |
| 会话视觉资源状态 | 入口/源/有效目录/重定向/错误非持久状态，不表示浏览器已渲染 | session visual resource state |
| 会话视觉入口与更新检测 | entry签名先就绪，site/style目录版本独立；目录失败保有效入口，stage只看入口 | visual entry / update detection |
| 聊天区样式暂停开关 / 舞台层暂停开关 | 按会话独立控制视觉加载 | chat style / stage pause toggle |
| 公开样式选择器契约 | data-chat-scope、data-message-role等稳定选择器；embedded-messages/embedded-message分别标识嵌入组/局部气泡，不是新的顶层message | public style selector contract |
| 会话离线导出 | 空闲主会话现存完整History与受支持媒体/style/stage的有界离线只读包；非Site/备份，不恢复已删原文 | offline session export |

视觉目录签名跳过.git但不扩大隐藏目录过滤，权限/ZIP不因此改变。两阶段不是原子快照；未点击Site不加载正文，HEAD成功不证明CSS真实加载。离线导出与独立预览均不等同运行时工作空间。

## 退役称谓与接口

以下仅用于识别旧资料，不用于描述当前设计。

| 退役称谓/接口 | 当前替代 |
|---|---|
| 冒险模式 / Adventure、正常模式（审批） | 脱手模式、手动模式 |
| 演化 / 演化循环 | 进化 / 进化循环 |
| 子代理调度器 | 子Agent编排器 |
| RIPER Yolo | 无对应运行模式，不与项目YOLO混同 |
| 允许列表 | 白名单 |
| orchestrator裸称run.py | 启动入口，SubAgentOrchestrator类名仍合法 |
| 右侧触发条 | 右侧Tab栏 |
| 资源/模型配置/会话网页抽屉、子会话面板、动态空间管理弹窗 | 对应Tab |
| 抽屉分页按钮 | 模型配置Tab分页按钮 |
| 顶部栏覆盖层/热区/抽屉状态/折叠按钮 | 结构性常驻Header |
| 小地图 / 逻辑Minimap映射 | 轮次导航条 |
| 审批Profile名称指针（用于全局配置） | 审批Profile实例引用，区别于会话名称指针 |
| AgentConfig | 完整LLMProfile及精简运行档案 |
| register_tools / ToolsetEntry | TOOLSET对象声明 / BaseToolSet |
| _blocks / _user_blocks / _queued_messages / result_text_blocks运行协议 | 正式ToolOutput、消息块与embedded_messages；旧字段仅冻结History解码使用 |
| 普通模式主会话 / 多Agent模式主会话 | 统一主会话，路由标签与显式名单决定可见与响应 |
| ParentAgentLoop / ColloquyLoop / MultiAgentLoop / SubAgentLoop / TaskAgentLoop / BasePrivateChatAgentLoop / MultiAgentWorker | 单一 `AgentLoop` 与显式配置字段、注入协作者 |
| Loop 枚举 / loop_type / LoopMeta | 会话 `fixed_builtin` / `loaded_toolsets_locked` / `loaded_toolsets` 等显式字段 |
| EnterMultiAgent / ExitMultiAgent、模式切换接续 | 无模式切换入口；仅保留内部 Loop 交接基础设施 `replace_loop` |
| `ToolAvailability` / MAIN、SUBAGENT、MULTI_AGENT、TASKAGENT 位掩码 | 会话 `loaded_toolsets` 与通用 check_fn、危险等级与审批规则 |
| 会话持久 `agents` 名单 / `agents_locked` | 主会话运行时加载全体有效 Agent；`agents` 仅作只读运行时投影，名单字段已删除 |
| `loaded_toolsets.json` 独立文件 | 会话索引 v2 记录的 `loaded_toolsets` 字段（旧文件迁移后清理） |
