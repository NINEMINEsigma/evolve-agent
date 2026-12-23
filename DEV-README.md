# Evolve Agent — 开发者文档

Evolve Agent是支持工具调用、独立子Agent、多Agent协作和代码进化的运行时。开发助手AI维护origin仓库；项目Agent只通过授权沙盒操作工作空间与进化/修复目标。本文描述当前架构与开发要求，详细契约归所属包文档。

## 阅读顺序与文档维护

开始工作先读.gitignore、config.py、run.py，再依次读本文、[术语表](DEV-glossary.md)、[类关系与所有权](DEV-class_relationships.md)。进入包代码前读该包DEV文档。

DEV文档是当前设计说明，不是更新日志。行为变更直接改写所属主题，移除被替代描述；跨包只保留责任边界并链接详细契约。日期、实施步骤、审查轮次、临时验收矩阵和执行记录放任务材料或提交记录，不继续追加“本节覆盖前文”。兼容格式、真实限制和必要部署要求保留在对应主题，不因清理历史记录而删除。

## 设计原则

- 唯一所有权：全局生命周期对象由Application直接或经System持有，调用状态归单次执行，不放共享实例。
- 最大复用与解耦：接口槽位、正式模型和公共协议优先，避免服务镜像、重复配置与隐式全局回退。
- 快速失败与只崩溃软件：明确业务拒绝按边界返回，内部错误传播；不伪空、不伪成功，不假定已完成副作用自动回滚。
- 真实资源结束：取消等待不等于线程/进程/SDK退出，保留强引用与结果观察直到真实交接。
- 类型保留：消息、工具、HTTP和存储保持正式模型，到Provider/网络展示边界才投影。
- 模型响应所有权：模型响应正文、路由标签和有序回复部件由模型拥有；系统只能旁路解析路由信息，不能清洗、删除、规范化、改写或替换模型响应。提示词可以指导模型省略一对一对话中的标签，但模型仍输出时必须原样保留。
## 源码、运行副本与数据布局

| 路径 | 职责 |
|---|---|
| origin_agent/ | origin仓库，正式源码与构建必需文件，唯一持久化源码真相 |
| workspace/fast_agent_space/ | fast仓库，当前运行副本 |
| workspace/slow_agent_space/ | slow仓库，进化目标 |
| workspace/.fallback/ | fallback仓库，备份运行体，用于修复fast |
| workspace/agentspace/ | 工作空间，ws:通用文件与会话资源 |
| workspace/sessions/ | 聊天索引/History/目标/用量等存储，与ws:sessions不同 |
| workspace/logs/ | 运行日志与evolution.status |
| third/ | easysave、framework只读第三方源码 |
| custom_hooks/、custom_tools/、custom_mods/ | 宿主扩展入口 |
| origin_agent/llm_clients/ | [内置客户端、协议编解码器与请求上下文](origin_agent/llm_clients/DEV-README.md) |
| custom_models/ | 保留模型目录，无运行时自动接入 |
| pre-skills/、skills/ | 预置技能源与首次启动复制生成的运行技能 |
| desktop/ | 独立Electron启动器，详见[桌面文档](desktop/DEV-README.md) |
| preview/frontend_page/ | 复用正式前端的内存模拟展示工程 |
| dev_helpers/ | 开发者/开发助手AI离线辅助工具，先读[README](dev_helpers/README.md) |
| .cursor/、.codex/、.agents/skills/ | 开发助手命令/子Agent定义与共享skills，不是项目运行工具 |

表中workspace、fast/slow、agentspace、logs均为默认配置名；.fallback为run.py固定名。配置、运行副本、生成技能和任务材料等忽略规则以.gitignore为准。SOUL.md首次补入工作空间并保留为默认项；模型配置Tab从工作空间根目录的 SOUL.md 和 `SOUL_<名称>.md` 实际文件中选择。具体主身份来源由所选LLMProfile.soul_file决定。

## 启动、复制与进化

config.py提供12项启动字段：console_log、fast_agent_space_path、slow_agent_space_path、force_init、gateway_host、gateway_port、merge_concat_threshold、workspace_path、agentspace_path_name、logs_path_name、mcp_config_path_name、frontend_force_build。模型/人格在Profile，审批为会话三态，不使用旧启动yolo/soul_file。--load/--save/--interactive互斥；无参数路径不再提示输入config key。显式bool解析与桌面共享语义见桌面文档。

run.py仅运行副本。force_init=true时删除并重建slow/fallback，fast始终合并覆盖不先删，目标独有文件保留；相关初始化分支移除前端锁文件。非force且fast缺入口时初始化fast，不把它描述为每次重置全部空间。工作空间SOUL缺失才补拷贝/创建，skills目录缺失才从pre-skills复制。启动只读收集宿主Git remote传入提示词。

