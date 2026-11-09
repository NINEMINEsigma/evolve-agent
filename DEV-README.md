# Evolve Agent — 开发者文档

## Application装配清单迁入util（2026-11-09）

原`system/application.py::_build_system_manifest`迁至`util/system_manifest.py::build_system_manifest`，Application.start在原位置调用，不保留旧私有入口。22个接口槽位、构造顺序与参数保持，依赖图校验、注册、唤醒和关闭仍由Application及framework负责。具体实现只在函数调用时延迟导入；函数仅返回本次新实例，不注册或缓存服务。此模块是util中明确的装配入口例外，不放宽其他辅助模块的具体业务依赖约束，详见[util文档](origin_agent/util/DEV-README.md)。

须配套部署Application与新模块并完整重启；已有fast仓库普通重启不自动同步origin，保护本地进化内容，force_init不是无损部署。无前端或持久化格式变化。仅源码/文档与只读差异审阅，未运行实际导入、测试、校验、构建或应用；下文旧函数归属说明由本节覆盖。

## 输入目标恢复的握手名单补齐（2026-11-09）

普通/随意聊聊握手和轮次同步明确发送agents=[]，Multi仍发送实际参与名单，主Agent名字独立沿既有身份消息传递。握手在身份发送await后重新查询当前Loop并同步序列化History载荷，避免等待期间模式切换被旧名单覆盖；当前Loop缺失不伪造普通模式。前端继续只接受明确名单，不以字段缺失猜模式。

本补充与下节目标恢复、投递回执及前端必须成组部署，完整重启并由用户自行构建运行时前端；保护本地进化内容，普通重启不自动同步origin，force_init不是无损部署。无新增依赖、System或持久化版本，未运行测试、导入、校验、构建或应用；人工场景V38—V48及P4/P5替代关系见任务2026-11-09_4。

## 输入目标失效恢复与明确投递反馈（2026-11-09）

输入栏统一按子会话真实可交互状态维护目标：保留仍有效选择，全部失效恢复主Agent并提示。没有可交互子会话且目标仅为主会话时隐藏会话目标按钮行，自动恢复主会话后同样隐藏；有可交互子会话或仍有异常/未恢复目标时保留切换入口。退出多Agent后清理后续输入角色定向，角色三态按钮独立。新连接的旧running缓存不作为发送证据。若发送瞬间才发现变化，本次保留草稿/附件并要求用户看到新目标后再次发送，不自动转发已写给其他Agent的内容。

后端在主登记前检查全部子目标，并在Inbox注入前复检；严格user_message_delivery按消息ID报告完整接受/拒绝结果。前端唯一pending记录以目标接收和主消费两个独立事实处理乱序、部分失败及断线未知，失败材料有界保留；仅子发送不再制造主活动。多Agent无初始响应者也有正式状态提示，Parent消费和自动接续不变。

无新System、第三方依赖、History版本或easysave key；需成组部署后端/前端并重启，由用户自行构建既有运行时前端。保护进化内容，普通重启不自动同步origin，force_init不是无损部署。未运行测试、导入、校验、构建或应用，人工验收及修订以任务2026-11-09_4为准。详细契约见frontend/gateway/subagent/entry/interface文档。

## WebFetch工具移除（2026-11-09）

内置WebFetch及其独立TOOLSET模块已删除，同时清理专用常量及再导出、extools目录说明、前端审批标签和预置技能引用；其他工具和发现流程保持。旧History与加载记录不改写，无持久化版本或类关系变化。

部署时须由用户保护进化内容后，定向删除所有可能运行、提升或承担修复的fast/slow/fallback仓库中的旧`buildin_tools/extools/web_fetch.py`并完整重启；普通重启不自动同步origin，run.py合并复制及fast仓库的force_init不清除该残留文件。前端标签由用户在既有运行时前端目录构建刷新，预置技能变更须定向合并至已有skills。详细边界见[内置工具开发文档](origin_agent/buildin_tools/DEV-README.md)。开发助手AI未操作运行时副本，未运行导入、测试、校验、构建或应用。

## 子会话底部started气泡修复（2026-11-09）

普通子Agent和临时Agent启动改为只通过现有`subagent_update`更新running状态，不再把started通知写入聊天反馈。此前该通知不属于子History，前端快照合并却将其作为wsOnly永久保留在末尾；唯一`useSubagentManager`现在在实时接收、快照首次接入及后续合并中定向清理精确`role=status/content=started`的旧通知，其他消息、状态与错误保持。

无新增协议字段、依赖、System、History/easysave版本或持久化迁移。用户须保护本地进化内容，配套部署编排器及前端hook、重启后端，并在既有运行时前端目录自行构建刷新；普通重启不自动同步origin，force_init不是无损部署。开发助手AI仅完成源码/文档与只读审阅，未运行测试、导入、校验、构建或应用，人工验收见任务2026-11-09_2的V01—V12及P1-A1。详细边界见subagent和frontend开发文档。

## 钩子系统提示词与时间采集语义（2026-11-09）

custom_hooks合法消息钩子新增可选同步`hook_system_prompt(session_id="", workspace="", **kwargs)`，在每次系统提示词组装时返回关于该hook的常态解释。普通主会话、随意聊聊、多Agent全部参与者及普通子Agent均接入；临时Agent继续无system。消息回调与说明回调独立，说明收集不调用tag/message/fixator，不更新计时或首次标记，不写入History。无此函数的旧hook保持兼容，单独只有说明函数的文件不成为合法消息hook。

加载结果以纯字段`MessageHookDefinition`按Loop实例缓存，文本不跨组装缓存；无新增注册器、System或Application服务镜像。None/空白说明略过，非空str按文件顺序独立注入；不可调用/异步声明沿原ERROR加载边界跳过模块，非法返回及说明执行异常真实失败。旧消息收集的WARNING日志跳过策略保持。参数仍支持既有关键字与两参数回退，内部TypeError不重试。新函数必须无副作用，因只读上下文入口也可能组装，且不表示SDK每次重试重新执行。详细协议见[custom_hooks文档](custom_hooks/README.md)与[entry文档](origin_agent/entry/DEV-README.md)。

time hook的间隔文案改为同一会话“上次记录的hook调用至本次调用”，并常驻说明：动态端点、Cron等自动投递、恢复和工具续轮不刷新消息扩展；前端独立顶层输入、显式重新生成和新建压缩/旋转/继承user摘要会收集。固定日期与动态间隔都是采集快照，不能凭大间隔推断用户离开或对话中断；缺失缓存不等于首次发言，启动标记按hook文件跨会话登记。原时间计算、JSON字段、路径及状态写入策略保持，旧History不重写，旧误导文案按相同采集语义解释。

本次不改前端协议、History/easysave key或缓存格式，无数据迁移/旧文件删除要求。用户须保护进化内容与备份，停机成组部署两个entity文件、entry辅助/Base/Parent/Multi、普通子Loop及宿主time_hook后完整重启所有可能运行/提升/修复的版本；普通重启既有fast仓库不自动同步origin，force_init不是无损部署。无需因本次单独构建前端；回滚成组恢复文件即可。开发助手AI不操作workspace，仅源码/文档实施及只读审阅，未运行校验、测试、实际导入、构建或应用；用户人工验收见任务2026-11-09_3的V01—V18及R1。

## 业务模块接口导入整理（2026-11-09）

Application、工具发现器、Gateway、子Agent编排器及主会话Loop相关的9个业务文件，运行期使用的interface类统一通过职责子模块在模块顶层显式导入，函数内重复和未使用导入已移除。Application的具体System实现仍只在_build_system_manifest内延迟导入；架构查询、API组件发现/装配及其他业务操作仍在原调用位置执行，System槽位、依赖声明和生命周期流程保持不变。

仅用于类型注解的TYPE_CHECKING导入保持；util/history_storage.py及util/local_fonts.py在运行期I/O入口内延迟导入Application/IFileSystem的前置辅助模块边界保持。导入任何interface子模块仍会执行interface/__init__.py的集中再导出，本次未改变包入口或接口定义。仅完成源码/文档整理与只读差异审阅，未运行实际导入、校验、测试、构建或应用。

## 工具时间格式与模型元信息（2026-11-06，适配类型化结果）

ListSessions.last_activity_at、StartShell／StopShell的Shell起始／活动时间及ListDynamicEndpoints.created_at只在工具适配层的输出副本转换为运行机器本地日期时间与UTC偏移，精确到秒，并在包装为ToolOutput之前完成。ListSessions内部0仍按0排序、不回退创建时间，对外显示null；其他必需时间的0为合法纪元。上述共享模型、服务、会话索引和REST继续保持数值Unix秒，前端导航栏排序、会话簇及资源日期计算不改，不能把工具文本反向送入这些机器通道。

Cron工具亦统一展示：ScheduleCron／ListCronJobs／RescheduleCronJob／WaitCron的next_run及列表last_run经带时区ISO转换为本地秒级输出副本，再包装为ToolOutput，message引用同一值，null保留。CronRouter、CronTaskInfo及REST继续交付原ISO精度供前端倒计时／资源Tab／Tab预览解析，调度／存储／提醒正文不改。ISO输入无时区或非法时真实失败，转换用UTC timedelta整日／整秒避免微秒转浮点进位，不猜时区、不回退原ISO。格式化若发生在任务创建之后失败，不承诺回滚或自动重试。

公共ToolResultMessage.get_content覆盖所有经框架交付的工具元信息，从独立call_meta构造实际对话模型请求读取的局部副本：application_time显示带三位毫秒与偏移的时间，不再重复附带绝对application_time_ms；数值审批／调用耗时及相对偏移保留。权威call_meta、prepare／after保留的元信息及前端独立tool_call_meta仍保存原数值字段；两执行层只采集一次绝对毫秒再派生文本，主会话审批前／子Agent执行前的原计时口径不变。有序正式正文、媒体、ModTextBlock与embedded_messages保持，不从正文dict、JSON或媒体尾部TextBlock提取框架元信息。

两个前置辅助模块仅依赖标准库及彼此，无新System、业务缓存或第三方依赖。时区按原瞬间转换，不缓存当前偏移；数学下界防止负小数／精度舍入进位，非法输入和平台范围错误真实失败。旧History v1/v2由版本化加载器先在内存迁移为v3，再通过正式call_meta生成模型副本；既有业务正文时间不回填，未知缺源时间不猜测，不恢复旧运行期结果协议。时间展示本身不再新增持久化版本，当前History v3与HTTP／WS正式结果契约以下节为准。辅助摘要沿message_to_plain_text读取正式正文及嵌入消息，默认不包含调用元信息；工具链大小估算显式计入原始call_meta及媒体载荷长度，不经get_content，保持类型化结果改造后的计量策略。时间投影不改变该元信息计量，工具业务正文的日期文本仍按实际长度计入，阈值／配对算法未改。

用户保护进化内容、备份后，完整时间改动须配套部署util/time_format.py、util/tool_result_metadata.py、四个工具模块（含Cron）、entity/messages.py、entry/tool_executor.py、subagent/loop.py及元信息模型说明，并与下文类型化结果／History v3的后端、扩展及前端成组交付；合并版本不能仅同步Cron或时间模块。完整重启所有可能运行／提升／修复的版本，已有fast普通重启不自动同步origin，force_init不是无损部署。时间格式本身无需单独构建前端，合并版本仍须按下节完整部署及构建前端；开发助手AI不操作工作空间或代跑验证。仅源码／文档实施与只读审阅，未运行实际导入、测试、校验、构建或应用。原部分场景已有用户转述Agent通过记录，不证明全部调度路径正确；新增V43—V56待用户人工验收，原V20的Cron工具ISO排除口径已被替代，详见任务2026-11-06_3。

## 进入/退出多Agent后的自动接续（2026-11-09）

EnterMultiAgent与ExitMultiAgent在工具结果提交后请求模式切换接续，并声明不接受同批后续调用。旧Loop仍结束当前工具循环/级联；其工具结果、延迟媒体、用量及资源完整收尾后，SessionManager交接输入和最终用量，再释放目标队列。新队列优先从已提交History接续一次，不追加用户消息、不重放工具。进入时只由准备新身份后的主Agent开始，后续沿原响应路由级联；手动resume的全体初始响应保持。

接续由现有consumer及回复task持有，非持久化state在来源/目标队列间共享，携带目标活动ID。中断取消待接续但保留真实输入；取消、失败和关闭均有明确结算路径，真实任务未结束时不宣布完成。旧Multi退出后不再执行超限旋转；接续前的Read强制user媒体按原顺序严格保存。新Loop继承轮次回调，重连握手重新绑定；History同步processing以当前注册Loop为准。

不新增System、依赖、前端协议或存储key，History v3与Profile版本保持。用户需保护进化内容、成组部署变更后端并完整重启；普通重启不自动同步origin，force_init不是无损部署，无需因本次单独构建前端。仅源码实施与只读审阅，未运行测试、校验、导入、构建或应用；人工验收见任务2026-11-09_1的V01—V32。

## SOUL同级元数据与会话身份（2026-11-09）

主Agent的正文、角色名与头像统一跟随已提交模型配置的SOUL文件，完整文件名追加.meta作为同级元数据。system/soul.py共用路径选择和可选配置读取；普通、随意聊聊及多Agent主参与者各自持有身份快照，Runtime的进程级主角色名接口退役。本节覆盖下文固定SOUL.md.meta与全局名称的旧描述。

身份在输入定向及逻辑请求准备边界应用，已经开始的请求、重试和整批工具保持同一角色。RefreshIdentity在结果提交后登记下一请求重读；新来源自动切换，同源改名仍需该工具。不同名称是不同角色，不改写History、不建立别名或转交旧角色资源；相同名称沿原可见性规则。多Agent先严格保存名单候选再发布身份，冲突明确拒绝。

Multi的process_message、run_pending_round和resume保存入口准备的完整主请求快照，沿本次级联局部传给首次主槽位执行，并由其首个逻辑请求消费一次。输入回显等待或非主参与者先执行期间的配置变更不改变该首请求；后续逻辑请求重新准备最新配置。未执行主槽位的级联不留下快照缓存。

IMainSessionLoop通过只读identity_refresh_pending公开待刷新标记；SessionManager.replace_loop在发布新Loop及队列交接前，与当前Profile同步交接刷新意图。旧Loop为真时调用新Loop的request_identity_refresh，旧值为假不清除新Loop已有意图；模式切换只交接标记，下一请求再按最新已提交配置读取，不携带旧预览或覆盖新owner/revision。

头像GET增加必需session_id，使用现有已加载Loop的身份；唯一WS发布owner/revision与来源。前端按会话与请求代际拒绝迟到结果，监听实际meta及ws头像路径，不新增连接或轮询。全部新快照/调用态不持久化，History v3、Profile v2.1及索引字段不变。详细约定见system、entry、gateway和frontend文档。

本批须配套部署后端、前端、模板及mod并完整重启，由用户在既有运行时前端目录构建刷新；保护本地进化修改，普通重启不自动同步origin，force_init不是无损部署。用户SOUL/meta不自动移动或复制；旧固着mod需要时显式RecallMod重读。仅源码/文档实施和只读审阅，未运行校验、测试、导入、构建或应用，人工验收见任务2026-11-08_5的V01—V43。普通消息显式旧角色目标缺少不可用提示的问题RV3暂缓，相关V19范围按R3记录执行。

## Agentspace编辑器图片与音视频预览（2026-11-08）

独立Agentspace编辑器在原文件树/标签栏中按已登记扩展名打开只读图片、音频和视频，文本继续Monaco编辑、版本化保存与冲突比较。图片复用现有灯箱缩放，音视频使用浏览器原生控件，不自动播放；切换/关闭/刷新后停止旧播放。只有活跃媒体获取有界HEAD及原始文件URL，不将二进制送入文本read接口、不转码或调用模型。文件服务、Sandbox及唯一SSE均复用现有实现。

媒体标签不携带文本草稿、版本或冲突。文件变化/重连只失效预览，顶栏刷新在同步降级时仍可用；同类改名重载，跨类别干净标签关闭后重开，脏文本保留。路径转换统一失效旧/新路径和后代请求，文本快照与错误核对当前路径，按operation_id防止同次移动重复处理后来重建的旧路径。独立预览新增明确来源适配，只覆盖已有虚拟SVG，音视频解码/进度须正式部署实机验收。

无后端端点、依赖、System、History或easysave版本变化。用户须保护本地进化修改，配套部署前端后在既有运行时前端目录自行构建刷新；普通重启不自动同步origin，force_init不是无损部署。回滚配套恢复前端和预览适配再构建，无数据迁移。开发助手AI未运行校验、测试、构建或应用，用户验收仍待执行；完整契约见[前端开发文档](origin_agent/frontend/DEV-README.md)，人工场景见任务2026-11-08_4的V01—V34。

## LSP首次启动与替换修复（2026-11-08）

