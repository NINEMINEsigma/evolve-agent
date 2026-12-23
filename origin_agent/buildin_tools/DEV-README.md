# buildin_tools/ — 内置工具与 BrowserSystem

目录名按项目约定使用 buildin_tools。工具负责参数、权限和业务服务适配，长期资源归 System；审批在 system/approval，Cron/动态端点/MCP 管理入口在 component。

## 声明与执行要求

ReadForward 使用本次转发专属 History 调用所选内置客户端。历史工具链压缩使用通用调用名和参数对象构造摘要调用。

CompressHistory/CompressToolChains在压缩提交时通过 `flush_history_now` 立即刷盘本次 History，成功后调用 `Loop.reset_context_tokens`：使全部角色的最近请求测量为 null，保留会话累计并递增 usage revision；必要刷盘失败直接传播且不 rollout 已变内存；不把未知当已测 0。普通工具结果追加只登记脏、不自动清空测量，不重复登记模型消耗。两个工具保持原有 after 提交顺序和 History 版本。

五个来源按 tools→extools→multiagenttools→automation→browser 顺序发现，包内按路径排序。模块以顶层 `TOOLSET = BaseToolSet(...)` 声明 `TypedTool[S]`，导入只创建无连接对象，不查询 Application 或注册。可选 custom_tools 和独立 component.mcp_tools 之后加入同一 Registry。读取、AST、导入、预热、冲突失败直接传播。

before_handle→handle→正式结果提交→after_handle 为统一顺序。handle 返回 `ToolHandlerResult[S]`，无状态固定 None，有状态使用明确模型；错误无 state。ToolOutput 使用有序正式 blocks、is_error 及 Read 专用 user_blocks，不使用正文暗字段。调用状态、History 引用、进化意图和取消事实不写共享工具实例。

accepts_following_calls 在审批/执行前决定批次前缀；after 不能回头改边界。`LoadToolset` 的动态说明、批量加载结果和 `ShowTool` 使用调用角色范围内的目录。同名 MCP 配置沿用相同的公开工具集和工具名，`LoadToolset` 只将调用角色对应的 `load_key` 写入会话，`ShowTool` 按公开名返回其实际加载状态。其他角色的 Agent 级 MCP 按未知名称处理，不写入加载意图；已加载也不会对其他角色公开。加载只改变会话加载集合，不扩大危险等级上限、角色约束、main_agent_only、check_fn 或 Sandbox 权限。完整执行器/发现规范见 [abstract](../abstract/DEV-README.md)。

## 工具地图

| 位置 | 工具/职责 |
|---|---|
| `tools/filesystem/` | Read、Write、Delete、PatchEdit、Copy、Move、SearchFiles、Grep、ReadForward、ReadSessionVariables、ListUploads，11 个独立声明模块 |
| `tools/code.py` / `frontend.py` | ValidateCode、EvolveCode、ValidateFrontend |
| `tools/shell.py` | StartShell、ReadShell、WriteShell、InterruptShell、StopShell |
| `tools/run_script.py` | RunScript：主 Agent 使用 shell 工具集保存、编辑或重跑 Python 脚本，dangerous |
| `tools/load_toolset.py` / `show_tool.py` | 渐进加载与按会话 `loaded_toolsets` 及角色约束查看定义 |
| `tools/skills.py` / `mods.py` | RecallSkill/CreateSkill、RecallMod；core 工具集 |
| `tools/ask_question.py` / `progress_tools.py` | Ask 多问题表单、进度更新与清空 |
| `tools/compress_history.py` / `compress_tool_chains.py` | 会话摘要压缩与独立工具链压缩 |
| `tools/session_meta.py` | GetSessionMeta：当前会话ID/标题/角色、审批模式、前端连接、上下文测量与上限、自动超限方式 |
| `tools/session_search.py` / `session_query.py` | ReadSession（指定会话区间读取）、ListSessions（会话列表） |
| `tools/interagent.py` | 同实例通信：SendSessionMessage、CreateSession、TerminateSession、GetSessionUsage、ListLLMProfiles、ReadSessionConversation |
| `tools/session_goals.py` | 七项主Agent专用 TODO/目标工具 |
| `tools/sandbox_spaces.py` / `refresh_identity.py` / `lsp.py` | 动态空间、会话身份刷新、LSP |
| `extools/` | Cron、动态端点、归档和 diff |
| `multiagenttools/` | 动态角色发现、启动/对话/审批/停止、Profile 构造 |
| `browser/` | 连接、启动、关闭、标签页、导航、查询、交互、截图、等待及 BrowserSystem |
| `automation/` | Windows 窗口、输入、截图等自动化及共享 Win32 绑定 |

