# system/ — 基础设施与异步生命周期

## Application装配清单迁入util（2026-11-09）

原`application.py::_build_system_manifest`迁至`util/system_manifest.py::build_system_manifest`，Application.start在原位置调用公开函数，不保留旧私有入口。22个接口槽位、实现构造参数及顺序保持，注册、依赖图校验、查询、失败启动和关闭流程不变。装配函数仅构造并返回新实例，不注册、唤醒或缓存System；具体实现仍只在函数调用时延迟导入，RuntimeContext仅作TYPE_CHECKING引用。

application.py只保留自身生命周期使用的interface导入，装配模块显式导入完整清单需要的接口。该模块是util中明确的装配入口例外，不放宽其他辅助模块的具体业务依赖约束；详见[util文档](../util/DEV-README.md)。须配套部署Application和新模块并重启，已有fast仓库普通重启不自动同步origin。仅源码/文档与只读差异审阅，未运行实际导入、校验、测试、构建或应用。

## SOUL路径与会话身份（2026-11-09）

新增soul.py无缓存函数：resolve_soul_files沿原agentspace/Profile.soul_file选择正文并在完整路径后追加.meta；read_soul_metadata复用IFileSystem及parse_meta_content，仅在可选元数据边界处理缺失、OSError、解码及格式错误。缺失不读取其他SOUL的meta，错误日志保留诊断，返回条目错误不暴露新增物理路径。逻辑映射为词法归一化，不改链接/既有非默认路径语义。

Runtime不再持有或初始化全局角色名，主会话身份由IMainSessionLoop持有。character_avatars接收已应用MainAgentIdentity及必需keyword-only session_id，沿Sandbox的ws根物化已固定来源；线程不回查Loop/Runtime，头像文件仍经Sandbox绑定检查及原5MiB限制。prompt与元数据共用路径选择器并核对请求来源，主system提示词展示真实正文/meta路径与名称。

无新增System或持久化key；部署全部后端、前端、模板和mod并完整重启，用户自行构建运行时前端。仅源码/文档与只读审阅，未运行校验、测试、导入、构建或应用；人工验收及回滚边界见根文档与任务2026-11-08_5。

## P5失败启动与内部后缀修正（2026-11-08，已实施）

Application.start捕获注册/唤醒失败时先置STOPPING；_cleanup_startup_failure调用_unregister_systems(..., startup_failure=True)。内部参数为keyword-only bool，默认False，不存字段；普通_shutdown_impl不传该参数，保留原STOPPING→CLOSED/FAILED路径。_unregister_systems只在失败awake准备、真实工具工作屏障和全部System准备正常完成后，将失败启动置FAILED，再执行一次Logger根级联及原Runtime局部引用的cleanup.drain。准备失败/取消不在finally终态化，仍沿原_hold_failed_shutdown保留依赖和硬截止；无Runtime时原异常传播，未证明完成不伪报终态。根级联/最终清理失败保留原主异常与清理异常组合，端口占用及混合错误的退出码分类保持。

该时序保留准备期间非System I/O通过Application.current查询已绑定FS的能力，不开放Runtime新业务准入，也不放宽current对FAILED/CLOSED的拒绝。Watcher/Timer/MCP等仍由原所有者等待真实退出，没有FS缓存或新增后台工作。常量包另分离普通.tmp与内部.agentspace.tmp，模型候选恢复后者，Agentspace旧常量窄模块引用同一值，Watcher原过滤保持。R1两处源码修正已实施，待用户确认及重新REVIEW；未运行导入、测试、校验、构建或应用。详见[FileSystem文档](filesystem/DEV-README.md)。

## FileSystem接入与存储迁移（2026-11-08，最终实施）

Application manifest新增IFileSystem/FileSystem，当前22个槽位，声明首部为Logger、FileSystem、Runtime。FileSystem仅依赖Logger，不依赖Runtime；全部方法同步，无线程池/后台工作或自有流资源。返回资源仍由调用方关闭；Runtime对FileSystem的依赖使FileSystem晚于其注销。

SessionStore、SessionFileChangeStore与SessionGoalStore已统一实际I/O，构造保持原业务参数，私有只读_filesystem属性在使用时查询Application.current().get_system(IFileSystem)。History版本选择/验证及配对清理仍归共享业务加载器/SessionStore，辅助JSON维持原格式和原子文本写入；文件修改记录维持per-session锁、正式备份检查、直接easysave保存及成功后缓存提交；目标存储维持链接/reparse/类型检查及原子模型保存。SessionMetadataService、Gateway/SessionManager、SubAgentOrchestrator和AgentspaceService保留FS依赖，不向叶对象传服务参数。SessionExportService按原签名创建SessionStore，其自身有界读取、stat/lstat/fstat和流打开也已委托FS，保持路径/句柄分开复核、取消预算、容量票据和真实线程池退出。

35—39项已完成AgentspaceService、AgentspaceTrashStore、AgentspaceWatcher、SessionVariableService和SessionVisualResourceService的自有物理I/O迁移。System通过自身get_system查询，叶对象通过私有只读属性或静态I/O函数内部查询Application.current().get_system(IFileSystem)，不加FS参数或缓存。编辑保存保持操作锁、内容/身份双复核、临时文件flush/fsync后替换及finally清理；新建保持独占创建。垃圾桶保持metadata/payload/committed/staging顺序、无覆盖转移、恢复命名和损坏投影；Watcher保持第三方Observer/Timer及退出等待，观察性版本读取沿用原共享删除读取和错误策略。变量扫描保留逐组件拒绝链接/reparse、fd/path身份复核、预算和仅回收自己目标的继承清理；视觉资源保持独立授权、原入口分块哈希、目录软预算和链接过滤。目录项来自FileSystem.scandir，在上下文中使用，业务流由调用方关闭。

40—44项已完成本地字体检查、SessionExportService、CharacterProfileResolver/头像、审批存储及能力缓存的直接I/O委托。local_fonts在运行期函数内部查询架构，在线与导出保留不同的reparse/绝对路径政策；角色目录与附加提示词、头像校验沿Sandbox绑定访问，不另查询FS。ApprovalSystem和ModalityCapabilitySystem显式依赖IFileSystem；审批普通模式/白名单保持尽力保存，strict模式通过FS.save_model_atomic直接保存BaseModel后发布。能力缓存继续使用原默认EasySaveConfig和原key，缺失/损坏恢复及保存失败删除重试一次的范围不变。handsfree的正文和模板根查找均已委托，保留读取失败传播，没有改成缺失返回空串。

Runtime身份meta读取、AgentLoopSettingsStore和LLMProfileStore已迁移实际I/O。Runtime meta函数在内部查询架构，AgentLoopSettingsStore使用私有只读查询属性，LLMProfileStore使用自身get_system；不传播或缓存FS实例。Profile保留原JSON seed和finally清理，全局配置保留正式/临时备份检查及失败清理。物理封装不导入typeref，各业务仍传make_config并直接保存模型。下文历史“Runtime仅依赖Logger”由本节更新。

Sandbox已声明FileSystem依赖，通过自身get_system查询服务，实际解析/探测/读写/复制移动/删除/计行及动态空间存储均委托它，子进程仍归SubprocessRunner。私有_resolve_with_base同时返回授权路径与根快照，bind_read创建system/sandbox_read_access中的只读包装；包装在I/O时查询Application架构，不接收FS参数。保留动态锁内可用性探测，锁不扩大到后续正文读取；目录项只开放元信息，保留含链接目录的原列表行为。

动态空间缺文件仍初始化，存在但无支持key明确ValueError；保存继续用空JSON seed、原finally清理及原业务回滚，不改为保留其他key的通用模型保存。11个filesystem工具已拆到独立子目录并使用Sandbox文件接口。45—48项新增system.paths/templates/pkgmgr无状态运行期入口，内部查FS，不加服务形参；util的启动前/离线读法和纯渲染保留。paths基于util.pathutils.__file__解析，模板缺失/读取OSError仍为空串/日志，包管理器共用纯候选列表。prompt读取GENE/SOUL、mods构造路径上下文及共享模板/消息reader回调已接入；直接模板流、Cron/端点/网关等其余消费者也已在后续编号迁移，旧util/atomic_io与easysave_io在79项删除。详细能力、参数与资源边界见[filesystem/DEV-README.md](filesystem/DEV-README.md)。本阶段仅源码与文档修改，未运行测试、导入、校验、构建或应用。

49—52项已迁移LSPManager/ShellManager、SearchEngine、StrictDiscovery与工具发现器。两个System显式增加FS依赖，自身get_system完成目录/可执行文件探测及LSP初始化文档扫描/读取，原pyright/ConPTY/线程/清理登记保持。SearchEngine的物理解析、ripgrep文件哈希、忽略规则/文本探测、扫描和LF上下文读取在函数内部查FS，入口用Sandbox绑定访问，ripgrep进程及溢出日志仍经Sandbox；原回退、限额、排序和结果协议保持。StrictDiscovery与工具发现不增加FS参数，目录/源码I/O委托，原发现/导入/注册顺序、预检和错误传播不变；Gateway继续无参构造发现器，未awake时只查询已就绪的FS。

53—57项的插件/客户端发现、技能与mod文件访问也已在函数内部查FS，不新增参数。system.mods及主Loop/工具仍按原业务输入调用loader，角色目录/客户端/技能根继续由原Sandbox或运行期路径入口选择；各加载器的解析、顺序、错误和预算/身份复核留在业务层。collect_skill_prompts与Profile构造不传播FS；Gateway客户端列表保持原调用，技能列表自己的exists用所属System查询FS。未新增System、后台资源、模型/key或命令执行。

58—60项已迁移MCP配置、Core辅助文件/可执行探测及OAuth。MCPSystem显式声明FS依赖，配置缺失仍x模式创建空JSON；Core、Manager、Storage及remove入口不加FS参数，在实际文件访问时内部查架构。stderr共享句柄仍由Core持有/关闭，FS.open_text按P4增加buffering并透传，MCP显式1保留行缓冲。OAuth保留JSON形状、到期/mtime恢复、目录0700与O_EXCL/0600文件、flush/fsync、原子替换及失败清理顺序；关闭保留凭据，原loop/thread/回调/任务的退出等待不改，流关闭不查架构。