fast的__main__.py解析CLI/RuntimeContext、构建前端和日志后执行asyncio.run(App.run)。App持唯一Application、平台信号和退出映射；Windows信号使用signal.signal回退。前端仅在运行副本由检测出的pnpm/npm安装构建，签名缓存可跳过，frontend_force_build可强制；构建失败进入运行失败路径。

| 副本退出码 | run.py行为 |
|---|---|
| 0 | 正常停止 |
| -1 / Windows 4294967295 | fast→fallback备份、slow→fast提升，记录状态并重启 |
| 其他 | 启用回退时运行fallback修复fast，成功再启动fast，否则退出 |

进化备份/提升均copytree合并覆盖，不清目标独有文件；force_init禁用fallback，因为备份已与初始化源码同源。fallback缺失可从origin补齐，仍无入口则停止。fallback运行体与修复目标不同：`--fix_fork`指向fast，`fix:`映射该目标，不映射fallback自身。

项目Agent通过fork:修改slow并调用其正式验证/进化工具；通过后只在ToolContext登记本次进化意图。工具结果提交后先立即刷盘该 History（进化边界），EvolveCodeTool.after_handle 在刷盘成功后才消费意图并请求EVOLUTION关闭，Loop根据后处理效果停止当前轮次；关闭失败不能返回进化成功。开发助手AI不得据此运行验证器、入口或应用。

## Application与System生命周期

Application继承AsyncArchitecture，一个进程只创建一次。util.system_manifest.build_system_manifest构造当前22个接口/实现配对；Application校验槽位重复、实现类型、缺失依赖与环，再串行注册，实际唤醒由framework依赖就绪驱动，不要求清单拓扑排序或单次register后立即awake。

FileSystem 无 System 依赖，是关闭级联的根；Runtime 依赖 FileSystem。其余20个接口继承IDPRuntimeSystem，自动获得Runtime依赖。具体System按接口查询，不缓存Runtime或覆写公共runtime。诊断使用 Python 标准库 `logging`，不依赖 System 生命周期。全部注册/网关就绪后 mark_running，激活 Cron 并调度 MCP 客户端首次连接；业务输入不等待 MCP 连接或工具发现。完整槽位表见[类关系文档](DEV-class_relationships.md)。

关闭由唯一shield协调task执行：

1. Runtime原子关闭新输入，失败原因优先；Gateway、队列/Inbox、目标、Cron、工具/交互准入冻结，旧输出暂留。
2. 停止主/子回复及真实工具工作，取消路由/元数据/审批/媒体任务并解除交互等待。
3. 普通子会话未消费输入落自身内存 History 并按其显式 `history_path` 立即保存（临时Agent不持久化），反馈一次性交主会话；主会话按sequence只落内存History并登记脏，不调模型/标题/摘要/旋转。
4. History 持久化计时器系统停止周期任务，逐个尝试全量刷盘仍脏的 History，失败聚合报告。
5. 刷盘完成后关闭WS/SSE/serve；等待失败awake清理、真实工具屏障和逆依赖关闭准备。
6. 仅调用一次framework的shoudown_system(IFileSystem)根级联。成功后使用局部Runtime引用关闭清理生产者并drain；级联失败不继续最终drain。

失败启动在准备期间保持STOPPING，collect_failed_awake_systems只筛同槽位仍绑定、未awake的IDPRuntimeSystem，不接管生命周期。全部必要准备成功后进入FAILED；准备失败保留依赖/主循环直到硬截止。公共基类在解绑前完成依赖型释放，解绑后钩子只核对。Runtime watchdog硬截止5秒，超时os._exit(1)，成功路径在asyncio.run及默认线程池结束后解除。

TaskOwner区分后台任务与有等待方请求，登记预期取消/失败并等待结果交接到真实结束。Owner用expected_error按类型声明预期错误边界；停止准入拒绝、已知外部传输/协议错误在其边界处理，不因后台执行或取消后迟到而自动升级为全局失败；混合异常组逐叶保留未知成员，LifecycleFailure始终传播。Windows连接关闭回调仅在标准库对应位置完成被断连打断的实际释放后才局部处理。ResourceCleanupRegistry跟踪真实资源，已知纯释放超过观察窗口可返回pending并继续持有，不单独触发应用失败；持久化、内部逻辑和必要交接错误仍失败。详情见[system](origin_agent/system/DEV-README.md)。

## 模块地图