filesystem 包入口为空，下划线共享模块不声明 TOOLSET。WebFetch 不属于内置工具目录；扩展说明不能宣告不存在的能力。文档/媒体专用处理通过技能扩展，不在 extools 重建历史工具集合。

## 文件操作与权限

文件工具只通过 Sandbox/绑定对象访问，不直接查询 FileSystem。Read/ReadForward 保留同次 `bind_read`，目录项仅提供元信息，正文独立授权；real 物理路径不能用作绕过权限的入口。搜索委托 SearchEngine，保留 ignore/hidden/full_scan/exhaustive、LF 行号、上下文、预算和溢出日志政策。

Write 区分覆盖、追加和目录创建；PatchEdit 使用 strict UTF-8、exact/regex/range 匹配及原换行。Delete 是永久删除，编辑器垃圾桶不是工具语义。Copy 要求源可读、目标可写；目录目的必须不存在。Move 要求源和目标可写，在创建目标父目录前拒绝只读源。返回实际目的路径，不猜请求 destination。

明确 `ws:` 文件接触经 ToolContext.agentspace_access 登记回复轮次锁：Read/单文件 Grep 锁精确文件，目录读/搜索不锁整树；Write/PatchEdit 锁目标，Copy/Move 锁两端，目录 Move/Delete 递归锁。`RunScript` 与 `StartShell` 的工作目录可登记递归锁，但该登记只用于加锁，不计入梦境记忆接触，也不覆盖后续后台阶段。登记失败 fail-closed，真实回复收尾才释放。外部进程、MCP、自定义工具不宣称事前预锁。

自动记忆审查处于 `reviewing_memory` 状态时，文件系统工具目录临时收窄为 Read、Write、PatchEdit、Delete；这些工具的每个目标必须是 `ws:dream-memory/` 下的普通 `.md` 文件，Delete 的每个目标同样受限，不能操作目录。该白名单下的创建、修改和删除跳过普通审批，但仍执行工具参数校验、Sandbox 权限、回复轮次锁和真实文件错误处理。审查结束后工具目录和审批策略恢复为该会话原有状态。

逻辑路径只用 `/`，禁止绝对路径、反斜杠、尾斜杠、空段和 `.`/`..`，不自动修复。标准 Sandbox 权限不是 OS ACL，不能借 Shell 绕过。普通 custom_mods 读取只返回原文，不渲染/递归/登记 mod 来源。

## Grep 单行字符限制

`max_line_chars` 默认 1000，允许 1–10000（含端点）。只有省略才使用默认值，显式 null、布尔、浮点、字符串及其他非整数或越界值报错，且先于路径绑定和工作空间文件接触登记。

按完整源行匹配；命中正文和每条前后文独立保留前 N 个 Unicode 码点，超限时追加 ` ... [truncated]`。LF/CRLF 行尾先移除，标记不占额度，孤立 CR、空格和 tab 计入。命中落在预览之外仍会返回文件和 1 基行号；可用 `Read` 的 `offset = line - 1`、`limit=1` 和更大的 `max_line_chars` 查看更多原文。预览不能当作原文回写。