`LSPManager.start` 移除无来源的 `_closing_handle` 读取，修复首次启动被“已有进程”条件跳过的问题，并把预检查、旧实例释放、新进程创建/初始化、失败收尾及成功返回恢复到同一操作锁内。启动、替换和最终清理共用 `_operation_lock`；状态锁不覆盖响应等待或thread.join。输入拒绝、释放False的cleanup_pending结果、异常聚合、准入复核和成功结果字段均保留既有边界，不新增字段、依赖、System或持久化版本。详细契约见[system开发文档](origin_agent/system/DEV-README.md#lsp首次启动与替换控制流修复2026-11-08)。

仅完成源码/文档实施与只读审阅，未运行测试、导入、校验、构建或应用；用户验收见任务2026-11-08_3的V01—V10及V06a。用户须保护本地进化修改、停机并配套部署到所有可能运行、提升或执行修复的fast/slow/fallback仓库，完整重启Python进程；已有fast普通重启不自动同步origin，force_init不是无损部署。此次无需前端构建、数据迁移或旧文件删除；回滚须恢复该源码及配套文档并完整重启。开发助手AI不操作运行时副本。

## FileSystem审查修订（2026-11-08，P5实施）

R1发现的失败启动查询窗口与模型临时后缀偏差已按P5实施修正，源码结果仍待用户确认与重新REVIEW，未运行验收。Application在注册/唤醒失败后进入STOPPING，依次完成失败awake准备、真实工具工作屏障及全部System关闭准备，随后才进入FAILED并执行原Logger根级联与最终资源清理。准备期间Application.current仍可取得架构；业务准入由Runtime原关闭门禁拒绝。准备失败或取消沿原hold/硬截止处理，不在finally提前写入终态；普通关闭保持原路径。

普通原子文本默认后缀仍为FILESYSTEM_ATOMIC_TMP_SUFFIX（.tmp）；模型外层唯一候选恢复为FILESYSTEM_INTERNAL_ATOMIC_TMP_SUFFIX（.agentspace.tmp）。后者是保留历史值的物理内部标记，原AGENTSPACE_ATOMIC_TMP_SUFFIX通过窄模块引用同一常量；常量依赖单向，FileSystem不依赖Agentspace或Runtime。Watcher继续按内部标记过滤，不扩大到普通.tmp/.bak/.es。正式模型/key不变，配套部署及待验收场景见[FileSystem文档](origin_agent/system/filesystem/DEV-README.md)。

## FileSystem物理层与filesystem工具集（2026-11-08，实施完成）

Application 新增 IFileSystem/FileSystem 槽位，当前清单为22个System。FileSystem只依赖Logger，Runtime新增FileSystem依赖；同步物理路径、元信息、流、普通/原子读写和easysave实现在`system/filesystem/`按职责拆分。Runtime的身份meta、全局工具循环配置与LLMProfileStore已委托该服务，业务锁、版本key、候选内存提交和各自临时文件策略保持。

所有计划内运行期消费者已接入：System显式声明IFileSystem依赖并通过自身get_system获取；Store、Watcher、发现器、MCP/OAuth及独立I/O函数保持原业务参数，在实际入口或私有只读属性中查询Application架构，不传递或缓存FS实例。SessionStore/History、Profile/目标/审批、Agentspace/导出/变量、搜索/加载器、Cron/动态端点、网关、Loop/子Agent及工具的业务锁、版本、预算、恢复和发布策略仍由原所有者负责。

物理层保持普通覆盖、追加、独占创建、原子替换及类型保留easysave的区别，不把它们统一改成另一种提交方式。模型直接保存BaseModel，FileSystem接收调用方EasySaveConfig，不导入业务typeref；返回的流/fd/扫描上下文仍由调用者关闭。MCP的open_text(buffering=1)保留原行缓冲；关闭准备在依赖解绑前等待真实工作，FileSystem不持有后台资源。旧util/atomic_io.py与util/easysave_io.py已删除。

编号实施清单1—83的源码、文档、调用分类及交付记录已完成；仅经源码、限定rg和git diff审阅，未运行测试、导入、校验、构建、应用或用户验收。整批部署、七个旧入口的定向清理和人工验收场景统一见[FileSystem交付文档](origin_agent/system/filesystem/DEV-README.md#整批部署与回滚)。

范围仍按已确认FS-D4/FS-D6：统一origin仓库运行期及因旧入口退役必须适配的宿主调用方，保留启动前、离线和第三方内部I/O。四个不依赖退役入口的宿主钩子time_hook.py、session_meta_hook.py、recent_uploads_hook.py、client_info_hook.py仍有各自直接I/O，明确保留为本批范围外例外，未将所有宿主扩展纳入重构。离线pre-skills/office/docx/scripts/comment.py继续使用util.pathutils，消息模型默认离线reader继续可独立使用；具体分类和关闭审阅见任务E15。

FileSystem不解释逻辑命名空间；Sandbox将实际文件操作、动态空间存储及子进程工作目录探测委托它，保留权限和逻辑结果。bind_read将已授权目标与命名空间根绑定在同次解析结果上，目录项仅提供元信息，内容读取仍独立授权。filesystem工具集位于`buildin_tools/tools/filesystem/`的11个独立模块，Read/ReadForward沿绑定目标访问，工具不查询IFileSystem；包入口为空，沿原递归发现/merge注册。原四个工具入口已删除，ReadForward的既有参数、完整Profile快照、媒体预算和客户端收尾保持。运行期路径、模板和包管理器入口内部查询架构，启动前/离线util保留；消息模型通过可选template_reader业务回调保持独立，两份宿主客户端显式接入运行期reader。通用参数位于`entity/constant/filesystem.py`并显式再导出，原值100行、5次尝试、0.005秒初始退避和.tmp后缀不变。

## ReadForward正式归入filesystem（2026-11-07，当前约定）

指定Profile多媒体转发现由`buildin_tools/tools/filesystem/read_forward.py`独立声明，按既有merge=True流程加入filesystem；名称仍为ReadForward，safe/EVERY、异步、no_timeout、接受同批后续调用，工具集仍按需加载。宿主原自定义入口删除，不保留read_forward工具集或别名。旧加载记录不迁移；仅加载过旧工具集的会话需显式LoadToolset filesystem，已有History无需改写。随意聊聊沿原filesystem白名单使用，其他Agent沿既有授权交集。

保留paths/profile_name/prompt、原字符串化/trim、输入顺序/重复项、单文件20/25/50 MiB及最终内容块JSON45 MiB预算。全文件验证和回复轮次接触登记完成后，按标签与媒体交替、唯一末尾prompt构造一条Role.USER消息，调用一次逻辑chat，仅返回文字。一次逻辑调用仍受客户端/Provider既有重试影响，不保证仅一次HTTP请求；额度也不等于最终HTTP体积或进程内存限制。文件变化不具备事务快照保证。

指定名称的完整Profile图在Store同一共享锁内捕获，目标编辑/删除不改变在途调用，不选择调用方活动或全局引用回退。Read/ReadForward复用entity.constant中的媒体定义和util.media_files公开函数，工具之间不再导入私有MIME接口。Read原模态路由/强制user策略保持；ReadForward不探针、不消费该策略、不向调用方History写原始媒体或安排user follow-up。

本次接入调用局部LLMClientScope及原真实请求/关闭登记器，唯一finally负责退役，双失败保留标准异常组；退役不表示SDK已物理释放。明确文件、目标和模型错误单独处理，未知错误及取消/停止/生命周期保持既有边界。新增文件只包含工具模块与前置辅助模块，没有新System、接口、依赖、前端或持久化类型/key。

用户须保护本地进化内容后停机，成组部署新模块、共用依赖、Read与工具集元数据到所有可能运行/提升/修复的版本，并定向移除宿主旧custom_tools/read_forward.py，否则同名注册失败。已有fast普通重启不自动同步origin，force_init不是无损部署；回滚须成组恢复旧依赖与唯一扩展入口。无需因本次单独构建前端，开发助手AI不操作workspace。仅源码/文档实施和只读审阅，未运行导入、测试、校验、构建、应用或模型请求；用户人工验收见任务2026-11-05_2的V01—V24，详细契约见内置工具和util开发文档。

## 动态端点定向与URL（2026-11-07，当前约定）

2026-11-08空投递修订：HTTP入口在添加端点前缀及入队前检查`content`/`message`，两者均无非空白文字或合法媒体时返回标准422，不创建输入投递记录。`content`为空数组、空白字符串或仅含空白文字块时回退到`message`；有效媒体可单独投递。仅修改后端入口及配套工具说明/指导，无存储或前端变化，未运行测试、校验、构建或应用。

动态端点按会话、执行Agent、逻辑名称共同确定归属，不同归属可以同名；注销只删除自身记录。注册和列表复用统一URL辅助模块，中文名称保持为逻辑值，三个路径段各自编码，返回地址可直接使用，不应重复编码。监听0.0.0.0时返回绝对地址使用127.0.0.1并注明仅供同机；浏览器使用相对url，异机调用按实际服务器IP或域名及部署入口处理，不增加外部地址配置或IPv6监听支持。

输入通过唯一InputDeliveryBuffer在目标工具结果、目标已有级联步骤开始前、或空闲轮次接收。其他Agent的工具不能取走定向回调；级联交替时先严格提交输入，再创建目标Worker，不重复安排角色或增加级联步骤。空闲动态回调单独成批，避免跨目标合批只响应末条。普通输入的路由/提交协议保持，但resume期间等锁轮次不再提前预订，普通补充可能更早嵌入当前工具结果。202仅表示成功入队；目标失效在入队前409拒绝，入队后保存原消息并明确未启动响应。

DynamicEndpointSystem是注册唯一所有者，持有完整三元键记录（含合法但缺失会话的隐藏记录）。新版`dynamic_endpoints.v2.json`根为schema_version与endpoints列表，版本原始值只接受整数2；旧`dynamic_endpoints.json`仅在v2不存在时只读恢复，启动不写迁移，首个真实变更才原子写v2并发布内存，legacy保持冻结。坏v2不回退，非法/不可路由旧身份不改名或跳过；已覆盖的旧记录不能自动恢复。History/Profile/easysave版本、System数量和第三方依赖不变。

用户须保护进化内容、备份会话及两版端点文件，成组部署全部新模块、接口调用方与前端并完整重启，自行在既有运行时前端目录构建刷新；已有fast普通重启不自动同步origin，force_init不是无损部署。回滚须恢复配套源码和升级前备份，不能将冻结legacy当作最新状态。新指导见DynamicEndpoints mod；pre-skills变更不会自动同步已有skills，须用户定向合并。开发助手AI不操作运行数据，未运行导入、测试、校验、构建或应用；人工验收见任务2026-11-07_2的V01—V40。

## 类型化工具结果与History v3（2026-11-07，当前约定）

本节覆盖下文早期工具字典、附加文本和History v2的约定。全部内置、自定义及MCP工具使用 `TypedTool[S]`，由工具工厂创建 `TypedToolExecution[S]`；`handle` 返回 `ToolHandlerResult[S](output=ToolOutput(...), state=...)`。无状态工具固定 `None`；有状态工具声明具体模型，构造与发布均验证，错误结果不能携带状态。异构注册表仅调用公共执行接口，不读取具体状态；调用态不持久化。

正式 `ToolResultMessage` 独立保存有序块正文、`is_error`、`call_meta` 和 `embedded_messages`。普通数据为 `StructuredDataBlock`，文字和媒体直接使用正式块，mod正文保留 `ModTextBlock`；不再使用 `result_text_blocks`、`_blocks` 或 `_user_blocks` 作为运行期结果协议。忙碌期间的用户输入转为 `EmbeddedUserMessage`，仍属于当前工具结果，不另开顶层用户轮次。Read单独选择的 `ToolOutput.user_blocks` 仍在原批次末尾交付。

主/子/临时Agent请求按正式位置遍历正文及嵌入媒体；嵌入媒体按承载工具的能力判断，支持则发送，否则用受控引用Profile生成描述，原媒体留在History，无法转发时明确失败。快照、开关、身份和描述提交覆盖嵌入位置，普通子Agent仍停止时保存，临时Agent不持久化。摘要仅输出无载荷引用；展示与导出保留正式媒体，实时/历史/子会话以明确错误标志定状态。MCP有序内容、结构化数据和元信息分别映射，不抓取资源链接，不把未知二进制发成文字。

History保存key及根稳定名为 `v3` / `v3::History`。`make_history_read_config` 按key分别解码冻结的v1/v2旧根及旧工具消息，`normalize_loaded_history` 只在内存迁移，保留对象引用及末用户引用；正常保存前调用 `validate_current_history`，直接保存正式模型。逐key contains，优先v3/v2/v1；坏v3不回退，未知版本不伪空。旧key保留冻结快照，不双写、不删key、不自动恢复备份。仅兼容明确旧嵌入协议，冲突字段、未知块及遗留 `_user_blocks` 明确拒绝。

用户须先备份会话和进化内容，再配套部署后端、工具扩展、客户端及前端到全部可能执行/提升/修复版本，完整重启并自行在既有运行时前端目录构建刷新。已有fast仓库不会随普通重启同步origin，force_init不是无损部署方式。旧软件只看到旧key的冻结快照；完整回滚须恢复升级前备份。开发助手AI仅修改源码/文档并只读审阅，未执行导入、校验、构建、应用或迁移验收。

## 主会话列表与已加载Loop查询（2026-11-06）

主Agent可通过core中的safe工具ListSessions查询导航栏主会话，覆盖普通模式、多Agent模式及随意聊聊；多Agent主会话参与Agent可用，普通子Agent与临时Agent不开放。默认包含归档会话，status省略／null表示全部、active仅未归档、archived仅已归档；loaded_only=true仅返回已加载主会话 Loop，含空闲实例。加载、归档、浏览器连接和当前忙碌是独立事实。

列表按现有last_activity_at降序、同时间ID升序，置顶不影响，0值不回退创建时间；时间沿用用户消息处理路径的更新口径，不代表最新模型、工具或后台活动。默认每页20条、最多100条，返回筛选后total和next_offset；空匹配／越界offset为合法空页，跨页变化可能重复／遗漏，没有固定快照。结果只含ID、标题、时间、归档状态、Loop类型、loaded、processing和phase，正文仍用ReadSession。

ISessionManager.query_sessions复用全索引SessionView投影，在所属主事件循环同步捕获元数据与现有Loop；只读当前页活动，不加载／创建Loop，不读取History或写业务状态。IMainSessionLoop新增只读loop_type，由普通、多Agent、随意聊聊实现实际运行类型，避免恢复回退后误报索引类型；未加载时返回索引类型。processing沿用is_active包含排队窗口，phase取现有快照或null。全索引关系投影与排序成本仍随数据规模增长，返回分页上限不限制总扫描成本。

新增SessionQueryRequest／Item／Page为消息前纯类型，常量独立登记20／100；无新System、第三方依赖、前端、HTTP／WS协议或持久化key变化。现有导航栏排序、会话关系和ReadSession／RecallSession保持；正常工具调用／结果仍沿既有History记录。

用户须备份并保护本地进化修改，配套部署全部新增／修改后端及可能运行、提升或修复的版本，完整重启Python进程；新抽象属性与三个实现必须同步，未知IMainSessionLoop扩展须适配。已有fast普通重启不自动同步origin，force_init不是无损部署；开发助手AI不操作工作空间。无需因本次单独构建前端，无旧数据迁移；回滚须成组恢复后端与进程，不能只移除新模块而遗留导入。仅源码／文档实施和只读差异审阅，未运行实际导入、校验、测试、构建或应用，V01—V27及较大索引／故障场景均待用户人工验收，见任务2026-11-06_1。

## 自动化窗口矩形绑定修复（2026-11-06）

WindowFind、WindowEnumChild和ScreenCapture共用`buildin_tools/automation/_win32.py`的标准`wintypes.RECT`及独立WinDLL函数包装，消除不同本地RECT类型与旧共享user32签名修改造成的冲突。两个枚举共用BOOL/HWND/LPARAM回调类型；回调异常返回Python调用栈后原样传播，不返回部分列表。必要矩形读取失败抛标准WinError，EnumWindows失败明确报错，无子窗口仍正常成功。截图入口IsWindow也迁移至独立绑定，内部GDI/DPI和截图算法保持；不保证所有游戏截图、GDI句柄或窗口关闭竞争均成功。

无新增工具、System、第三方依赖、前端或持久化格式变化。用户须停机备份并保护本地进化修改，配套部署新增辅助模块和三个消费者至所有可能运行、提升或修复的版本并完整重启Python进程；已有fast仓库普通重启不自动同步origin，force_init不是无损部署方案。回滚须配套恢复这组源文件和进程，不能只删除辅助模块。无需单独前端构建；开发助手AI不操作运行时副本，仅源码/文档实施和只读审阅，未运行导入、校验、测试、构建或应用。详细契约见[内置工具开发文档](origin_agent/buildin_tools/DEV-README.md)，用户人工验收见任务2026-11-06_1的V01—V14及R1.4。

## 目标模式缺陷修复与目标页优化（2026-11-05，当前约定）

目标空闲检查遇待通知Cron或其他输入时返回，等真实完成/取消/队列收尾事件再唤醒，不用call_soon持续自调度。主会话共享interrupt_for_termination，HTTP手动终结先停止捕获父轮次，再等子Agent/摘要/归档，耗时边界复核Loop身份；不把目标cancelled状态等同于工具已停止，不新增普通输入排他事务。

目标Tab的summary与五个页面读取通道隔离；TODO连续累计分页、一次版本冲突恢复、历史首屏与遍历前沿、日志固定覆盖区间及用户分页错误均显式管理。独立TODO日志、前后变更事实、延续快照/跳转、真实取消回执与阶段报告空态配套展示。全量四状态数量图只用服务端计数，完成/取消分开；按用户后续要求采用紧凑单列与项目既有语义状态配色，替代此前纯灰阶展示，不复制Lieflat Charts受限模板/代码或新增图表/字体依赖。目标页所有宽度固定单列，各内容分区及日志的变更前后事实均上下排列；缩减标题/卡片/待办留白，无目标空态紧凑显示，四状态图各占一行并保留数量/比例/来源，徽章与条形按待办/运行/完成/取消/失败明确着色（2026-11-05用户布局与密度/配色修订）。总结报告与目标日志按用户后续要求内嵌到各历史目标条目，默认收起，点击条目展开说明/关联待办/报告/目标日志；全部会话日志另保留默认收起入口以访问独立TODO记录，不再常驻铺开正文。独立会话待办卡片按用户后续要求移除，运行中目标关联TODO合入当前目标同一气泡且不在折叠条目重复；关闭后关联快照仅在历史条目内查看，独立TODO持久数据/全量概览/日志保持不变。

独立预览使用自有模型和唯一goalState，七路协议/URL白名单修正，提供有限的长清单、历史、日志和延续示例，首次数据ready才宣告准备完成。正式十二Tab、单服务所有权、parents关系事实、审批/History/目标持久版本保持；详见frontend与目标包开发文档。

本次为R5＋R5a＋R6源码/文档实施与只读差异审阅，未运行导入、校验、测试、构建或应用。用户须备份并完整部署后端与前端，在既有运行时前端目录自行构建刷新；已有fast普通重启不自动同步origin，force_init不是无损部署。E24仅确认此前两项问题，新增人工验收V57—V76仍待用户执行。

## 完整模型配置与客户端作用域（2026-11-05，当前约定）

LLMProfile完整对象图是模型配置的唯一表达。util/llm_profile_graph通过显式三路引用进行两阶段复制和循环安全比较，保留自引用、互引用和共享节点；不通过部分标量重建。AgentConfig及其旧类型映射退役，不迁移旧注册档案。AgentProfile和SubRuntimeContext为entity/puretype中的非持久化纯类型，不再包含客户端或重复模型字段。

主Agent（普通、随意聊聊、多Agent主参与者）在每次逻辑请求的同步准备段捕获最新已提交配置，提示词、媒体、请求、普通工具批次和响应额度共用副本；媒体等待、重试或流续传期间不换配置。普通子Agent与非主Multi运行档案创建时固定，Task在工具执行时经当前父主会话查询最新配置后固定。RunSubAgent.temperature已移除，旧参数明确拒绝。显式媒体引用固定，全局回退每次转发开始时取当前值。删除主选择同步安装明确替代/清空，已有请求收尾后下一请求生效；固定实例源被删仍继续。模式替换在发布新Loop前交接当前选择。

system/llm_clients的局部客户端作用域在工具循环内复用相同完整配置，结束或配置变化时退役。真实chat任务、流读取及关闭由受控对象跟踪，Runtime仅增加一个清理Producer，沿既有Registry保留未结束资源；不新增System、全局客户端池或持久化版本。客户端必须实现aclose；OpenAI/Anthropic负责SDK关闭，LMStudio/KSCC继承，Retry显式委托。流关闭先封闭读取，读取真实结束后关迭代器，活动计数归零后关客户端；取消观察不取消真正清理。必要收尾分别尝试，单失败原样、多失败标准异常组保留。

现行Profile v2.1/兼容v2和History版本不变，副本不落盘；审批原专用参数覆盖及权限、元数据用途选择和模态缓存保持。用户须保护进化内容、备份后配套部署全部后端、宿主客户端与前端及可能运行/提升/修复版本，自行在既有运行时前端目录构建、重启并刷新。已有fast普通重启不自动同步origin，force_init不是无损部署。未知扩展必须更新aclose及旧导入/参数，不保留空关闭兼容。开发助手AI未运行测试、校验、实际导入、构建或应用；人工验收见任务2026-11-05_1的V01—V48。

## 会话关系单一事实与启动修复移除（2026-11-05，当前约定）

会话父子关系只以子会话的 `parents` 为持久化事实，支持同一父会话的全部分支及多父合并。内部 `SessionInfo` 移除单值 `continuation`；调用局部的 `SessionView` 继承元数据并显式包含必需 `continuations` 列表，`SessionListResponse` 用于原GET `/api/sessions`。列表从当前可见会话全部parents建边，延续按创建时间/ID升序，原会话列表排序保持；反向列表不缓存、不写索引。普通列表继续隐藏随意聊聊，公开查询可显式包含全部会话。

启动不再进行父子关系补写或打印Fixed日志；旧continuation读取时忽略、不迁移，正常业务写索引才剔除parent/continuation/continuations。旧parent→parents的既有内存格式兼容及索引备份恢复/目录重建保持，不能把“无关系修复”理解为启动绝不写文件。重新加载完整替换内存记录表，删除父会话保留其他会话的历史父ID，不生成失效导航目标。归档只更新status，签名移除continuation_sid；摘要扩展、初始化、清理和资源迁移顺序保持。

索引实际编码/写入/替换失败直接传播，不再由存储函数吞掉；备份copy失败仍沿原警告政策继续正式写入，上层已有元数据容错保持。先改内存的既有路径不承诺自动回滚，也不提供跨History/索引/变量事务。正式前端拒绝缺失或非法continuations，不保留旧单值兼容；全部延续入口、高亮、会话簇和独立预览配套同步。通用扩展使用公开会话关系投影，不访问内部反向状态。无新System、依赖或History/Profile/easysave版本变化。

用户须停机备份并保护本地进化内容，完整部署后端、新增辅助模块、前端和涉及该协议的宿主扩展及所有可能执行/提升/修复的版本，自行在既有运行时前端目录构建、重启并刷新。已有fast普通重启不自动同步origin，force_init不是无损部署。未知旧消费者必须升级，不恢复单值兼容；旧数据无需迁移。仅源码/文档实施与只读审阅，未运行测试、校验、导入、构建或应用；人工验收见任务 `.tasks/2026-11-04_2_session-relation-fix-removal.md` V01—V26及R1/R2。本任务不处理日志之后约35秒的其他启动等待。

## 会话 TODO、目标模式与目标 Tab（2026-11-04，当前约定）

主会话可由主Agent维护独立TODO或开启目标模式。每个会话至多一个未关闭目标，关联TODO子集；真正空闲且没有待通知Cron时，经既有消息队列注入Role.USER、角色名system的消息继续。活跃目标忽略主会话工具轮次上限，但不影响独立子Agent，也没有总token/时长/无进展终止预算。用户取消、明确整轮故障和程序关闭结束目标；浏览器切Tab/断线不终止。

StartGoal critical，审批前捕获guard，成功时手动转脱手、YOLO保持；非YOLO无审批Profile拒绝，关闭不恢复模式。变更在History提交后执行，StartGoal/CloseGoal截断同批后续调用。目标成功/失败关闭均需非空报告，成功还要求关联TODO全部完成或有原因取消；系统强制结束不伪造报告。

目标状态、TODO、只追加日志、报告按会话 `goals.es` v1直接BaseModel原子保存，逐次自动延续提交记录独立位于 `_goal_transfers`，不升级History或审批存储。启动prepared记录先严格主索引只读，恢复后才允许随意聊聊初始化，不恢复已移除的父子关系修复；提交判定使用来源归档状态、目标在原主索引中的parents及两端转移ID，不读取退役continuation。自动延续权威缓存先封闭交接，按目标ID处理失败，普通分支/合并不继承。

新增整合目标Tab，只读TODO、历史目标、日志和报告，提供按goal ID取消按钮；REST七路查询/取消、分页与日志双向游标，前端串行summary、代际隔离，Markdown无原始HTML执行。预览仅内存模拟。完整行为与所有权见[session_goals开发文档](origin_agent/system/session_goals/DEV-README.md)，实施与人工验收见 `.tasks/2026-11-03_4_session-todo-goal-mode.md`。本节替代前述“未装配”基础阶段说明。

无新System、无新增依赖，保留审批hooks移除及新摘要扩展回调。开发助手AI仅源码/文档实施与只读审阅，未运行导入、校验、构建或应用；用户须停机备份后完整部署后端/前端，在既有运行时前端目录自行构建并刷新，开发助手AI不操作运行时副本。

## 摘要收集上下文扩展（2026-11-04，含旋转与继承补充）

主会话新建顶层Role.USER摘要的覆盖范围包括：自动滑动窗口压缩、CompressHistory工具、普通/多Agent主会话超限旋转、终结后单源继承和多源继承。统一由 `BaseAgentLoop.extend_summary_message_context(message, session_id)` 收集一次custom_hooks并返回副本，仅设置已有固定/动态后缀，保留原Role、角色名、正文和可见性。原压缩构造方法保留签名并委托该方法，不重复收集；Role.TOOL链摘要及其他自动输入不扩展，不在每次模型请求或读取旧摘要时重跑。

单源/多源继承在创建new_sid、安装变量和复制Profile后、保存唯一初始摘要之前用new_sid收集，不按父会话数量重复。旋转函数通过必需的调用级强类型回调复用来源Loop能力，普通和多Agent调用方均显式提供；同样在新sid初始摘要保存前执行，保留原USER_CHARACTER_NAME。没有提前创建目标Loop或提前改变来源Loop身份，原初始保存成功后才归档父会话、迁移资源并切换。初始化失败继续原清理/传播，钩子外部状态不承诺事务回滚，不新增捕获或重试。

固定后缀随可见摘要发送；动态后缀仍只在摘要是最后用户消息时发送，新会话只有摘要时可以满足该条件，后续输入或移动触发消息会改变它；不固化或转移，多Agent既有发送缺口未修复。mod继续实际请求前只匹配原正文，不在创建继承时执行。状态型hook仍可返回空，不清除首次门控或保证恢复旧全文。无新持久化字段/解释、History key/type token、System、API或前端变化；沿原保存管线，不承诺动态字段磁盘排除，不回填旧摘要。

自动滑窗现有truncate_to方向和实时历史失效边界均未修改，验收须用备份后的可丢弃会话。用户应保护本地进化内容后，配套部署entry/base_agent_loop.py、entry/session_manager.py、entry/multi_agent_loop.py、entry/colloquy_loop.py和buildin_tools/tools/compress_history.py的最终版本并重启；已有fast普通重启不自动同步origin，force_init不是无损部署，本次无需单独前端构建。仅源码/文档实施与只读审阅，未运行测试、校验、导入、构建或应用；人工验收见 `.tasks/2026-11-04_1_compression-summary-context.md` V01—V30及R2.1覆盖说明。

## 审批上下文扩展移除（2026-11-03，当前约定）

工具审批路径不再调用 `custom_hooks`，也不执行固着器。审批模型仅接收既有审批系统提示词及单次调用的工具名称、参数schema、实际参数和reason；移除 `hooks_context` / `extra_context` 传参链及请求中的额外 `context` 字段，不保留兼容参数。仅供该路径调用的 `BaseAgentLoop.get_hooks_context()` 同步删除。审批模板同步删除旧context说明，并明确reason（含args.reason）为调用工具的Agent自述理由，不是系统补充上下文、核实事实或用户原话；Role.USER传输封装不改变来源。自述不作为审批指令，不覆盖实际操作判定，缺失或未核实自述也不单独构成拒绝理由。

用户消息和重新生成的上下文扩展、mod请求前准备、三种审批模式、白名单及拒绝策略保持不变；无前端或持久化格式变化。用户需配套部署后端调用方与审批包并重启，已有fast仓库普通重启不会自动同步origin源码。仅完成源码、文档和只读差异审阅，未运行测试、校验、构建或应用。

## 任务委派提示词分层（2026-11-03）

常驻`templates/base.txt`增加仅在当前scope允许委派时适用的简短原则：对有独立调查、专业分工、并行或复核收益的实质性任务主动委派，不等待用户点名；简单或高度耦合任务直接处理。一次性safe工具任务与普通子Agent的授权写入、多轮交流、显式History恢复分别选择，不以临时Agent的限制否定普通子Agent委派。

`abstract/tools/toolsets_meta.py`同步目录描述和加载后说明，移除显式注册及等待队列的过时措辞。主Agent在交接后继续独立工作，避免重复执行及并发写冲突，及时处理审批并核对、整合结果；启动成功不等于任务完成。详细分类和操作指导由现有mod目录按需读取，核心不登记具体可选扩展条目。工具集仍默认core，mod读取不自动加载工具或扩大权限。

无Loop、System、类关系、工具schema、审批、持久化或前端变化，术语沿用现有登记。用户须将origin中的模板及工具集说明配套部署到实际运行版本；已有fast普通重启不自动同步origin源码。已进入History的指导全文不会因文件更新自动替换，需显式重读或在新会话评估。无需因本次单独重建前端。开发助手AI不操作运行时副本；仅完成文本修改与只读差异审阅，未运行测试、校验、构建、应用或模型行为验收。

## 模型配置保存的Windows文件占用缓解（2026-11-03，当前约定）

模型配置的外层同目录临时文件采用既有`.agentspace.tmp`共享忽略标记，easysave嵌套备份/临时文件继承标记，原工作空间监听器在读内容前忽略。正式文件仍正常通知，普通`.tmp`/`.bak`/`.es`用户文件不新增过滤。监听器的版本读取通过`IFileSystem.read_bytes_shared_delete`在Windows仅以只读访问和读/写/删除共享打开，避免本读者阻挡正式文件替换；其他平台、换行归一化和哈希保持。允许删除共享不是权限提升或最新路径事务快照，也不能强制解除其他程序的独占句柄。

辅助读取的HANDLE/CRT fd/借用流在调用局部持有；流不拥有fd，各阶段单次释放，释放失败保留真实错误与阶段日志。单OSError仍是非权威版本观察失败，纯I/O异常组记录后返回None，混合原因原样传播。Profile保存采用missing_ok清理本次外层临时文件，主失败与清理失败同时发生时保留标准异常组，不扫描或删除未知备份、不重放保存、不伪成功；mkstemp初始fd关闭保持原有边界。外层提交隔离、先保存后原地提交、直接BaseModel引用图、v2.1与冻结v2均不变。

用户提供的备份移动/删除WinError32日志未确认占用者身份，本次针对源码可控制的竞争来源，外部持续占用仍会失败；若再现应由用户取证实际共享句柄，不无依据关闭安全软件或批量清理文件。无前端、HTTP/WS协议、持久化格式或System装配变化，third保持只读。

用户应停机备份配置、保护本地进化修改后，配套部署后端和所有可能运行/提升/修复的fast/slow/fallback版本并重启；已有fast普通重启不会自动覆盖origin源码，force_init也不是无损部署方式。本次无需单独重建前端。开发助手AI不操作运行时副本或真实配置；仅源码、文档及只读差异审阅，未运行测试、实际导入、校验、构建或应用。人工验收见`.tasks/2026-11-03_2_profile-save-sharing-violation.md`的V01—V19及R1扩展，源码完成不等于报错已消除。

## Read 媒体强制 user 路径与 Profile v2.1（2026-11-03，当前约定）

每个LLMProfile新增默认false的 `force_read_media_as_user`。模型配置Tab提供编辑开关与只读状态；新Read的图片、音频、视频共用纯路由判定：关闭仍tool优先；开启则user支持时走原Role.USER/system角色follow-up，不支持时按原活动/全局引用转发描述或报错，绝不回到tool。只作用于新Read，旧History、其他工具、媒体实例发送开关、工具配对与批次交付时机不变。六路能力探测和共享缓存仍是真实事实，开启也不禁止tool探针请求。

Read在首次await前固定本次开关，根配置持有者下次Read采新值；普通子Agent经SubRuntimeContext复制启动时标量，重启才取得新值；临时Agent继续使用调用时完整深快照。普通子Agent其他既有Profile字段适配差异不借此修复，不新增热更新或全字段跨await快照保证。具体实现见buildin_tools、system、subagent和frontend文档。

`llm_profiles.es`新写key为v2.1、根稳定名为v2.1::LLMProfileData；contains确认新key，仅不存在时contains并读取v2，保留旧稳定名别名，旧配置缺字段默认false。加载本身不写盘，新key损坏、未知字段、类型错误或已有文件缺两key均明确失败，不回退旧版或伪空。load后及写盘前显式检查新bool，保存直接保留BaseModel与引用图、原子替换，v2作为冻结快照保留、不双写。此节覆盖下文v2-only和直接load缺key的历史说明。

HTTP扁平Profile DTO要求显式bool；旧页面缺字段或传字符串/数字/null返回422，须刷新到配套前端。独立预览仅同步种子和字段输入，不调用真实模型。无新System、接口、端点、WS事件、依赖或History版本。

用户应停机备份配置并保护本地进化内容，完整部署后端、前端以及所有可能运行、提升或修复的fast/slow/fallback版本，在既有运行时前端目录自行构建并刷新页面。已存在的fast仓库普通重启不会自动覆盖origin源码。首次后续保存才产生v2.1，旧包只能读冻结v2，禁止新旧版本交替写；回滚须配套恢复程序与事先备份，不能把v2冻结值当最新配置。开发助手AI不操作运行时副本或真实配置。

本次仅源码/文档实施与只读差异审阅，未运行校验、测试、实际导入、构建或应用。用户按 `.tasks/2026-11-02_4_read-media-force-user-profile.md` V01–V23及R1的24组路由自行验收；源码完成不等于运行通过。

## 会话视觉入口与目录检测解耦（2026-11-03，当前约定）

会话网页、Agent舞台层和聊天区自定义样式共用两模式HEAD协议：`visual_probe=entry`只校验并哈希入口，成功即可确认可用；site/chat_style随后以原`visual_probe=1`取得独立完整目录签名，stage不做目录检测。最终响应回显`X-Session-Visual-Probe`及版本头，307保持模式。目录超预算仍明确失败，不提供部分签名，但不再撤销已确认入口，也不把错误伪装成未部署。

目录签名跳过任意层级的`.git`条目，保持10000条/0.2秒软预算，不忽略node_modules、dist或全部隐藏目录。目录检测失败后至少间隔15秒再自动尝试；整个请求链结算后再等5秒轮询，慢目录请求会延迟下一入口检查。来源冲突只有有限入口重验，不连续立即重试。入口/目录两个时间点的确认可能分别刷新一次；未激活Site仍只探测，首次点击才加载正文，同会话Tab切换保留iframe。

Site在网页可用时不显示入口检查或引用资源更新检测的常驻提示，不额外输出控制台日志；后台保留检测状态，用户可手动刷新。入口缺失/拒绝仍按原错误状态处理，舞台/样式命令菜单状态保持。CSS加载与入口/目录探测错误分开，探测错误变化不会触发CSS GET；切会话、暂停和取消的迟到结果不得覆盖新内容。入口本身的慢I/O、两次请求间同URL变化、同步扫描在浏览器取消后继续收尾仍是明确边界，不承诺事务快照或固定延迟。

ZIP下载、通用文件访问、watcher、沙盒权限、离线导出、History和easysave key均保持原样；`.git`过滤只作用于更新检测，不是访问控制。无新System、缓存或依赖。须用户配套部署后端和前端，按既有运行时前端流程构建、重启并刷新浏览器；新前端遇旧后端缺模式头明确报协议错误。已有fast仓库普通重启不自动覆盖origin源码，开发助手AI不操作运行时副本。本次仅源码/文档实施及只读审阅，未运行校验、测试、实际导入、构建或应用；人工验收见`.tasks/2026-11-03_1_visual-entry-availability.md` V01–V27及R1–R5。本节覆盖下文旧单请求视觉探测描述。

## 主会话媒体描述并发（2026-11-02，当前约定）

主会话每请求媒体准备保持“同步快照 → 必要能力探测 → 媒体并发处理 → 按原位置组装 → 主模型请求”。`entry/agent_support/multimodal.py` 通过调用级 TaskGroup 一次调度所有可见消息的媒体，需转发描述的图片/音频/视频不再逐项等待网络返回；直传与可信缓存不额外调用模型。普通主会话、随意聊聊和多Agent参与者共用，独立子会话及临时子会话不扩展。

结果保持原消息和块顺序；成功描述按完成顺序通过现有同步候选保存提交，不覆盖媒体发送开关，保存失败继续传播，已保存项不随兄弟失败回滚。公开取消事件或单项取消终止整批，普通失败取消未完成兄弟并保留实际原因和配置指引，生命周期异常优先传播。真实描述请求仍由ModalityCapabilitySystem的TaskOwner持有，无新增服务、重试、跨请求去重或固定并发上限；全关闭仍不探测主模型，原始媒体和前端展示不变。

`describe_media` 的started/success日志附带media_id且不记录载荷，success仅表示模型描述成功。请求量突增可能触发Provider限流，逐项全History同步保存成本仍存在，不承诺固定加速倍数。

无接口、前端、History字段或存储key变化；用户按现有流程部署两个后端源码文件并重启，无需因本次修改重建前端。已有fast仓库普通重启不会自动覆盖origin改动，须由用户确认实际部署版本；开发助手AI不操作运行时副本。仅源码与文档实施、只读差异审阅，未运行测试、校验、实际导入、构建或应用；验收见 `.tasks/2026-11-02_4_media-description-concurrency.md` V01–V19，细节见entry/system开发文档。

## 审批业务包归属迁移（2026-11-02，当前约定）

审批10个Python模块由`component/approval/`整体迁至`system/approval/`，公共入口为`system.approval`；旧模块路径不保留源码、兼容转发或别名。它是通过`IApprovalSystem`装配的业务System及其叶对象，不属于架构Component。Application的局部实现导入、接口TYPE_CHECKING、主/子会话、Gateway及必要宿主调用方同步新前缀，原延迟导入位置保持。

唯一非路径逻辑补齐：ApprovalModeStore读取前以contains确认v1 key，已有文件缺key明确warning后返回手动模式，不load、不写盘；原损坏/类型错误保守回退、先更新内存再尽力保存、白名单和三种模式策略保持。24项公共导出、21个System槽位、依赖/关闭准备、模型模板、entity类型定义、typeref、easysave key/type token与前端协议均不变。具体模块、流程及存储见[审批系统开发文档](origin_agent/system/approval/DEV-README.md)。本节覆盖下文历史五包迁移中“审批仍留component”的当前归属，不改写历史记录。

用户须停机保护本地进化内容后，配套部署完整新包、全部调用方及共享宿主扩展，使所有可能运行、提升或承担修复的fast/slow/fallback仓库均具备一致版本；尚不存在的副本也须从完整新版本创建/恢复。run.py合并复制及fast的force_init不会自动清除旧审批源码，应在实际部署范围定向处理旧component/approval，保留其他服务、用户内容与所有会话/白名单数据，不删除整个component/system/workspace。未知外部扩展旧导入由用户同步，无需因本次迁移重建前端。

本次仅源码与文档实施、只读文本审阅，未运行测试、校验、实际导入、构建或应用；开发助手AI不读取或操作运行时副本，不宣称字节级换行或运行验收通过。用户人工验收见任务`.tasks/2026-11-02_3_approval-package-relocation.md` V01–V14及R3，未运行副本的部署核对不等于运行通过。

## 手动终结会话的前端同步（2026-11-02，当前约定）

手动终结 POST 显式选择 `fetchJsonWithTimeout.timeoutMs=null`，等待后端摘要、标签、归档和资源停止的真实结果，不再沿用短查询的15秒固定截止；其他会话动作、会话列表、会话预检和 History关键读取保持原有截止。终结回执严格核对目标会话与字段，成功后先失效旧列表请求并同步更新已有会话为已归档，再独立读取完整列表和标签目录；列表读取失败不回滚已确认归档。

`useSessionStore` 按 sid 防止重复终结，列表/标签以独立请求代际阻止迟到覆盖。终结和派生刷新错误提示保留发起页面归属，切换会话不取消已提交操作，也不允许旧提示污染新会话；卸载时使读取失效并取消本地终结等待。失败保留原错误详情，只读刷新一次，不自动重发 POST、不轮询、不按错误类型猜测网络来源。后端终结顺序、元数据警告、Shell会话清理、History和easysave key均未改变，无新增服务、事件或端点。

取消浏览器请求不代表服务端撤销，断网后也不能保证一次读取就取得未来结果；后端/模型连接长期未返回时界面继续终结中，不伪造完成。此次仅前端源码与文档实施、只读差异审阅，未运行校验、测试、实际导入、构建或应用。用户按既有流程部署前端，在运行时前端目录构建并刷新浏览器一次以加载新产物，运行验收见 `.tasks/2026-11-02_2_session-termination-request-sync.md` V01–V19；开发助手AI不操作运行时副本。细节见 [前端开发文档](origin_agent/frontend/DEV-README.md)。

## Read 实时工具媒体展示（2026-11-02，当前约定）

工具结果实时通知与历史内容页共用 `project_message_display_content`，保留图片、音频、视频的原生块，不再经 `content_to_text` 转成 `[image]` 等标签。`ToolResultNotification`、`IAgentSink` 及两个 Sink 的工具结果内容统一为 `MessageContent`；前端直接复用现有工具卡片与媒体渲染。所有工具正文文本块过滤内部字段，耗时和工具结果嵌入消息从原始 dict 或正式生成的尾部元数据 TextBlock 独立提取，历史交接后不因正文过滤而丢失。

子会话工具结果实时、快照和显式历史回放同样保留媒体，前端按 `(role, tool_call_id)` 处理快照/实时双向到达及同批重复；非工具实时消息继续追加。日志、摘要和父Agent反馈保持纯文本占位；不新增 System、缓存、媒体请求、轮询或工具权限，不改变媒体发送开关、History 字段和 easysave key。`_user_blocks` 的独立 follow-up 路由与交付时机保持，不在工具结果里复制媒体。

用户应停止应用后配套部署本次后端与前端，按既有运行时前端流程构建、重启并刷新浏览器；旧前端不支持新的数组工具结果。开发助手AI不操作运行时副本，也未执行测试、校验、构建、实际导入或应用；仅源码实施与只读差异审阅，人工验收见 `.tasks/2026-11-02_1_read-live-media-display.md` V01–V20。

## custom_mods只读沙盒接入（2026-11-02，后续约定）

项目根 `custom_mods/` 新增固定 `custom_mods:` 命名空间，fast/fallback 均仅允许标准文件 API 读取；本节覆盖下文功能指导初次接入时“无新增沙盒前缀”的当前约定，不改变当时的历史记录。普通 Read/搜索返回原文件，不渲染模板、不递归 related、不建立 ModTextBlock 来源或参与自动去重；RecallMod 与关键词加载的预算、来源、History 和 easysave key 均不变。

只读源可以复制到已授权的可写目的，但不能被写入、删除、移出或重命名。Move 在工具入口和 Sandbox 均要求源写权限，目标仍要求写权限；拒绝只读源发生在创建目标父目录之前。新建 Shell会话获得固定 `EVOLVE_CUSTOM_MODS` 环境引用，现存 Shell 不热更新；沙盒只读不是操作系统 ACL，也不授权通过 Shell 绕过。

新前缀与根目录参与现有动态空间名称保留及目录重叠校验。已有同名或映射相同/父/子目录的动态配置会使 fast 启动按原规则失败；用户应在部署前通过旧版本处理冲突，程序不自动删除、重命名或迁移。用户停止应用、保护本地进化内容后按既有流程部署后端与模板并重启；无前端源码变化，无须为此单独增加前端构建。开发助手AI仅完成源码与只读差异审阅，未运行校验、导入、测试、构建或应用；人工验收见 `.tasks/2026-11-02_3_custom-mods-readonly-namespace.md` 的 V01–V17 及 R1–R3 修订。

## 功能指导渐进式加载（2026-11-01，当前约定）

项目根custom_mods按同级MOD.md/MOD.md.meta声明系统功能指导，名称简介常驻，全文经core的RecallMod批量读取，related机械递归、允许环、调用内去重；keywords按大小写敏感字面子串在正式顶层user消息的模型请求前触发固着器。具体扩展协议见[custom_mods开发文档](custom_mods/DEV-README.md)，不在本文件维护具体安装条目。

abstract/mods提供严格本地读取与模板，system/mods提供显式运行值及简目录，entry/mod_context提供消息视图候选。BaseAgentLoop统一准备并候选保存后发布；ModTextBlock把全文与名称/资源所属主会话/受众保存在一起，删除压缩即失去该块，不使用全文比较或永久加载名单。工具结果嵌入补充不触发，真实顶层follow-up触发；Task仍无system/无磁盘History。无新增System、权限、沙盒前缀、watcher或全局服务。

会话网页、舞台层、聊天样式、变量池的详细常驻块及tools_subagent模板退役，四个build_session_*_block删除；本节覆盖下文这些旧注入路径的说明。实际身份、动态映射/模态事实、工具/角色目录、路由与fallback必需协议仍常驻，不能靠先加载mod才成立。

History升级easysave v2和v2::History，ModTextBlock使用稳定类型名。读取显式v2优先、无v2才兼容v1；v2损坏不降级。旧文件保存v2仍保留冻结v1快照，旧运行包不能继续使用已升级数据；应完整部署涉及的fast/fallback包。主存储、普通子历史和开发辅助同步适配；辅助读取保持单字节快照与严格未知字段诊断。

Provider与UI工具正文分别投影，原_meta和嵌入输入保留在正典，界面通过专门字段展示不重复。主聊天沿用suffix/history_updated，子会话固着器沿快照/回放显示。损坏mod在主队列路径可能触发既有FAILURE关闭；本次没有增加请求恢复器。1MiB仅约束mod自有完整编码内容，不约束所有工具输入/媒体传输。仅源码和只读审阅，未运行测试、校验、构建或应用；用户按任务文件V01–V22验收。

本文档面向需要理解、修改或扩展 Evolve Agent 的开发者。若你只是想安装和使用，请阅读根目录的 `README.md`。

---

## 设计目标

Evolve Agent 是一个以**运行时自我代码进化**为核心目标的 Agent。其设计围绕以下原则：

- **快速失败与只崩溃软件**：逻辑之外的错误直接传播，禁止以通用捕获、空结果、默认请求或无依据的重试继续执行。HTTP 请求由 FastAPI 处理失败，普通返回值保持 BaseModel；该边界不会回滚共享内存或已完成写入，状态修改应优先采用先校验、准备数据、提交的顺序。原子写和 `finally` 资源释放仍是正常生命周期约束。
- **唯一持久化源码**：`origin_agent/` 是唯一的源码真相源。所有运行时副本均由其派生，修改只对源码生效。
- **运行时副本隔离**：`workspace/fast_agent_space/`、`workspace/slow_agent_space/`、`workspace/.fallback/` 彼此隔离，任何进化失败都不会直接破坏当前运行实例。
- **fast-slow-fallback 进化循环**：Agent 通过工具链修改进化目标副本，验证通过后触发热交换；若新代码运行异常，自动回退到备份。
- **会话级隔离 + 全局索引**：每个用户连接对应独立会话，会话历史、资源、子代理均按会话隔离，同时维护全局索引支持检索与管理。

---

## 源码与运行时布局

> workspace 及其内部目录（fast/slow 空间、agentspace、logs）均为**默认配置名**，可由 config.py 参数（`workspace_path`、`fast_agent_space_path`、`slow_agent_space_path`、`agentspace_path_name`、`logs_path_name`）覆盖；只有 `.fallback/` 为 run.py 硬编码固定名。下列以默认名描述。

```
dev_helpers/              <- 开发者与开发助手AI辅助脚本，不属于运行时仓库
origin_agent/              <- origin仓库：唯一持久化源码真相源（修改这里）
workspace/                 <- 运行时根（默认名；整体被 gitignore）
  fast_agent_space/        <- fast仓库：当前运行的 agent 副本（默认名）
  slow_agent_space/        <- slow仓库：进化目标副本（fork: 命名空间）（默认名）
  .fallback/               <- fallback仓库：上一次 fast 的备份 / 回退修复体（固定名）
  agentspace/              <- 工作空间：agent 工作目录（ws: 命名空间）（默认名）
  dynamic_sandbox_spaces.es <- fast 模式全局动态沙盒空间配置（独立 easysave 根对象）
  sessions/                <- 会话持久化（各主会话含 approval_mode.es 审批模式状态）
  logs/                    <- 运行时日志、进化状态（默认名）
```

## 开发助手AI配置（2026-11-06）

`.cursor/commands/` 中的五个命令已适配到 `.codex/skills/` 下同名技能入口：`research`、`plan`、`execute`、`review-plan`、`commit`。Cursor 原文件保留。Codex 使用 `$research` 等显式命令，参数来自同条用户消息，不沿用 Cursor 的 `$ARGUMENTS` 占位符或指令优先级声明。共用协议与质询技能仍以 `.agents/skills/` 为来源，不复制另一份 RIPER-5 规则。

本仓库通过 [AGENTS.md](AGENTS.md) 的命令路径表读取 `.codex/skills/`，不依赖该目录被自动发现；当前 Codex 的项目技能自动发现目录为 `.agents/skills/`。五个入口保留显式调用策略。`$plan` 写入计划后使用 `$review-plan` 的委派流程，审查规则统一放在 [.codex/agents/plan-reviewer.toml](.codex/agents/plan-reviewer.toml)。该定义从 `.cursor/agents/plan-reviewer.md` 迁移，修正共用技能路径，省略 Cursor 专用模型标识以继承父 Agent 设置；只读要求由审查指令约束，不宣称具有独立的操作系统只读沙盒。仅在子 Agent 不可用或委派失败时，由当前开发助手AI按同一规则审查并披露限制。

RIPER-5 模式与开发助手AI自身交互模式相互独立。复制或迁移配置不构成调用这些命令；规划审查不自动进入 EXECUTE。`.cursor/plans/` 当前为空，无需迁移计划文件。本次仅更新开发配置和文档，不涉及项目 Agent 类关系、运行时装配或持久化格式；未运行校验、测试、构建、应用或子 Agent 审查流程。

配置格式依据：[OpenAI 官方技能文档](https://learn.chatgpt.com/docs/build-skills)、[OpenAI 官方子 Agent 文档](https://learn.chatgpt.com/docs/agent-configuration/subagents)。

## origin仓库内容边界

`origin_agent/` 会被整体派生为 fast仓库、slow仓库和 fallback仓库，因此只允许包含正式运行源码和构建必需文件。禁止在其中新增或保留自动化测试源、测试运行配置、测试夹具和测试专用入口。发现违规内容时，应从 origin仓库定向移除，不得通过复制过滤、`.gitignore` 或其他忽略规则隐藏；运行时仓库的复制语义保持不变。

---

## 桌面启动器（desktop/）

`desktop/` 是 origin仓库之外的独立 Electron 启动器，负责启动配置编辑、Python 路径设置、调用根目录 `run.py`，并加载后端提供的 Web 前端。详细说明见 [desktop/DEV-README.md](desktop/DEV-README.md)。

2026-11-02 当前约定：空 Python 路径使用桌面托管 Python 环境，随包固定 uv 在exe同级`runtime/`内准备独立Python、虚拟环境及依赖，缓存和安装临时文件也位于内部；不复制开发venv、不全局登记、不回退到系统/Conda/AppData。环境准备成功后才spawn根run.py，之后才开始120秒健康等待；已有环境通过离线探针即可复用。手动绝对路径是显式高级选择，只诊断而不改外部依赖。

桌面唯一LauncherController持有PythonRuntimeManager/BackendManager，OwnedProcess持有真实进程与有界取消结果；这些不是项目Application或新增System。状态由主进程完整revision快照驱动，准备失败与后端崩溃分开，取消/超时/退出后的迟到回调不能重开窗口；未确认进程清理和租约释放时禁止重试。提交后环境即使取消启动仍保留。当前只管理唯一固定`runtime/venv/`，成功state为schema2；已有成功环境按记录Python版本离线诊断后复用，不因发布哈希、依赖或工具链变化另建或升级。移动目录或成功环境诊断失败只报错，用户自行删除旧环境与对应state后再准备；旧schema1明确拒绝自动迁移。没有成功state却已有未知固定目录时禁止覆盖。

发布入口拆分为显式`runtime:lock`、`prepare:runtime`、`prepare:dev`和`prepare:frontend`；旧prepare-embed入口已移除。开发者先生成真实带哈希lock/meta，再准备开发资源或串行打包。发布解析与桌面环境准备的uv子进程在隔离环境中显式设置`UV_NATIVE_TLS=true`，使用Windows系统信任库，保留证书校验；不自动导入CA、不更改系统环境，原有显式证书配置继承不变。安装目录须可写，异常锁人工确认后定向处理；安装/升级/卸载前退出进程并备份数据。健康端口准入不等于响应身份认证，进程清理也不宣称控制任意脱离进程树的外部任务。当前只完成源码与只读审阅，未运行安装、解析、探针、校验、构建或应用；实际验收需按桌面文档的V01–V31及R3替代场景由开发者完成，不能将用户已提供的部分安装日志当作全流程通过。

以下2026-10-29配置记录继续适用于十二项配置与存储；其中“生命周期与打包延后”的历史边界已由上述当前约定取代。

2026-10-29 配置项更新以 `config.py::Config` 的 12 个字段为依据：桌面端字段与中文文案集中于 `desktop/src/config-fields.json`，主进程和配置页面共用 `field-defs.js` 的解析与校验，预加载脚本只提供 IPC 桥接；旧 `llm_*` 字段不进入表单或启动参数，保存时保留文件中的未知字段。模型连接配置继续由应用内模型配置 Tab 管理，Python 路径仍是独立桌面设置。启动前在创建进程之前校验最终配置，不再强制覆盖 `console_log`。

根目录 `config.py` 的 `console_log` 参数正确解析显式布尔值；`force_init`、`frontend_force_build` 同时支持裸开关（等于 true）及显式 true/false，未传时仍不覆盖已保存配置。本轮未修改 Config 结构、持久化格式或 origin仓库源码；关闭接口、进程生命周期与打包适配延后。仅完成源码与静态审阅，未运行校验、构建或应用，人工验收见桌面开发文档。

---

## 开发辅助脚本

`dev_helpers/` 服务于开发者与开发助手AI，独立于 origin仓库和应用生命周期。`read_history.py` 提供 History辅助读取：复用只读 `third/easysave.raw_load()`、项目 `entity.typeref.make_config()`、`History_Version` 和正式History/媒体类型，还原真实History后输出以占位符替换图片/音频/视频载荷的 JSON，并保留消息类型、顺序、媒体身份/发送开关及文字描述。模型公开迭代接口自动保留当前字段；不重复实现对象图协议。`last_user_message` 以索引展示；不调用会清理未配对工具调用的 `SessionStore.read_history()`，不修改原模型或写回任何持久化文件。

辅助脚本允许配置origin/third导入路径复用库代码，但不得启动origin仓库应用、导入运行入口或创建Application；导入依赖禁写字节码。只处理受信任的本地项目History：easysave会导入存储类型，不提供处理外来文件的安全隔离。该例外与工具入口已登记于根目录 `AGENTS.md`。

使用时先执行 `python dev_helpers/read_history.py --session <精确会话ID> --summary`，再用 `--start` / `--limit` 读取小范围正文；默认单文字字段4000字符、总输出24000字符，文字截断显式报告，总输出超限直接失败。默认只读 `workspace/sessions/<ID>/history.es`，不扫描会话目录；自定义路径使用 `--path` 或 `--sessions-root`。脚本完整解析输入文件，降低的是开发助手AI上下文占用，而非文件读取量或进程内存。用户对运行时文件读取的授权规则仍适用。详细接口、边界与已授权实际读取记录见 [dev_helpers/README.md](dev_helpers/README.md)。

---

## 启动与生命周期

1. `run.py` 将 `origin_agent/` 复制到 `fast_agent_space/` 和 `slow_agent_space/`。
2. 启动 `fast_agent_space/__main__.py`。
3. `__main__.py` 解析 CLI、构造 `RuntimeContext`、构建前端，随后 `asyncio.run(App(ctx).run())`；返回后由 App 解除关闭硬截止 watchdog。
4. `main.py::App` 只负责创建唯一 `Application`、平台信号处理（统一经 `RuntimeSystem.request_shutdown`）、等待关闭事件与退出码映射；`run()` 在 `application_start()` 返回后按原控制流调用同步方法 `register_signal_handlers()` 注册 SIGINT/SIGTERM，方法内部通过 `Application.current().get_system(IRuntimeSystem)` 获取运行时系统，保留 Windows 的 `signal.signal` 回退及原异常处理；不再持有 Gateway 实例、第二份关闭事件或各子系统清理逻辑。
5. `Application` 继承 `AsyncArchitecture`，`start()` 串行登记21个 System 接口槽位（含 `ILoggerSystem`），登记顺序不要求按依赖排列；graphlib 仅校验依赖图完整性，实际唤醒由 framework 在依赖就绪后完成。其余20个业务 System 接口通过 `ILoggableSystem` 间接继承 `AsyncSystem`，自动声明 `ILoggerSystem` 依赖。注册失败进入同一 Logger 根节点级联回收入口并传播；全部注册完成后获取 Runtime，调用 `mark_running()` 并激活 Cron，输入接收才开放。`AgentspaceService` 的垃圾桶恢复与 watcher 在 `virtual_awake` 完成，启动失败直接传播（D2）。
6. `GatewaySystem` 启动 uvicorn，监听 `WS /ws/chat`、REST API 与 Agentspace SSE。聊天页的 Agent 舞台层、会话网页和会话聊天区自定义样式复用各自已有的会话 WebSocket接收 typed `agentspace_event`，不再建立额外 SSE；独立 Agentspace 编辑器继续使用一条 SSE。`server.py` 只保留 `build_router_app(gateway)` 工厂；`gateway/apis/` 按职责声明91个API端点组件实例，启动时按类型发现并交给 `GatewaySystem.display_apis` 统一绑定与按优先级登记（92条路由注册，文件GET/HEAD共用一个组件），运行实例、组件、socket、serve 任务与 ready 事件均由 `GatewaySystem` 持有；启动前端口占用按退出 0 的普通业务拒绝（`GatewayPortBusyError`），bind 竞态失败属启动失败。
7. 用户连接后，`SessionManager` 创建新的 `ParentAgentLoop` 实例并绑定 `FrontendSink`。

关闭由 `Application.shutdown()` 单一协调任务执行（重复请求等待同一任务）：

1. `RuntimeSystem.request_shutdown` 原子封闭新输入，记录首个关闭原因（失败永远优先于进化）；跨线程请求经 `call_soon_threadsafe` 唤醒主循环。
2. Gateway 封闭新业务（HTTP 503、WS 1001）但保留既有输出连接；SessionManager/SubAgentOrchestrator 冻结队列与 Inbox；CronRouter 停止安排 Timer；ToolRegistry/MCP 封闭新调用。
3. 停止各会话在途生成与工具调用，取消路由后台任务；解除待审批/提问等待。
4. 子Agent未消费 Inbox 落各自 History 并保存（临时Agent不持久化），未交接反馈经专用接口并入父会话关闭批次；主/多会话按 sequence 只落 History 一次，严格写盘，不触发模型、标题、摘要或旋转（D4/D5）。
5. History 刷新完成后才结束 SSE/WS（1001）与 uvicorn serve 任务。
6. 通过一次 `shoudown_system(ILoggerSystem)` 从 Logger 根节点级联注销：framework 先关闭依赖该根的业务 System，再移除 Logger 槽位并执行其关闭钩子；Application 不维护逆清单或逐个调用 `unregister()`。级联成功后使用 Runtime 局部引用封闭并等待最终资源清理；级联失败直接向外传播，不再执行其后的最终清理。最终清理错误保留在异常组中，不通过已注销的 Logger 或 Runtime 诊断入口补打。必要关闭失败以退出码1结束，绝不返回进化成功-1（D6）。关闭硬截止5秒由 RuntimeSystem 的 daemon watchdog 兜底，超时 `os._exit(1)`；成功路径由 `__main__` 在 `asyncio.run` 及其线程池结束后解除 watchdog。

Shell会话由 `Application.current().get_system(IShellManager)` 统一持有。Agent 通过五个 Shell 工具跨工具调用操作 Windows ConPTY；单条命令完成或当前回复结束不触发停止，未完成任务或后续可复用时保留 Shell会话，只有明确需要销毁整个 Shell 时才调用 `StopShell`。WebSocket 断线不停止，自动旋转迁移到延续会话，手动终结、永久删除、进化热交换与应用关闭时停止。Shell 输出仅由 Agent 拉取，前端资源抽屉只显示元数据与停止按钮。单个 Shell会话的原生 PTY 访问通过生命周期同步边界收敛，停止流程先等待 reader 收尾再关闭原生对象，并保留超时兜底日志；该防御性处理不等同于已确认 `0xC0000005` 根因。

2026-10-13 首次观察到待复现现象（来源：运行时日志）：手动终结主会话停止其遗留 Shell会话时，进程树终止后 ConPTY reader 线程持续阻塞于 `pty.read()`，未在 `SHELL_STOP_WAIT_SECONDS`（5 秒）期限内退出；`_stop_state_blocking` 按设计抛 `LifecycleFailure("Shell reader did not stop")`，经 `RuntimeSystem.record_failure` 放大为全应用 FAILURE 关闭（关闭协议 D6），fast仓库 进程以退出码 1 结束；force_init 启动时回退修复被禁用（fallback仓库 已与 origin仓库 同源），run.py 直接退出。同一失败实例在关闭日志的 ExceptionGroup 中多次嵌套出现，来源是停止任务复用、`_cleanup_failures` 聚合与 `RuntimeSystem.failures` 记录的叠加，属日志表现而非多个独立失败。该行为属停止流程超时兜底的设计内放大，reader 阻塞根因（pywinpty ConPTY 管道读行为）未确认，等待复现后再评估是否收窄此类清理失败的影响面，当前不改代码。

2026-10-16 再次观察到同类 reader 退出超时（来源：用户提供的运行时日志）：主会话 `91c8567f965b` 显式调用 `StopShell` 停止 Shell `384128d6e160`，03:50:39.193 开始停止，约 5 秒后出现 `Shell reader did not stop`，按既有 `record_failure` 路径请求全应用失败关闭；force_init 禁用 fallback，最终退出 1。对照本次工具对象化改动，ShellManager、生命周期公共实现与等待常量均未改变，StopShell仍await原handler，属于迁移前已记录故障的再次出现，而非新后处理阶段触发；底层阻塞/EOF原因仍未确认。已在 `system/shell_manager.py::_stop_state_blocking()` 的 reader 等待处登记 TODO，后续调查 pywinpty/ConPTY 读取的安全唤醒及释放顺序，当前只补注释，不改失败传播或放宽超时。同一停止任务及清理失败的重复聚合解释了多层异常组，不据此判断为多次独立停止故障。

主会话永久删除使用进程内删除中标记封闭并发恢复：Gateway 先使现有 WebSocket失效并停止子Agent，再回收活动回复、运行时 Loop、消息队列、客户端信息和 Cron 注册，最后删除持久化索引/目录及附带资源。已建立连接以 WebSocket 4004关闭码停止旧 ID重连；握手前拒绝通过会话状态接口二次确认。显式恢复已经删除或删除中的 ID不会创建随机新会话，当前前端固定切换到“随意聊聊”。

进化流程：

1. Agent 通过工具链读取 `fork:` 命名空间中的源码，修改后写入 `slow_agent_space/`。
2. 调用 `validate_code` / `validate_frontend` 完成语法与构建验证。
3. 调用 `evolve_code` 完成深度验证；通过只在本次工具调用登记调用级进化意图（`ToolContext.request_evolution()`），`finalize_evolution` 不再直接修改运行器。
4. 所属 Loop 的 `store_tool_result` 在该工具结果严格保存成功后才消费意图并调用 `RuntimeSystem.request_shutdown(EVOLUTION)`；保存失败不产生进化成功。请求之后立即停止后续模型/工具，未执行的 tool_calls 补现有中断占位。
5. `run.py` 执行 `fast -> .fallback` 备份、`slow -> fast` 交换，重启 agent。
6. 若进化后运行出错，进入 fallback 模式，由 `.fallback/` 修复 `fast_agent_space/`。

---

## 异常定义包与集中迁移（2026-10-30，当前权威约定）

origin仓库所有自定义异常（含内部控制信号）只在 `origin_agent/entity/error/` 定义，按 `abstract.py`、`entry.py`、`gateway.py`、`session_export.py`、`subagent.py`、`system.py`、`util.py` 划分职责。公共类型在 `__init__.py` 显式导出，调用方统一 `from entity.error import X`；私有 `_SourceUnavailable` 仅从 `entity.error.session_export` 显式导入，不公开。标准库和第三方异常继续从原来源导入。本包不依赖具体业务实现或 Application，不引入统一捕获器；定义约定与完整模块地图见 [entity/error/DEV-README.md](origin_agent/entity/error/DEV-README.md)。

异常保留原 Exception 家族、构造、字段和异常链，不强行改 BaseModel，不改抛出/捕获策略、重试、HTTP 映射或快速失败与只崩溃软件语义。`ToolInterrupted`、连接终止哨兵等控制信号同样纳入；`SessionExportError` 是唯一公共导出基类，entry/system/gateway 使用的全部导出子类保持同一族。业务模块继续负责分类、抛出、捕获与必要资源释放。

`system/agentspace/errors.py` 已删除，纯转发 `system/lifecycle_errors.py` 已删除；原业务模块不再是异常定义位置或兼容导入入口。本节覆盖历史章节中“异常定义在所属业务模块”及旧 util/LLM/导出定义位置说明，历史记录不全量改写。异常不进入 easysave 或 typeref，持久化模型、存储 key、System 槽位与装配不变。

用户应停机后完整部署新包与全部调用方并重启进程，避免混用旧模块缓存中的异常类。`run.py` 合并复制不会自动删除目标侧旧文件，`force_init` 对 fast仓库亦如此；应保护本地进化修改后按部署范围定向处理残留，不删除整个业务包或运行时根目录。开发助手AI不读取、搜索或操作 workspace代码。本次仅源码迁移与文档同步，未运行测试、实际导入、构建、校验或应用，运行验收由用户执行。

## 模块地图

| 模块 | 职责 | 详细文档 |
|---|---|---|
| `entry/` | Agent 主循环与抽象：`BaseAgentLoop`、`ParentAgentLoop`、`ColloquyLoop`、`MultiAgentLoop`、`LoopSessionManager`、`AgentSink`、`ToolExecutor`、`StreamConsumer`、`SessionMessageQueue`（会话级消息队列）、`tool_execution.accept_tool_batch`（工具批次接收声明）、`tool_post_dispatch.ToolPostprocessor`（工具结果提交后统一后处理） | [entry/DEV-README.md](origin_agent/entry/DEV-README.md) |
| `subagent/` | 子代理编排与生命周期：`SubAgentOrchestrator`、`SubAgentLoop`、`TaskAgentLoop`（临时Agent：无系统提示词、无持久化、纯文本回复即终止） | [subagent/DEV-README.md](origin_agent/subagent/DEV-README.md) |
| `gateway/` | WebSocket / HTTP 网关、消息路由、会话管理 | [gateway/DEV-README.md](origin_agent/gateway/DEV-README.md) |
| `buildin_tools/` | 内置工具的五个子包（`tools/`、`extools/`、`multiagenttools/`、`automation/`、`browser/`）及随包 BrowserSystem、共享构造逻辑 | [buildin_tools/DEV-README.md](origin_agent/buildin_tools/DEV-README.md) |
| `component/` | MCP 管理入口、Cron 路由与任务模型、动态端点服务；审批已迁入 system/approval，尚未完成 Component 专用整理 | [component/DEV-README.md](origin_agent/component/DEV-README.md) |
| `abstract/` | 抽象层：LLM 客户端、对象工具注册表（`BaseTool`/`BaseToolSet` 工具集元数据与渐进式加载）、AST 发现、技能、插件、MCP 客户端 | [abstract/DEV-README.md](origin_agent/abstract/DEV-README.md) |
| `frontend/` | React + Vite + TypeScript 前端 | [frontend/DEV-README.md](origin_agent/frontend/DEV-README.md) |
| `system/` | 基础设施：`Application`、`RuntimeContext`、沙盒、会话存储、生命周期、审批系统（`approval/`）、业务提示词组装与 LSP（`lsp.py`） | [system/DEV-README.md](origin_agent/system/DEV-README.md) |
| `util/` | 前置辅助模块：路径、模板读取、文本/元数据解析、转换、日志、包管理器检测与原子文件操作 | [util/DEV-README.md](origin_agent/util/DEV-README.md) |
| `evolve/` | 进化系统：代码交换与验证 | 见下文 |
| `entity/` | 常量、异常与消息体系：`error/`（异常定义包）、`puretype/`（消息前纯类型）、`messages.py`（`BaseMessage` 体系）、`puretype_after/`（消息后纯类型），以及 `constant/`（按职责拆分的全局常量包，`__init__.py` 统一导出） | [异常定义包](origin_agent/entity/error/DEV-README.md)及相关模块文档 |
| `templates/` | Prompt 模板 `.txt` 文件与模式切换（含 `modes/`、`multiagent/`、`subagent/`、`approval/`、`evolve/`、`llm/`、`messages/` 子目录） | 见 `system/prompt.py` |

前端布局约定：`Layout` 以 `.app-layout` 纵向排列 28px 结构性常驻 `Header` 和 `.app-body`；`.app-body` 横向承载左侧导航栏与主内容区，右侧 Tab 栏由可滚动图标区和固定底部控制区组成。顶部栏主徽章的右侧边缘与右侧 Tab 栏的左边界对齐，连接健康灯在主徽章右侧与屏幕右缘、顶部栏底边围成的矩形中心。命令菜单位于右侧 Tab 栏底部，审批模式入口位于聊天 Tab 输入栏右侧操作区，顶部栏不再使用浮层热区或 56px 顶部安全区。详细组件、样式与人工验收边界见 `origin_agent/frontend/DEV-README.md`。

初始引导由前端 `features/onboarding/useOnboardingTour` 统一管理：开屏完全退场、会话就绪且无阻挡交互后首次展示，保留旧完成标记，旧用户不因升级自动重看；命令菜单提供“重新查看引导”。十一项步骤覆盖当前布局、模型配置三个分页、输入栏右侧审批入口和全部十二个 Tab（含目标与活动大盘）。展开目标只使用临时展示状态，不写导航栏偏好或业务数据；会话变化/断线/锁定/待交互等中断不标记完成，准备失败有有限等待及明确通知。本次只完成源码和只读审阅，运行验收由用户执行。

---

## 端到端数据流

```mermaid
sequenceDiagram
    participant FE as 前端 (React)
    participant GW as gateway/apis/websocket/chat.py
    participant MR as gateway/message_router.py
    participant SM as gateway/session_manager.py
    participant PAL as entry/parent_agent_loop.py
    participant FS as entry/agent_sink.py (FrontendSink)
    participant LLM as abstract/llm/ (BaseLLMClient)
    participant TR as abstract/tools/registry.py
    participant APP as system/approval/

    FE->>GW: WS user_message
    GW->>MR: MessageRouter.route()
    MR->>SM: route to ParentAgentLoop
    SM->>PAL: process_message()
    PAL->>PAL: append_user_message, build system prompt + hooks
    PAL->>LLM: chat_stream(BaseMessage[])
    LLM-->>PAL: StreamChunk (text delta / tool_calls)
    PAL-->>FS: emit_stream_delta / emit_tool_call
    FS-->>FE: typed stream_delta / tool_call JSON
    PAL->>TR: async_dispatch(execution)
    TR->>APP: request_approval (if needed)
    APP-->>PAL: approval decision
    PAL->>PAL: append tool result, continue loop
    PAL->>TR: async_postprocess(execution) (after committed)
    PAL-->>FS: emit_stream_done
    FS-->>FE: typed stream_done JSON
```

主要阶段说明：

- **消息接收**：`gateway/apis/websocket/chat.py` 的 `ChatWebSocketAPI` 通过 WebSocket 接收 `user_message`，`gateway/message_router.py` 在路由内同步完成目标校验并登记输入记录，再由 `GatewaySystem.spawn_work` 启动准备任务，交给 `SessionManager` 分配到对应 `ParentAgentLoop`。
- **上下文组装**：`entry/agent_support/messages.py` 加载钩子与 system prompt，将钩子返回的上下文扩展块和历史消息组装成 `BaseMessage` 列表。
- **流式生成**：通过 `abstract/llm/` 抽象层的 `BaseLLMClient.chat_stream()` 调用大模型（具体后端由 `custom_llm_client/` 插件提供），`ParentAgentLoop` 实时解析 `StreamChunk` 中的文本增量与工具调用。正式 `create_llm_client()` 统一返回 `EmptyResponseRetryClient` 装饰器：正文零长度且无工具调用的正常返回最多尝试3次（初次+2次，等待1秒/2秒），耗尽通过现有错误出口结束，不写空assistant；纯工具调用合法，网络/认证/解析错误、取消和关闭失败不由这层重试。流式正文/思考/工具增量实时透传，失败空尝试的usage与结束原因不作为完成；各尝试的思考在同一流中连续展示但不加入重试输入。已有工具参数片段而无完整调用且无正文时明确失败、不重播。子Agent、临时Agent的非流式调用与辅助模型同样适用；模态探针持续空会整体失败且不写能力缓存，审批持续空不放行。该预算独立于Provider/SDK已有网络重试，实际HTTP次数和耗时可能更多，详细边界见 `abstract/DEV-README.md`。仅完成源码与只读审阅，未运行校验或启动应用，等待用户人工验收。
- **工具执行**：工具来源为 `BaseTool` 子类，各模块以顶层固定名称 `TOOLSET` 声明 `BaseToolSet`；`ToolRegistry` 直接持有 `BaseTool` 对象，模型返回的整批 tool calls 在写入 assistant 消息前经 `accept_tool_batch()` 按每个工具的 `accepts_following_calls` 声明截断，后续调用不审批、不执行、不配对并向前端发送 `tool_calls_discarded`。`ToolExecutor` 在审批前做前置快速拒绝，`async_dispatch(execution)` 执行工具调用前的 `before_handle` 与工具主体 `handle` 并写回 `body_executed`/`body_completed_normally`/`result`/`state`；工具结果写入 History 后，`ToolPostprocessor.after_committed()` 对已提交调用调用工具调用后的 `after_handle`。工具集加载检查在分发中统一拦截未加载工具（工具对象与四阶段执行已按任务文件 v8 实施并静态复核，完整任务复核与用户验收仍待完成）。主会话 safe 始终免审批，write 在手动模式也直接执行；dangerous 在手动模式由用户审批，write/dangerous 在脱手模式由审批模型审批，非 critical 可由参数匹配的白名单放行；critical 在手动/脱手模式均由用户审批，YOLO 则全部免审批（`system/approval/`，不改变工具权限与执行校验）。工具定义按会话已加载工具集动态生成（渐进式加载），首轮只加载 `core` 工具集，其他工具集通过 `LoadToolset` 按需加载。手动/脱手/YOLO 模式由 Application持有的 ApprovalSystem 内唯一的 `ApprovalModeStore` 按主会话缓存，并将 `SessionApprovalModeState` BaseModel直接交给 easysave保存到 `approval_mode.es`；Gateway连接时读取恢复后的服务端权威值，前端不持久化该模式。
- **前端推送**：实时事件（流式文本、工具调用、工具结果、任务进度、子代理更新）通过 `FrontendSink` 经 WebSocket 推回前端。正典聊天历史不再在连接时整体回放：Gateway 先发送 typed `history_sync` 元数据，前端再通过 REST 取得全历史骨架与可见范围的历史内容页；`History` / `history.es` 仍保持整体存储。工具请求和匹配结果在前端以每个 `tool_call_id` 一张工具调用卡片显示；工具结果内部 `_meta` 与 `_queued_messages` 不作为普通 JSON 正文展示，分别通过耗时元数据和 `embedded_messages` 独立渲染；孤立结果保留降级行。聊天页会话视觉所需的 Agentspace 变化也通过同一会话 WebSocket的 typed `agentspace_event`推送，页面内事件总线扇出到三个视觉 hook；独立 Agentspace 编辑器仍使用 SSE。会话状态预检、History骨架和历史内容页具有15秒硬截止；超时显示持久通知，并在 WebSocket可用时以不进入 History 的脱敏 `client_diagnostic`记录 Gateway warning。

- **流式事件类型边界**：`StreamConsumer` 将 `ToolCallRequest` / `ToolCallDelta` 实例直接传入 `IAgentSink`；`FrontendSink` 构造 `StreamDeltaEvent` / `StreamDoneEvent`，仅在 `_send_stream_event()` 中序列化一次。工具增量是 WebSocket顶层对象，计时元信息保持 `MessageMetrics` 类型，不再经过内部 JSON往返或前端 `JSON.parse(content)`。两种事件在前端组成按 `type` 区分的联合，并在接收边界验证结构。Gateway未使用的字符串事件回调和启动注册已移除，其他非流式协议保持不变；部署时前后端同步更新并刷新旧页面。

- 前端主聊天区使用全历史骨架 + 历史内容页：Gateway 进程内 `History` 仍是正典对象，连接与轮次结束仅通过 `history_sync` 宣告消息数，正文按 History 索引范围读取。前端以 Virtuoso 只挂载可视行；工具调用请求与匹配的工具结果按 `tool_call_id` 合并为同一工具调用卡片，实时 user/assistant/tool/system 行都通过明确的 `live_id → history_row_id` 关联提升到正典位置，只有完成交接的行才从实时尾部清理。
- 主聊天区被动追底由 `useChatScrollController` 统一协调：实时提交、正典交接的布局提交和列表总高度变化只提交可取消的单帧追底请求，执行时以 Virtuoso scroller 的物理底部为唯一锚点；最新流式消息超过视口时不定位到消息顶部。用户主动滚动、主动改变消息高度或会话状态离开 `following` 时取消待执行追底；`atBottomStateChange(false)` 不独立触发反馈循环。物理指标继续驱动底部状态、自动追底和显式回底动作；回到底部按钮由 `ChatArea` 挂载时常驻，不受内容数量、初始化、物理离底或 `followMode` 控制。异步回底按动作序号和会话代际取消，过期请求不得接管新操作。
- 快速滚动占位沿用 Virtuoso 原行高度，避免展开长消息在正文与占位之间切换时发生高度跳变。无 History 索引且非业务状态的握手欢迎文本仅作为连接通知，不进入聊天 Footer；其他系统消息及顶部连接状态保持不变。
- 流式结束时位于聊天视口内的普通长回复保留展开；后端在存入 History 后、对应 `history_sync` 前通过 `system.stream_meta` 发送 `stream_id`、History 索引和可选 `live_history_links`权威关联，前端在 skeleton 已包含目标行时先提升到正典位置，REST 内容页到达后覆盖临时内容并原子传递展开选择。缺失关联时保留实时行并记录诊断，不按正文或顺序猜测。
- 主聊天区右侧为轮次导航条（`RoundNavRail`）：每条目对应一条 Role 为 `user` 的展示行，点击跳转到该消息（目标消息顶部落在视口中部略偏上），当前轮高亮并自动保持可见；骨架 user 行由后端投影附带 `content_excerpt` 摘要。本地性能遥测由右侧 Tab 栏底部的命令菜单手动启用，默认关闭且不上传消息正文。
- 右侧 Tab 栏底部的命令菜单提供 system 角色用户消息显示开关，默认显示并保存为浏览器全局偏好。关闭时仅隐藏 Role 为 `user` 且角色名为 `system` 的消息，覆盖主聊天历史/实时行、子会话及工具结果嵌入消息；轮次导航条和分页/滚动定位使用过滤后的展示行顺序，完整 History、原始索引、正典交接与模型上下文保持不变，系统状态和错误提示不受影响。

---

## 子代理与多代理系统

Evolve Agent 内置两套多代理运行时：

### 子代理模式（SubAgent）

- `subagent/orchestrator.py` 的 `SubAgentOrchestrator` 是 framework `AsyncSystem`，按父会话维护子代理上下文；它通过 `SessionManager` 查询真实父会话，不再依赖启动用 Loop。子Agent输入由 `InputDeliveryBuffer` 记录，停止先等待任务收尾再刷新Inbox和保存普通子AgentHistory，反馈经 `SubAgentFeedbackDelivery` 一次性交接。
- 每个子代理是独立的 `SubAgentLoop`（继承 `BasePrivateChatAgentLoop`），拥有独立的 LLM 配置与历史；启动过程登记启动状态，不设置活跃数量上限，显式历史加载失败会拒绝启动并回滚，不会静默从空历史继续。
- `subagent/profile.py::CharacterProfileResolver` 每次动态扫描 `ws:characters/roleplay/` 与 `ws:characters/task/`，从 `profile.md.meta` 的 `[llm_profile]` 解析当前 LLM Profile、读取 `[description]` 简介，并按 `[profile]` 的多行逻辑路径加载多个独立系统提示词；角色名称跨类型全局唯一。主Agent系统提示词每次构建时注入当前可运行角色的名称、类型和简介。
- `buildin_tools/multiagenttools/` 提供动态发现、启动、对话、审批、停止和列表工具，不再提供显式注册工具。
- 子代理的工具可见性由 `availability` 位掩码控制：通常只能看到标记为 `SUBAGENT` 或 `EVERY` 的工具。
- 审批结果和子代理输出会周期性注入父 Agent 的消息循环。

详见 [subagent/DEV-README.md](origin_agent/subagent/DEV-README.md)。

### 临时Agent（TaskAgent）

- `RunTaskAgent` 只接收单个 prompt，并在调用发生时取得父主会话活动 LLM Profile的非持久化深快照；后续 Profile切换或编辑不影响已经启动的临时Agent。
- 临时Agent无系统提示词、无历史持久化，产生纯文本结果后立即终止；不设置临时Agent数量上限。
- 工具范围严格为“已加载工具集 ∩ `TASKAGENT` 可用范围 ∩ `safe` 危险等级”，定义生成和执行期均校验，因此不会进入审批流程。
- 初始工具集状态默认从 `core` 开始；符合相同权限交集的 `LoadToolset` 可以加载其他工具集，但加载本身不扩大授权范围。

### 多 Agent 协作模式（MultiAgent）

- 通过 `enter_multi_agent` 工具切换，不可逆。切换后所有用户消息由 `MultiAgentLoop` 处理。
- 所有参与 Agent 共享同一份对话历史，每条用户消息触发一轮并发响应。
- Agent 可在回复中通过 `response_characters` 指定下一轮的响应者，按轮次级联直到无人指定或达到最大深度。
- `MultiAgentWorker` 是单个 Agent 的一轮响应执行器，由 `MultiAgentLoop` 创建并聚合 token 统计。
- 多 Agent 模式下 multiagent 工具集被禁用。

### Colloquy（随意聊聊）

- 内置的固定闲聊会话（session ID `____buildin_colloquy__`，常量 `COLLOQUY_SESSION_ID`），启动时由 `main.py` 调用 `SessionManager.ensure_colloquy_session()` 确保存在，不出现在普通会话列表中且不可删除。
- 由 `entry/colloquy_loop.py::ColloquyLoop`（继承 `ParentAgentLoop`）处理，仅暴露白名单工具集（`COLLOQUY_TOOLSET_WHITELIST`，filesystem/core/shell/python 等，不含进化工具），超长历史按 `COLLOQUY_COMPRESS_RATIO` 滑动窗口压缩为摘要。

---

## 路径沙盒

所有文件操作必须使用逻辑路径前缀，禁止裸路径、`..` 遍历和绝对路径。

逻辑路径的格式为 `命名空间:相对路径`：路径段之间统一使用 `/`，但路径不能以 `/` 或 `\` 开始或结束，也不能包含 `\`。目录路径同样不使用末尾斜杠，例如使用 `ws:reports/2026`，不要使用 `ws:reports/2026/`。文档中的目录示例有时以末尾 `/` 表示“这是一个目录”；该写法只是说明性记号，不能原样作为文件工具的 `path` 参数。

这样限制是为了让同一个物理路径只有一个逻辑表示。`ws:reports` 和 `ws:reports/` 在 Windows 文件系统中可能指向同一目录，但会成为不同的逻辑字符串，导致 Agentspace 文件锁、路径比较、文件变化事件和文件修改记录出现不一致。反斜杠属于 Windows 物理路径语法；禁止它可以避免 `ws:reports\2026` 与 `ws:reports/2026` 产生两个逻辑表示。不自动删除末尾斜杠或把反斜杠转换成正斜杠，格式错误按快速失败处理。

> 下表映射目录所涉 workspace 内部名为**默认配置名**，实际由 config.py 参数决定（`slow_agent_space_path`、`agentspace_path_name` 等）；`.fallback/` 为硬编码固定名。权威映射见 `system/sandbox.py::namespace_bases()`。

| 前缀 | 映射目录 | 模式 | 用途 |
|------|----------|------|------|
| `fork:` | `workspace/slow_agent_space/` | fast | 读写进化代码 |
| `ws:` | `workspace/agentspace/` | fast / fallback | 通用 I/O |
| `fix:` | `workspace/.fallback/` | fallback | 修复目标 |
| `skills:` | `skills/` | fast / fallback | 技能读写 |
| `third:` | `third/` | fast / fallback | 第三方子模块（只读） |
| `custom_hooks:` | `custom_hooks/` | fast / fallback | 自定义钩子（只读） |
| `custom_llm_client:` | `custom_llm_client/` | fast / fallback | 自定义 LLM 客户端（只读） |
| `custom_tools:` | `custom_tools/` | fast / fallback | 自定义工具（只读） |
| `custom_mods:` | `custom_mods/` | fast / fallback | 功能指导原文件（只读；正式加载仍使用 RecallMod） |
| 用户定义的动态前缀 | 用户授权的规范化绝对目录 | fast | 全局共享；每项为工具层只读或读写 |

fast 模式的动态沙盒空间由 Application 持有的 Sandbox 单例统一管理，配置直接以
`DynamicSandboxSpaceData` 根对象保存到 `RuntimeContext.workspace/dynamic_sandbox_spaces.es`，
不属于 `ws:`、会话或 LLM Profile。目录可暂时不存在；不存在时配置保留但该空间
不可读写，目录恢复后自动恢复。所有 Agent 共享动态映射；只有普通模式和多Agent模式
主Agent可在加载 `sandbox` 工具集后，通过 critical 的 `AddSandboxSpace` /
`RemoveSandboxSpace` 修改。用户也可从所有会话的右侧 Tab 栏打开动态沙盒空间 Tab，
通过 REST 接口直接查询、创建、更新和删除配置；更新不通过删除后重新添加，空间名称不可修改。
随意聊聊会话只能使用已有空间，临时Agent无动态空间提示词。
动态只读权限与现有只读空间相同，仅约束标准 Sandbox 文件 API，并非 OS 级 ACL。

**没有 `self:` 命名空间** — agent 不能读取或修改自身运行时副本，进化完全通过 `fork:`/`fix:` 实现。

沙盒实现位于 `system/sandbox.py`（权限表 `_PERMISSIONS`，映射 `namespace_bases()`）。

---

## Agentspace 编辑器数据流

- 用户文件操作由前端 `agentspaceApi.ts` 调用 Gateway typed REST，再委托 `Application.current().get_system(IAgentspaceService)`；Service 负责路径校验、按目录优先自然排序、内容 SHA-256 版本与原子写。
- 前端本地版本计算优先使用浏览器原生 Web Crypto；远程普通 HTTP 部署下 `crypto.subtle` 不可用时自动回退到纯 TypeScript SHA-256 实现（`utils/sha256.ts`），结果与服务端 Python `hashlib.sha256` 完全一致，不改变版本/冲突流程。
- 用户删除进入 `ws:.trash/` 的事务垃圾桶；Evolve Agent `Delete` 的永久删除与审批语义保持不变。
- 内置 Agent 文件工具在明确接触 `ws:` 路径时登记回复轮次文件锁，主Agent、参与Agent、子Agent与临时Agent在各自回复收尾后释放。
- `watchdog` 把外部变化送入事件总线。独立 Agentspace 编辑器通过 `GET /api/agentspace/events` SSE 接收缓存失效信号；聊天页会话视觉通过已有会话 WebSocket的 `agentspace_event`接收同源事件，避免每个视觉功能建立长连接。两者都通过 REST 重新取得权威快照；依赖不可用时界面显示同步降级。
- 编辑器保存携带预期版本；冲突返回 HTTP 409，前端保留本地草稿并显示 Monaco 差异比较，禁止静默覆盖。
- Monaco Editor 和 DiffEditor 的 Web Worker 由 `services/monacoEnvironment.ts` 集中配置，应用入口在 React 渲染前初始化；Worker 通过 Vite `?worker` 打包为同源构建资源，远程普通 HTTP 部署下从当前应用地址加载。

---

## 扩展点

系统提供多个热扩展点，无需修改核心源码：

**文档边界**：DEV 文档和 README（包括 `custom_*` 目录自身的 README）只描述扩展机制、公共接口、加载流程和通用约定，不登记 `custom_*` 目录中的具体工具、客户端、钩子、模型或其专属参数、协议、行为及验收记录。教学示例须独立于当前扩展内容，不作为实际扩展清单。扩展专属常量和类型留在所属 custom 目录，origin仓库只提供通用接口。

- **自定义工具**：在 `custom_tools/` 目录下编写 `.py` 文件，声明顶层固定名称 `TOOLSET = BaseToolSet(...)`，其中持有 `BaseTool` 子类实例；导入只创建无连接、无 Application 查询的工具对象，`ToolDiscoverySystem` 按 AST 识别 `TOOLSET` 后交给唯一 `ToolRegistry` 注册并预热，导入期不注册、不取得运行时服务。
- **自定义 LLM 客户端**：在 `custom_llm_client/` 目录下编写 `.py` 文件，暴露 `create_llm_client(runtime_context, profile)` 工厂函数，返回 `BaseLLMClient` 子类实例。
- **自定义钩子**：在 `custom_hooks/` 下实现 `hook_tag_name()` 与 `hook_message()` / `hook_fixator()` 至少一个，返回上下文扩展块；可选 `hook_system_prompt()` 返回独立钩子系统提示词，每次适用Loop组装时收集，不执行消息回调或写入History。
- **本地模型**：在 `custom_models/` 下放置 `.gguf` 文件，可作为审批模型自动加载。
- **技能文件**：运行时 `skills/` 目录存放 `SKILL.md`，通过 `load_skill` / `list_skills` 工具加载。`pre-skills/` 提供参考模板。
- **插件**：`abstract/plugins/discover.py` 基于目录扫描插件，解析 `plugin.yaml`，启发式检测 provider 类型。
- **MCP**：`MCPSystem` 读取并校验 `mcp_config.json`，由 `MCPCore` 连接服务器并注册远程工具，远程与资源/提示词工具统一为 `MCPTool`，服务器元数据为 `MCPToolSet`；`component/mcp_tools.py` 以 `MCPRefreshTool` 与顶层 `TOOLSET` 声明 `MCPRefresh`。单 server 的配置校验失败或连接失败（含 401）只记录错误日志并跳过该 server 的工具注册，不中止应用启动、不影响其他已连通 server；失败原因在 `MCPSystem.status()` 与 `MCPRefresh` 结果的 `error`/`errors` 中可见。刷新在同名同集锁内用 `register_tool(MCPTool(...), replace=True)` 原子替换，只注销新集合中已消失的名称（含资源/提示词辅助工具）。OAuth 按 Provider 独立回调端口并显式持有 `MCPOAuthManager`，认证任务、HTTP 回调线程与 401 dedup 均有完整归属；stdio 进程由 `MCPStdioTransport` 直接持有真实句柄和独立 cleanup task，不猜测宿主 PID。关闭时 `close_admission` 拒绝新工作，`stop_calls` 确认请求/连接任务实际退出，`shutdown` 等待 OAuth、stdio、cleanup 全部完成后才释放；资源未退出不伪装成功。`abstract/mcp/schema.py` 在注册和 sampling 的 provider 边界规范化工具参数 schema。
- **会话变量池**：`ws:sessions/<主会话ID>/variables/`中的数字/字符串JSON标量与同级.meta，文件是唯一真相。ReadSessionVariables在filesystem工具集safe全量读取，与只读会话变量Tab的REST共用解析服务；Tab位于媒体输入后，注册表共十一项（含活动大盘）。meta支持label/description/min/max/integer/percent/display，percent=true仅显示×100，约束违规保留真实值。AgentspaceService持有无缓存叶服务，不新增System、watcher或WS类型。自动旋转/单源分支独立复制，多父合并按sources/<父ID>分组；捕获/复核受预算限制，无法完整继承时明确拒绝并要求修复，来源不提前归档。普通子Agent保留旋转前父ID，晚到写入不自动同步；读改写非原子，主Agent统一结算，重新生成不回滚，删除会话后文件保留。池限512变量/4096节点/16层/单文件64KiB/逻辑512KiB/响应1MiB/2秒软截止，继承另有512KiB复核额度。右侧会话变量 Tab 使用同一会话 Tab 能力探测；存在变量条目或可展示问题时启用，普通空目录或无问题的普通 `.meta` 不启用，完整变量池仍在进入 Tab 后读取。
- **Agent 舞台层**：会话级背景渲染层，位于聊天区背景之上、聊天气泡之下。Agent 通过 `ws:sessions/<session_id>/stage/` 目录写入 `index.html` 及图集/动画资源，前端以透明 iframe 渲染，默认鼠标穿透。`Layout` 统一管理舞台层探测并订阅聊天 WebSocket扇出的 Agentspace事件，AgentStageLayer 只负责渲染；`stage/index.html` 是部署提交标记，资源应先写、入口最后写，只有入口文件的新内容版本经 1 秒安静窗口后重建 iframe。`resync` 和非入口资源变化不会重置正在运行的舞台。独立于会话网页 `site/`。系统提示词通过 `build_session_stage_block()` 注入。
- **会话网页**：独立于 Agent 舞台层的完整网页预览。Agent 通过 `ws:sessions/<session_id>/site/` 部署 `index.html` 及引用资源；前端提前用 HEAD 探测入口并监听聊天 WebSocket中的该目录 Agentspace事件，部署完成后启用右侧会话网页 Tab。首次点击该 Tab 后才创建 iframe、加载网页正文及引用资源，悬停/仅聚焦不触发加载；同会话切 Tab 保留网页，切会话、返回原会话或刷新页面后重新等待点击。首次激活后资源连续变化仍等待 1 秒安静窗口后热刷新 iframe，隐藏 Tab 也可刷新；入口文件或整个目录被删除/移走后禁用 Tab 并回聊天，已激活的同会话重新部署后可自动重建 iframe。未激活会话部署/更新只改变探测状态，不创建 iframe。
- **会话聊天区自定义样式**：会话级聊天区 CSS 覆盖层。Agent 通过 `ws:sessions/<session_id>/chat-style/index.css` 写入 CSS，前端探测并经 PostCSS 作用域处理后注入 `<style>` 标签，仅作用于 `.chat-area` 聊天区。禁止 `@import`，允许 `@font-face`（`ChatStyle-` 前缀）和 `@keyframes`。CSS 缺失、超限（256 KiB）或作用域处理失败时恢复默认样式。用户可通过右侧 Tab 栏底部命令菜单独立暂停 Agent 舞台层和聊天区自定义样式。系统提示词通过 `build_session_chat_style_block()` 注入。

---

## 基础设施与未拆分模块

- **会话视觉资源重定向**：`stage.meta`、`site.meta`、`chat-style.meta` 的 `[redirect]` 由 Gateway 服务端单层解析，稳定入口用 HTTP 307 指向有效逻辑目录；非法配置静默回退，前端 Hook 只消费最终 URL并自动刷新。
- **会话视觉资源状态**：会话 status REST 经公开服务接口读取的非持久化 `visual_resources`，包含 stage/site/chat_style 的状态、源目录、有效目录、重定向标志和错误原因，不写入 History 或会话索引。

### system/

- `system/application.py`：`Application` 进程级唯一单例（继承 `AsyncArchitecture`），通过 `Application.current()` 访问。`start()` 用 graphlib 校验依赖图后按固定拓扑顺序串行注册全部 20 个 System，全部唤醒后 `mark_running()` 并激活 Cron；`shutdown()` 是唯一关闭协调任务，先业务停止与 History 提交，再按逆拓扑 `unregister`（RV10 顺序），失败合并上抛并保留 RuntimeSystem 失败记录。`Application` 不保留服务镜像字段，也不暴露 `runtime_context` 属性；各业务系统经类型化 `app.get_system(IRuntimeSystem).context` 取得唯一 `RuntimeContext`。
- `system/runtime.py`：`RuntimeSystem`（`AsyncSystem`），持有唯一 `RuntimeContext`、应用状态、输入接收同步边界、跨线程关闭请求与失败记录；还持有进程级**主Agent角色名**（启动时从 `ws:SOUL.md.meta` 的 `[character_name]` 读取，缺失回退到 `DEFAULT_MAIN_AGENT_CHARACTER_NAME`，运行期由 `RefreshIdentity` 工具刷新）。`context` 为只读属性；完整应用装配在 P22 完成，中间阶段代码不具备启动条件。
- `system/character_avatars.py`：角色头像映射的纯函数组装（非 System、无缓存）。`collect_character_avatars()` 实时读 `ws:SOUL.md.meta` 与 `ws:characters/roleplay|task/*` 的 `[avatar]` 键，产出「角色名 → /files URL」条目（`CharacterAvatarsResponse`）；仅校验可读、是文件与 ≤`AVATAR_MAX_BYTES`（5 MiB），不限扩展名。Gateway `GET /api/characters/avatars`（no-store + `to_thread`）调用；声明无效仅条目级 error，不阻断。
- `system/approval/system.py`：`ApprovalSystem` 通过 `IApprovalSystem` 装配，依赖 RuntimeSystem、LLMProfileStore，持有唯一模式Store、后端管理器和白名单Store。类型化入口是 `Application.current().get_system(IApprovalSystem)`；模型审批作为请求级任务等待，生命周期及清理失败继续传播，原21个接口槽位与关闭准备不变。完整约定见[审批系统开发文档](origin_agent/system/approval/DEV-README.md)。
- `entry/agent_sink.py::FrontendSink`：已继承 `AsyncSystem` 与 `AgentSink`，依赖 RuntimeSystem；无参构造，`virtual_awake` 取得 RuntimeSystem 并创建 TaskOwner。`Application.frontend_sink` 属性已移除，全量引用迁移为 `get_system(IFrontendSink)`。发送与交互属请求级操作：新交互（审批/提问）只在 RUNNING 接收，既有结果与 History 回显在 STOPPING 仍允许到关闭输出，发送期限不超过 `SHUTDOWN_SEND_TIMEOUT_SECONDS`（1秒）；网络断线/发送超时不回滚 History，模型构造/序列化错误与内部错误传播。`cancel_pending_interactions` 同步解除所有待审批/提问 Future；`close_all_connections` 以标准 1001 关闭所有连接，结束连接前等待/取消真实发送任务及交接，不把自身登记进同一 Owner 再等待；`close_session` 保留永久删除 4004 语义。所有原 emit 签名与消息协议保持不变，typed stream boundary 不退化。`ParentAgentSink` 不作为 System，转发经 `get_system(IFrontendSink)` 取得唯一实例。
- `system/approval/mode_store.py`：由 ApprovalSystem 持有的唯一会话级审批模式存储。按会话惰性读取 `approval_mode.es`，在 load 前用 contains 确认 easysave `v1` key，并通过 `entity/typeref.py` 的 stable type token重建 `SessionApprovalModeState`；业务 `RLock`保护缓存事务，easysave负责路径锁、前置 `.bak`、同目录临时文件与原子替换。模式变更先更新内存再尽力保存，写入失败不回滚；损坏、缺 key或类型错误回退手动模式。新建、单源分支、多父合并产生的主会话统一初始化为手动模式；上下文超限产生的自动延续通过 `inherit_session()` 继承来源模式。归档保留，永久删除随会话目录清理。
- `system/agentspace/`：Agentspace 编辑器后端业务包。`AgentspaceService` 已注册为 framework `AsyncSystem`（依赖 `RuntimeSystem`、`Sandbox`），由 `virtual_awake` 取得依赖并完成原 start 工作（绑定 EventHub、恢复垃圾桶、启动 watcher）；持有 `visual_resources: SessionVisualResourceService` 只读叶服务。统一版本化 CRUD、用户垃圾桶、按 Agent 回复轮次持有的文件锁、文件变化 watcher、`AgentspaceEventHub`和用户变更摘要；Gateway 将同一事件总线适配为独立编辑器 SSE与聊天 WebSocket typed事件，内置工具通过该服务协作。watcher 启动失败不再降级（D2）。
- `system/llm_profile_store.py`：`LLMProfileStore` 已注册为 framework `AsyncSystem`（依赖 `RuntimeSystem`），无参构造，由 `virtual_awake` 取得 `RuntimeContext` 确定 agentspace 路径并加载 v2 根对象。Store 自身创建唯一的共享 `threading.RLock`，通过 `locked()` 上下文管理器暴露同一把锁，替代原 `Application.profile_lock`；SessionMetadataService、审批后端及 Gateway Profile CRUD 经此接口进入事务边界。仅支持 `llm_profiles.es` 的 `v2` key，直接持有并保存 `LLMProfileData` 根对象；Profile 间多模态分工、审批 Profile、全局元数据 Profile、工具链摘要 Profile以及图片/音频/视频三条全局多模态回退引用均使用根列表中的实例引用，Gateway 通过 `get_system(ILLMProfileStore)` 的单 Profile CRUD 和全局用途引用接口修改。写入先准备候选根、成功保存后提交共享内存，不再捕获任意异常做内存回滚；更新通过显式两阶段复制并重连引用图准备候选，提交保留原 Profile 实例身份和引用身份。删除可在同次根保存中清空审批/元数据/工具链摘要引用，但其他 Profile 与全局多模态引用仍阻止删除。不存在的文件允许初始化，已有文件缺 v2 key 直接失败；不启用未知存储字段跳过，缺失字段仍遵循 easysave/Pydantic 默认值语义。存储层保留外层临时文件原子替换，不做备份清理专属重试；Profile 文件与会话名称指针不构成跨文件事务。
- 前端模型配置抽屉通过“模型配置 / 全局配置引用”分页分别管理 Profile 定义和全局用途引用。模型定义按客户端、端点纵向分组，详情单项展开、先只读后编辑；切分页保留内存草稿，离开未保存配置时明确确认。会话待用 Profile 选择只在顶部栏修改，浏览器按会话独立保存名称；无本地覆盖时通过 `GET /api/sessions/{id}/llm-profile` 读取持久化指针及既有全局最近使用回退。选择本身不写服务端，发送到主会话或重新生成才提交；`resume` 保持后端当前配置。全局配置引用页还管理工具链摘要 Profile 与图片、音频、视频三条独立回退引用，状态分别经 `/api/toolchain-summary/profile`、`/api/modality/profiles` 和 `toolchain_summary_profile_changed`、`modality_profile_changed` 同步。旧浏览器全局选择不猜测迁移到任何会话。
- `system/session_metadata.py`：`SessionMetadataService` 已改为 framework `AsyncSystem`（依赖 `RuntimeSystem`、`LLMProfileStore`），无参构造，由 `virtual_awake` 取得依赖并创建本服务的 `SessionStore`。不创建独立 Profile 事务锁，原 `Application.profile_lock` 语义统一经 `LLMProfileStore.locked()` 访问同一把共享 RLock。全局元数据 Profile优先；未配置时按目标会话持久化的活动 Profile回退。统一生成标题、标签和摘要，并为分支、合并与自动旋转提供摘要保障。明确配置不可用时不静默回退。工具链摘要 Profile（`LLMProfileData.toolchain_summary_profile`）为 `CompressHistory` 和独立 `CompressToolChains` 折叠工具链生成紧凑链摘要（`generate_tool_chain_summary`），未配置时回退到目标会话活动 Profile；解析/校验/客户端创建与元数据共用 `_resolve_session_profile_fallback`、`_assert_profile_usable`、`_create_client_for_profile`，模板为 `toolchain_summary.txt` / `toolchain_summary_input.txt`。五个完整异步操作通过 `TaskOwner.run_request()` 登记，包含读取、模型调用、解析与必要写盘；普通请求异常交回原业务边界，用户取消不被误报为整个应用失败。首条用户消息自动标题经同步入口 `maybe_generate_first_title`（路由层判定无标题+非空文本后调用）：同一同步代码段内检查+登记 per-session 防重集合，`task_owner.create` 派发一次性后台任务（不套 run_request）；LLM 失败回退 30 字符截取，停机竞态静默放弃，`CancelledError` 传播，finally 对称清理防重。`close_admission()` 在 STOPPING 期间仍可封闭接收，`cancel_pending()` 等待实际任务及结果交接，生命周期/清理失败继续传播。关闭消息刷新不调用生成接口。
- `abstract/tools/registry.py`：`ToolRegistry` 已迁移为依赖 RuntimeSystem 的 AsyncSystem，模块级单例与兼容代理已移除。工具表直接保存 `BaseTool` 对象，工具集元数据直接使用 `BaseToolSet`；`register_toolset(toolset, merge=True)` 装载/合并声明，`register_tool(tool, replace=True)` 供 MCP 动态刷新原子替换，查询入口为 `get_tool`/`get_toolset`。`async_dispatch(execution)` 执行 before/handle，`async_postprocess(execution)` 在结果提交后托管 after，二者复用同一 TaskOwner 与真实同步 Future。异步工具通过 TaskOwner.run_request 托管；包含同步历史扫描、磁盘读取或 CPU 密集计算的工具应声明为同步工具，交给 ToolRegistry 的专用线程池执行，不能因为 handler 声明为 async 就在事件循环线程执行阻塞逻辑；同步工具由唯一执行器持有真实 Future，取消等待不删除仍在运行的线程登记。停止分发、请求取消、真实工作等待及线程池异步关闭分别核对结局，生命周期失败继续传播。
- `abstract/tools/discover.py`：`ToolDiscoverySystem` 依赖工具所需的已就绪 System，按固定顺序扫描五个 buildin_tools 子包与可选 custom_tools，AST 只识别顶层固定名称 `TOOLSET` 并登记唯一模块集合；最后注册 MCP 管理工具和固定 `BaseToolSet` 工具集元数据，不重新建立 MCP 连接。退役的 `register_tools`、旧全局注册表导入、`ui_event_router` 导入与导入期注册直接拒绝；读取/语法/导入/注册错误直接失败，未授权名称覆盖拒绝会抛错；保留 Python 模块缓存，不通过重载或注入修补发现。
- `system/lifecycle.py`：`TaskOwner.create/track` 负责后台任务，`run_request` 负责有明确结果等待方的请求。`cancel` 登记预期取消并复用固定截止；`is_idle` 同时要求任务结束和交接完成，取消后仍运行的任务不能从所有权记录中移除。原生线程/子进程仍由各 System 持有真实资源，不由异步包装任务的结束替代。
- `system/context.py`：`RuntimeContext`（`BaseModel`，不可变运行时配置）。全局 `set_runtime_context`/`get_runtime_context` 单例入口已删除；配置唯一真相来源由 `RuntimeSystem` 持有，经 `app.get_system(IRuntimeSystem).context` 取得。
- `system/sandbox.py`：`Sandbox` 已注册为 framework `AsyncSystem`（依赖 `RuntimeSystem` 与 `SubprocessRunner`），无参构造，`virtual_awake` 取得依赖并加载动态空间；由 Application 在 P22 装配后经 `app.get_system(ISandbox)` 取得。路径沙盒、固定命名空间解析，以及 fast 模式全局动态沙盒空间的严格加载、原子持久化、增删改、目录可用性和权限管理；`Sandbox.read()` 按 UTF-8、系统编码和 Windows 常见编码自动探测，返回准确原文，分页只按 LF 定位原文行片段，保留 CRLF、孤立 CR 与末尾换行；工具 `Read` 在其上独立应用正文单行展示截断，未截断内容保持原文。编辑和 LSP 使用的 `limit=0` 路径仍返回完整解码原文。`write()` / `append()` 禁用平台换行转换，按传入文本原样写入 UTF-8，避免 Windows 上 `PatchEdit` 写回时给已有 CRLF 增加一个 CR；`PatchEdit` 按原文匹配与替换，已有异常换行不自动修复。动态配置位于 workspace 根且由唯一 Sandbox 实例持有。动态沙盒空间 Tab 通过 Gateway REST 复用该单例。所有调用方（包括内置文件工具与自定义扩展）统一经 `app.get_system(ISandbox)` 取得，不再从 `filesystem._s` 跨工具引用或 `Application.current().sandbox` 旧属性获取。
- `system/session_store.py`：单个会话的文件读写（`history.es`、`summary.txt`、`token_usage.json`、`tool_resources.json` 等）；活动 LLM Profile 仅以 `{"profile_name": ...}` 名称指针保存。旧版 `messages.jsonl` 已由 `scripts/migrate_v0_to_v1.py` 迁移到会话 v1 格式。`history.es` 通过 easysave 的安全写入事务保存：同目录临时文件、刷新/同步、原子替换和前置备份；残留 `.bak` 会阻断后续保存并要求人工处理，读取侧不自动恢复损坏文件。
- `system/prompt.py`：依赖运行时配置与业务服务的 System Prompt 组装；模板读取与渲染由 `util/templates.py` 提供，本次不迁移业务组装模块。
- `system/subprocess_utils.py`：`SubprocessRunner` 已注册为 framework `AsyncSystem`（依赖 `RuntimeSystem`），是内部子进程同步/异步执行、活动进程登记与中断终止的唯一所有者；提供 `close_admission()`/`terminate_all()`/`wait_idle()` 关闭接口，由 Application 在 P22 装配后经 `app.get_system(ISubprocessRunner)` 取得。代码验证、搜索、LSP 等基础设施继续复用。`build_subprocess_env` 为显式参数纯函数，无隐式全局配置读取。
- `StartShell` 在 Windows 上启动 powershell/pwsh 时使用 `-NoProfile`，并通过启动阶段内部 `-Command` 优先尝试移除 PSReadLine，失败时回退为关闭预测；第一阶段不提供历史、预测和方向键等行编辑能力。Agent 依赖显式的 `EVOLVE_PYTHON` 与 namespace 环境变量。
- Shell 单行输入通过 ConPTY 发送单独的 CR（`\r`）作为 Enter，不发送 CRLF；未换行提示符作为待提交逻辑行，在最后原始输出静默 0.4 秒后提交并立即返回，因此 InterruptShell 和 ReadShell 不必等待 30 秒硬截止。
- `system/search_engine.py`：`SearchFiles` / `Grep` 的搜索引擎封装。Windows x64 优先使用随 Agent 分发的固定版本 `ripgrep`（`origin_agent/vendor/ripgrep/win32-x64/rg.exe`），不可用、校验失败或单次兼容错误时回退 Python；ripgrep 匹配、Python 回退和上下文读取均按 LF 计行，孤立 CR 不会错位；统一处理 ignore/hidden 过滤、`limit` 截断、`full_scan`、`exhaustive`、`engine` 与 `warning` 返回字段。
- 主会话强制中断：`IMainSessionLoop` 只登记已经取得处理锁的单次回复 task；长期 `SessionMessageQueue` consumer 不属于中断目标。`request_interrupt()` 先设置轮次取消事件并等待协作式收尾，超时后只强制取消该轮 task；轮次 finally 在下一条消息开始前清除取消状态。`StreamConsumer` 自行竞速取消信号与流读取，并作为异步迭代器的唯一关闭者。前端以 `history_sync.processing` 的 true/false 为主会话处理状态权威。
- `gateway/session_manager.py`：SessionManager已改为AsyncSystem，virtual_awake加载索引与随意聊聊索引，外部统一get_system取得。S16已接入输入记录、主/多Agent逐项保存确认、工具结果先提交再发送与退役Loop交接；S17的SubAgentOrchestrator通过其公开关闭反馈入口完成子会话交接；S21完成Gateway提前接收登记，P22完成Application最终装配。
- `component/cron_router.py`：CronRouter已迁移为依赖RuntimeSystem/Sandbox/SubprocessRunner的AsyncSystem，持久任务严格加载但不启动Timer，RUNNING后由Application统一activate。工具和API只经公开实例方法操作；冻结保留持久任务，命令使用独立进程会话键，先终止命令再确认Timer退出。快照与原子写串行，失败传播，关闭后不再投递新模型工作。
- `buildin_tools/browser/system.py`：`BrowserSystem` 已迁移为依赖RuntimeSystem的AsyncSystem，持有唯一Playwright/CDP连接、端点和全部自有无头进程；可选浏览器仍按需启动。请求与清理分别持有，原生进程确认退出后才回收句柄，用户自有浏览器不被终止。`_connection.py`只保留无状态函数，main.py重复清理已移除。
- `system/lsp.py`：`LSPManager` 已迁移为依赖 RuntimeSystem/Sandbox 的 AsyncSystem，工具和文件诊断附加通过 `get_system(ILSPManager)` 取得实例。唤醒不启动 pyright，按需 start 保持；启动握手与正常响应共用唯一 reader，复用 Runtime 主 loop。最终关闭在线程中等待进程和 reader/stderr 退出，失败保留资源并传播；旧模块 getter/cleanup 与 main.py 重复清理已移除。
- `system/modality_capability.py`：`ModalityCapabilitySystem` 已迁移为依赖 RuntimeSystem/LLMProfileStore 的 AsyncSystem，独占探测锁、媒体及缓存路径。探测与转发请求由 TaskOwner 管理，六路子探针使用 TaskGroup 完整收尾；HTTP 400 模态拒绝经模块级 `_is_modality_rejection` 统一判定，只识别客户端归一化的 abstract 层 `LLMAPIStatusError(400)`（openai/anthropic 协议非流式由客户端转换、流式回退经 `StreamChunk.error_code` 重建），system 层不依赖具体 SDK 异常族；认证/网络/超时不写入不支持缓存。有状态调用经 get_system，纯媒体构造和显式引用解析保持函数。多模态能力探测与缓存（探针已内化为系统自动行为：伪装 Read 工具调用，按 模态 × 消息路径六路并发探测 tool/user 消息的图片/音频/视频支持；easysave 缓存按 model+base_url 联合索引；`build_modality_prompt_block()` 每轮生成 system prompt 注入块；`resolve_modality_reference_profile()` 按活动 Profile 对应引用优先、全局图片/音频/视频回退引用次之解析目标；`forward_modality_to_ref_profile()` 只将明确的模态/Provider 请求失败转换为转发错误，其他异常继续抛出）。`build_media_content_block()` 提供不附加 prompt 的共享单媒体块构造入口。多模态预检调用（`ParentAgentLoop._run_tool_loop` 与 `MultiAgentWorker`）纳入模型错误转换边界：无法转发（`ModalityForwardUnavailableError`）时终止本轮并把配置指引持久化展示给前端，provider 错误降级为用户可见错误。

### util/

前置辅助模块仅依赖标准库、第三方库、已核实无反向业务依赖的 entity/interface 子模块及同包辅助模块；不依赖具体 System、Agent Loop 或业务实现。当前十个模块的项目内依赖为 `entity.constant`、`entity.error`、`util.pathutils` 和 `util.text_codec`，`util/__init__.py` 保持为空，不做聚合导入或运行时初始化。消息层模板依赖为 `entity.messages → util.templates → util.pathutils`，渲染时再引用 `entity.constant`，不反向导入消息类或类型映射。

- `util/pathutils.py`：项目根、当前代码副本根和模板路径；同级目录迁移保持 `__file__` 相对深度与路径算法。
- `util/templates.py`：模板读取与多Agent占位符渲染，模板缺失和读取失败的处理不变；需要模板目录的调用方直接从 `util.pathutils` 导入。
- `util/text_codec.py`：编码探测、解码和 LF 分行/行尾处理，原文及编辑契约不变。
- `util/text_preview.py`：无 I/O 的 `truncate_lf_lines` 纯函数，由 Read 在原文分页统计后调用。Read 新参数 `max_line_chars` 默认 1000，仅允许正整数且可显式提高、不能关闭；按 Unicode 码点保留每行前 N 个正文字符，超限附加 ` ... [truncated]`（含前导空格），标识及 LF/CRLF 行尾不占额度，孤立 CR 仍按正文计数。成功文本结果附带 `max_line_chars`、`truncated`、`truncated_lines`（原文件绝对 0-indexed 行索引）；原行数和分页不变，`remaining=0` 仍可有截断。标识不是原文，PatchEdit 使用前需检查截断状态，必要时提高有限上限重读。自动附带 meta、目录和媒体不应用此展示策略，内部完整读取不变；这不是总输出预算或全文件解码内存限制。
- `util/file_metadata.py`：Read 的元数据文件纯文本解析器，`parse_meta_content(content)` 按独立的 `[key]` 行解析一层字符串字典，保留值的原始空白和换行；非法/重复键及前导非空文字抛带行号的 `MetaFormatError`。`buildin_tools/tools/filesystem.py` 负责通过 Sandbox 读取目标完整名称追加 `.meta` 的同级文件，目录也使用同级 `目录名.meta`；命名空间根目录不附带，显式 `.meta` 不继续嵌套。成功时结果附加 `meta` 字典，缺失省略，元数据访问/解析失败附加错误字符串而保留原结果。会话视觉源目录的 `redirect` 由 `system/session_visual_resources.py` 单层消费，Read 只在 `meta.redirect` 中报告错误，不跟随目标。目录列表隐藏 `.meta` 文件（后缀不区分大小写，保留同后缀目录），其他文件工具与前端文件树不变。自动附带的元数据完整读取不受正文分页或单行字符限制影响；显式 Read `.meta` 目标则按文本正文分页及截断，但不继续查找 `.meta.meta`。ws: 元数据文件沿用回复轮次文件接触登记；当前不自动维护文件。
- `util/convert.py`：类型转换工具（`as_enum()`、`as_bool()`）。
- `util/error_utils.py`：异常识别、降级与日志辅助；`contains_port_busy`从`main.py`迁入，递归判断直接异常或嵌套异常组中的`GatewayPortBusyError`，启动端口占用仍按普通停止退出；可恢复副作用失败的日志策略不变。
- `util/local_fonts.py`：在线路由与离线导出的共享字体路径/MIME校验，导出额外拒绝 reparse，在线权限口径不变。
- `util/pkgmgr.py`：包管理器检测，优先 pnpm，回退 npm，Windows 返回显式 `.cmd` 名称。
- `util/atomic_io.py`、`util/easysave_io.py` 已退役删除；原子替换、独占/无覆盖操作、共享删除读取及模型原子发布统一经IFileSystem，正式实现位于`system/filesystem/`。

原 system 下十模块已移除，不保留旧路径转发。用户须完整部署新模块与所有调用方，再重启对应运行进程；合并复制不保证清除目标侧旧文件。预置技能源更新不会覆盖已有 `skills/`，需由用户定向同步对应脚本并保留其他修改。开发助手AI不操作运行时副本或已生成技能。本次仅完成源码和只读静态审阅，未运行校验、构建、实际导入或应用；持久化类型、easysave key 与 System 装配均未改变。详细约束见 [util/DEV-README.md](origin_agent/util/DEV-README.md)。

### `evolve/`

- `evolve/code.py`：进化编排，提供 `finalize_evolution()` 触发退出码 `-1`。
- `evolve/validator.py`：Python 语法与 `py_compile` 目录级检查。

运行期读取/目录扫描在validator函数内部查询IFileSystem；finalize_evolution在Sandbox授权后委托FS检查物理目录。原函数签名、语法结果和纯summary保持，validate_compile的原有子进程调用流程未改。此次仅迁移正式源码中的文件操作，开发助手AI未调用验证器、编译或进化。

### `entity/`

- `entity/messages.py`：`BaseMessage` 消息体系，包括 `BaseMessage`、`CharacterConversationMessage`、`CharacterSystemMessage`、`ToolResultMessage`、`History` 等。所有 LLM 调用统一使用 `list[BaseMessage]` 而非 `list[dict]`；`History.remove_message_with_pairing()` 返回稳定的 `SessionMessageDeletionResult`。
- `entity/puretype/`：消息前纯类型包，不依赖正式消息类；按职责拆分为 `_base`、`approval`、`llm`、`skills`、`session`、`subagent`、`agent`、`ws`、`lsp`、`runtime`、`extools` 子模块。包括 `LLMResponse`、`StreamChunk`、`Role`、`ToolAvailability`、`ToolDangerLevel`、子Agent编排结果/快照模型以及 Agent Loop 公共操作结果模型。`ToolChainSpan` 仅含索引，仍位于 `puretype/session.py`。
- `entity/puretype_after/`：消息后纯类型包，供依赖正式消息类的纯字段模型使用。`session.py::ToolChainReplacement` 保持 `start` / `end` / `messages: list[BaseMessage]`，直接导入真实 `BaseMessage`，无需压缩工具补装配。依赖方向为 `puretype_after → messages → puretype`，后期包也可依赖前期包；前期包不得直接、间接或仅在 `TYPE_CHECKING` 下反向依赖消息体系或后期包，消息定义层的模块级依赖不得反向导入后期包。两个包分别显式导出自己的类型，前期包不重新导出后期类型；这里的先后是类型依赖顺序，不是应用生命周期阶段。既有持久化类的定义路径、类型映射和存储版本保持不变。
- **会话离线导出**：`entry/session_export.py` 与 `BaseAgentLoop` 提供完整隔离捕获、非持久化实例/代际及线程侧摘要投影；`GatewaySystem.session_exports` 持有 `system/session_export.py::SessionExportService`，通过 `/export/snapshot`、`/export/resource`、`/export/verify` 只读采集及下载前复核。前端 `features/sessionExport/` 生成含自包含 `index.html`、清单和说明的 ZIP，独立阅读器通过固定产物路由加载后内嵌，不克隆在线虚拟列表 DOM。服务端保证不同工具请求 ID 绝对唯一，沿用正式工具配对；保留所有现存思考/上下文/system消息、工具调用和已支持媒体、chat style/stage，缺失显式报告，跨源不代理抓取。仅空闲可导出，变化拒绝，不改 History、不调用模型、不创建Loop。新增纯类型分别位于 `entity/puretype/session_export.py` 与 `entity/puretype_after/session_export.py`，常量位于 `entity/constant/session_export.py`，不改变 easysave/typeref。源码已接入，构建/断网打开等运行验收尚未执行，由用户按 `.tasks/2026-10-15_2-session-static-export.md` 验收；更新必须同步后端源码和前端构建，不能仅刷新页面。
- `entity/gentype.py`：泛型工具类型（`RefWrapper[T]` 可变引用容器，供 loop 与 `ToolExecutor` 等组件共享可变值，如工具循环计数器）。
- `entity/constant/`：按职责拆分的全局常量包。`constant/__init__.py` 显式重新导出历史公共名称，保持 `from entity.constant import ...` 兼容；`frontend_build.py` 集中定义前端构建签名缓存文件名与根目录级签名源文件清单，入口统一导入，签名算法与构建行为保持不变；`sandbox.py` 保留 `Namespace` 与 `is_namespaced_path()`，其余常量按基础、限制、超时、协议、Shell、文件系统、搜索、Agentspace、上传、聊天样式、HTTP、LLM、Agent、子Agent、多Agent、Cron、会话搜索、Watching、Skill、随意聊聊和 easysave 版本职责分模块维护。

### 前端主聊天统一渲染行补充

主聊天区将历史 skeleton、历史内容页和实时消息统一投影为 Virtuoso 数据行。每条消息首次出现时确定稳定 `renderId`；后端 History 行 ID只作为 `historyRowId`关联字段，正典交接不得替换渲染 key。实时行进入正典位置时保留同一组件实例，折叠状态与高度记录均按 `renderId`维护；Virtuoso 离屏卸载仍按正常虚拟化规则执行。

`stream_meta`中的 `live_history_links`仍是唯一权威关联来源。历史页面乱序、关联缺失、身份不匹配或页面错误时保留实时行，不按正文或数组顺序猜配。`ChatLiveFooter`只承载等待状态、页错误和底部留白，流结束可见性判断改为查询统一聊天列表。

---

## 独立工具链压缩

`core` 工具集新增 `CompressToolChains`（`buildin_tools/tools/compress_tool_chains.py`），没有业务参数，仅压缩当前会话全部历史中的完整工具链。用户消息、system 消息和不带工具调用的普通回复保持原样；工具链内带调用的 assistant 正文及工具结果由链摘要替代，不截断会话轮次、不要求 Agent 编写会话摘要。每条链须含真实工具调用、全部调用已有配对结果，并达到既有 `TOOL_CHAIN_COMPRESS_MIN_CHARS`（4000 字符）；未完成链及纯 `CompressedToolChain` 占位链跳过，含新增真实调用的混合链仍可压缩。

`CompressHistory` 仍替换旧轮次并压缩保留轮次内的链，二者共用 `buildin_tools/tools/_history_compression.py::prepare_tool_chain_replacements()`，由唯一 `SessionMetadataService` 使用工具链摘要 Profile（未配置则回退目标会话活动 Profile）逐链生成摘要。共享入口只返回非持久化 `ToolChainReplacement`，所有摘要成功后才修改 History；生成失败/期间取消不提交压缩，写盘失败沿原生命周期传播，不伪装成功或承诺内存自动回滚。无可压缩链时返回零计数，不调用模型或写历史。两工具通过公开 `BaseAgentLoop.reset_context_tokens()` 重置旧 prompt token 计数，不修改累计用量。

新工具与现有压缩工具同为 `MAIN` / `critical` / `no_timeout`：普通模式主Agent和随意聊聊会话可用，手动/脱手模式由用户审批，YOLO免审批；不扩展到多Agent、子Agent或临时Agent，不新增工具集、模型配置、UI事件或持久化版本。源码已实施并静态复核，未运行校验、构建或应用验收。

## 主会话媒体实例发送控制

前端右侧 Tab 栏新增媒体输入 Tab（显示标题「媒体输入」），独立于原资源 Tab。界面采用中文相册式网格，图片预览默认可见，视频只在临近视口加载静帧，音频用类型图标；点击独立资源后打开中文详情窗，集中大预览、元信息和发送开关。中文文案由正式JSON数据资源加载，源码标识保持英文。清单只列当前主会话 History 的实际图片、音频、视频块，不按内容/路径/URL去重；用户附件、Read tool结果与user路径follow-up分别保留独立实例。普通模式、随意聊聊和多Agent模式共享这一控制范围，子Agent/临时Agent独立History不纳入。媒体输入 Tab 的右侧按钮由会话 Tab 能力探测提前判断：能力探测确认媒体实例数量大于零才启用，探测未知/失败或数量为零时禁用；探测只返回计数，完整媒体清单仍在进入 Tab 后读取。

`entity/messages.py::MediaBlock` 持有 `media_id`、`send_multimodal`、逻辑来源、工具关联与可信描述标记；三个原媒体类保持类名、type token和wire输出。状态随History BaseModel直接交给easysave保存，旧缺字段默认开启并在首次访问/请求前补齐稳定身份；GET身份迁移也必须写盘成功。重复非空ID或损坏字段快速失败，不自动修复。

BaseAgentLoop开关更新采用候选History先保存、成功后只改原媒体块，保持既有消息引用。`prepare_main_multimodal_request` 每次请求在首个await前固定媒体开关/消息视图；开启沿能力路由直传或转发，关闭优先可信描述/单跳转发，只有无可用配置或明确模态不支持才占位。网络、认证、超时、未知400和空描述继续错误。迟到描述只改缓存，不覆盖最新开关；重新开启可从未被文字替换的原历史视图恢复媒体。

普通模式准备视图精确重连最后用户消息引用，保留原动态后缀；多Agent仍使用原 `last_user_message=None`，不新增后缀注入。客户端忠实发送收到的内容，上层发送控制不改变 LLM 客户端公共接口。

新增typed REST：分页 `GET /api/sessions/{id}/history/media`、单实例 `PUT .../media/{media_id}`、按需单媒体 `GET .../media/{media_id}/content`。处理中可改，保存后的下一请求生效；已开始请求不撤回。归档用户写403，未恢复Loop409，实例不存在404，应用停止503；不创建Loop或独立读取活动History。清单不含Base64/描述正文；图片网格使用单块端点懒加载原媒体，视频临近视口才挂载metadata请求，详情窗按点击加载播放器。预览不调用模型，退出Tab或关闭详情停止播放；不是新增后端缩略缓存，原文件可能较大。

关闭不是全局隐私禁传：转发目标仍收到原媒体，新Read产生新默认开启实例。原聊天展示与磁盘/内存History体积不变，开关仍全量写History且首次转发可能有等待/费用。已完成源码实施，尚未运行构建、类型检查或应用验收；由用户按任务文件场景验证。

媒体列表响应 `GET /api/sessions/{id}/history/media` 在分页 `items` 之外新增六个全 History 聚合字段：`enabled_count`/`disabled_count`（开启/关闭直接发送实例数）、`enabled_inline_payload_chars`/`disabled_inline_payload_chars`（对应状态中内联载荷字符之和，字符数非字节数）、`enabled_unknown_payload_count`/`disabled_unknown_payload_count`（`inline_payload_chars=null` 的远程/非内联数量）。聚合由 `entry/history_media.py::project_history_media` 在同次 `iter_history_media` 遍历中计算，包含分页之外的全部实例；前端严格解码并校验 `enabled_count+disabled_count==total_count`、未知载荷数量不超过对应状态数量。

---

## 右侧 Tab 悬停预览

右侧 Tab 栏（十个 Tab：聊天、资源/任务、文件修改、媒体输入、会话变量、子会话、角色档案、会话网页、模型配置、动态沙盒空间）对「启用且非当前」的图标提供只读悬停预览小窗，形式类似 Windows 任务栏悬停窗口但内容为专门组织的摘要。预览只消费页面已加载快照，悬停/聚焦不发请求、不刷新、不切换 activeTab；媒体输入和会话变量 Tab 只有能力探测确认可用后才具备悬停资格；未知不伪装为 0（`null` 未读取、`[]` 才计 0）。

- 数据唯一来源：`features/tabs/TabDataContext.tsx` 的唯一 Provider 持有 `useCharacterProfiles`/`useDynamicSandboxSpaces`/`useSessionMedia`/`useSessionVariables` 各一份，正式 Tab 与预览共享同一快照。
- 摘要纯选择器 `tabPreviewSelectors.ts` 十个选择器 + `useTabPreview.ts` 只读组装 + `TabHoverPreview.tsx`/`useAnchoredHoverPreview.ts` 悬停状态机与几何；中文文案集中在 `tabPreviewLabels.json`。
- 媒体摘要使用两根独立只读进度条（开启/关闭占比 = 状态数量/总数），展示内联载荷字符与未统计数量；聚合独立于当前分页（`useSessionMedia` 的 `aggregate`），翻页不改变全局统计，切会话/404 才清空。
- 变量摘要显示总数/数字/字符串/无效/问题数与扫描完整性，严格区分读取中、尚未读取、空池、错误四态。
- 资源摘要追加最近一项普通 Cron / WaitCron（`is_wait` 只读身份），共同按 `next_run` 升序、`task_id` 字典序打破并列；本地倒计时仅在预览显示时运行。
- 会话资源（Shell/Cron/动态端点）改由 `useSessionStore` 的 Scope 快照（sid+generation）承载，`useWebSocket` 的原轮询经 Token 校验提交，杜绝迟到响应污染新会话。已完成源码实施，尚未运行构建、类型检查或应用验收。

---

## 重新生成的前端历史截断同步

后端原有重新生成流程先截断并保存 History，再通过 `SYSTEM.content` 发送 `regenerate_trim`，之后才调用模型。前端现消费该权威通知：按当前会话双检和严格载荷守卫确认 `keep_count === message_index + 1`，同步取消旧帧/历史请求、递增聊天运行时 `generation` 并移除目标 user 之后的旧正文、工具结果与实时关联，不等 POST 完成，也不在按钮点击时抢先删除。

保留目标 user 和更早历史、草稿、待发送记录、显示偏好及当前活动空占位；目标 user 的上下文扩展字段同步更新。跨截断范围或无法证明结果索引的工具调用卡片正文与已加载标记失效，后续页重取；后到旧历史请求和旧活动轮询不能重新带回被删除内容。`replaceSkeleton` 与实时关联/结束事件生命周期解耦，避免异步补取骨架清掉本代际的新流。

重新生成失败或中断不恢复已删除旧回复。POST 终态只可修改仍属于同一本地请求和 WebSocket 实例的提示；截断确认后网络/HTTP 失败不能将服务端活动置空闲，未确认时也只能清理未被收编的本地乐观空占位。后端协议、持久化、文件/变量池等副作用均不改变。该远程改动原先延期的“漏通知且数量不下降”重连风险，在本次合并中由下节历史更新链路的首次连接完整重载处理；局部截断通知与完整重载指令各自保留，不互相替换。

本次只完成前端源码与开发文档实施及定向静态审阅，未运行校验、构建或应用；具体用户验收见 `.tasks/2026-10-15_3-regenerate-stale-messages.md`。

---

## 历史更新指令

已提交历史发生非追加变更时，后端可发送仅含 `type=history_updated` 与 `session_id` 的类型化指令；当前接入两种压缩工具。前端立即取消旧历史请求、提高请求代际，使旧骨架/正文/关联/资源缓存失效，重新取得完整骨架与按需正文；这不刷新页面，不重放工具，不依赖消息数是否减少。指令之后的新实时行和关联、输入草稿、排队消息及会话业务状态保留。重载失败保持完整重载标志，重试不会再次清掉新流；每次物理连接首次历史同步也完整读取，覆盖断线漏通知的历史缓存恢复。批次后缀仍只用 `tool_calls_discarded`，普通追加和轮次状态仍用 `history_sync`。该通知与网络发送不构成事务或可靠投递确认，源码已接入，运行验收仍待用户执行。

## 会话文件修改记录与文件修改 Tab

文件修改 Tab 位于资源/任务之后，按逻辑路径显示五种内置文件工具 `Write`、`PatchEdit`、`Delete`、`Copy`、`Move` 成功目标的操作类型、次数、修改者和最近时间。主会话汇总所属子Agent及多Agent模式参与Agent，Shell、脚本、自定义工具等来源不纳入。目录目标不形成可见文件条目，不展开内部文件；成功但内容未变也计操作次数。Copy仅记目的，Move同时更新源/实际目的两行但全局只加一次，因此行次数不能求和当全局次数。

唯一 `SessionFileChangeStore` 由 `AgentspaceService.file_changes` 暴露，缓存、逐会话锁和删除封闭标记均为实例字段；Application仍注册20个System。五工具在实际文件目标成功后、宽泛文件错误转换之外同步保存，`FileChangeRecorder` 固定主会话和角色归属；调用级 `ToolExecution.cancel_requested` 与轮次中断共同阻止未进入保存的迟到目标记账，不负责终止原生线程。

持久路径为 `RuntimeContext.workspace/sessions/<主会话ID>/file_changes.es`，与History同级、使用独立easysave `v1` key。聚合根与条目/作者保持BaseModel类型，通过stable type token重建；时间保存为带 `+00:00` 的毫秒精度UTC字符串，不保存datetime对象、文件正文、diff或逐次日志。候选先保存后提交缓存；必要保存失败沿现有LifecycleFailure路径使应用失败关闭，GET读取损坏仅交回请求边界。无记录查询不创建文件，无旧数据回填。

压缩、消息删除、重新生成与归档不改记录；分支、合并、自动旋转的新主会话从空清单开始，旧子Agent继续归原主会话。永久删除先有界等待并封闭统计，再关闭连接/运行时，统计文件随会话目录删除；锁争用5秒返回409且不提前拆除原会话，迟到线程不能重建目录。统计与业务文件/History没有跨文件事务，失败目录操作的部分副作用不追踪。

只读REST为 `GET /api/sessions/{id}/file-changes/summary` 和分页 `GET /api/sessions/{id}/file-changes`（默认100、上限200）；不创建Loop，归档可读。前端唯一 `useSessionFileChanges` 由 `useTabSystem` 持有，经 `TabRenderContext.fileChanges` 共享给页面和纯预览，而不是在TabDataProvider再创建一份。文件修改 Tab按钮始终可进入；页面可见、会话ready且未锁定时，摘要请求结束后间隔3秒串行刷新；完整页仅在激活时按需读，同会话切回重拉。摘要和树分别显示加载中、读取失败、当前没有可显示文件或过期状态；旧响应用会话/请求代际与单调revision拒绝。悬停不请求、不增加轮询，不展示统计起点说明。

本功能仅完成正式源码与只读审阅，未运行校验、构建或应用验收。

## 资源清理待完成（2026-10-22）

外部资源清理超时不再单独请求全应用失败。`RuntimeSystem` 持有唯一 `ResourceCleanupRegistry`，资源所有者保留旧实例并继续收尾；明确的 `ResourceCleanupTimeout` 只记录诊断。持久化失败、内部逻辑错误、必要业务交接失败和 60 秒最终退出保护保持原策略。显式停止返回真实未完成状态，不宣称资源已经释放。

## System 接口槽位与装配约定（2026-10-20）

Application 的 20 个 AsyncSystem 使用 `origin_agent/interface/` 中对应的 `I...` 接口作为 framework 注册槽位。`Application._build_system_manifest()` 返回有序的「接口类型、实现实例」配对，启动时直接调用 `register(instance, system_type=interface_type)`；依赖声明、`get_system()` 查询、关闭编排和逆序注销均使用接口类型。Application 在注册前检查实现实例确实继承对应接口，接口重复、依赖缺失、拓扑错误和实现不匹配直接失败。

接口只声明跨模块公开契约，不承载业务实现或 framework 生命周期成员。事件出口契约 `IAgentSink` 也位于接口层：`IFrontendSink` 继承它并追加前端连接/广播能力，`FrontendSink` 与 `ParentAgentSink` 分别实现，`entry/agent_sink.py` 不再定义重复抽象。接口迁移完成前不具备可启动条件；本任务源码未运行验证。


### 目录树展示修订（2026-10-18）

文件修改 Tab 现在只显示实际文件和实际目录条目的只读目录树，父目录仅为结构节点，不计入文件/目录数且没有操作徽章。持久化条目增加 `display_state` 与 `created_by_session`：首次创建以绿色显示，已有路径修改以黄色显示，已有路径删除以红色显示，会话新增路径删除后隐藏；删除后同路径重建为黄色。新增后修改继续保持绿色；新增后删除从树中隐藏；删除后同路径再次创建或成为复制/移动目的地时显示黄色，表示该路径已有历史而非首次新增。每个可见文件徽章仍显示该路径最后一次操作。删除事实和操作次数继续持久化，摘要的文件数只统计当前可见文件，操作次数仍包含隐藏的删除操作。目录目标仍可形成可见目录条目；目录内部文件不展开，父目录仅为合成结构节点。

前端激活 Tab 后顺序读取全部可见分页，构造完整树；切换会话、摘要revision变化、页面隐藏和删除竞态继续由请求代际控制。树加载失败保留旧树并显示过期状态，不展示半页数据；悬停预览只读取摘要，不加载目录树。

## 单次强制调用工具（2026-10-23）

输入栏发送按钮旁新增默认关闭的一次性开关。空闲主会话发送或重新生成在请求发出时消费当前选择；忙碌补充发送、仅子会话发送、resume及工具链续轮不使用、不消费。同会话历史删除/重建、History重载和流结束保留尚未消费的选择，真正切换/重置会话和刷新关闭。失败请求不自动恢复已消费状态，旧请求终态不能清除新选择。

非持久 `require_tool_call` 从typed入站模型经QueuedMessage或重新生成process_message参数、主/多Agent局部首次请求状态、StreamConsumer及BaseLLMClient传到Provider。普通/随意聊聊首次请求一次，多Agent各有效初始指定响应者分别一次；工具返回后的请求及后续级联默认自主。工具权限、审批和执行成功要求不变，不增加响应检查或专门重试，依赖服务原生工具选择契约。

普通输入保持现有合批/链中注入；强制记录独立成批，工具注入不越过未提交的ACCEPTED/RESERVED强制记录，预订先选择后提交。无新增System、History/Profile字段、easysave版本或依赖。客户端公共关键字参数需前后端及实际扩展同批部署；现有活动快照传播与重新生成并发边界仍是尽力处理。已完成源码实施，未运行校验、构建或应用；用户验收见 `.tasks/2026-10-23_1_require-tool-on-user-response.md`。

## Reasoning effort passthrough（2026-10-24）

模型配置 Tab 提供协议无关的常见推理深度值 `none`、`minimal`、`low`、`medium`、`high`、`xhigh`、`max`，其中 `none` 是“不启用”的显式值。值不按客户端过滤；当前 Profile 的 `reasoning_effort` 会由 OpenAI-compatible、Anthropic-compatible 与 KSCC 客户端无条件透传给 Provider 或协议。旧 Profile 的空字符串在客户端构造时归一为 `none`。无效值由 Provider 或协议返回错误，沿现有 LLM 错误处理记录日志并向会话前端推送系统状态消息。

## 独立前端预览（2026-10-27）

`preview/frontend_page/` 是面向展示与官网截图的独立前端预览工程。开发时只读引用origin仓库前端的真实入口、组件、样式与类型，预览专属模块仅替代浏览器内通信、存储命名空间、媒体URL、录音与演示导出；固定会话、模型配置和虚拟文件不来自运行时数据。业务交互只改变页面内存，不启动后端或调用模型，不写宿主文件。其依赖和构建产物只放在预览目录，构建后的dist可独立HTTP静态托管，不改变正式前端必须在fast仓库构建的约定。

预览包含十二项Tab与独立Agentspace编辑器，默认复用原界面且不显示辅助面板。URL可选固定场景，`controls=1`显示场景/重置/动画定格工具；定格不等于停止全部DOM更新。临时会话不跨标签页恢复，导出明确为演示内容而非正式会话备份。用法和用户人工验收见 `preview/frontend_page/README.md`、`COVERAGE.md`；当前仅源码实施与只读复核，未由开发助手AI安装、启动、构建或运行校验，视觉一致性仍待用户验收。

## 开发者阅读顺序建议

1. 先通读本文件，建立整体架构认知。
2. 根据你关心的领域阅读对应子模块 DEV-README：
   - 改主循环、消息处理 -> `entry/DEV-README.md`
   - 改网关、会话、前端协议 -> `gateway/DEV-README.md`
   - 改工具、浏览器或桌面自动化 -> `buildin_tools/DEV-README.md`
   - 改审批 -> `origin_agent/system/approval/DEV-README.md`
   - 改 MCP 管理、Cron 或动态端点服务 -> `component/DEV-README.md`
   - 改抽象层、注册表、LLM 客户端 -> `abstract/DEV-README.md`
   - 改前端 UI -> `frontend/DEV-README.md`
   - 改子代理 -> `subagent/DEV-README.md`
3. 深入具体源码时，从 `__main__.py` -> `main.py` -> `system/application.py` -> `gateway/server.py` -> `entry/parent_agent_loop.py` 这条主线开始追踪。

## Logger System 与全局活动事件

`Application` 新增 `ILoggerSystem`/`LoggerSystem` 槽位，LoggerSystem 无其他 System 依赖，内部装配 `ActivityLoggerComponent`。`ILoggerSystem` 只暴露日志与活动事件契约，不提供 `IRuntimeSystem` 获取入口；需要运行时能力的调用方直接经 `app.get_system(IRuntimeSystem)` 获取。组件同时实现第三方 `BaseLoggerComponent` 与异步 framework `Component`；LoggerSystem 通过第三方 `BaseLogger` 分发兼容文本入口，结构化活动事件经 `ActivityEventDraft` 业务校验后在组件初始化时绑定的所属事件循环分配 sequence/timestamp。

`ActivityEvent` 仅携带主会话消息接收、Agent response stream、tool call 的安全元数据。`message_received` 是单条 observed 事实事件；Agent response/tool call 有 started/completed 生命周期。Gateway 通过 LoggerSystem 订阅活动 SSE，前端 Activity Tab 不直接读取混合日志或内部 protected 字段。

活动事件写入统一复用 `ILoggableSystem.record_activity()` 转发：`BaseAgentLoop.record_activity_event()` 通过 `IRuntimeSystem` 发布，MessageRouter通过 `IGatewaySystem` 发布；原有响应与工具事件上层调用、事件构造及发布时序保持不变。GatewaySystem不再重复声明能力基类已加入的Logger依赖；活动SSE仍直接通过 `ILoggerSystem` 订阅及取消订阅。未新增System、缓存Logger或改变日志终止边界；本次仅修改源码与文档，未运行校验或应用。

## 全局工具循环配置（2026-10-26）

前端“模型配置 Tab → 全局运行配置”提供所有Agent共用的工具循环轮次上限；正整数或留空用默认，`MAX_TOOL_TURNS`保留为唯一默认来源（当前90），显式配置90与未配置null不同。保存/恢复默认通过typed `GET/PUT /api/agent-loop/settings`，服务端返回自定义值、有效值与默认值，前端不写localStorage也不复制默认数字。

RuntimeSystem持有独立AgentLoopSettingsStore叶服务，经IRuntimeSystem公共契约与BaseAgentLoop只读属性供普通/随意聊聊/多Agent参与者/子Agent/临时Agent读取。无新增System或装配依赖，可变值不进启动配置、RuntimeContext、LLM Profile或会话History。默认物理路径为 `workspace/agent_loop_settings.es`，实际跟随RuntimeContext.workspace；key为新格式v1，直接保存AgentLoopSettingsData模型和稳定类型名。文件缺失不写盘，首次保存不同配置才创建；重启及正常进化保留，支持新配置的fast/fallback共用。

各Loop每次下一迭代条件检查使用最新值，当前模型/审批/整批工具继续完成；只改变上限来源，保留原计数周期、提问工具重置和多Agent级联深度，循环次数不等于单批工具数量。提高额度不自动恢复已终结回复。前端无新增广播/轮询，跨页面通过再进入或主动重读同步；网络超时保存要先确认当前状态，GET不是旧PUT结束屏障，最后成功提交生效。

加载未知key/损坏/正式.bak直接失败，不能用90掩盖；共享文件错误可能同时阻断新fast/fallback启动，用户停机后人工处理，开发助手AI不操作运行时文件。保存采用外层临时easysave、正式原子替换、同步发布缓存，失败不覆盖旧有效值。仅完成源码与只读审阅，未运行校验、构建、应用或实际导入，人工验收见任务文件 `.tasks/2026-10-26_1_global-max-tool-turns.md`。

## Cron子进程清理与关闭诊断修订（2026-10-28，当前约定）

命令型Cron在Timer普通线程执行同步SubprocessRunner；同步入口只允许无运行中事件循环的线程。每次操作在进程创建前取得清理预约，创建结果、业务消费者和唯一真实清理任务由 `SubprocessOperation` 交接；正常收尾、会话中断和应用停止共享同一清理申请。清理在Runtime所属loop安排，普通线程使用线程安全提交，不再要求Timer线程存在事件循环。异步取消不丢失迟到创建结果，管道读取实际交接后才接管剩余输出；命令非零退出仍是任务结果，纯wait不创建子进程。

Runtime首次收到非清理超时故障时立即记录完整异常栈与关闭原因，不再依赖最终注销返回才能诊断。日志错误不覆盖已提交的原故障；Cron追加session/task/is_wait定位，不记录新的命令正文。最终强制退出保持无业务锁/日志锁回调，硬截止按用户2026-10-28明确要求设为5秒；子进程5秒仍是独立的清理观察预算，观察超时保留真实任务，但全局期限到达会直接结束进程。

关闭先停止业务并提交History，再按逆拓扑注销非Runtime所有者，使其有机会安排释放；之后封闭全部清理producer并最终drain，Runtime最后注销。确定清理失败即时上报，但其他真实清理仍须完成；未知资源继续等待到硬截止。业务或所有者未安全收尾时保留依赖和主loop，不继续拆依赖或提前返回给asyncio.run。Gateway、全应用WebSocket关闭、watcher与自有浏览器进程的最终等待不再把短观察窗口返回当作物理释放。既有21个System槽位（含LoggerSystem）不变，无新持久化格式。

本轮仅源码实施与只读审阅；未运行校验、构建、脚本、导入或应用，用户需部署后人工验收。前端全局故障通知、Grep超长行和Cron自动重试不在本次范围；实际任务配置没有自动暂停或恢复。规范与验收矩阵见 `.tasks/2026-10-27_3_cron-subprocess-silent-shutdown.md` PLAN v2.1。

## Application 注册校验收窄（2026-10-29）

`_validate_system_graph()` 保留重复槽位、实现类型、依赖缺失和循环依赖检查，移除依赖必须出现在清单前面的顺序检查；`start()` 移除每次 `register()` 返回后当前实例必须立即唤醒的检查，依赖就绪与延迟唤醒继续由 framework 处理。前文“固定拓扑顺序”不再表示 Application 对清单顺序的强制校验。

本轮仅移除这两项校验；清单顺序、Runtime 引用获取、输入开放和关闭流程保持原样，尚未完成 Application 对任意注册顺序的完整适配。未运行校验或应用。

## Application 关闭约束移除（2026-10-29，后续修订）

`_unregister_systems()` 移除 `unregister()` 返回 False 时主动抛错的额外校验，并取消跳过 Runtime、资源清理 drain 后再单独注销 Runtime 的特殊安排。所有 System（含 Runtime）统一按注册清单倒序调用 `unregister()`；循环后仍通过已持有的 Runtime 引用封闭并等待资源清理，保留实际异常的传播和失败处理。此处更新前文“Runtime 最后注销”的约定。

注册清单当前仍将 Runtime 放在首位，因而它仍会在现有倒序遍历中最后被尝试注销，但已无专属分支保证该位置。本轮不新增拓扑排序或级联注销，不改变 framework 自身的依赖拒绝规则；返回 False 不再被 Application 转为异常，也不代表全部注销成功。未运行校验或应用。

## Application Runtime 引用移除（2026-10-29，后续修订）

移除 `Application._runtime_ref`；正常启动在注册完成后经 `get_system(IRuntimeSystem)` 获取 Runtime，正常关闭和注销函数在注销前取得局部引用，注销后的清理与失败处理使用已有局部引用或显式参数，不再查询已注销的槽位。启动失败通过 `has_system()` 处理尚未注册或尚未唤醒的实际状态，未注册时不使用 Runtime，不建立备用实例。

硬截止解除仍必须晚于 `asyncio.run()` 及默认线程池结束。为此，App 持有标准库 `ExitStack`，经 `Application.start(shutdown_callbacks=...)` 传入，正常启动完成或失败清理前登记 Runtime 的 `disarm_shutdown_deadline` 绑定方法；`App.disarm_watchdog()` 在既有外层位置关闭回调栈。回调按必要生命周期保留实例，但 App 不持有可供业务查询的 Runtime 服务字段；Application 的同名硬截止转发方法随字段一起移除。既有 `App.run()` 局部 Runtime 引用继续负责信号处理与注销后的退出码读取。

本节更新前文“已持有的 Runtime 引用”的具体来源；不改变注册清单、倒序注销及 framework 返回值语义，不涉及持久化格式或术语变更。仅完成源码与只读审阅，未运行校验、构建、导入或应用。

## 注销失败实例保留字段移除（2026-10-30）

移除仅被写入、没有读取方的 `Application._failed_owner_refs` 及注销异常分支中的追加操作；注销异常仍交给现有 `_hold_failed_shutdown(error, runtime)`，不改变注销顺序、History 保存、资源清理等待或错误传播策略。前文失败实例保留专指该字段的描述由本节更新。未运行校验或应用。

## 日志能力继承与 Logger 根节点级联注销（2026-10-30，当前约定）

现有20个非 Logger System 接口统一继承 `ILoggableSystem`，具体实现仍只继承各自接口；`IFrontendSink` 额外保留 `IAgentSink` 事件契约。能力基类自动在原依赖集合中加入 `ILoggerSystem`，不新增注册槽位或覆盖原业务依赖。`ILoggerSystem` 自身直接继承 `AsyncSystem`，LoggerSystem 无 Runtime 依赖，作为21个槽位的共同依赖根；`ILoggableSystem` 不是另一个服务实例。

Application 移除 `_registered_types` 及逐节点注销循环，普通关闭和启动失败回收共用一次 `shoudown_system(ILoggerSystem)`。登记仍可 Runtime 在前、Logger 在后，由 framework 处理延迟唤醒；关闭则由 framework 递归处理依赖方后再关闭根，不以清单倒序代替依赖遍历。本节覆盖前文所有当前注销顺序、逆清单与失败节点保留路径中不再适用的描述，历史记录保留。

`ILoggerSystem` 开始自身注销后不再提供日志能力；不缓存 Logger、不使用备用日志或直接终端输出补打，错误通过异常向外传播。本阶段保留既有文本日志与活动事件调用，未实现 Rich、标准日志桥接或现有全部日志入口的迁移；入口、Runtime 和资源清理模块的旧标准日志残留由后续任务处理，因此不声称全局日志终止边界已完成运行验收。

根级联抛错时直接交给现有外层异常边界，不重新逐节点注销，也不继续其后的最终 drain；成功后仍使用 Runtime 局部对象完成现有清理。最终 drain 抛错保留原异常组，不再调用 Runtime 诊断入口补日志。未完成 awake 的节点不会执行 framework 的关闭钩子，本次不扩大为 failed-awake 资源协议改造。System 数量、History/配置/持久化格式、业务停止顺序及5秒硬截止不变。仅完成源码和只读差异审阅，未运行校验、导入、构建或应用，部署验收由用户执行。

## Runtime 依赖公共基类（2026-10-30，后续修订）

19个依赖运行时系统的 System 接口统一继承 `IDPRuntimeSystem`，由其构造自动加入 `IRuntimeSystem` 依赖，并经 `ILoggableSystem` 自动加入 `ILoggerSystem` 依赖；具体实现仍只继承各自接口，构造仅声明其他业务依赖。`IDPRuntimeSystem` 定义于 `interface/runtime_system.py` 并由 `interface/__init__.py` 显式导出，它是公共基类，不是 `IRuntimeSystem` 服务实现或新增注册槽位。

`IRuntimeSystem` 自身继续直接继承 `ILoggableSystem`，避免自身依赖；`ILoggerSystem` 仍直接继承 `AsyncSystem` 且无 Runtime 依赖，保持依赖根无环。最终依赖集合、21个接口槽位、Application 装配和 Logger 根级联关闭均不变。本节更新前文20个非 Logger 接口直接继承 `ILoggableSystem` 的表述：其中19个现经 `IDPRuntimeSystem` 间接继承。

12个接口重复声明的抽象 `runtime` 属性已移除，公共只读属性统一来自 `IDPRuntimeSystem`。具体实现中的 `_runtime` 引用、唤醒初始化、`runtime` 覆写和关闭后清空行为保留：framework 在调用 `virtual_shotdown()` 前已解除架构绑定，关闭期不能用基类的 `get_system()` 查询代替已有引用。非 System 对象仍使用原显式查询或注入，不加入此继承链。无持久化、前端或业务调用变更；仅完成源码和只读差异审阅，未运行校验、构建、实际导入或应用。

## Runtime 属性访问与关闭准备（2026-10-30，当前约定）

19个 Runtime 依赖 System 统一使用继承的 `IDPRuntimeSystem.runtime`；移除15个 `_runtime` 字段和12个具体属性覆写。初始化需要的 Runtime 可以是函数局部引用，但不在 System 实例上保存另一份服务或架构镜像。非 System 的 Loop、TaskOwner、MCPCore、GatewayAdmission 和导出叶服务保留原显式注入。本节覆盖前节“缓存保留”的当前约定，历史记录保留。

framework 仍先解绑再调用 `virtual_shotdown()`，`third/` 不改。公共基类持有 `_shutdown_preparation_task` 与 `_startup_cleanup_task` 两个非持久化动作任务：首次准备核对唤醒/绑定状态及所属 loop，重复等待同一任务且不重新查询 Runtime；等待方取消不取消真实清理，创建时绑定的失败观察方持续取得终局。18个具体关闭主体移到 `virtual_prepare_shutdown()`，真正 framework 钩子只核对准备结果。

Application 的正常退出和部分启动回收共用：先等待实际失败 awake 节点的受持有清理，再封闭并等待已唤醒 ToolRegistry 的真实工具工作，随后用继承的 `_get_system_stack()` 局部逆依赖快照逐项准备，最后仍只执行一次 Logger 根级联。准备失败保持绑定并沿原失败等待与5秒硬截止处理；根级联或根后 drain 失败保持原异常传播，不补打已结束的 Logger。原 History/反馈提交及最后关闭输出的业务顺序保持。

Gateway/MCP/Agentspace 的失败 awake 不能只因 framework 跳过钩子就丢掉工作；Agentspace 另持有真实恢复任务，watcher 结束后才关闭事件总线。LSP准备核对进程/读线程终局，Shell区分已登记释放与尚未可靠交接，子进程准备确认消费者交接后才允许纯物理释放留给最终 drain。完成观察回调提前绑定失败能力；工具 Future 结算同时绑定 loop，且在发布请求释放事实之前取得能力。

ToolRegistry线程池关闭的既有软观察 pending 仍由原任务/执行器持有，由既有线程退出阶段承接，不属于 Runtime.cleanup.drain 的覆盖范围；本轮不宣称修复全部线程池退出和日志终止边界。21槽位、依赖集合、持久化格式、前端和硬截止不变。仅实施源码及开发文档并做只读审阅，未运行测试、校验、导入、构建或应用，运行验收由用户执行。

## 内置工具五包迁移（2026-10-30）

`component/` 下的 `tools/`、`extools/`、`multiagenttools/`、`automation/`、`browser/` 共61个Python文件整体迁至同级 `buildin_tools/`，五包名称、文件层级与50个 `TOOLSET` 声明保持。工具发现按原五包顺序只扫描新前缀；可选 `custom_tools/` 随后发现，`component.mcp_tools` 仍单独注册，不扫描旧五包、不保留兼容转发。BrowserSystem 与 `_connection.py` 随 browser 包移动，前者仍通过 `IBrowserSystem` 装配；共享 Profile 构造器仍供进入多Agent模式、会话恢复和运行期 Profile 切换使用，延迟导入位置保持。

本轮只迁五包及必要引用，不移动审批、Cron、动态端点或 MCP 管理入口，也不移动 `ActivityLoggerComponent`；`component/` 尚未完成最终 Component 专用整理。工具名称、schema、权限、四阶段执行、第三方依赖版本、21个System槽位、依赖关系、关闭准备、持久化模型与 easysave key 均保持。工具完整约定见 [buildin_tools/DEV-README.md](origin_agent/buildin_tools/DEV-README.md)，保留服务见 [component/DEV-README.md](origin_agent/component/DEV-README.md)。

部署须由用户停机后同步新包与全部调用方。`run.py` 的合并复制不会自动删除目标侧旧五包，`force_init` 对 fast仓库同样不保证清除；用户应先保护本地进化修改，再定向处理 fast/slow/fallback仓库的旧五包，保留 component 的其他服务与用户内容，不删除整个 component 或 workspace。开发助手AI未检查或清理运行时副本；未知外部扩展使用旧导入路径时需同步修改。本轮仅源码与文档实施、只读文本审阅，未运行校验、实际导入、构建、测试或应用；字节级换行校验和运行验收未执行。

## API端点组件与HTTP协议统一（2026-10-31，协议约定；装配见下节后续修订）

GatewaySystem在自身唤醒期间将self传给`gateway/server.py::build_router_app(gateway)`；工厂通过`gateway/apis/__init__.py::register_apis`按固定顺序创建并绑定91个`APIComponent`，显式登记92条原路径/方法。每个具体端点独立文件并按职责分组，GET/HEAD文件服务共用组件，原同步文件/ZIP handler继续由FastAPI线程池执行。组件不保存当前会话、Request、WebSocket、订阅或单次结果。静态产物位置/hash/MIME由`gateway/frontend_assets.py`提供，跨模块子Agent状态通知改从`gateway/notifications.py`导入，不再依赖server或具体端点。完整目录与扩展规则见gateway及apis开发文档。

`gateway/http_boundary.py`在读取正文之前拒绝非RUNNING的新`/api`、`/dynamic`请求，包含只读查询和新建SSE；仅此执行前拒绝标记`detail.request_accepted=false`。health、public文件/字体/下载/ZIP、首页/SPA、WS既有准入及已建流的关闭协议保持。未知业务路径不再伪装SPA成功。既有输出仍按History提交后关闭的原顺序收尾，不增加System或资源所有者。

请求格式/字段/参数错误为标准422列表；明确业务拒绝为非2xx和`detail:{code,message,...}`，原锁、版本（含显式null）、路径、中断结果、导出source/proof等专属字段保留。仅转换已有业务异常和HTTP协议异常；未知错误继续交FastAPI，不新增通用Exception/OSError捕获。普通成功结构保持，正常取消、空列表、资源清理pending及部分失败不当作整体业务拒绝。合并缺内部依赖直接RuntimeError，避免把软件不变式破坏包装成业务失败。

配套前端共用`services/httpErrors.ts`，失败不回空数据、不提交成功状态，关键JSON截止覆盖正文与解码前后检查。交互提交按request_id和会话代际持有，清理提交中请求不再另发相反答案；资源操作绑定原scope、继续已有三秒轮询，不凭Cron触发回执增加实际执行次数。未知503/网络失败仍可能晚于提交，只有明确执行前拒绝可排除副作用。独立预览的模拟HTTP协议同步，不改WS帧或增加真实后端依赖。

用户须同批部署完整后端与配套前端并重新构建/重启/刷新；外部错误调用方同步升级，无旧错误协议兼容层。持久化结构/type token/easysave key、21个System槽位、依赖及5秒关闭截止均不变。开发助手AI未运行测试、校验、实际导入、构建或应用，也不操作workspace副本。人工验收矩阵见`.tasks/2026-10-31_1_gateway-endpoint-components.md`的P9/P19。独立预览已有媒体ID与正式32位十六进制要求不匹配的限制已登记，未在本轮扩大为种子/身份生成修复，不能据预览断言正式媒体链路已验收。

## API端点启动发现（2026-10-31，后续装配修订）

本节替代前节中央`register_apis`清单的当前装配约定，HTTP协议与原资源所有权保持。`gateway/apis/__init__.py`只保留包说明，各具体模块在类定义后创建无参`APIComponent`实例；变量名不限，当前统一采用`api`，不维护中央导入或类型清单。

`abstract/discovery.py::StrictDiscovery`复用只读framework的模块变量类型收集及对象身份去重，自身提供严格的常规源包遍历和导入：逐层确定性排序、完整候选预检、同名文件/包导入歧义拒绝。目录读取、结构、导入或回调失败直接传播，不使用第三方默认发现器的跳过错误行为，不修改Python模块缓存或导入路径；工具`TOOLSET`的AST发现保持原样。

工厂调用`gateway.display_apis(router)`，由GatewaySystem完成收集、应用层优先级校验、稳定排序、全部`add_component`绑定后逐个`display`，最后检查相同文本路径的协议/方法重复；成功后才include_router、设置hash并按原位置挂载assets。普通组件默认优先级0，数值小者先，同值保持发现顺序；唯一1000声明由SpaFallbackAPI提供，使其位于所有普通端点之后。这不是自动URL具体程度排序，也不声称检测所有参数模板的语义重叠。

组件仍在Gateway自身awake完成前装配，不能查询未awake的自身槽位或读取尚未赋值的fastapi_app。新增`APIComponent.priority`类级元数据和`GatewaySystem._api_assembly_started`一次性状态，无组件镜像表、System/持久化格式/依赖变更；同进程重复装配拒绝，不自动解绑、克隆或reload。现有91组件/92登记是本次迁移基线，不是运行时硬编码数量限制；原URL/name/响应模型、同步文件与ZIP、WS/SSE行为保持。

新增内置端点仅需在合法常规Python包的独立模块声明实例，部署并重启后生效；不支持外部端点目录或运行期热加载。`run.py`合并复制保留目标侧独有旧文件，自动发现可能加载残留的已删除/移动端点；用户须先保护本地进化内容、定向处理旧文件并完整部署后重启，`force_init`对fast仓库不保证清除独有残留。开发助手AI不操作运行时副本。

本次只完成源码/开发文档和只读文本审阅，未运行测试、校验、实际导入、构建或应用。人工验收见`.tasks/2026-10-31_2_gateway-api-discovery.md` P11及V12，运行结论由用户确认。