61—64项完成Cron、动态端点与会话索引及管理器剩余模板读取。Cron和DynamicEndpointSystem新增显式FS依赖，用自身get_system处理物理访问；日志仍先经Sandbox授权，append内容、锁、恢复与候选发布顺序不变。chat.SessionManager保持原业务构造，通过私有只读属性查架构，保留普通索引备份/重建、严格启动原证据读取及创建失败清理策略。SessionManager已具FS依赖，模板用open_text完整读取；Store与叶对象构造不传FS，FileSystem仍无Runtime反向依赖。

65—68项完成Gateway上传与静态文件的自有I/O迁移及Profile API调用核对。MessageRouter和frontend_assets函数在入口内部查架构；server及API组件使用已绑定Gateway查询就绪FS，装配时不反查未awake的Gateway。上传保留硬链接/copy2与原Base64条件；公共文件仍先Sandbox授权，ZIP保留逐文件授权、原扫描/预算和第三方编码，FileResponse/StaticFiles内部读取归框架。字体和三处Profile API原调用已匹配，按P3不传播FS，未改Profile锁和提交顺序，没有新增System或文件服务依赖方向。

69—73项完成Loop目录清理/直接模板流、钩子扫描、子Agent History保存和临时目录、evolve源文件/目录访问及前端/多Agent工具自有I/O。Loop使用已有app属性查询，独立I/O函数内部查询Application；SubAgentOrchestrator已有FS依赖，未新增槽位或服务缓存。原History校验/直接模型保存/key、模板缓存、钩子导入、恢复和资源退出保持；validator/frontend仅改源码中的访问，未执行验证器、编译或构建。其他共享模板、History/角色绑定和Profile构造均按P3核对原签名。

74—76项完成归档/差异、浏览器/自动化工具及已知宿主记忆钩子的自有I/O迁移。函数内部查架构，Sandbox原授权、codec/截图内部读写和原资源所有权保持；差异fast/origin根改为业务调用时按原__file__基准解析，模板匹配原始字节经FS后交OpenCV解码。宿主钩子内部导入/读取/原子保存均在函数体，原JSON版本、五区顺序及提交关系保持。BrowserSystem未新增自有文件访问或服务字段，不改槽位/进程/关闭编排；后续77—80的入口、例外、关闭链及旧辅助退役核对也已完成。