成功结果始终回显 `max_line_chars`。每项 `text_truncated` 表示本项命中正文或任何已附前后文确实缩短；顶层 `truncated` 仅表示有命中未列入结果，不表示正文缩短。exhaustive 溢出日志仍列出全部命中，但只保存同样的正文预览；文件名、行号等日志前缀不受此限制。单行限制不保证响应总长度、token 数或扫描内存有界；`SearchFiles` 不变。

## Read 文本与元数据

`max_line_chars` 默认1000，只有省略才默认，显式值必须真正正整数；bool、浮点、null、字符串和非正数拒绝。路径解析前校验，目录/媒体分支忽略合法值。先 offset/limit 分页，再按 Unicode 码点截行：LF/CRLF 行尾不计入，空格/tab/孤立 CR 计入，可能截开字素簇。

超限保留 N 个码点及 ` ... [truncated]`，保持原行尾，无行号/折行/补换行。结果给 max_line_chars、truncated、原文件绝对0索引 truncated_lines；total_lines/remaining 按原文，remaining=0 仍可能截行。空文件/越界为空且不截断。提高有限上限重读可取长行，没有字符 offset 或无限制值。人工标记不能作为 PatchEdit 原文；单行限制不保证总输出、读取量或内存有界。

只有 Read 自动附带同级完整文件名加 `.meta`；命名空间根和显式 `.meta` 不再嵌套。目录列表隐藏后缀匹配的 meta 文件，保留同名后缀目录，count 是过滤后数量，其他列表/搜索不改变。

元数据解析以独立 `[key]` 行分段，键区分大小写、不 trim，值保留空白和原行尾；空文件为 {}，无值键为空字符串。重复键、非法整行标记、首键前非空内容抛 MetaFormatError，不部分返回，不执行键内容。成功目标可附 meta 字典，缺失省略，元数据读取/登记/解析错误为错误字符串且不覆盖目标结果。自动 meta 全量读取，不用正文分页/截行；显式读取 meta 则按文本规则。视觉源 redirect 由专属服务解释，普通 Read 不跟随目标。

## Read 媒体路由

图片/音频/视频共用完整六路实测能力与请求固定的 `force_read_media_as_user`，未知或非 bool 不能当不支持。策略在首次 await 前固定，开关不修改探针或能力缓存。

| 策略 | tool 支持 | user 支持 | 结果 |
|---|---|---|---|
| false | true | 任意 | ToolOutput.blocks 的正式媒体 |
| false | false | true | ToolOutput.user_blocks，批次末尾顶层 user follow-up |
| false | false | false | 对应引用单跳描述或明确错误 |
| true | 任意 | true | user_blocks |
| true | 任意 | false | 单跳描述或明确错误，不能回 tool |

显式活动引用优先，只有空引用才读全局回退；引用失败不换另一个模型。user follow-up 的 Role.USER/system 角色、受众和交付时点固定，不复制到工具卡片。仅新 Read 受开关影响，旧 History 和其他工具不变。

正式块保留逻辑路径与来源 tool_call_id，不采信客户端内部身份字段。每次新 Read 交付的原始媒体是默认自动的新实例；修改旧实例不禁止重读、不删除原媒体。固定转发或预算转发仍可能让引用模型收到原件，不是所有模型的隐私禁传。成功描述才缓存；网络/认证/超时/未知400/空描述不能伪成功。

## 指定 Profile 多媒体转发

ReadForward 属于 filesystem 工具集，为 safe、async/no_timeout 无状态工具，接受同批后续调用。输入为有序非空 paths、profile_name、prompt，保留重复项和字符串化/trim 规则，无独立文件数量上限。

首次 await 前在同一 Profile Store 锁内按名取根并捕获完整图；必须配置 llm_client_name，在途编辑/删除不改变快照。不用调用方活动或全局引用回退，不探针、不递归转发、不消费 Read 策略。