| 包 | 职责与详细文档 |
|---|---|
| interface/ | [System/事件/APIComponent公共契约](origin_agent/interface/DEV-README.md) |
| entity/ | 正式消息、消息前/后纯类型、常量、typeref与[异常定义包](origin_agent/entity/error/DEV-README.md) |
| entry/ | [输入终端、统一AgentLoop、工具执行/提交、输出订阅、History与接续](origin_agent/entry/DEV-README.md) |
| subagent/ | [角色解析、独立子/临时Agent、审批/反馈/停止](origin_agent/subagent/DEV-README.md) |
| abstract/ | [LLM客户端、对象工具、发现、技能、插件、MCP](origin_agent/abstract/DEV-README.md)；[mod加载](origin_agent/abstract/mods/DEV-README.md) |
| buildin_tools/ | [tools/extools/multiagenttools/automation/browser五包](origin_agent/buildin_tools/DEV-README.md) |
| component/ | [Cron与动态端点System、MCP管理工具](origin_agent/component/DEV-README.md) |
| system/ | [应用、资源、Profile、存储、Agentspace等](origin_agent/system/DEV-README.md)；[FileSystem](origin_agent/system/filesystem/DEV-README.md)、[审批](origin_agent/system/approval/DEV-README.md)、[目标](origin_agent/system/session_goals/DEV-README.md) |
| gateway/ | [HTTP/WS、会话索引/Loop与协议](origin_agent/gateway/DEV-README.md)；[API组件](origin_agent/gateway/apis/DEV-README.md)；[互联MCP](origin_agent/gateway/interagent/DEV-README.md) |
| frontend/ | [React状态归属、聊天、Tab、编辑器、离线导出](origin_agent/frontend/DEV-README.md) |
| util/ | [前置辅助、版本加载、纯转换、装配清单/筛选](origin_agent/util/DEV-README.md) |
| evolve/、templates/、vendor/ | 进化/正式验证流程、提示词模板、固定平台工具 |

## 端到端数据流

```mermaid
flowchart LR
    UI[Web前端] -->|WS输入| Router[MessageRouter]
    Router -->|同步登记 sequence 与输入事件| Input[AgentInputTerminal / SessionMessageQueue]
    Router -->|后台准备后 ready 与回执| UI
    Input --> Loop[AgentLoop]
    Loop -->|固定配置与身份| LLM[客户端 Scope]
    LLM --> Stream[StreamConsumer]
    Loop --> Output[AgentOutputTerminal]
    Output -->|有序订阅事件| Sink[FrontendSink / 子会话输出订阅者]
    Loop --> Executor[ToolExecutor / ToolPostprocessor / 子会话执行]
    Executor --> Registry[ToolRegistry]
    Registry --> Tool[单次 TypedToolExecution]
    Tool --> Commit[正式结果写入内存 History]
    Commit --> After[after 后处理]
    After --> Output
    Commit --> Store[IHistoryPersistenceSystem 周期与立即刷盘]
    Sink --> UI
    UI -->|WS接受后独立读取History| Gateway[Gateway API组件]
    Gateway --> Loop
    Gateway -->|骨架含明确行关联，正文按页返回| UI
```

输入登记、接收、History提交、消费、回复完成是不同事实。聊天Tab只投主会话；子会话Tab的输入栏只投当前打开的独立子会话，发送前复核资格，失败不改投。子会话直投的文字与媒体按正文块保序进入独立 History，模型能力按子会话实例固定配置决定。主回执accepted只证明队列登记，子回执证明Inbox注入；原始消息在内存 History 追加并登记脏后标 PERSISTED/通知，PERSISTED 表示内存已提交/已登记，不代表已落盘；APPENDED失败不能重放。工具中补充为正式EmbeddedUserMessage，不新建顶层轮次；Read的user_blocks则是批次末尾独立后续user。工具结果监听在结果准备时按该角色最近完整请求的分角色测量与固定 Profile 有效上限检查上下文占用，越过 50%/75% 阈值时各附加一次内嵌用户消息提醒，仍不新建顶层轮次；已触发阈值只在进程内按会话+角色记录，不改变持久化格式。

工具采用before→handle→History commit→after。TypedTool[S]/TypedToolExecution[S]保留具体调用状态，ToolOutput分有序blocks/is_error/user_blocks；ToolResultMessage把正文、call_meta、embedded_messages分开。共享工具不保存调用材料；批次accepts_following_calls在审批执行前截断。主体异常不运行after，正常业务错误仍运行；after替换正文保元信息，不额外产生follow-up。

已知会话在WS接受后即可读取History。独立子会话的消息展示与模型等待走自己的快照/更新，复用正式前端的消息体和等待气泡，不接入主会话活动；见[子会话编排](origin_agent/subagent/DEV-README.md)。骨架和同次投影的实时行映射一起安装，尾页与可见页独立加载，成功页按会话和代际即时发布。前端只凭后端索引/links完成live→正典关联，用稳定renderId统一同一行。history_sync用于追加与状态，完整assistant回显提示补读尾部，history_updated用于已保存的非追加变更，regenerate_trim用于确认的局部截断，tool_calls_discarded只撤未执行实时卡片。骨架的关联只属传输。