77—80项已通过源码、限定rg和git diff完成运行期入口/直接调用分类、旧辅助退役和关闭链审阅。启动前/离线util及库内部I/O保留，四个非退役依赖宿主钩子按FS-D4/FS-D6范围外登记；没有把这些例外称为已迁移。实际文件能力只在正式FS实现或调用架构/绑定对象的入口执行。Application绑定期间先等真实工作、History、Watcher/Timer、MCP、Cron和导出收尾，再根级联注销；FileSystem无自有资源，Runtime解绑后不再读写文件，MCP关闭已有日志流不查架构。没有修改关闭编排或新增后台工作；这只是源码结论，未运行退出或失败启动场景。81—83最终文档与交付核对已完成，完整退役清单、部署/回滚和用户验收见[FileSystem文档](filesystem/DEV-README.md#整批部署与回滚)。

## History v3与正式工具媒体（2026-11-07，当前约定）

SessionStore.read_history先共享版本化只读加载/内存迁移，再执行原未配对工具调用清理。write_history在原HistoryPersistenceError包装范围内验证完整新版图，再直接保存History模型到v3，不提前model_dump；保留v1/v2冻结key，不自动恢复备份、不在加载时迁移磁盘。普通子Agent停止保存同样使用新版验证；目标、Profile、审批和其他存储版本不变。

ModalityCapabilitySystem六路探针仅补齐正式ToolResultMessage字段，能力事实、缓存和调用资源所有权不变。新工具及嵌入媒体进入共享请求准备和描述提交，实例发送控制仍由既有History媒体管理负责；不新增System、全局缓存或后台迁移任务。未运行探针、导入、校验、应用或持久化验收。

## 会话 TODO 与目标服务（2026-11-04，当前约定）

`SessionManager` 持有 `SessionGoalService`，通过 `ISessionManager.goals` 访问，不增加System槽位。服务在主循环维护目标状态、持久化、自动继续、取消/终结及自动延续，详细契约见[session_goals文档](session_goals/DEV-README.md)。目标根与独立转移记录均使用新v1、直接BaseModel原子保存，不修改History/审批既有key。

启动存在prepared转移时，先严格只读主索引再完成目标恢复，禁止先由旧逻辑复制备份、重建或创建随意聊聊；全部恢复后才允许随意聊聊创建，父子关系修复保持移除。prepared提交判定使用原主索引来源归档状态、目标parents和两端转移ID，不依赖退役continuation。普通无prepared启动保持原索引备份恢复/目录重建策略。自动延续严格提交后立即发布权威缓存但保持handoff封闭，失败按target/goal结束，不回写旧来源；合法永久删除前记录关联转移的删除授权。

程序关闭经SessionManager先freeze、再按权威缓存逐会话interrupted严格保存；单个保存失败封闭该会话、其他会话继续，保留异常组。目标服务未绑定浏览器或独立后台任务，消息与资源由既有主会话队列、Loop、Cron及审批System所有。

本节替代前述“未装配/仅基础”阶段描述。完整验收按任务文件由用户执行，开发助手AI未运行导入、校验、测试、构建或应用，未操作运行时副本。

## 完整Profile与受控客户端资源（2026-11-05，当前约定）

LLMProfileStore.snapshot_profile保留根身份检查，委托util.llm_profile_graph完整复制引用图；候选根复用同一辅助但保留全部根成员约束。运行副本消费不再错误送回根身份检查。RuntimeSystem在awake创建唯一llm_cleanup_producer供所有LLM资源预留，最终沿已有close_producers/drain，不新增System或全局客户端池。

llm_clients提供LLMClientScope、ManagedLLMClient、ManagedLLMStream。Scope内完整配置相同则复用、变化则退役，退出不代表物理释放；真实chat Task独立持有并shield等待，流覆盖未迭代/yield/读取/关闭全程，关闭同步封闭新读取，真实读取结束后关闭迭代器并注销流，活动操作清空后aclose SDK。Registry唯一任务保留真实资源，观察者取消/超时不取消清理；迟到普通模型错误与真正关闭失败分开。单错误原样、多错误标准异常组，必要收尾不能相互跳过；原关闭硬截止不变。

多模态有效引用解析在锁内固定完整副本，显式引用优先且失败不退回全局；无显式时每次转发读取当前全局回退。Read及History媒体描述均支持合法运行副本。描述/空媒体/六路探针在真实请求内部持有局部Scope；缓存、六路事实与History提交保持。元数据五种内部生成和两个Profile解析使用完整快照及局部Scope，不改变用途与错误分类。现行Profile/History结构/key不变，没有启动数据迁移；人工验收见任务2026-11-05_1 V01—V48，开发助手AI未运行任何校验或应用。

## 常驻任务委派原则（2026-11-03）

`templates/base.txt`新增简短任务委派原则，使主Agent在加载委派工具集前即可评估独立调查、专业工作、并行执行及独立复核的收益。适用前提是当前scope允许委派；普通子Agent、临时Agent及缺少启动工具的参与者不得据此递归启动或切换模式绕过限制。一次性safe工具任务与普通角色的授权写入、多轮交流明确区分，简单或高度耦合任务仍直接处理。

常驻块仅规定决策、充分交接、继续独立工作及主Agent核对整合责任；详细分类和流程通过现有mod目录按需读取，不硬编码可选扩展名称。等待反馈只约束依赖结果的工作和再次交流，不要求主Agent停止其他独立任务。用户授权、工具加载、scope、审批和沙盒仍是执行权威，prompt不构成权限。

本次不改`build_system_prompt`装配、Loop、异步结果投递、System、持久化或前端。已有运行副本不会随origin源码自动更新，须用户配套部署模板与工具集说明；本次无需单独重建前端。仅完成文本修改与只读差异审阅，未运行模型行为验收、测试、校验、构建或应用，不宣称实际委派率已经改善。

## Profile保存与监听器文件占用缓解（2026-11-03，当前约定）

`LLMProfileStore._save_unlocked`的外层同目录随机临时文件复用`AGENTSPACE_ATOMIC_TMP_SUFFIX`（`.agentspace.tmp`）。easysave内层备份、备份临时文件和写临时文件继承该标记，由原`AgentspaceWatcher._classification`在读取和安排去抖前按文件名包含关系忽略；不增加针对全部`.tmp`/`.bak`/`.es`的过滤。ignored→normal仍发布CREATED，normal→ignored仍发布DELETED，正式配置及普通用户文件事件保持。

`AgentspaceWatcher._version`统一调用`IFileSystem.read_bytes_shared_delete`（2026-11-08迁移，替代原util.atomic_io入口）：Windows只请求只读数据访问，允许其他句柄读、写、删除或原子替换；非Windows沿原字节读取。UTF-8的CRLF与裸CR归一为LF、非UTF-8原bytes和SHA-256保持。读取中的旧句柄可能对应已被替换的旧对象，不承诺最新路径快照，也不能解除其他进程独占。普通OSError继续返回None；纯OSError异常组记录完整ERROR后返回None；含非I/O原因的异常组原样传播。底层释放失败另记录阶段与路径，不输出配置正文；观察性None不适用于保存或候选提交。

外层临时路径清理使用`unlink(missing_ok=True)`；主保存失败且清理成功时原异常传播，双失败通过标准BaseExceptionGroup同时保留。仍只清理本次外层路径，不扫描、删除或恢复相邻备份，不重放保存。mkstemp返回后的初始fd关闭保持原边界，不纳入新增异常聚合保证。共享RLock、外层隔离及先保存后提交原实例、直接BaseModel和v2.1/冻结v2均不变，HTTP未知错误仍失败。

用户提供的WinError32日志未记录占用者身份；本改动消除项目可控制的竞争来源，不宣称监听器是该次唯一根因。无新System、锁、持久化字段、接口或前端改动；third只读，外部持续独占仍可能失败。由用户配套部署后端及可能运行/提升/修复的版本并重启；已有fast普通重启不自动更新origin源码，不因本次单独重建前端。开发助手AI不操作运行时副本或真实配置；仅源码、文档和只读差异审阅，未运行测试、实际导入、校验、构建或应用，人工验收见`.tasks/2026-11-03_2_profile-save-sharing-violation.md`的V01—V19及R1扩展。

## Read 媒体配置与 Profile v2.1（2026-11-03，当前约定）

`LLMProfile.force_read_media_as_user` 为默认 false 的 StrictBool，控制新 Read 的图片、音频、视频交付策略，不代表实测能力。`LLMProfilePayload` 要求调用方显式提供该布尔值；Store的创建、原地赋值和扁平输出均显式传递，候选图复制、共享引用及先保存后提交原实例的机制不变。

`llm_profiles.es` 只写 `v2.1`，根稳定名为 `v2.1::LLMProfileData`。读取先 contains 新key，存在则只读新key；仅不存在时 contains并读取v2，namespace保留 `v2::LLMProfileData` 别名，旧配置缺字段由模型补false。加载本身不写盘；保存保留原v2冻结快照，不同步旧版。缺文件可初始化空根，已有文件缺两个key、未知字段、根类型错误、损坏或I/O错误明确失败，不降级或伪空。

两版均不跳过未知存储字段；`_validate_read_media_flags`在load后和任何save写盘前检查profiles列表、模型项及真正bool，弥补easysave重建不做赋值校验的边界。该检查不是全量引用图/旧字段验证器；不递归重建或model_dump降级。原外层临时文件和原子替换保持。

`_build_modality_prompt_block`和模板把该Profile策略单独显示，六项探测事实仍原样展示；能力缓存、六路探针、单跳描述、TaskOwner和关闭协议不变，无新增System或接口。此节覆盖下文v2-only/跳过未知字段的旧描述。用户应配套部署所有运行/提升/修复版本并备份配置；旧包只能读取冻结v2，不能交替写入。仅源码与文档实施、只读审阅，未运行校验、测试、实际导入、构建或应用，人工验收见任务2026-11-02_4_read-media-force-user-profile的V01–V23及R1。

## 视觉入口与资源版本分离（2026-11-03，当前约定）

`SessionVisualResourceService.get_entry_version(state)`只校验并分块哈希入口，摘要包括有效逻辑路径、物理路径身份和完整入口内容；不扫描兄弟文件。`get_version(state)`对stage委托该方法，对site/chat_style保留排序后的完整普通文件元数据签名和10000条/0.2秒软预算。目录遍历先计数/检查预算，再按名称跳过.git，发生在stat、resolve_read和入栈之前；Windows大小写折叠，其他平台精确比较。其他隐藏目录、依赖和构建资源保持参与；符号链接/junction/reparse仍不跟随。

`build_entry_url`新增默认version的`probe_mode: SessionVisualProbeMode`，source存在时携带原模式，普通URL仍只有visual_raw。get_state/get_all_states依旧只读轻量状态、不扫描目录。预算超限或已有路径读取失败仍返回既有异常，不生成部分或默认签名；入口HTTP成功与目录请求失败现在由前端独立消费。物理路径只进摘要，不外泄。

该服务仍由AgentspaceService持有，无新缓存、任务或System。ZIP、watcher、文件权限与存储均不变。软预算不保证单次阻塞I/O/排序的硬截止；两次探测不是事务快照。仅源码/文档和只读审阅，未运行校验、实际导入、构建或应用；配套部署及用户验收见根文档与任务2026-11-03_1。

## 媒体描述并发与诊断（2026-11-02，当前约定）

主会话请求准备在 entry 层通过请求级 TaskGroup 并发调用单媒体 `describe_media_block`，跨所有可见消息的图片/音频/视频，不增加全局并发锁或固定上限。ModalityCapabilitySystem 的公开签名、引用选择与快照、结构化成功/不可用、六路能力探针及缓存均不变；每项真实描述请求仍通过原 `TaskOwner.run_request` 管理。包装任务取消遵循 Owner 既有真实任务清理、固定期限、重复取消和迟到失败归属，不能把批次退出当成外部连接释放证明。

`_describe_media_block` 仅在引用与必需配置有效、调用模型前打印 INFO `describe_media ... media_id=... started`；有效非空描述返回后打印同身份的 `success`。日志仅包含 session/profile/media_type/media_id，不包含媒体URL、载荷、提示词、描述或密钥。success表示模型描述成功，不表示 entry 层的 History 缓存已提交；无引用或配置不完整不打印started。多项started先于首项success可观察调用层并发，不证明Provider实际调度或精确HTTP耗时。

无新System、模型字段、存储key、接口或前端变更；本次只修改描述诊断日志，并发与消息位置/缓存提交归 entry 层。仅源码与文档实施、只读差异审阅，未运行测试、校验、实际导入、构建或应用；用户验收见 `.tasks/2026-11-02_4_media-description-concurrency.md` V01–V19。

## mod组装与History v2（2026-11-01，当前约定）

system/mods.py是无持久化、无缓存的业务组装函数：通过项目根定位文档目录，从显式RuntimeContext和资源主会话ID构造受控值，提供名称简介目录。不读取密钥、不猜测子Agent的主SOUL、不伪造fallback目标；不可用的必要模板值明确失败。没有新增System或Application镜像。

system/prompt.py保留实际GENE/SOUL、运行事实、命名空间、工具/角色目录、模态事实和mode必需协议；四个build_session_*_block及旧详细模板已删除，功能教程改由mod读取。tools端口占位在主/子装配点使用真实端口替换。下文旧详细块注入记录不再表示当前行为。

SessionStore只对真正不存在的History返回None；存在但无支持key、损坏或非法对象直接失败。共享util/history_storage优先读取v2，只有无v2且有明确v1时兼容；运行时v1跳过退役未知字段、v2严格。写入仍直接将History模型交easysave v2，保存失败沿既有必要History责任。旧文件保留冻结v1项，新程序不回退损坏v2，也不双写v1；完整部署fast/fallback相关包后再读新数据，旧程序不可借冻结项降级运行。

自动mod准备错误沿现有Loop/主队列传播，可能触发应用FAILURE关闭；关闭只落输入，不再次读取坏配置。未新增恢复器或后台重试。仅源码与只读审阅，未运行校验、构建或应用。

## 异常定义包（2026-10-30）

origin仓库所有自定义异常（含内部控制信号）只在 `entity/error/` 定义。本包的 Shell、Sandbox、Profile、元数据、生命周期、资源清理、搜索、会话变量/视觉/文件统计及 Agentspace 异常统一位于 `entity/error/system.py`，公共类型从 `entity.error` 显式导入；标准库/第三方异常继续使用原来源。`LifecycleFailure`、`ApplicationStoppingError`、`HistoryPersistenceError` 等不再定义于业务模块。

`system/agentspace/errors.py` 已删除，`system/agentspace/__init__.py` 不再导出异常；纯转发 `system/lifecycle_errors.py` 已删除，不保留兼容入口。`lifecycle.py`、`cleanup_errors.py` 中的分类/异常组聚合辅助函数和 `resource_cleanup.py` 的清理行为仍留原职责，不随类型集中而移动或改策略。

导出公共异常统一定义于 `entity/error/session_export.py`，`SessionExportError` 是唯一基类，entry/system/gateway 使用同一族；线程侧私有 `_SourceUnavailable` 仅从 `entity.error.session_export` 显式导入，不公开。异常保持原 Exception 家族、字段、构造与异常链，不强行改 BaseModel，不改变抛出/捕获、资源清理观察超时、必要失败传播及快速失败语义。完整约定见 [异常定义包文档](../entity/error/DEV-README.md)。

异常不进入 easysave/typeref，持久化模型、存储 key、21个System槽位和装配不变。本次仅源码迁移与文档同步，未运行测试、实际导入、构建、校验或应用。用户须停机完整部署新包与全部调用方并重启，注意合并复制（含 fast仓库 force_init）不清除旧文件，保护本地进化内容后定向处理；开发助手AI不操作 workspace。

## 前置辅助模块边界（2026-10-22）

`pathutils`、`templates`、`text_codec`、`text_preview`、`convert`、`error_utils`、`file_metadata`、`local_fonts`、`pkgmgr`、`atomic_io` 十个整文件已迁入同级 `util/`，原路径不保留转发；模块地图和依赖约束见 [util/DEV-README.md](../util/DEV-README.md)。System、叶服务、RuntimeContext、TaskOwner、ShellTextNormalizer 及业务组装模块仍留在本包，20 个 System 的装配和资源所有权不变。

`prompt.py`、角色数据组装与搜索仍依赖具体业务实现，本次只更新其辅助模块导入，不作为前置辅助模块迁移。`util/__init__.py` 保持为空；`atomic_io` 的 Windows DLL 绑定仅随该模块的显式导入发生。函数契约、错误策略与持久化格式保持；只做源码和静态审阅，未运行校验、构建或应用。

## 迁移状态

本包已完成 framework 迁移；当前由 `Application.start()` 串行登记21个 System 接口槽位（含 Logger），graphlib 只检查图完整性，登记顺序不约束唤醒顺序，framework 在依赖就绪后唤醒节点。20个业务接口经 `ILoggableSystem` 间接继承 `AsyncSystem`，在原依赖中自动加入 `ILoggerSystem`。全部注册完成后获取 Runtime、调用 `mark_running()` 并激活 Cron，输入接收才开放。`Application.shutdown()` 先冻结输入并停止生成，子会话输入与反馈交接后主/多会话按 sequence 只落 History 并严格写盘，再结束 SSE/WS 与 uvicorn；随后通过一次 `shoudown_system(ILoggerSystem)` 从根级联注销，不再按清单倒序逐项 unregister。必要失败沿现有异常边界传播（退出码1，绝不返回进化成功-1），运行验收尚未执行。

## 已实现的所有权

| 类型 | 职责 | 依赖（下列业务节点均另经 ILoggableSystem 自动依赖 LoggerSystem） |
|---|---|---|
| Application | 唯一AsyncArchitecture实例及完整依赖图检查；最终装配另阶段接通 | 注册表由framework持有 |
| FileSystem | 同步物理路径、元信息、流/fd、普通/原子读写和easysave存取；无Runtime依赖 | LoggerSystem |
| RuntimeSystem | 唯一RuntimeContext、主事件循环、输入接收锁、序号、关闭信号和失败记录 | LoggerSystem、FileSystem |
| SubprocessRunner | 同步/异步内部子进程、正在创建的进程及实际操作完成记录 | RuntimeSystem |
| Sandbox | 固定命名空间、全局动态空间、逻辑文件权限及物理/子进程委托 | RuntimeSystem、FileSystem、SubprocessRunner |
| ShellManager | Shell会话、原生PTY、reader线程和业务/原生/关闭任务 | RuntimeSystem、Sandbox、FileSystem |
| AgentspaceService | 文件操作、文件锁、垃圾桶恢复、事件总线、watcher及视觉资源叶服务 | RuntimeSystem、Sandbox、FileSystem |
| LLMProfileStore | 唯一LLMProfileData根对象、所有Profile CRUD与共享RLock | RuntimeSystem、FileSystem |
| SessionMetadataService | 会话标题/标签/摘要生成及其在途元数据任务 | RuntimeSystem、LLMProfileStore、FileSystem |
| ApprovalSystem | 审批模式、白名单、后端与模型审批请求 | RuntimeSystem、LLMProfileStore、FileSystem |
| FrontendSink | 前端连接、交互及真实发送任务 | RuntimeSystem |
| ToolRegistry | 工具表、检查缓存、异步请求与真实同步Future | RuntimeSystem |
| MCPSystem | MCP配置、MCPCore及原生工作/请求生命周期 | RuntimeSystem、ToolRegistry、FileSystem |
| LSPManager | pyright进程、读取线程、响应等待及清理任务 | RuntimeSystem、Sandbox、FileSystem |
| BrowserSystem | CDP/Playwright、自有无头进程及清理任务 | RuntimeSystem |
| ModalityCapabilitySystem | 探测锁、媒体、缓存路径、探测与转发请求 | RuntimeSystem、LLMProfileStore、FileSystem |

RuntimeContext继续是不可变BaseModel；system.context不再提供模块级配置单例。业务通过已持有的app获取`get_system(IRuntimeSystem).context`，不创建备用上下文。Application.current()/get()只取得同一个已创建实例，不调用framework的默认惰性工厂。

## 生命周期公共工具

`system/lifecycle.py::TaskOwner`仅由所属System持有，不扫描`asyncio.all_tasks()`。`create/track`明确管理后台任务，意外异常或无来源取消会向System上报；有明确调用方等待结果的工作使用`run_request(factory, admission=...)`，普通异常交回请求方，预期请求取消不触发整个应用失败。`LifecycleFailure`及含有它的异常组始终上报，不能被请求级分类隐藏。例常的连接级失败可在结算前经`mark_expected_failure(task)`标记为预期失败（仅豁免BACKGROUND任务）：结算时不向所属System上报，`LifecycleFailure`及其异常组仍始终上报不被豁免；标记须在首次结算（`terminal_reported`置位）前完成，经done_callback调用时（task已结束、结算未发生）置位仍先于结算生效，返回False表示已错过；调用方需保证标记回调的注册先于`track`的结算回调。

请求任务在执行工厂前通过启动屏障完成所有权登记，并再次检查接收状态。`cancel(task)`先标记预期取消再发出一次取消，不重复打断finally或重置清理截止。请求方再次取消时，可以退出等待，但Owner继续持有同一清理任务；实际子任务超时未退出仍保留强引用并报告失败。`pending`表示活任务，`is_idle`还要求请求结果/取消交接完成。整个Owner关闭只汇总后台与生命周期失败，已交给请求方处理的普通异常不在之后重复上报。

所有记录绑定所属事件循环；原生线程和子进程仍由各System登记真实Future/进程，TaskOwner任务结束不等于这些资源已释放。

`close_resources()`只用于必要释放：尝试完成各独立释放动作，然后以BaseExceptionGroup保留原异常；它不是继续业务的通用异常降级器。

`entity/puretype/lifecycle.py`中的输入投递记录、关闭统计和工具通知都是非持久化模型，不改变History文件格式。子会话反馈交接数据定义在puretype/subagent.py。

## RuntimeSystem

System构造不取得外部资源；virtual_awake绑定主事件循环并进入STARTING。整个应用就绪后才允许mark_running，STOPPING不能被覆盖回RUNNING。

admission同步区间用于同时校验运行状态和登记完整输入，不允许在其中await、访问磁盘或调用模型。request_shutdown在锁内封闭接收，通过call_soon_threadsafe设置主loop事件；record_failure先分离明确的资源清理超时，只保留其余失败并请求失败关闭。

关闭硬截止由该实例持有的daemon Timer执行，超时只执行失败退出，不获取业务锁或日志锁。它不能在framework注销RuntimeSystem时提前取消；最终取消位置在后续App/asyncio.run外层接线。资源清理待完成不能被报告为进化成功，也不能单独把正常退出改成失败。

## 资源清理登记

`system/resource_cleanup.py` 是 RuntimeSystem 持有的进程级叶对象。资源所有者在创建前取得 reservation，在释放时登记唯一真实任务。观察超时返回 `CleanupReport(complete=false)`，不取消真实清理，也不按异常文本猜测可恢复性。无法证明原始进程身份时禁止查杀，保留引用并保持未完成。

## SubprocessRunner

三种run入口在进程创建前登记操作。同步Popen和异步创建任务都拥有明确完成记录；调用方取消等待，不会直接从登记表删除尚未退出的进程。异步创建使用独立且受跟踪的任务，取消时仍取得/回收创建结果。

kill_active只请求终止，不清空注册表。原run操作在确认进程退出、完成管道/读取任务收尾后才解除登记。terminate_all关闭接收并终止已登记进程，晚完成创建的操作自行终止；wait_idle同时等待正在创建及执行的操作，不使用未填充的等待集合冒充空闲。

清理失败继续传播且保留资源记录；同步wait通过工作线程执行，不在主loop等待Popen退出。同步/异步调用的TimeoutExpired语义、stdout/stderr解码和逐行输出截断策略保持。

## Sandbox

Sandbox为无参AsyncSystem，virtual_awake取得唯一RuntimeContext和SubprocessRunner，加载fast模式全局动态空间。fallback仍不读取或启用这些动态配置；目录暂时不可用仍是原有业务状态，不改变权限规则。

业务通过get_system(ISandbox)取得唯一实例，禁止从另一个工具模块导入私有_s入口。它没有自有进程线程，关闭不删除动态空间文件或清空持久映射。

`custom_mods:` 固定映射项目根 `custom_mods/`，fast/fallback 均仅有 READ 权限；枚举派生的前缀保留及静态目录重叠校验同样覆盖它。已有同名或目录重叠的动态配置会按原严格加载规则拒绝启动，用户需部署前处理，不自动迁移或更改存储 key。普通文件读取不渲染 mod 模板、不递归关联或建立 typed 来源，不代替 RecallMod。

`Sandbox.move()` 的源、目标均通过 `resolve_write()` 校验后才创建目录或移动；文件工具入口也在创建目标父目录前拒绝只读源。所有只读空间均不可移出或重命名；`copy/copy_folder` 保持源可读、目的可写，允许复制而不修改原文件。该边界是标准文件 API 层权限，不是操作系统 ACL。

## ShellManager

新建 Shell会话通过现有固定命名空间映射获得 `EVOLVE_CUSTOM_MODS` 及对应命令解释器引用，路径来自同一 `namespace_bases()`；现存 Shell 不热注入环境。环境变量只提供路径，不构成操作系统只读隔离，也不授权绕过沙盒文件权限。

业务操作从接收开始到锁等待、原生调用及结果返回均有任务归属；原生线程调用使用独立受跟踪的任务，取消外层协程不等于原生工作完成。创建中的PTY先登记状态，取消或关闭发生在创建期间也会回收最终结果。

关闭先停止接收并中断活动操作，等待仍会写业务状态的原生任务结束，再把纯资源释放交给清理登记器。每个 Shell 只有一个实际关闭任务；全部释放确认后才从会话表移除。显式停止返回 `ShellStopResult`，`stopped` 只能等于 `cleanup.complete`。

先请求一次已授权的进程树终止，再在原生操作锁内关闭 PTY，然后等待 reader 退出。reader 或锁观察超时保持同一任务继续，不并发第二次 close，也不把清理超时升级为全应用失败。原有会话/角色所有权、旋转迁移和 WebSocket 断线不停止 Shell 的约定不变。

已知待处理问题：2026-10-13会话终结及2026-10-16显式StopShell均观察到reader未在5秒内退出，沿既有生命周期失败策略导致应用关闭；本次工具对象化未修改该停止实现。`_stop_state_blocking()`的reader等待处已登记TODO，调查pywinpty/ConPTY读取唤醒及PTY释放顺序，根因尚未确认。当前仅记录复现，不吞清理失败、不取消真实线程退出确认、不扩大等待期限。

## AgentspaceService

virtual_awake完成原构造与start：取得Sandbox，构造事件总线/文件锁/垃圾桶/watcher和visual_resources叶服务，绑定loop，恢复垃圾桶，启动watcher。已启用watcher启动失败会导致初始化失败，不降级为启动成功。

Agentspace 逻辑路径由 `AgentspaceService._normalize()` 统一规范化：命名空间前缀后只能是相对路径，路径段之间使用 `/`，不能以 `/` 或 `\` 开始或结束，也不能包含 `\`、空路径段、`.` 或 `..`。目录路径不使用末尾斜杠；文档中目录示例的末尾 `/` 只是说明性记号，不能原样传给文件工具。路径不自动删除末尾斜杠或把反斜杠转换成正斜杠。Agent 文件工具会在实际读写前登记 `ws:` 路径锁，路径不符合规范时先报 `Agentspace access lock failed`，不会继续执行文件操作。统一规范化保证路径锁、父子路径匹配、文件变化事件和文件修改记录使用同一个逻辑路径身份。

初始化失败时也等待正在恢复垃圾桶的线程结束并释放已取得资源；Observer在start前即记录，部分启动可以找到资源并停止。最终virtual_shotdown在后续应用编排完成History提交及Gateway事件流关闭后执行。

watcher停止时封闭新的debounce安排，取消并join已持有Timer及Observer，检查实际存活状态；超时是资源清理失败。SessionVisualResourceService仍为独立可复用业务类，由`get_system(IAgentspaceService).visual_resources`暴露，不自行创建另一份Sandbox。

## LLMProfileStore

注册为framework AsyncSystem，依赖RuntimeSystem；无参构造，virtual_awake取得RuntimeContext确定agentspace路径并加载v2根对象。Store自身创建唯一的共享``threading.RLock``，通过``locked()``上下文管理器暴露同一把锁，替代原Application.profile_lock；SessionMetadataService、审批后端及Gateway Profile CRUD均经此接口进入事务边界，不再注入第二把锁。

原六写方法的「先准备候选、保存成功后提交共享内存」顺序不变；update的两阶段复制并重连引用图、Profile实例身份与根对象引用图、先save后commit、easysave直接保存LLMProfileData的约定完全保留。未替换easysave为framework存储，未复制实例替代注册表根。业务经``get_system(ILLMProfileStore)``取得唯一实例。

## SessionMetadataService

注册为framework AsyncSystem，依赖RuntimeSystem与LLMProfileStore；无参构造，virtual_awake取得依赖并创建本服务的SessionStore。不创建独立Profile事务锁，所有原``_profile_lock``语义统一经``LLMProfileStore.locked()``访问同一把共享RLock。

五个公开异步入口（generate_title、generate_tags、generate_summary、regenerate_summary、ensure_summary）通过TaskOwner.run_request登记完整操作，覆盖历史读取、Profile选择、模型调用、解析和必要写盘。内部ensure→regenerate→generate仅调用内部实现，不嵌套公开请求包装；原来只登记client.chat的_run_llm_call已移除。所有公开返回类型保持不变。

_admit_generation在Runtime接收锁内只校验服务接收状态，不执行I/O或模型调用；_create_client在新模型调用前再次检查状态。close_admission在所属loop同步设置服务关闭标志，STOPPING时也合法；cancel_pending先封闭接收再等待Owner的任务和结果交接，virtual_shotdown即使pending为空也核对Owner历史失败，不在解绑后get_system。普通元数据错误仍交原业务边界；生命周期失败、取消及相关异常组继续传播，不能被包装成普通MetadataGenerationError。

元数据Profile优先与会话回退语义不变；关闭消息刷新不调用本服务生成接口，仅允许既有钩子做只读查询。既有业务Profile选择及fallback保持；Runtime停止后不新启LLM。全量Application.session_metadata_service引用已迁移为``get_system(ISessionMetadataService)``。

首条用户消息自动标题：MessageRouter在准备任务内调用同步入口``maybe_generate_first_title(session_id, text)``（前置「标题为空+文本非空」判定保留在路由层）。入口在同一同步代码段内完成per-session防重集合（``_first_title_pending``）的检查+登记，经``task_owner.create``派发一次性后台任务（不套run_request，与内部实现不嵌套公开包装的惯例一致）。任务体``_first_title_task``按固定分流：LLM成功→``_apply_first_title``写入标题（内存+磁盘）并经SYSTEM消息推送``session_title_updated``；``SessionMetadataError``及未知业务异常→30字符截取回退（``_fallback_title``）后同样写入推送；``ApplicationStoppingError``停机竞态与``LifecycleFailure``（create入口捕获）均静默放弃不写标题，避免把正常停止翻转为失败关闭；``CancelledError``传播；finally对称清理防重集合。``_apply_first_title``中SessionManager/FrontendSink经``Application.current().get_system``动态取得（依赖图不变），update_title磁盘失败与推送失败均仅warning降级不回滚。

## 审批系统接入

`system/approval/system.py::ApprovalSystem`已实现，依赖RuntimeSystem和LLMProfileStore；会话审批模式、后端管理器和白名单均为该System的叶对象。Application不再定义ApprovalBackendManager或提供审批服务属性。模型请求采用TaskOwner.run_request，关闭先结束实际请求再清除后端缓存引用；审批Profile未配置仍是原有业务状态，三种审批模式与白名单持久化策略保持。完整模块地图、公共入口、存储与关闭约定见[审批系统开发文档](approval/DEV-README.md)。

2026-11-02审批包整体从component迁入system/approval，旧Python路径不保留转发，21个接口槽位、继承与关闭准备不变。唯一非路径逻辑补齐是在模式load前contains确认v1 key，缺key明确warning后手动模式、不load、不写盘；easysave key/type token和数据结构保持。用户须停机配套部署全部调用方与共享宿主扩展，所有可能运行、提升或承担修复的fast/slow/fallback仓库均需完整新包；合并复制及fast的force_init不会自动清除旧审批源码，须保护本地进化改动后定向处理，不能删除整个component/system/workspace或会话数据。开发助手AI只修改源码与文档并只读审阅，未运行校验、实际导入、测试、构建或应用，不操作运行时副本。

## FrontendSink接入

`entry/agent_sink.py::FrontendSink`只继承`IFrontendSink`（该接口本身是`AsyncSystem`子类并继承`IAgentSink`），依赖RuntimeSystem；无参构造只创建内存字段，`virtual_awake`取得RuntimeSystem并创建TaskOwner。Application不再提供`frontend_sink`属性；全量`app.frontend_sink`/`Application.current().frontend_sink`引用已迁移为`get_system(IFrontendSink)`，包括Gateway、MessageRouter、SessionManager、main.py引导Loop、审批core、ask_question工具与ParentAgentSink转发路径。

发送与交互属有调用方等待的请求级操作，经`TaskOwner.run_request`登记。新交互（`request_approval`/`ask_question`）只在RUNNING接收：`_admit_interaction`经`RuntimeSystem.require_running`校验并检查`_interaction_closed`，关闭后返回ApplicationStoppingError而非发起模型或等待前端。既有结果与History回显（`emit_*`与四个broadcast）在STOPPING仍允许到关闭输出：`_admit_send`只检查`_send_closed`，不要求RUNNING，使关闭刷新的发送不被Runtime.require_running拒绝。

关闭发送期限不超过`SHUTDOWN_SEND_TIMEOUT_SECONDS`（1秒）。网络断线/明确发送超时只跳过网络输出，不回滚History；模型构造/序列化错误与其他内部错误传播——`_send_stream_event`与`_send_message_model`将模型构造与JSON序列化置于网络try之外，序列化错误不被`except Exception`吞掉。

`cancel_pending_interactions`同步解除所有待审批与提问Future。`close_all_connections`以标准1001关闭所有连接，结束连接前调用`cancel_and_wait`等待/取消真实发送任务及交接；本方法不登记进同一TaskOwner再等待自己，由独立应用关闭任务协调；`_closing_connections`标志防止重复close并发。`close_session`保留永久删除4004语义，与应用退出1001分开。`virtual_shotdown`关闭接收、取消在途请求并关闭连接，资源/内部错误传播。

ParentAgentSink不作为System；它直接实现`IAgentSink`，其转发方法经`Application.current().get_system(IFrontendSink)`取得唯一实例，不在运行时新建单例。所有原emit签名与消息协议保持不变；typed stream boundary不退化，`_send_stream_event`仍是流式事件唯一序列化发送边界。

## ToolRegistry接入

`abstract/tools/registry.py::ToolRegistry` 是依赖 RuntimeSystem 的 AsyncSystem，拥有工具/工具集/可用性缓存及唯一执行器。工具表按名保存 `BaseTool` 对象，工具集元数据使用 `BaseToolSet`，运行期成员索引为 `_tool_names_by_toolset`；模块级单例与兼容代理均已删除，运行期使用 `get_system(IToolRegistry)`。注册期由 `ToolDiscoverySystem` 按 AST 识别顶层 `TOOLSET` 后，以 `register_toolset(toolset, merge=True)` 装载 `BaseToolSet` 并执行一次 `preheat()`；`register_tool(tool, replace=True)` 供 MCP 动态刷新原子替换同名工具；查询入口为 `get_tool`/`get_toolset`，不再有 `get_entry`/`get_toolset_entry` 或函数式 `register`。

异步请求通过 TaskOwner.run_request 托管；同步 handler 通过 contextvars.copy_context 和 executor.submit 保留上下文及真实 Future。SyncToolCallRecord 是非持久化纯数据记录，真实线程结束且请求交接完成后才解除登记。请求取消不提前清除原生工作，迟到失败仍报告 Runtime。关闭先封闭接收、取消并等待请求，再等待真实线程；线程池 join 在线程中执行并持有关闭任务，超时/清理失败传播，不以清表或 wait=False 伪装释放完成。关闭编排由 Application 统一执行。

## 工具事件路由移除

`UIEventRouter` 与 `abstract/tools/ui_event_router.py` 已删除，Application 拓扑相应由 21 个 System 减为 20 个。工具后处理不再经独立事件路由，而是在结果提交 History 后通过工具实例的 `after_handle(execution)` 直接向前端 Sink 发送事件（如任务进度）；发送与取消清理责任仍由所属 Loop 与 FrontendSink 承担。

## LSPManager接入

LSPManager继承AsyncSystem并依赖RuntimeSystem、Sandbox；virtual_awake只保存唯一Sandbox和Runtime主loop，pyright仍按需启动，不从工具线程新建事件循环。旧get_lsp_manager/cleanup_lsp模块入口已删除，工具和文件诊断附加经get_system(ILSPManager)查询；公开业务方法不再传入可由System取得的Sandbox。

启动/替换与最终原生清理由独立operation锁串行化，状态锁不覆盖等待或join。握手与后续响应都由同一stdout reader读取，启动线程通过pending Event有界等待，避免直接readline绕过截止。异步请求的原生Event等待任务单独持有，取消请求的异步等待不取消真实线程。close_admission唤醒现有请求，拒绝新操作；最终关闭在线程中杀进程、等待进程退出、join reader/stderr线程并关闭管道，全部成功才移除句柄。清理失败/超时保留引用并传播，独立原生清理task受实例持有，主loop不阻塞join。最终注销由 Application 逆拓扑统一执行。

关闭使用独立释放动作聚合：原生清理失败或超时仍检查响应等待线程，所有错误最终一起传播；不会因首个清理异常跳过其他已持有工作。文件写入完成后仅将明确的ApplicationStoppingError转换为跳过可选诊断，其他异常继续传播，保留真实写入结果。原生响应线程的异步包装使用shield隔离正常请求取消，直接取消原生包装仍属生命周期失败，不借TaskOwner取消包装冒充原生线程结束。

### LSP首次启动与替换控制流修复（2026-11-08）

`start(root_logical)` 已移除没有定义、赋值或登记路径的 `_closing_handle` 检查；从准入与路径/pyright检查、旧实例释放，到新进程创建、线程启动、握手、可用性检查、失败收尾和成功返回，完整流程均在同一 `_operation_lock` 内。首次启动直接进入公共创建流程；替换只在旧实例成功释放后进入。状态锁 `_lock` 只保护既有短时共享状态访问，不覆盖Event等待、进程等待、跨线程协程等待或thread.join；最终清理继续在工作线程内使用同一操作锁。

输入拒绝或缺pyright仍先于旧实例清理。替换时释放False仍返回原cleanup_pending拒绝，释放抛错不创建新进程；Popen失败保留原错误返回。初始化失败仍先清理：清理未抛错时设置IDLE并重抛原异常，包括清理False时保留未释放引用；清理另抛错时保留原异常组。不新增清理句柄、资源所有者或持久化字段，原Runtime/Sandbox/FileSystem依赖及接口不变，成功结果和previous_root的旧URI语义保持。关闭准入及最终复核沿用原边界，不增加与Popen或成功返回的原子事务。

本次仅源码与文档实施及只读审阅，未运行测试、导入、校验、构建或应用。用户须保护本地进化修改后停机，配套部署到可能运行、提升或执行修复的fast/slow/fallback仓库并完整重启；普通重启不自动同步已有fast，force_init不是无损部署方案。无需前端构建或数据迁移；开发助手AI不操作运行时副本。用户验收及回滚见任务 `.tasks/2026-11-08_3_lsp-start-lifecycle-fix.md` 的P4/P5、V01—V10及V06a，运行验收仍待用户执行。

## BrowserSystem接入

buildin_tools/browser/system.py 的 BrowserSystem 为依赖RuntimeSystem的AsyncSystem。CDP/Playwright/端点与所有应用自有无头进程仅由该System持有，唤醒不启动可选浏览器；_connection保留纯函数。请求使用TaskOwner，独立断连/原生进程回收任务保留至真实结束，取消异步等待不代表原生结束。只停止已登记无头进程，普通CDP连接仅断开，不停止用户浏览器。多进程句柄不互相覆盖，释放错误汇总传播。Application 关闭先停止在途工具调用，再逆拓扑注销并释放浏览器资源。

## ModalityCapabilitySystem接入

system/modality_capability.py 的 ModalityCapabilitySystem依赖RuntimeSystem与LLMProfileStore，唯一持有探测锁、生成音频/载入视频探针及缓存文件路径；媒体构造、显式Profile引用解析与文本格式化保持无状态函数。导入模块不再读取探针模板或创建共享锁，virtual_awake完成媒体准备，关闭不删除持久化能力缓存。

run_modality_probe/ensure_modality_capability与多模态转发使用TaskOwner.run_request托管完整操作，开始与同模型锁等待后检查Runtime；六路子探针由TaskGroup持有，全部结束/清理后才返回或传播错误，锁与媒体只在实际任务完成后释放。HTTP 400 模态拒绝经模块级 `_is_modality_rejection` 统一判定，只识别客户端归一化的 abstract 层 `LLMAPIStatusError(400)`（openai/anthropic 协议非流式路径由客户端转换抛出、流式回退路径经 `StreamChunk.error_code` 重建），system 层不依赖具体 SDK 异常族；认证/限流/服务端错误继续传播且不写缓存。不同模型探测保存前重新合并最新缓存根，保留其他已完成探测；仍直接交easysave保存ModalityCapability实例。缓存可丢弃的既有读取/保存策略不因System迁移扩大为其他存储策略。

全部有状态缓存/探测/有效Profile解析/提示词查询经get_system(IModalityCapabilitySystem)，关闭刷新只允许只读查询，不触发模型。

## CronRouter接入

CronRouter依赖RuntimeSystem/Sandbox/SubprocessRunner/FileSystem，唯一持有任务、路由、全部Timer、运行中命令记录和原生停止任务。唤醒严格加载并验证原JSON，不启动Timer；activate仅在RUNNING开放。工具/API/会话生命周期统一get_system(ICronRouter)，工具层不再读写任务内部状态。_CronTask与时间解析位于component/cron_tasks.py，JSON字段不变。

接收与Timer登记锁序固定Runtime→Cron，磁盘快照及同路径原子写只在Cron事务锁内串行执行，不在Runtime接收锁内I/O。freeze取消Timer但保留should_schedule和真实线程引用；实际回调完成后也须join确认才移除。运行命令按独立cron前缀登记SubprocessRunner，停止先kill再join，工作线程中完成原生等待；关闭任务自身强引用并免受调用方取消传播，失败汇总，超时保留活资源。

SubprocessRunner登记迟到创建的进程后再次检查Runtime状态，修复全局STOPPING后kill快照遗漏正在创建的Cron进程窗口；该检查在进程锁外，不反转Runtime锁顺序。关闭后的Cron结果只保留执行结局，不唤醒模型。输入持久化闭合已随 S16/S17 完成，最终装配件 Application 统一执行。

## SessionManager接入（S16进行中）

Gateway SessionManager无参构造并继承AsyncSystem，dependencies按计划包含Runtime、Profile/元数据/审批、FrontendSink、工具/事件注册表、Cron、Agentspace、Shell和模态系统。virtual_awake才加载索引和确保随意聊聊索引，不创建Loop或提前取得尚未唤醒的自身；运行入口经get_system(ISessionManager)，不保留Application镜像属性。

输入登记与接收关闭同步，记录状态与严格History保存绑定，主/多Agent共享准备后提交工具结果协议。SessionManager持有退役Loop与交接任务，等待所有可能写入History的回复任务后才串行刷新；反馈关闭交接沿用子会话已分配sequence，不重开普通接收。原任务和原始错误保留；System 最后注销与 60 秒硬截止由 Application/RuntimeSystem 在 P22 统一接通。Gateway 跨连接输入的提前承诺已由 S21 完成（路由内同步登记 + ready 准备任务）。

## GatewaySystem接入（S21完成）

`gateway/system.py::GatewaySystem` 是 FastAPI/uvicorn/socket 与全部路由后台工作的唯一所有者，依赖 RuntimeSystem、ToolDiscoverySystem、SessionManager、SubAgentOrchestrator、DynamicEndpointSystem、FrontendSink、AgentspaceService、ApprovalSystem、LLMProfileStore、SessionMetadataService、CronRouter、ShellManager、Sandbox，按 P1 最后唤醒、首先注销。`gateway/server.py` 仅保留静态 `APIRouter` 与 `build_router_app()` 工厂，模块级 FastAPI 实例、`_agentspace_path`/`_BUILD_HASH` 运行快照、`set_agentspace_path` 与旧 `create_server` 已删除。`gateway/lifecycle.py` 提供输入准入与真实 ready 跟踪；启动由 `_GatewayUvicornServer` 在 startup 成功后置 ready，等待 ready/serve 提前结束/30 秒超时三者竞速，禁用 uvicorn 自身信号安装。USER_MESSAGE 在路由内同步完成目标/字段/Profile 校验并登记输入记录（ready=False），准备任务完成 Profile 就绪、标题与子会话转发后 `mark_ready`；准备任务非取消异常按 RV9 记录应用失败。关闭顺序为 `stop_accepting()`（HTTP 新业务 503、WS 1001）→ `cancel_background_work()` → `stop_server()`，既有输出连接保留到 History 刷新完成；最终注销由 Application 逆拓扑统一执行。

## ToolDiscoverySystem接入

`abstract/tools/discover.py::ToolDiscoverySystem` 依赖已就绪的工具注册表、工具业务 System 及 MCPSystem，按 P1 顺序在 MCPSystem 之后、Gateway 之前唤醒。模块只导出对象声明，导入不创建运行实例。发现器按 `buildin_tools.tools` → `buildin_tools.extools` → `buildin_tools.multiagenttools` → `buildin_tools.automation` → `buildin_tools.browser` 原顺序扫描新五包，再处理可选 custom_tools；按路径读取/解析/导入，AST 只识别顶层固定名称 `TOOLSET`，唯一已注册模块集合由该 System 持有；遇到退役的 `register_tools`、旧全局注册表导入、`ui_event_router` 导入、导入期注册或任何读取/语法/导入/注册错误直接失败，缺失内置目录同样失败，可选 custom_tools 不存在才跳过。

复用已缓存模块仍以 `register_toolset(toolset, merge=True)` 显式注册对象声明，不重新加载或改写 sys.modules。发现后注册仍位于 `component.mcp_tools` 的 MCP 管理工具（`MCP_TOOL_MODULE`）和固定 `BaseToolSet` 元数据，远程连接归 MCPSystem；最终注销仅释放发现记录和本次加入的宿主导入路径，注册表条目归原 ToolRegistry。Application 完整注册已由 P22 接通；构造发现器不执行扫描或调用 Application.current()。

## 会话变量池

`AgentspaceService.session_variables` 持有唯一无缓存 `SessionVariableService` 叶服务，使用已有 Sandbox，不增加 AsyncSystem、线程、watcher或后台复制任务。逻辑根为 `ws:sessions/<主会话ID>/variables/`，与聊天 History 的 workspace/sessions 根不同；普通子Agent使用父主会话目录，临时Agent不扩大现有工具授权。

JSON文件保存单个数字/字符串，同级完整名称追加 `.meta`。业务键为 label、description、min、max、integer、percent、display；布尔只接受小写true/false，百分比只把显示值乘100。无效值保留原文、配置错误与constraint分别报告，不自动裁剪或改写。`read_pool` 同时供safe工具和REST使用，文件为唯一真相，scan_complete=false明确表示不受支持子树未读取。`has_visible_content(session_id)`复用同一受预算扫描但不构造完整响应，用于会话 Tab 能力探测：任何变量值文件、`.json.meta`孤立元数据、节点/顶层问题或不完整扫描均视为可展示内容；普通无问题的 `foo.meta` 和空目录不启用 Tab。扫描异常补齐变量根路径后沿既有错误边界传播，不返回默认空结果。

读取预算：512变量、4096节点、16层、64KiB单文件、512KiB逻辑内容、1MiB响应与2秒软截止。继承全部来源合计逻辑512KiB，额外复核512KiB，实际读1MiB；超预算明确拒绝，不静默截断。根与子树拒绝符号链接/reparse point，Windows显式检查属性；Sandbox是应用级边界，不是OS ACL。

`capture_inheritance` 捕获全部普通文件原bytes及空目录并复核内容版本；坏JSON/meta仍原bytes继承，无法完整读取则拒绝。`install_inheritance` 独占创建目标，不合并覆盖，初始化scope失败仅按目录身份回收本次目标；原失败与必要清理失败以异常组保留，LifecycleFailure不降级。复制材料及身份均非持久化模型，无easysave格式迁移。

直接Write不是原子覆盖，读整池不是跨文件事务，文件锁不互斥多个Agent。主Agent统一结算，重新生成/删除消息不回滚；旧子Agent旋转后仍写旧父目录，捕获后的变化不自动同步；正常永久删除会话不清理变量文件。

## 会话文件操作聚合叶服务

`system/session_file_changes.py::SessionFileChangeStore`由AgentspaceService.virtual_awake构造，经只读file_changes属性取得；没有额外AsyncSystem、后台Owner、watcher、原生资源或模块级单例，20个System的装配与关闭拓扑不变。ToolRegistry在逆拓扑中早于AgentspaceService释放，调用级记录器持有必要Store引用，迟到收尾不重查已经注销的System。

每会话RLock保护严格惰性加载、候选聚合、easysave必要保存与缓存发布。根位于RuntimeContext.workspace/sessions/<主会话ID>/file_changes.es，v1 key，Data/Entry/Actor使用typeref稳定映射，直接保存BaseModel；UTC时间只存毫秒精度+00:00字符串。根revision等于成功目标全局次数；Move两行各加路径次数但只加一次revision，后续操作可分别更新时间/序号。所有计数、键、作者和源/目的关系在业务层显式校验，不使用反射或model_dump降级。

目录仅记显式目标、逻辑路径聚合不读文件正文。无记录GET不创建文件，已有根缺key、损坏、孤立备份拒绝，不自动恢复。缓存根不暴露可变引用给HTTP调用者，分页只限制传输行数，底层仍整体快照保存。必要记录保存失败使应用失败关闭；HTTP只读错误不主动报告全应用失败，文件与记录/History不构成跨文件事务。

block_session与相同会话锁同步，在拆除运行时前封闭记录，锁争用5秒为删除业务409；unblock/forget是有界必要收尾。forget清缓存但保留进程内锁与封闭标记，避免旧线程获得另一把锁或重建会话目录；内存随访问/删除会话数增长，不扫描会话目录。归档保留，分支/合并/旋转不继承；旧子Agent按原父会话归属。

Sandbox.copy/copy_folder/move新增真实目的ResolvedPath返回，消费shutil返回值并沿本次逻辑目的拼接子路径；不重新解析后来变化的动态映射，不改变原磁盘语义或权限。`ensure_parent_directories(logical)`在Write/Copy/Move需要时创建缺失父目录并返回本次新建的逻辑目录，文件工具在目标成功后逐条记录，已存在父目录不重复计数。ToolExecution只新增调用级取消事实，不以外层等待结束冒充线程退出。

## 文件修改聚合状态

`SessionFileChangeEntry.display_state`与`created_by_session`保存当前逻辑路径生命周期：首次成功创建/复制目的/移动目的为`created`；对created路径的修改保持created；删除已有路径为`deleted`且可见为红色，删除会话新增路径为deleted但由当前Tab隐藏；删除后同路径再次创建、复制目的或移动目的为`modified`。Store的分页和摘要只投影可见条目（文件或目录），合成父目录由前端树构造，不写入目录条目。`operation_count`仍来自全部成功目标操作，隐藏删除不丢失。

Move在一次revision中更新源和目的两行，源为deleted、目的按历史决定created/modified；Copy只更新目的。加载校验允许deleted条目存在，删除后重建不能把历史路径误判为首次新增。前端完整树只在同一revision的全部可见分页取得后替换，半页结果不渲染。

## 会话离线导出叶服务

`system/session_export.py::SessionExportService`由GatewaySystem唯一持有，经`IRuntimeSystem`、`ISessionManager`、`ISandbox`接口注入运行时依赖，并接收既有SessionVisualResourceService；无长期导出job或History缓存，不新增System。重操作1路、资源读取2路，达到容量立即429；独立线程池的工作在真实结束后释放容量，取消不会让线程失去所有权，Gateway退出关闭线程池。

capture使用Loop公开分段隔离输入，线程读取严格metrics并计算完整摘要/展示投影；保存原metrics字节状态以区分缺失和空文件，损坏明确拒绝。视觉签名覆盖源meta原字节、源目录身份、有效逻辑目标及入口实际内容/身份；不把stage旧version当成全部素材签名，也不枚举打包整个有效目录。configured/availability区分未配置、入口缺失、配置损坏和权限问题。

资源只按明确逻辑文件或已有字体规则读取，原路径组件及最终映射拒绝symlink/junction/reparse；读取前后身份/mtime/ctime/size和SHA参与proof。Windows下路径stat/lstat与文件描述符fstat的字段可能具有不同表示/精度，禁止直接交叉全量比较；metrics和资源共用同一校验入口，分别比较同来源的路径前后状态、同句柄前后状态及实际读取字节数，非Windows平台另检查打开身份。原路径映射/reparse和最终SHA/proof复核保持，检查失败以WARNING记录kind、脱敏source_ref、reason和数值签名，不输出物理路径或内容。已保存文件在verify变化则整体409，不伪装缺媒体成功；明确初始缺失/权限拒绝/单文件超限才资源级降级。读取、编码和复核均有独立字节/时间预算，最终guard与会话存在性/空闲状态复检，不宣称跨文件原子事务。

`util/local_fonts.py`的`resolve_local_font`和MIME函数复用既有在线规则，strict_reparse仅用于导出，不改变在线字体权限口径。新增纯字段类型按消息依赖位于puretype/puretype_after，带校验器的资源读取结果留在业务模块；不加入easysave/typeref，不写workspace、不调用模型。源码已接入，未运行构建、校验或应用。

## 验证约束

本次迁移未由开发助手AI运行测试、类型检查、Lint、构建或应用。只做源文件读取和定向差异审阅；正式运行验证由用户在完整迁移完成后执行。

## Logger System

`LoggerSystem` 是 Application 持有的进程级结构化活动事件 System，无其他 System 依赖，不持有或暴露 `IRuntimeSystem`。`ILoggerSystem` 只声明日志与活动事件契约；需要运行时能力的调用方直接经 `app.get_system(IRuntimeSystem)` 获取。它内部持有 `ActivityLoggerComponent`，组件实现第三方 `BaseLoggerComponent` 与异步 framework `Component`，初始化时自行绑定所属事件循环，保存最近256条非持久化活动事件并管理有界订阅队列。标准 Python `logging` 仍独立负责诊断日志。

`ActivityEventDraft`/`ActivityEvent` 位于 `entity.puretype`，跨字段事件矩阵校验位于 `system/logger.py`，不把业务 validator 放入 puretype。活动发布入口位于 Gateway 消息接收、Parent/MultiAgent LLM stream 和主会话 ToolExecutor；LoggerSystem不创建或终结主会话 activity ID。

本包的 Runtime、SubprocessRunner、Sandbox、Shell、Agentspace、Profile、元数据、LSP 和多模态等 System 均继承对应 `interface/` 接口。它们的 `dependencies` 和内部 `get_system()` 查询只使用接口类型；Application 负责将实现实例注册到接口槽位。资源所有权、virtual lifecycle 和关闭错误传播仍由具体实现负责，接口不声明这些 framework 生命周期成员。

## 全局工具循环配置（2026-10-26）

`RuntimeSystem._agent_loop_settings` 唯一持有 `system/agent_loop_settings.py::AgentLoopSettingsStore` 叶服务，无新增 System、后台任务或装配依赖。构造不做I/O，`virtual_awake` 初始化；`IRuntimeSystem` 暴露只读 `max_tool_turns`、`get_agent_loop_settings()` 和 `set_max_tool_turns(value)`，不暴露具体Store。可变值不进入不可变RuntimeContext。

持久化位于 `RuntimeContext.workspace/agent_loop_settings.es`，初始key为 `v1`，稳定类型名为 `v1::AgentLoopSettingsData`；根字段 `max_tool_turns: int | None`，null使用 `MAX_TOOL_TURNS`（当前90）。持久化Data不冻结以兼容easysave逐字段还原，只有Store私有持有；HTTP请求与独立状态快照仍冻结。范围为1至JavaScript安全整数上界，不提供无限制；加载后显式验证，排除布尔/字符串/小数。GET只查缓存且缺文件不创建；已有文件缺key、类型/值损坏或正式 `.bak` 都失败，不静默用默认覆盖。该文件由支持此功能的fast/fallback共用，坏文件可能同时阻断两者启动，只允许用户停机后人工处理，不自动恢复或删备份。

写入在Store唯一RLock内准备候选：复制正式文件原字节到同目录独占临时文件，把BaseModel直接交给easysave保存临时路径，内部提交/清理全部成功后用IFileSystem.replace_atomic替换正式文件，随后无await、无后置磁盘清理地发布缓存。失败仅清理本次临时资源，原错误与清理错误并组，不改正式目标或旧缓存；相同值短路前也拒绝正式备份冲突。HTTP保存为同步短事务，不持Runtime接收锁跨磁盘I/O，不承诺零阻塞或跨进程事务。必要配置保存失败交回HTTP边界，不据此主动关闭应用。

所有Loop每次循环检查读取内存有效值，不反复读盘。文件不放进会话、LLM Profile或派生源码副本；重启/正常进化保留，不改变既有计数周期。仅完成源码与只读审阅，未运行校验、构建、应用或导入验证，需用户人工验收。

## 子进程清理修订（2026-10-28，覆盖前文旧关闭顺序）

SubprocessRunner同步run只允许普通线程；异步入口只在Runtime loop执行。SubprocessOperation持有创建前预约、真实进程、原始身份、消费者task、唯一清理submission及handle。执行调用离开与物理释放各发布一次索引事实，任何绑定后登记失败或提交失败都保留operation，不会误报idle。创建完成回调与等待方放弃共同结算迟到结果，不能只依赖其中一方。

kill_active/terminate_all/正常收尾复用同一资源清理；先终止可证明身份的自有进程，再等真实消费者完成交接，最后排空输出并wait。无身份只观察自然退出，不按裸PID补杀；异步残余输出按块丢弃。同步Popen超时后沿同一实例复用标准库communicate收尾，不新建竞争reader。5秒是观察窗口，不取消真实清理。

清理预约显式区分UNUSED/BOUND/RETURNED；自有cleanup task的错误立即传播，adopted业务task错误仍归原业务所有者。release_observed仅表达物理已收回；清理失败不能改成成功。registry先封闭producer再最终drain，drain必须在非Runtime所有者注销安排释放之后；失败未知资源保留到按用户明确要求设置的5秒硬截止。业务或owner注销失败则Application保留依赖和主loop，不以asyncio.run取消剩余任务冒充释放。

Runtime对原输入异常对象去重并立即打印完整栈，关闭状态和硬截止先提交、日志锁外进行；日志handler错误不会替代原故障。watchdog不做额外日志I/O。Agentspace最终注销在关闭EventHub前等待watcher.is_stopped，避免短join结束但线程仍活。本轮未执行校验、脚本、导入、构建或应用，人工验收见对应Cron关闭任务文件。

## Application 注册校验收窄（2026-10-29）

依赖图检查不再要求依赖位于注册清单前面，启动循环不再要求当前实例在单次 `register()` 返回后立即唤醒。重复槽位、实现类型、依赖缺失与循环依赖仍快速失败；依赖就绪和延迟唤醒由 framework 处理。

本轮未调整注册清单、Runtime 引用获取、输入开放或注销流程。前文固定拓扑顺序描述的是现有清单排列，不再是校验要求；Application 对任意注册顺序的其他适配尚未实施。未运行校验或应用。

## Application 关闭约束移除（2026-10-29，后续修订）

`_unregister_systems()` 对所有 System（含 Runtime）统一按注册清单倒序调用 `unregister()`，不再检查其返回值，也不再跳过 Runtime 并在 drain 后单独注销它。循环后通过已持有的 Runtime 引用执行 `cleanup.close_producers()` 与 `cleanup.drain()`；实际抛出的注销异常仍保留 owner 并进入既有失败处理，资源清理异常仍记录并上抛。业务停止、History 提交与关闭硬截止保持原样。

本节替代前文“最终 drain 后才注销 Runtime”的顺序约定。当前清单仍使 Runtime 在倒序循环中最后被尝试注销，本轮未重排清单或加入拓扑/级联注销；framework 仍可因存活依赖拒绝注销并返回 False，Application 不再为该返回值抛错，不能据此宣称完整适配了任意注册顺序。未运行校验或应用。

## Application Runtime 引用移除（2026-10-29，后续修订）

`Application` 不再持有 `_runtime_ref`，也不提供 `disarm_shutdown_deadline()` 转发方法。正常启动在全部注册完成后经 `get_system(IRuntimeSystem)` 获取 Runtime；`_shutdown_impl()` 与 `_unregister_systems()` 在注销前将引用缓存在函数内，注销后的清理、失败记录和失败关闭保留路径显式传递或使用同一局部引用，不重新查询已移除的槽位。

启动失败可能发生在 Runtime 注册之前或唤醒期间，因此失败入口用 `has_system()` 取得可选实例：未注册不使用，部分初始化仍按 Runtime 的关闭与清理契约收尾。注销入口同样区分该状态，只有已唤醒实例才经 `get_system()` 查询；不为未注册状态创建备用 Runtime。

`Application.start(*, shutdown_callbacks: ExitStack)` 接收 App 持有的退出回调栈，在正常启动完成或失败清理前登记 Runtime 的硬截止解除绑定方法。该方法按必要生命周期保留实例，但 App 不增加可供业务使用的 Runtime 服务字段。`App.disarm_watchdog()` 仅关闭回调栈，调用位置仍在 `__main__` 的 `asyncio.run()` 与线程池结束之后；Runtime 注销不提前取消硬截止。未取得 Runtime 的启动失败保留空栈。注册清单与倒序注销策略、资源清理 drain 和实际异常传播保持，未运行校验或应用。

## 注销失败实例保留字段移除（2026-10-30）

删除 `Application._failed_owner_refs` 字段与注销异常时的追加操作，该字段原本没有读取方；注销异常分支仍调用 `_hold_failed_shutdown(error, runtime)`。本节更新前文“注销异常仍保留 owner”中通过实例字段保留的部分，不改变函数局部引用、持久化保存、注销顺序或资源清理流程。未运行校验或应用。

## 日志能力继承与 Logger 根级联关闭（2026-10-30，当前约定）

`interface/` 中20个非 Logger System 接口统一继承 `ILoggableSystem`，具体实现和原业务构造保持不变；FrontendSink 继续通过 IFrontendSink 取得 IAgentSink 事件契约。能力基类只自动增加 `ILoggerSystem` 依赖并提供现有转发方法，不新增服务槽位、Logger 缓存或日志输出。`ILoggerSystem` 自身仍直接继承 `AsyncSystem`，LoggerSystem 不依赖 Runtime，是所有业务 System 的依赖根；21个槽位不变。

Application 不再保存 `_registered_types`，`_unregister_systems()` 统一等待 `shoudown_system(ILoggerSystem)`。framework 在关闭根前递归关闭依赖方，不以登记清单倒序代替依赖图，也不逐节点重试注销；正常关闭和启动失败回收共用这个入口。根级联失败直接进入既有外层异常边界，不再转交逐节点失败保留逻辑，且跳过其后的最终 drain。尚未完成 awake 的节点不执行 framework 关闭钩子，本次不重写其资源协议。

级联成功后使用现有 Runtime 局部对象封闭并等待资源清理；drain 失败只加入关闭异常组，不调用已注销后的 Runtime 诊断方法补日志。`ILoggerSystem` 开始自身注销后日志能力结束，不增加缓存 Logger、备用日志出口或直接终端输出，错误只通过异常传播。现有入口、Runtime 和资源清理模块的标准日志调用尚未迁移，本阶段不声称全面完成日志终止边界；活动事件、History 和其他持久化不变。

本节替代前文逆清单逐节点注销和相关局部异常保留的旧描述，不恢复 `_runtime_ref` 或 `_failed_owner_refs`，不改变业务停止顺序、ExitStack 与5秒硬截止。仅完成源码和只读差异审阅，未运行测试、校验、实际导入、构建或应用，待用户完整部署验收。

## Runtime 依赖声明来源（2026-10-30）

19个依赖 `IRuntimeSystem` 的接口改继承 `IDPRuntimeSystem`，构造只声明其他业务依赖；Runtime 和 Logger 依赖分别由该公共基类及其父类 `ILoggableSystem` 自动加入。`IRuntimeSystem` 自身保留 `ILoggableSystem` 基类，Logger 无 Runtime 依赖。`IDPRuntimeSystem` 不是新槽位，21个槽位及各节点最终依赖集合不变，Application 和关闭编排不改。本节更新前文所有业务接口直接继承 `ILoggableSystem` 的描述。

12个接口的重复抽象 `runtime` 属性收敛至公共基类，具体实现中的缓存属性覆写不删除。framework 在调用 `virtual_shotdown()` 前解除架构绑定，基类默认 `runtime` 通过 `get_system()` 查询只适用于架构仍绑定的阶段；关闭钩子和迟到回调保留现有 `_runtime`、绑定方法或局部引用。Agentspace、Sandbox、Profile 等原有上下文访问不因新基类而改写，叶服务及非 System 对象保持显式注入或查询。无资源所有权、持久化或硬截止变更；未运行校验、构建、实际导入或应用。

## Runtime 无缓存与绑定期间关闭（2026-10-30，后续修订）

本节覆盖前节缓存保留约定：基础设施System移除Runtime实例缓存和同名属性覆写，统一使用继承`runtime`，Sandbox/Profile/Agentspace初始化也用此属性。已有RuntimeContext、Runner、Sandbox及叶服务职责不变，非System注入不改。

`IDPRuntimeSystem`持有关闭准备和失败启动清理的唯一task。Application先等待实际failed-awake清理，再等待已唤醒Registry的真实工作，使用继承依赖栈的局部逆序快照完成各节点`prepare_shutdown`，然后仍只做一次Logger根级联；解绑后公共钩子只检查准备结果。准备失败保留绑定及主loop到原硬截止，根级联/最终drain的原异常边界不扩大。

Agentspace恢复task由实例持有，部分初始化失败也等待恢复线程与watcher真实结束后才close EventHub。LSP核对进程/读线程终局；Shell区分登记前必要交接失败与已登记的可选释放错误；Runner在原wait_idle预算内确认消费者和I/O交接，跨线程清理及native观察提前绑定能力。元数据/模态请求仍由原TaskOwner取消和结算。

子进程/PTY/浏览器连接的已登记纯释放继续由Runtime清理登记器最终drain。工具线程池原软观察pending仍按既有task/线程退出阶段持有，不在本轮扩大改造或宣称由drain覆盖；日志退出边界既存限制保留。21槽位、依赖、持久化、History顺序、ExitStack与5秒硬截止不变。仅源码及只读审阅，未运行校验、导入、测试、构建或应用。

## Gateway API端点组件装配（2026-10-31）

GatewaySystem._start改为build_router_app(self)。已有admission、TaskOwner与SessionExportService先就绪，再由工厂把91个APIComponent通过add_component绑定到这个同一实例，显式登记92条路由；不经Application查询尚未awake的Gateway槽位，不创建备用服务/Runtime/Owner。server仅工厂，具体端点和共享辅助位于gateway/apis、api_support、http_boundary、notifications及frontend_assets。

组件只持有framework父关系，单请求/连接状态保持局部；FastAPI、uvicorn、socket、真实serve/ready及导出线程池仍唯一归Gateway。原启动失败清理、端口占用普通拒绝、History先落盘后关闭输出、绑定期间关闭准备与Logger根级联保持。HTTP准入限制新工作，不逐次限制旧输出；未知异常继续原边界传播。无System槽位/依赖/持久化/key变更，未运行校验、导入、构建或应用。