单文件图片20 MiB、音频25 MiB、视频50 MiB；最终内容块紧凑 JSON UTF-8 上限45 MiB，含标签、data URL、prompt、转义和数组分隔，等于上限允许。初检 Base64 仅是拒绝下界，读后复查非空/大小；预算不是最终 HTTP 体积或进程内存限制。

按顺序先登记全部明确文件，再读取；失败不撤销已登记轮次锁。每个路径形成 File 序号/逻辑路径/MIME 标签与媒体交替块，唯一末尾 prompt，一条 Role.USER、一次逻辑 chat，全部准备成功才发送，不拆批/部分发送。文件不是事务快照。

局部 LLMClientScope 和唯一 finally 负责退役，主失败/退役失败并组；退役不等于 SDK 已释放。发送前复查中断/准入，不额外重试，客户端原重试可能产生多次 HTTP。只返回正式结构化文字/error，不把原媒体写调用方 History 或 user follow-up。已知文件/Profile/模型拒绝按专属边界转换，未知、取消、停止、生命周期及异常组传播，纯空白响应失败，日志不含载荷/prompt/密钥。

## 压缩与 History 更新

工具选择提示词将用户意图明确映射：压缩会话/会话历史使用 CompressHistory；压缩工具链/会话中的工具链使用 CompressToolChains，不要求用户额外强调“仅”。两者不得互相替代，也不因用户只请求其中一种而连续调用两者；单纯要求输出摘要不代表修改 History。该规则、压缩时机与前端确认要求同步于两个工具 schema、core 工具集说明和 base/tools 提示模板。

主动压缩时机与确认由提示词教导，不改变自动预算判定或压缩后处理：先用 GetSessionMeta 读取实际剩余容量、当前生效上限与最近测量，按下一步预计工作量（计划读取、工具输出、长回复）判断，不用固定已用百分比。小窗口在低占比时不应急于压缩，大窗口在单次大读取或长工具链面前也不能拖到接近上限；prompt_tokens 仅为最近一次已完成请求的测量，之后追加的材料未计入，null 表示未测；自动超限处理（rotate/compress）只是兜底。两种压缩工具仍为 critical：YOLO 免审批，手动与脱手模式需用户经已连接前端确认；提示要求在非 YOLO 模式主动调用前检查 GetSessionMeta，仅 frontend_connected=true 时发起，否则先请用户在前端确认。前端断开时既有审批入口立即拒绝而非保留挂起确认，连通性仅表示前端 WebSocket 连接，不证明用户正在观看。

两种压缩工具均 core/critical/no_timeout，由会话 `loaded_toolsets` 与通用可见性规则（含显式危险等级上限）约束；临时Agent上限为safe时不包含它们。handle 仅准备调用材料，after 在自己的结果提交后重新扫描完整工具链。共享 `_history_compression.py` 准备非持久化 ToolChainReplacement，阈值4000字符，摘要 Profile 未设置则回退目标会话配置。

CompressHistory 保留轮次、排除当前调用整链，预生成链摘要后构造唯一会话 user 摘要，并收集一次消息钩子；CompressToolChains 不截断轮次、不插会话摘要，可压缩自身已经完整的链，未完成和纯占位链跳过，不收集摘要钩子。

全部摘要成功且中断检查通过后，逆序 replace_range，必要时截断并插会话摘要，再立即刷盘本次 History 并 reset_context_tokens。准备失败不提交，立即刷盘失败不承诺回滚已变内存。结果回填 ToolOutput 的压缩数、净移除数、剩余数；零链也是明确零计数。刷盘成功后 mark_history_updated，后处理完成必要结果回填再通知完整重载，成功提示在通知后；取消不伪成功但已刷盘事实仍尝试通知。

discarded_tool_call_ids 只用于内部移除事实与 suppress 校验，不让前端自行重构。只有 CompressToolChains 自身结果随链被移除才 suppress，不更新已离开 History 的消息；CompressHistory 当前调用保留。链内正文/媒体也被摘要替代，字符阈值不保证 token 必然减少。

## 会话、目标与模式