## 会话、配置、身份与协作

统一 `AgentLoop` 承载全部会话：主会话运行时加载主 Agent 与全部有效角色档案，共享主 History 按 response_characters/路由标签串行级联，每个参与者完成独立工具循环；用户与 Agent 的路由标签旁路解析并保留正文，默认规则由已加载 Agent 集合决定。主会话只有主 Agent 时，提示词要求省略路由标签；即使存在可用角色档案，普通的用户↔主 Agent 直接对话也不要求标签，只有明确移交给其他 Agent 时才使用。省略语义等同于 `@visible(all-agents)` 与 `@response(none)`；路由解析只生成独立的可见性、响应对象和级联调度数据，绝不清洗、删除、规范化或改写模型响应正文；模型即使在一对一对话中输出路由标签，也必须原样进入 History、实时输出和后续上下文。普通子Agent是单 Agent 实例，有独立History/Inbox、实例Profile和父反馈；TaskAgent是一次任务、无system/持久化的单 Agent 配置，危险等级上限为safe。角色目录动态解析profile.md/meta，无效列表条目保错误并拒绝启动。

主会话在命令菜单独立选择超限旋转或原地压缩，默认旋转；`fixed_builtin` 固定内置会话保持固定ID、固定原地压缩与锁定设置，不旋转、不归档。选择按会话持久化，刷新/重启保留；新建、人工继续/合并、MCP创建与自动后继不继承。回复期间可修改，下一次超限检查采用新选择；已经选定并开始的处理不撤销，终结期间修改来源不会改变后继默认值。

自动压缩由entry/context_compression共享，在完整轮次边界摘要最早约30%，保护近期消息与工具配对。主会话摘要使用全体已加载 Agent 可见标记，未压缩尾部保留受众。候选立即刷盘成功、计时索引重映射和全部角色测量失效后才通知历史重载；业务失败保留历史并停止本轮/活跃目标，不自动旋转。参与者完整响应先正式提交，工具批次及after/follow-up后复核有效测量，工具已压缩而测量失效时不重复处理；旋转在参与者资源收尾后执行。统一主会话共用独立的超限检测、原地压缩两个入口。检测只返回布尔值，上限字段为0时使用对应的Profile默认值。预算公式和详细提交边界见[entry](origin_agent/entry/DEV-README.md)。旋转和归档各层仍在业务副作用前保护 `fixed_builtin` 会话，旧错误归档及资源不自动恢复。

设置存于每会话context_limit.es的v1，缺文件只读返回rotate/0；损坏、未知key或备份冲突失败，不伪默认。GET/PUT `/api/sessions/{id}/context-limit` 返回权威值，PUT通过修订号比较后保存，坏成功/超时不自动重发。后端类型、接口、Loop、正式前端与三个context_compression提示模板须成组部署并重启，预览另行同步；合并复制残留的colloquy_compression模板由用户定向清理。旧程序回滚仍可能旋转，不保证尊重新设置；原History/Profile key不变。

会话参与者始终是运行时主 Agent 与全部有效角色档案，没有可持久化或可编辑的名单字段；`SessionManager.replace_loop(continue_reply=True)` 仅作为内部 Loop 交接基础设施保留（无工具/API 暴露入口）：结果提交后发布新Loop并封闭其消费，旧回复/工具/用量/资源完整收尾后交接输入和释放。一次接续使用已提交History，不追加user/重放工具，不持久化。

Profile根存完整对象图与实例引用；浏览器待用名称、服务端已选根引用、请求固定副本、实例固定副本分别管理。主Agent每逻辑请求捕获完整配置/身份，在途重试与普通工具批次固定；普通子/非主参与者创建时固定，Task在工具执行时取父最新。显式媒体引用随副本，全局回退每次转发读取。客户端由Scope退役，真实关闭登记，不设进程池。

主身份归主Loop，由所选SOUL完整文件名追加.meta解析，owner/revision非持久化。RefreshIdentity登记下次请求重读；改名不重写历史/建旧名别名，主身份冲突先校验已加载参与者再发布。头像按实际会话身份同步，不由浏览器待用Profile驱动。