ListSessions 属于 core 工具集、safe，在 Runtime 所属循环同步捕获；可见性由会话 `loaded_toolsets` 与通用角色/运行期规则决定。status 省略/null为全部，active/archived 区分归档，loaded_only 严格 bool，offset/limit 严格整数（0起，默认20/最多100）；不夹取/忽略未知字段。按原 last_activity_at 降序、ID升序，0不改用创建时间而展示 null，置顶不影响。只返概况，不读 History/创建 Loop，跨页非快照；正文用 ReadSession。内置工具不提供跨会话正文搜索。

GetSessionMeta 为 core/safe、无参数只读查询（async handle 在运行时事件循环执行，以便读取本 Loop 自动超限设置）。返回当前会话 ID、会话索引标题、执行角色名、会话审批模式、frontend_connected（IFrontendSink 当前会话 WebSocket 是否已注册）、context_usage（当前角色最近有效 prompt_tokens，可为 null；当前请求固定 Profile 的生效 max_context_tokens，配置 0 使用默认 Profile 上限，无 Profile 为 null；remaining_tokens 二者皆有效时相减；model）及 context_limit_mode（rotate/compress，固定内置会话固定 compress）。prompt_tokens 是最近一次已完成请求测量，不实时计入之后提交的工具结果，读取用量快照可触发首次加载；不读/改 History、不改变审批或连接。会话未在索引中返回明确错误。

内置 ReadSession 为 core/safe，按会话 `loaded_toolsets` 与通用角色、危险等级及运行期规则提供给参与 Agent（含符合资格的普通和临时子会话）。它读取索引中的单个主会话完整用户/助手对话投影（用户后缀保留），不按调用者角色过滤；与自动记忆审查的共享素材边界独立。在 Runtime 所属循环无 await 选择来源并完成投影：已加载 Loop 的当前内存 History 为权威，空历史也不退回磁盘；未加载的索引会话经 SessionStore 读取磁盘版本，未配对工具调用清理仅作用于本次独立对象。不创建 Loop、不强制刷盘。索引缺失、删除中、已加载 Loop 的 ID 不匹配及冷读历史缺失均明确拒绝，损坏不伪空，生命周期失败传播。冷读取同步加载完整 History，分页不限制磁盘读取量。

ReadSession 要求显式提供 0 起的 `start_index`（包含）和 `end_index`（不包含）。请求跨度超过 100 时自动缩短至 100 个消息位置，并在成功结果中附 `_note`；会话末尾之后的位置不返回条目。先按用户/助手消息序号选区间，再省略最终投影 `content` 为空字符串的条目，不返回工具调用或工具结果。响应的消息 `index` 与 `total_conversation_messages` 仍按省略前的序列计算。响应的 `end_index` 是应用跨度上限后的右边界，不随会话实际长度变动；若小于 `total_conversation_messages`，可将其用作下一次的 `start_index`。互联MCP的同名工具使用独立参数和序号口径。

## 同实例通信

`tools/interagent.py` 声明独立 `interagent` 工具集，默认不加载；同实例通信不依赖 self MCP、HTTP 或动态端点。core 的 ListSessions 和原 ReadSession 保持原接口。`ReadSessionConversation(session_id, index=0, length=10)` 复用互联MCP ReadSession 的正式展开投影及分页（最多100条，next_index），含嵌入用户消息和已保存系统状态；仅返回正文，不附加上下文扩展（含 mod）。空字符串或纯空白正文（含纯工具调用的 assistant）在计数、编排 index 与分页之前排除，媒体占位和非空正文保留，history_index/embedded_message_index 仍指原始位置。升级后从 index=0 重新分页，原 ReadSession 序号不能混用。`GetSessionUsage(session_id)` 和 `ListLLMProfiles()` 复用 `gateway.session_queries`，用量含最近测量与当前配置两个口径，仅返回 Profile 名称。完整对话与用量可按需加载已有归档或活动主会话，三种查询为 safe。

`SendSessionMessage(session_id, message)` 为 dangerous、仅主 Agent 可用；非空白文本、另一未归档主会话，按需恢复目标，取当前主身份并定向入队，正文前缀 `[interagent]` 加 Source JSON（sender_character_name、sender_session_id、transport=local），发送角色名修饰为 `角色名@local:会话ID`。来源由实际 ToolContext 注入，不允许调用者指定；响应 session_id/agent_name/queued=true 仅表示入队，不等待对方回复、不自动重发。内部与动态端点共用 `publish_directed_input` 与定向消费判定，目标接收方 Agent 可能在工具期间、级联前或空闲时接收；目标角色失效不改投。仅接收方 Agent 可见并响应，实际执行依目标审批模式；固定内置会话可以接收，但其工具集锁定仍限制主动回复工具。

`CreateSession(llm_profile_name?, sources=[])`、`TerminateSession(session_id)` 为 critical、仅主 Agent 可用、no_timeout，经工具 Registry 管理真实任务，复用 `gateway.session_lifecycle`，不再走 MCP TaskOwner 或网络。创建直接初始化 YOLO，默认全局最近配置，归档继承及失败边界同 MCP，返回 session_id/llm_profile_name/approval_mode/parents，不建立动态端点或发送首条消息。终结拒绝当前调用会话（防止停止自身工具执行任务）及固定内置会话，其他终结/并发拒绝、部分提交与查询确认策略同 MCP。三个变更入口执行前复核当前主 Agent、Loop 归属及取消事实。已入队/已创建或归档副作用不因调用取消或结果传输失败回滚。非 YOLO 下 critical 仍须用户确认。查询和变更使用正式参数模型，过滤框架内部字段与 reason 后验证；明确业务错误返回结构化错误，未知及生命周期错误传播。

七项目标工具的权限、guard、after 提交和审批模式转换见 [session_goals](../system/session_goals/DEV-README.md)。ReadSessionVariables 属于 filesystem 工具集、safe，用 resource_session_id 读完整池及 meta/issues，逐明确文件登记接触，不锁整树，不提供原子增减或聊天回滚。

主会话始终加载全体可用 Agent，路由标签决定可见与响应。`RefreshIdentity` 的 after 只登记下一请求重读，当前请求/重试/批次身份固定。`LoadToolset` 按统一写入路径更新会话级 `loaded_toolsets`（`loaded_toolsets_locked` 会话拒绝）。详见 [entry](../entry/DEV-README.md)。

RunSubAgent 配置来自角色完整 Profile，不接受 temperature 覆盖；RunTaskAgent 在工具执行时捕获父主会话最新已提交配置。角色发现、审批和多轮交流见 [subagent](../subagent/DEV-README.md)。RecallMod 的显式请求可重读当前全文；递归关联中已向同一角色交付的正文跳过，但仍遍历其传递依赖。结果使用有序结构化数据，正文与 `History.mod_load` 登记随成功结果一同提交；不自动加载工具或扩权。

## Shell、动态空间与时间

Shell 跨命令/回复复用。PowerShell 和 pwsh 以 `-NoProfile` 启动，按命令序号报告开始、结束及再次就绪；`command_state=idle` 才可提交，quiet 只是输出等待结束。WriteShell 默认 `input_mode=command`，交互回答须显式用 `stdin`，仅限运行中的普通命令。cmd 保留原始输入，状态为 unsupported。`running/exit_code` 属于 Shell 进程；`command_success` 属于命令，`command_exit_code` 只报告可确认的脚本进程退出码。状态 unknown 时重建 Shell；StopShell 的 stopped 只表示确认释放。

RunScript 支持 `code` 自动保存在 `ws:.temp/scripts/python/`、`path+code` 指定路径、`path` 重跑、`path+edits` 顺序修改后运行。临时脚本保留至显式删除。`filesystem/_patch.py` 共享 PatchEdit 的 exact/regex/range；1–32 项编辑先在内存完成，任一失败报 0 基索引，不落盘。入口限可读写的 UTF-8 .py 文件，每版至多 64 KiB。参数至多 64 个、共 2048 字节。