主索引只保存parents，延续数组由投影生成。Web前端统一主动查询并在页面可见时周期同步主会话列表与全局标签，不依赖当前会话的活动或连接；外部创建与归档等变更不需要刷新页面。详见[前端会话列表](origin_agent/frontend/DEV-README.md#会话列表终结与profile)。HTTP/MCP共用无状态会话业务，终结先停父轮次再停子Agent、摘要/标签/归档，辅助元数据失败可warnings；元数据等待后按固定History/活动guard及队列空闲复核，已完成的新回复或未ready输入也拒绝归档。拒绝前摘要可能已写，需最新摘要时显式重生成再重试。人工分支/合并与MCP继承共用摘要、最近10轮文本、变量和关系，摘要受众按目标主身份。自动旋转先保证摘要和变量继承，严格创建新会话后归档来源。输入/文件/索引非跨文件事务，提交后资源迁移失败不反向回滚。

## 同实例通信与可信内网互联

同实例的主会话优先使用按需加载的 `interagent` 内置工具集，不必配置自身 MCP。`ListSessions` 与原 `ReadSession` 保留在 core；新增 `SendSessionMessage`、`CreateSession`、`TerminateSession`、`GetSessionUsage`、`ListLLMProfiles` 和 `ReadSessionConversation`。后者复用互联 MCP 的展开对话分页，只返回正文（不附加上下文扩展及 mod），空白正文在计数和分页前排除；旧分页须从 index=0 重新开始，core ReadSession 的参数与序号保持不变。创建/终结和查询复用底层业务，创建直接初始化 YOLO 但不注册端点或发送首条消息。发送方身份由真实 ToolContext 提供，目标为另一主会话的当前主 Agent，直接使用定向队列；入队不是回复完成。发送 dangerous、创建/终结 critical，三者仅主 Agent 可用；查询 safe。目标审批模式保持自身设置，自我终结拒绝。详见[内置工具](origin_agent/buildin_tools/DEV-README.md#同实例通信)。

互联MCP以Streamable HTTP复用网关 `/mcp`，启动时发现八个工具：`ListSessions`查询主会话及关系，`GetSessionUsage`查询用量与当前角色配置，`ListDynamicEndpoints`查询端点，`EnsureCommunicationEndpoint`取得主Agent沟通端点，`ReadSession`读取对话、嵌入输入及已保存系统状态，`CreateSession`新建固定YOLO主会话并可选配置/归档来源，`TerminateSession`停止并归档主会话，`ListLLMProfiles`查询配置名。连接使用网关实际可达的内网地址及监听端口；默认回环只供本机，`0.0.0.0`是监听配置。可信内网开放，不要求令牌。

CreateSession缺省统一取调用开始时全局最近配置名，继承也不改投首来源配置；显式选择成功后同步全局最近名称。首次审批保存直接为YOLO，人工新建/分支/合并仍默认手动。缺省配置为空或失效允许创建；保存失效指针仅按ProfileNotFoundError恢复为无配置，真正存储损坏传播。回复时报错保存在History，ReadSession以role=system、character_name=null返回，不公开模型提示词；分页总数包含状态消息。已加载Loop不自动热选后来出现的同名配置，冷加载/重启会重新解析名称。

新建返回ID和沟通端点，不发送首条消息或自动回复。初始化、全局指针、端点及响应不是跨文件事务，失败/超时可能已创建；先查询真实状态，不盲目重试。源码与宿主MCP功能指导成组部署并重启，客户端重新取得工具目录和新的ReadSession分页口径；完整契约见下方互联文档。

部署时先按根 `requirements.txt` 更新运行环境，桌面构建的依赖锁由用户按[桌面文档](desktop/DEV-README.md)重新生成，再部署运行副本并重启。主会话列表不加载 Loop；历史、用量和输入在需要时恢复已有主会话，无需先打开前端。归档可读取，不能取得或调用端点。普通归档删除端点，旋转将端点转给后继会话。

发送 Agent 向端点 POST 时填写自身角色名、会话ID与服务端口。接收网关用实际连接对端 IP 修饰角色名，将来源说明连同正文沿现有输入队列写入 History；202只确认入队。字段和分页见[互联MCP契约](origin_agent/gateway/interagent/DEV-README.md)。

## 路径、文件与长期资源

| 前缀 | 映射与权限 |
|---|---|
| fork: | RuntimeContext.fork_path，默认slow，fast模式rw |
| fix: | RuntimeContext.fix_path，即fallback启动参数指定的待修fast，fallback模式rw |
| ws: | RuntimeContext.agentspace，两个模式rw |
| skills: | 项目生成技能目录，rw |
| third: | 只读第三方库 |
| custom_hooks: / custom_tools: / custom_mods: | 各宿主扩展目录，ro |

没有self:。namespace_bases是有效映射来源，动态空间仅fast启用，名称/根冲突严格拒绝。逻辑路径必须前缀+相对路径，不允许裸绝对路径、..或反斜杠；目录示例末尾/不是工具实参。只读是标准Sandbox API权限，不是OS ACL，也不授权Shell绕过。Copy源可读/目标可写，Move两端可写且在建目标父目录前拒绝只读源。

Sandbox负责逻辑授权，FileSystem负责同步物理I/O；工具不得借real绕开授权，bind_read固定同一授权目标。System显式依赖查询FS，非System运行helper/Store在I/O入口内部查询，不传递/缓存FS。返回流/线程等归调用方。运行期paths/templates/pkgmgr在system，启动前/离线版本在util，不能按Application是否可用动态回退。

Sandbox的write_bytes_atomic提供二进制完整发布，默认拒绝覆盖；写权限检查、临时文件、flush/fsync和关闭后发布均由公开接口完成。调用方负责中断、预算与工作空间接触登记，不直接操作物理路径。详见[System文件边界](origin_agent/system/DEV-README.md)。

RunScript 属于 shell 工具集，主 Agent 可在一次危险工具调用内保存、局部编辑或重跑 Python 脚本。审批覆盖最终源码；独立进程复核目录和入口版本，指定 PowerShell/pwsh 时预留空闲 Shell 并继承环境。临时脚本不自动删除。等待预算用尽后执行继续，SessionManager 按执行 ID 将结果定向投给原角色。详见 [工具契约](origin_agent/buildin_tools/DEV-README.md) 和 [执行生命周期](origin_agent/system/DEV-README.md)。

Agentspace提供版本化编辑、垃圾桶、回复轮次文件锁、事件、变量与文件修改记录；工具Delete仍永久删除。Shell由父主会话ID+角色持有，回复/断线不自动停止，旋转迁移、终结/删除/退出停止。LSP按需启动并串行化完整替换操作；Browser只回收自有进程；Cron冻结保留任务，动态端点以会话+Agent+名称归属，202只入队。

## 上下文、媒体与目标

消息钩子在指定顶层用户入口及新摘要收集，各返回 `ContextExtensionBlock` 或 `None`。固定、动态和 mod 扩展带模式，作为有序列表随正式用户消息保存；模型请求和前端按各自的规则投影。动态块只走适用的最后用户消息路径。Cron、工具续轮、嵌入补充不因此采集。可选hook_system_prompt每次适用system组装独立调用，缓存声明不缓存文本，不触发消息/固着器状态；Task无system。没有核心MemoryManager，记忆通过钩子/mod承载。详见[钩子契约](custom_hooks/README.md)。

custom_mods目录提供名称简介，正文按RecallMod或正式user关键词加载。`History.mod_load` 按角色记录已交付的名称，仅对关联加载去重；显式读取及关键词直接命中可重读。普通 custom_mods: 文件读取不渲染、不跟随关联、不写登记。详见[功能指导文档](custom_mods/DEV-README.md)。

默认梦境记忆另有[自动记忆审查](origin_agent/entry/DEV-README.md#自动记忆审查)：统一 AgentLoop 仅在完全由前端用户消息发起、有工具调用、未明确接触梦境记忆且正常完成的主会话级联收尾审查一次。工作目录加锁和 `Read ws:` 的根目录列表不算接触梦境记忆。审查作为当前主 Agent 的后续请求，复用其完整 History、系统提示、身份和已选 Profile，不启动无上下文的独立审查 Agent；审查状态下只暴露已有文件系统工具，并将操作限制在 `ws:dream-memory/` 下的 `.md` 文件，创建、修改和删除不经过普通审批。审查请求视图与临时工具调用不写入正典 History。使用共享可见的本轮素材作为明确证据，排除混入其他投递、身份变化及未完成级联等情况。记忆回顾作为正式系统状态提交到内存 History 并随懒持久化周期或退出刷盘。首次固着器仍只读，不负责审查和写入。

压缩保会话、旋转换会话、摘要作载体。CompressHistory与CompressToolChains共享完整候选摘要准备；后者可在自身结果提交后压本链，前者排除当前链。所有候选备齐再修改，压缩提交立即刷盘本次 History，失败不声称自动回滚。GetSessionMeta只读返回当前主会话ID、标题、角色、审批模式、前端连接状态、最近有效上下文测量与当前生效上限（配置0使用默认上限）及自动超限方式；提示词指导按剩余容量与下一步预计工作量判断主动压缩时机而非固定已用百分比，且非YOLO模式主动压缩前检查前端连接，断开时审批入口直接拒绝、不保留挂起确认。

媒体实例与发送策略随 History 保存。完整对话请求正文超过 20 MiB 时，自动媒体只原样保留最新连续且累计不超过 10 MiB 的整块，其余改用描述或占位符。不转发保留原件或明确拒绝，固定转发始终走描述或占位；两者不占 10 MiB。策略和预算不删除载荷，描述模型仍可能收到原媒体。详细计量与续传见[内置客户端](origin_agent/llm_clients/DEV-README.md)。Read 按能力决定 tool/user/描述，force_read_media_as_user 禁止退回 tool；ReadForward 显式指定完整 Profile 一次逻辑调用，不探测能力或改投，不写原媒体到调用方 History。

SessionGoalService是SessionManager叶服务，单主会话至多一个未关闭目标，关联稳定TODO并在真实空闲时事件驱动续行。主目标活跃豁免工具循环上限，子会话不豁免；中断/关闭结束目标，关闭不恢复审批模式。工具handle准备、after检查Loop/代际/轮次/取消后提交。目标/转移各v1严格存储，prepared恢复先读严格原索引。无额外总时长/token/无进展预算。

## 模型、存储与扩展开发

History 以内存为权威，普通消息、工具结果、mod/媒体描述与人工编辑等修改立即在内存生效并只登记脏，不再把同步写盘成功作为普通路径前置。`IHistoryPersistenceSystem`（`system/history_persistence.py`）持唯一全局 30 秒周期与脏登记表：持有主 History 的 Loop 创建时登记、`session_id` 变化时换绑、真正退役且不再持有 History 时注销（存在未刷脏数据时注销失败）；周期只刷本轮脏项，无脏跳过，保存期间的后续脏登记不丢失。立即刷盘仅用于压缩（含旋转后新会话 History 首次写入）、进化工具结果（刷盘成功后才消费意图）、新建/合并/分支/旋转/终结/归档/删除等会话生命周期边界、内部 Loop 交接及子会话显式 `history_path` 保存，且只刷本次涉及的 History。`token_usage`、metrics、`loaded_toolsets`、context limit、目标与索引等 sidecar 保持各自写入策略，不纳入周期。会话持久化层异常链含 `OSError` 为可重试 I/O 故障：暂停全部 Loop 的新模型请求、新工具批次、新级联、新子会话启动与输入消费（在途请求/工具自然完成并提交内存后停在安全点，未消费输入保留在内存队列），按常量最多合计 4 次尝试、间隔 2 秒逐轮刷全部脏登记项；任一轮成功即解除暂停恢复，耗尽或非 I/O 错误记录 Runtime 失败并以非零退出码异常退出交由回退流程。退出关闭编排停止业务后调用 `flush_all_for_shutdown` 逐个尝试全量刷盘并聚合失败。启动早期读会话持久化层的 I/O 错误沿相同上限重试后异常退出；Sandbox 工具自身文件错误不触发暂停。

主会话用量保存在 token_usage.json v2，TokenUsageRecord 保存会话累计消耗、单调 revision 和按实际角色名的最近请求测量（prompt_tokens/max_context_tokens/model）。null 表示无有效测量，真实零值独立保留；旧无版本文件只迁移累计消耗，无法归属的占用不猜测。工具结果监听使用这些最近请求测量按固定 Profile 有效上限判断 50%/75% 阈值并在内嵌提醒中交付，触发状态不进入 token_usage 存储。流自然结束、清理成功且收到明确 usage 时，主会话参与者按本次请求登记一次，参与者结束不再累计。提前中断或缺少 usage 时保留原 Agent上下文用量快照和用量修订号。压缩与人工历史修改使测量失效且修订号递增，普通追加不重算占用；同会话清空仍保留累计消耗。内部 Loop 交接深复制交接完整记录，旋转换新会话才归零。快照查询供既有传输与未来查询复用，不新增公开端点；独立子/临时Agent不并入本统计。

既有 WS/HTTP 用量统一传 usage 正式快照，旧 token_usage/context_tokens 标量传输退役。前端按 sid/revision 拒绝迟到快照，只展示实际名单，使用请求记录中的上限。Header保持28px，顶部主Agent长条不显示角色名；tooltip保留标题、主Agent百分比/已用/剩余与会话累计，并把多参与者进度区域扩展为逐角色名称/进度条列表，仅列有最近请求记录的角色并按占用比例从大到小排序，超过五行在容器内纵向滚动，不展示模型信息。后端、正式前端、预览须成组部署并刷新，不混用旧协议；不变更 History/Profile/easysave key。

纯字段模型按依赖放entity/puretype或puretype_after，后者可依赖正式messages，前者禁止反向依赖（含TYPE_CHECKING）；带方法/validator放业务模块。异常仅entity/error，公共显式导出；常量按职责entity/constant，附中文用途/单位。已知字段显式访问，不以反射/字典化绕过类型。

easysave 直接保存正式模型与引用。业务代码从 `entity.history_type` 导入当前 History。普通消息以 `TextBlock`、`StructuredDataBlock` 和其他正式块承载正文；`AssistantReplyMessage.parts` 按顺序保存正文、推理和工具调用。用户上下文扩展带模式，与原始输入分开存储。模型请求按完整历史推导末用户，不另存末用户引用。读取依次选择 `A1V2`、`A1V1`、`v3`、`v2`、`v1`，交由 easysave 恢复并核对根类型；`A1V1` 的旧媒体字段只在读取时转换为当前格式。`v1`～`v3` 只在读取时转换为当前模型；旧工具结果沿用独立解析规则，非空旧后缀整体转为扩展块。详见 [History 读取流程](origin_agent/util/DEV-README.md#正式内容与-history)。

主会话和普通子会话仅写 `A1V2`。读取 `A1V1` 时只在内存中把旧媒体字段转换为 `auto` 或 `fixed_forward`，不改磁盘原件。部署前备份存档并同时部署后端与正式前端，独立预览也需配套更新。已存在的旧 key 不再更新，回滚时不能把它当作最新历史。Profile 优先读取 v2.2，再依次兼容 v2.1、v2。

模型配置Tab选择 `responses_client` 即使用 Responses API。History 保留有序回复部件供后续客户端翻译，本地函数调用进入项目审批与执行。请求、终态、落盘与异常的详细时序见[客户端契约](origin_agent/llm_clients/DEV-README.md#responses-协议)。主会话流式请求的 HTTP 错误保留原始异常链，并在运行日志记录 Provider 的错误说明与参数诊断。失败占位消息（`[character 响应失败: ...]`）作为 assistant 消息进入 History，可能再送入模型，因此只显示 HTTP 状态；详细 Provider 诊断只保留在运行日志。详见[流与输出订阅](origin_agent/entry/DEV-README.md#流与输出订阅)。

浏览器右侧的 MCP 配置Tab 使用工作空间的版本化文件接口展示服务器和适用范围并编辑 MCP 客户端 JSON；其右侧Tab预览小窗只展示已确认的配置计数和读取状态，不触发读取。省略 `agent_name` 保持全局 MCP；服务器项设置 `"agent_name": "researcher"` 即为 Agent 级 MCP，仅实际角色名完全匹配的 Agent 在各会话中可发现、加载与调用。同名 MCP 配置在同一个服务器名下以非空数组分别列出不同角色的配置，不混入全局项；前端按全局、角色归属分组。连接仍在启动后后台建立，`LoadToolset` 按公开名加载当前角色的实例，其他角色需独立加载。升级后已有 Agent 级 MCP 需重新加载，OAuth 可能需重新授权。保存不刷新连接，调用 `MCPRefresh` 或重启后才应用新配置；归属变化时刷新会替换原连接。该限制只针对工具接口，不隔离工作空间配置文件、历史或凭据，与对外 `/mcp` 互联服务无关。详见[客户端范围](origin_agent/abstract/DEV-README.md#agent-级-mcp)及[前端文档](origin_agent/frontend/DEV-README.md#mcp-配置tab)。

工具模块导出固定 TOOLSET 对象，AST 发现后显式注册/preheat。API 组件按类型发现并绑定。内置 LLM 客户端由 llm_clients.factory 注册，Profile 的 default_headers 与 client_kwargs 在 SDK 初始化时传递。模型配置 Tab 使用 JSON 文本框编辑，Header 与额外参数可能含凭据。未知客户端名在工厂边界报错。

## 开发与部署边界

origin只放正式运行/构建必需文件，不放测试源/配置/夹具。严禁在origin前端运行pnpm/npm；开发助手AI不运行校验、测试、构建、run.py/check_env.py或启动应用。Git只用diff/log，写操作由用户执行；不使用批量编辑脚本。

开发助手AI不读/搜/改workspace代码，运行日志等非代码只读，具体历史须获得授权。History优先dev_helpers/read_history.py先summary后小范围正文，用媒体占位，不直接把Base64送上下文；只处理可信本地数据，不启动应用或写盘。

活动大盘已移除。覆盖部署时，须在保留业务数据与进化内容的前提下，从复用的运行副本定向清理旧 `frontend/src/features/activity/` 和 `gateway/apis/activity/` 两个目录。前端 TypeScript 构建会检查整个 `src`，即使旧大盘组件已不再被导入，残留源码仍会被检查；网关也会自动发现并尝试导入残留端点。清理后再构建并重启，浏览器刷新后使用新前端。

源码修改不会自动同步已初始化fast。合并复制保留删/迁文件，force_init亦不清fast独有文件且会重置其他空间；用户先保护进化内容与业务数据，再按范围部署、处理残留、构建和重启。会话索引升级为 v2 对象根，旧裸数组索引与旧会话级 `loaded_toolsets.json` 在读取时明确迁移，迁移后清理旧文件；v2 不含 `loop_type`/持久 `agents`，新增 `fixed_builtin`、`loaded_toolsets_locked`、`loaded_toolsets`。前后端/类型/扩展协议成组升级，生成skills需定向同步而非覆盖用户修改。History 懒持久化与 `PERSISTED` 内存提交语义改变了输入回执含义；后端、正式前端、预览与提示/部署说明须成组更新，旧前端不兼容新回执语义（不再把 PERSISTED 视为已落盘）。开发助手命令仅显式调用才加载入口，RIPER-5模式与Codex/Cursor交互模式及项目Agent提示器模式相互独立。