独立执行用实例解释器，cwd 默认 `ws:`，timeout_ms 默认 300000。指定 `shell_id` 时仅支持空闲 PowerShell/pwsh，继承目录和当前 PATH 的 Python，不接受 cwd 和 timeout_ms。等待预算 wait_ms 默认 5000，0 立即交接，null 等待终态；submitted 只表示接管，后台结果按 execution_id 投递。saved 为真时即使执行失败也不撤销文件修改。

动态空间 sandbox 工具集 fast-only、按需加载，Add/Remove 为 critical，仅主角色管理。Add 同名同配置幂等、不同配置拒绝，Remove 缺名幂等；用户通过动态沙盒空间 Tab 的 REST 管理。非主角色不提供管理工具，随意聊聊固定工具集不包含 sandbox，可使用已有空间。

ListSessions、Shell、端点及 Cron 的日期只在工具副本格式化，本地秒级附 UTC 偏移；调用元信息绝对时刻含毫秒，耗时仍数值。服务/REST 时间不改，副作用后格式化失败不承诺回滚。

## 浏览器、LSP 与 Windows 自动化

BrowserSystem 经 IBrowserSystem 唯一持有 CDP/Playwright 和自有无头进程；按需启动，用户浏览器只断连。连接与关闭有真实 task/原生进程所有者，纯连接释放交登记器，自有进程实际等待，观察超时不误报完成。LSP 经 ILSPManager 按需启动，工具不创建另一个 manager/loop；文件成功后可选诊断只对明确停止跳过。

automation/_win32.py 使用独立 WinDLL 包装和标准 wintypes.RECT，枚举共用 BOOL/HWND/LPARAM 回调签名，消费者不改签名。RECT/结果/回调异常为调用局部，原生失败立即取 last-error，回调异常返回 Python 后原样抛出，不返部分列表。EnumChildWindows 无子窗口可为空；截图保留原 GDI/DPI/回退算法，不保证任意窗口竞争成功。截图工具保存文件返回路径，不新增内联媒体。

## 成功文件目标记录

FileChangeRecorder 在调用开始固定资源主会话、实际会话和角色，取唯一 file_changes Store。六种写工具（含 RunScript 对脚本及新建父目录的直接写入，不含脚本运行副作用）的每个显式目标成功后立即保存元数据，必要保存在普通工具错误转换之外，失败为 LifecycleFailure；不是 after 才统计。Write/PatchEdit 先记成功再可选诊断，Copy 记实际目的，Move 一次 revision 更新两端，Delete 逐目标。

必要保存前采样调用取消与轮次中断，已保存成功不回滚，取消后的迟到目标不提交。成功同内容覆盖/已有目录创建/删除不存在文件仍可计次数。目标成功后逐条记录本次新建父目录，既有父目录不重复；目录内部不展开，Shell/脚本/自定义工具不属于此来源。created/deleted/重建 modified 的可见投影见 system 文档。

## 部署与开发边界

工具新目录与消费者须配套，合并复制不会清除旧模块。旧 component 五工具包、旧单文件 filesystem 入口、旧独立 ReadForward、WebFetch 文件残留可引起发现/导入冲突，应由用户定向处理；正式对应表见 [FileSystem](../system/filesystem/DEV-README.md)。不保留别名，旧加载记录不自动改写。

`tools/session_search.py` 保留原路径，现只声明 ReadSession。覆盖部署时与 `entity/constant/session_search.py`、`entity/constant/__init__.py` 一并同步并重启，以替换现有运行副本的工具声明。

工具中的验证/进化能力是项目 Agent 的功能，不授权开发助手AI运行校验或应用。新增工具同步 schema、权限、声明、结果、后处理与文档，不在 origin仓库放测试代码。
