# util/ — 前置辅助模块

## Application装配清单（2026-11-09）

新增`system_manifest.py::build_system_manifest(context)`，承接原`system.application._build_system_manifest`，返回原22个有序「接口类型、实现实例」配对；参数、构造顺序和返回结构保持，不保留旧私有入口。Application.start在原调用位置获取清单，继续独立负责图校验、注册、唤醒和关闭，System仍归唯一Application的framework注册表持有。

这是本包明确的装配入口例外：模块顶层只导入interface契约，AsyncSystem/RuntimeContext只在TYPE_CHECKING引用；函数调用时允许延迟导入abstract、buildin_tools、component、entry、gateway、subagent和system的具体实现并创建新实例。模块导入不构造System、不查询Application；函数不注册、唤醒、缓存System或持有生命周期，不是通用纯转换或离线入口。该例外不放宽其他util模块的业务依赖约束，包入口保持为空。

须配套部署`system/application.py`和新模块并重启；无前端、持久化格式或easysave key变化。仅源码/文档与只读差异审阅，未运行导入、测试、校验、构建或应用。

## 启动端口占用识别（2026-11-09）

`error_utils.contains_port_busy(error: BaseException) -> bool`由`main.py`迁入，识别直接的`GatewayPortBusyError`或嵌套`BaseExceptionGroup`中的任意匹配成员，保持原短路判断；不遍历异常cause/context，不改变启动端口占用按普通停止退出的策略。异常类型从`entity.error`显式导入，不依赖Gateway或Application实现，不查询架构。`main.py`仅导入并调用该函数，旧私有函数和未使用的局部异常导入删除。仅源码/文档整理，未运行导入、测试、校验、构建或应用。

## 工具时间文本与元信息副本（2026-11-06，适配类型化结果）

`time_format.py`提供`format_unix_timestamp(timestamp: float) -> str`与`format_unix_milliseconds(timestamp_ms: int | float) -> str`，单位分别固定为Unix秒／毫秒，不猜单位或解析字符串。运行机器本地时区按原瞬间从UTC转换，不缓存当前偏移；文本为`YYYY-MM-DD HH:MM:SS ±HH:MM`，毫秒入口增加固定三位`.mmm`，历史偏移中的秒完整保留。秒入口先取数学下界到整秒，毫秒入口先取数学下界到整毫秒后用整数商余拆分，防止负小数向零截断及微秒舍入进位。两入口共用私有`_format_local_datetime`，0是合法纪元，缺失值语义由工具承担。

上述两个Unix入口只接受有限int／float，bool和其他类型抛TypeError，非有限float抛ValueError；平台日期／时区范围错误原样传播，不回退当前时间或伪造默认日期。模块只依赖标准库datetime／math，无业务依赖、I/O、时区配置或全局缓存，格式字面量只私用于格式函数。

`format_iso_timestamp(timestamp: str | None) -> str | None`用于已有带时区ISO的工具展示：None保持，其他非str类型TypeError；标准库fromisoformat解析失败或utcoffset为None时ValueError，不猜时区。解析后转UTC并减去Unix纪元，以timedelta整日及非负整秒取得所在秒，再复用format_unix_timestamp；不用浮点timestamp／total_seconds，不把负小数向零截断或将微秒舍入进下一秒。Z／正负偏移表示同一瞬间时产生同一宿主本地文本，0仍是合法纪元，超出平台支持范围真实失败。Cron等工具在包装为ToolOutput之前转换输出数据，正式数据进入StructuredDataBlock；服务ISO及其微秒不改，新增人工验收见任务2026-11-06_3的V43—V56。

`tool_result_metadata.py`的`project_tool_result_time_metadata(payload: dict[str, Any]) -> dict[str, Any]`对顶层`_meta`字典中明确存在的`application_time_ms`生成独立顶层／元信息副本：模型副本以带偏移的`application_time`表达绝对时刻，移除重复的绝对毫秒键，时长、相对偏移及其他键保持。输入原字典不改；没有该键或元信息不是字典时原样返回，不推断未知数据。正式ToolResultMessage.get_content只把独立call_meta构造成调用局部元信息数据交给此转换边界，不从content中的业务dict、JSON或媒体尾部TextBlock取值；权威call_meta及有序正式正文不变。

`project_tool_result_time_text(text: str) -> str`仍是只解析完整JSON对象的低层辅助函数：解析失败、非对象或无变化保留原文，仅捕获JSONDecodeError，非法日期／类型／范围错误传播。该辅助函数不构成新版工具正文协议，正式工具消息不借它解析旧结果。旧History v1/v2仅在版本化加载边界迁移为v3，随后统一读取正式call_meta；既有业务正文时间不回填。

元信息模块只依赖标准库json／typing及time_format，不导入entity、正式消息或业务实现，不作为HTTP／持久化编码器。两个模块均不导入Application、不拥有生命周期，util包入口保持空。时间展示不额外升级easysave版本；当前History v3及FileSystem委托以下节为准。配套部署及V01—V42人工验收见任务2026-11-06_3，须与类型化结果、全部调用方成组交付。未运行实际导入、测试、校验、构建或应用。

## P5正式替代接口与临时标记（2026-11-08，已实施）

正式接口仍为IFileSystem.save_model_atomic(key, config, BaseModel)，运行期入口内部查询架构，不传递或缓存FS。P5将模型外层唯一临时后缀恢复为FILESYSTEM_INTERNAL_ATOMIC_TMP_SUFFIX（.agentspace.tmp），与退役easysave_io原策略一致；普通write_text_atomic默认FILESYSTEM_ATOMIC_TMP_SUFFIX仍为.tmp。原AGENTSPACE_ATOMIC_TMP_SUFFIX通过窄模块引用同一内部标记，Watcher的包含过滤、Profile/编辑器实际值和嵌套产物忽略策略保持，不扩大到普通.tmp/.bak/.es。

atomic_io.py/easysave_io.py继续退役，不恢复兼容实现；BaseModel/引用图、其他key、正式存储版本、提交和失败清理保持。运行期文件查询可用期由Application失败启动的准备边界保证，FileSystem不增加Runtime依赖。源码修正待用户确认及重新REVIEW，未运行保存、导入、测试、校验、构建或应用；部署说明见[FileSystem文档](../system/filesystem/DEV-README.md#整批部署与回滚)。

## 运行期审阅与旧I/O模块退役（2026-11-08，最终实施）

77—80已完成源码范围内的调用、直接文件操作分类和关闭调用链审阅。确认没有外部调用者后，删除atomic_io.py与easysave_io.py，不保留兼容入口或另一套底层实现。原原子替换、共享删除读取、独占/无覆盖操作和类型保留发布统一由IFileSystem提供，业务调用在原锁/版本/提交边界内查询架构；通用服务接收调用方EasySaveConfig，不反向导入业务typeref。

保留的直接磁盘入口为util.pathutils/templates的启动前/离线读法和util.pkgmgr的启动前which；运行期已转到system同名入口。entity.messages默认离线reader、纯render、纯包管理器候选函数及pre-skills/office/docx/scripts/comment.py离线模板目录调用保持；宿主两份LLM客户端所有相关转换显式传运行期reader。没有按Application是否存在选择回退，历史章节中的atomic_io/easysave_io名称只描述迁移前实现。

审阅区分FS/绑定目录项元信息、已打开流/fd、库内部codec/响应、纯路径/文字和会话业务查询。FS-D4/FS-D6只扩展必须适配的已知宿主调用方，其他宿主钩子的直接I/O明确登记在任务例外表，未扩大本批重构范围。仅源码/rg/git diff，未运行导入、测试、校验、构建、应用或运行时读写；完整退役清单与交付要求见[FileSystem文档](../system/filesystem/DEV-README.md#整批部署与回滚)。

## 路径、模板及包管理器的启动前/运行期边界（2026-11-08，阶段7）

util.pathutils四个原路径函数和util.templates的select_template_root/read_template_path/read_template保留启动前/离线用途与原签名，不增加FS参数，不根据Application是否存在选择实现。运行期对应入口为system.paths、system.templates.read_template和system.pkgmgr.detect_package_manager，在函数内部查正式IFileSystem；路径基准继续使用util.pathutils.__file__，返回当前代码副本与模板目录的含义不变。新的system模块是独立运行期能力入口，不是旧模块的兼容转发，也不新增System槽位或服务缓存。

util.pkgmgr提取纯package_manager_candidates() -> tuple[tuple[str, str], ...]供启动前/运行期共用：pnpm优先、npm回退、Windows返回.cmd名字保持；启动前detect仍用shutil.which，运行期用FS.which。__main__保留原启动前导入；共享纯render_multi_agent_prompt保留在util.templates。entity.messages默认离线模板读取仍在该模块，实际LLM客户端显式传入运行期template_reader业务回调；回调不含FS对象，不进入模型字段/持久化或普通消息格式化kwargs。模块导入与纯转换不要求Application。

## 本地字体的运行期文件访问（2026-11-08，阶段6）

local_fonts.resolve_local_font(font_path, *, strict_reparse=False)与reject_reparse_components(path)保持原签名，在纯参数校验后于函数内部延迟导入Application/IFileSystem，并通过架构查询委托实际resolve、存在/类型/大小检查和逐组件lstat。调用要求Application可用，不捕获查询失败回退直接Path I/O；模块导入和local_font_mime_type等纯转换不查询架构。在线字体路由仍允许原相对路径规则，导出仍要求绝对路径并拒绝链接/reparse，错误code/status和大小/MIME限制保持。网关与导出调用无FS实参可传播，FileResponse内部文件访问仍归框架。

## History存取的FileSystem架构查询（2026-11-08，P3修正）

`history_storage.load_history_file(path: Path) -> History`在函数内部延迟导入Application和IFileSystem，通过Application.current().get_system(IFileSystem)取得服务，实际exists/contains/load委托该服务；不接收或缓存FS实例。模块导入不查询架构，调用该运行期I/O入口要求Application可用，查询失败直接传播。v3/v2/v1选择、逐版本解码配置、校验、内存迁移和错误传播保持原样。select_history_key/normalize_loaded_history及其他纯转换签名不变，离线read_history继续使用raw_load及这些纯接口，不要求Application。

SessionStore和子Agent编排上下文直接调用无FS参数的加载器；FileSystem不接管History版本或工具配对清理。45—48已实施路径/模板/包管理器运行期入口及消息reader回调，后续迁移保持业务输入签名，在运行期I/O入口内部查询架构；util保留启动前和离线读法，不以Application是否存在动态选择路径。旧atomic_io/easysave_io已在79项核对无外部调用后删除，能力只保留于正式FileSystem；未运行导入、校验、测试、构建或应用。

## 文件媒体MIME推断与分类（2026-11-07）

新增`media_files.py`，公开`guess_media_mime(path: str) -> str`与`classify_media_mime(mime_type: str) -> tuple[ModalityType, int] | None`，供Read和ReadForward共享。前者保持标准库mimetypes.guess_type的原有行为，未知返回application/octet-stream；后者精确匹配entity.constant的三组MIME并返回已有ModalityType与对应单文件字节上限，不扩展格式或归一化。

两个函数不读取目标媒体文件、不执行项目业务I/O、不查询Application或System；mimetypes首次调用可能进行既有系统MIME初始化，不能据此承诺标准库内部无I/O。实现仅运行期依赖标准库和entity.constant，ModalityType通过TYPE_CHECKING从entity.puretype.modality引用；无正式消息或后期纯类型依赖、业务服务、缓存或生命周期。util/__init__.py保持原样，调用方显式导入职责子模块。

原filesystem中的私有MIME/格式/单文件限制改为正式常量包的共享定义，Read原行为保持；ReadForward正式归属filesystem，无需导入其他工具模块。无第三方依赖或持久化变化；仅源码/文档及只读审阅，未运行导入、校验、测试、构建或应用。

## 动态端点名称与地址（2026-11-07）

新增dynamic_endpoint_urls.py，公开normalize_dynamic_endpoint_name、build_dynamic_endpoint_path及build_dynamic_endpoint_address。仅依赖标准库unicodedata/urllib.parse、entity.constant、entity.error和puretype中的地址/注册模型，不依赖Application、System、Loop或全局配置，不持有状态；util包入口保持原样。

归一化只按工具既有名称约定处理普通空格与斜杠；逐段验证原始身份并用quote(safe='')编码，支持中文及字面百分号，不解码预编码输入。不可路由路径段或不能形成地址的配置抛DynamicEndpointInputError。0.0.0.0仅在生成地址时映射回环，并返回明确作用域说明；不修改监听或推断外部地址。服务在写盘前调用该边界，注册/列表复用，不通过后置格式化发现坏注册。没有easysave变化，未运行导入或校验。

## 正式内容工具与History v3（2026-11-07，当前约定）

`message_content.py` 提供严格四种wire转换、正文后接嵌入内容的两层位置遍历、隔离复制/替换和无媒体载荷的message_to_plain_text；不递归业务JSON猜测媒体，不访问运行期System。`tool_results.py` 显式构造普通JSON/错误输出、验证ToolOutput、读取单结构化正文和创建正式工具消息，不依赖Application。

`history_storage.py` 统一select_history_key、load_history_file、normalize_loaded_history、migrate_legacy_history和validate_current_history。contains后按v3/v2/v1选择，逐版本namespace将旧根/工具解码为冻结模型；memo保留未变消息/媒体及末用户引用，转换只在内存。v1重置新增mod字段，v2保留；明确旧字典/尾部/字符串协议才恢复嵌入媒体，普通正文不猜测，冲突、未知块或遗留_user_blocks拒绝。v3验证完整正式字段、严格JSON/bool、mod、嵌入及媒体身份，不整图dump/validate重建。不存在key或损坏新图均明确失败，不回退备份或伪空。

此处覆盖下文早期v2-only约定。加载不写盘、不清理工具配对；主/普通子存储正常保存前验证，直接写v3模型并保留旧key冻结图。开发辅助单快照raw_load复用版本配置和规范化，但不忽略未知字段；运行期仅v1保留忽略退役未知字段的既有政策。未运行导入、校验、历史读取或保存验收。

## 类型保留模型的原子发布（2026-11-04，已退役历史实现）

以下为原实现记录；当前接口为IFileSystem.save_model_atomic(key, config, data)，正式实现位于system/filesystem/_easysave.py，util/easysave_io.py已删除。

新增`easysave_io.save_model_atomic(key: str, path: Path, data: BaseModel) -> None`，供目标存储后续提交复用。目标原字节复制到唯一同目录临时文件，保留其他key；仅目标缺失时初始化空JSON容器。直接把BaseModel传给easysave，嵌套保存和清理全部返回后再用已有replace_atomic发布，成功后不执行多余清理或日志。失败仅删除本次外层临时文件，主失败和清理失败以异常组同时保留；不扫描未知备份、不自动业务重试。

新模块依赖easysave、pydantic、entity.constant、entity.typeref及util.atomic_io，不依赖System/Loop/Application。typeref经消息类型的既有util.templates路径不反向导入本模块；util包入口仍不聚合。现有Profile保存未迁移，不宣称跨文件事务、跨进程协调或外层目录fsync保证。未运行实际导入、测试、校验、构建或应用。

## 完整LLMProfile对象图（2026-11-05）

llm_profile_graph.py公开clone_profile_graph(Sequence[LLMProfile])与same_profile_graph(left,right)。复制先为每个可达节点生成三个已知引用清空的独立副本，再深复制其完整普通字段，最后按身份重连image/audio/video引用；源图不修改，输入顺序、重复根、自引用、互引用和共享节点保持。比较使用双向身份配对和清空引用后的BaseModel值比较，禁止直接比较带环根或dump/JSON降级。

本模块只依赖标准库及entity.puretype.llm，无System、Application、I/O、全局缓存；util包入口保持为空。Store调用方独立维护根成员约束，运行副本复制不要求根身份。新增普通字段自动保留，未来新增Profile引用字段须同步图协议和验收。它不是新的序列化格式，不改变任何easysave key；未执行导入、测试或校验。

## 兼容原子替换的只读接口（2026-11-03，已退役路径的历史约定）

以下语义由IFileSystem.read_bytes_shared_delete保留，正式实现位于system/filesystem/_atomic.py，util/atomic_io.py已删除。

`atomic_io.read_bytes_shared_delete(path: _PathT) -> bytes`提供物理路径字节读取。非Windows沿`Path.read_bytes`；Windows在既有kernel32条件绑定中增加CreateFileW/CloseHandle，完整声明ABI，以GENERIC_READ、FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE、OPEN_EXISTING和FILE_ATTRIBUTE_NORMAL打开。不创建、截断、写入或请求删除权限，不回退普通open、不重试、不绕过其他独占句柄；路径正规化与既有原子替换一致，不提供新长路径保证。

句柄只属于调用局部：open_osfhandle成功前由函数持有HANDLE，失败只尝试CloseHandle一次并核对返回值；成功后由函数统一持有CRT fd，流通过`os.fdopen(..., closefd=False)`借用。流构造失败仍由函数关闭fd；成功则先关流再关fd，流关闭失败仍继续尝试关闭fd，各资源至多一次关闭，不因EBADF重试。msvcrt仅在读取函数通过非Windows早退后局部导入，ctypes也在该处显式局部导入，避免静态分析把函数外平台条件绑定判断为可能未绑定；无新增包依赖、业务依赖、后台资源或util包入口导出。

原操作及必要释放均成功才返回bytes；单失败原样抛出，多失败按发生顺序组成标准BaseExceptionGroup。CloseHandle失败立即取得WinError，释放失败记录阶段、路径和原异常，不含文件内容；失败不宣称已释放，也不安排后台重试。直接调用方必须处理真实异常；watcher单独保留非权威版本观察的OSError→None，并对纯I/O异常组记录后作相同投影，混合组仍完整传播。共享删除许可仅避免本读者阻挡替换，不是事务快照、权限提升或外部占用修复。

既有写入/移动函数、重试次数与策略不变；仅源码与只读差异审阅，未运行实际导入、测试、校验、构建或应用。Windows ABI、部分流构造及释放失败人工验收见任务`2026-11-03_2_profile-save-sharing-violation.md`的V06—V10/V18及R1扩展。

## History版本读取（2026-11-01）

新增history_storage.py：select_history_key显式v2优先/legacy v1回退，仅无v2时允许v1，未知key拒绝；load_history_file逐key contains后load；normalize_loaded_history核对正式对象并对v1仅在内存置旧输入processed=true、清空新mod字段，不解析正文重建加载记录。本节为早期版本描述，当前v3优先规则与运行期load_history_file的架构查询以上文为准；纯转换无Application、System、Loop依赖，加载无写盘或配对清理。

新增依赖为已核实无反向依赖的entity.messages、entity.typeref、相关常量及easysave；messages不依赖history_storage，util包入口仍为空。运行时v1跳过退役未知字段、v2严格，开发辅助单快照raw_load两版均严格，二者差别明确记录而不伪装成同一兼容承诺。旧key冻结项不用于错误恢复，新保存只写v2。

该模块可被主/子History恢复及开发辅助读取复用，不是新的存储协议。未运行校验、导入、构建或应用。

本包承载无需 Application 装配即可导入的辅助函数模块。纯转换、启动前和离线函数可独立复用，明确属于运行期的I/O入口调用时要求架构可用。前置辅助模块的规范定义见根目录 `DEV-glossary.md`；“前置”不等于所有函数无 I/O，也不表示把本包整体提前初始化。

## 异常定义包（2026-10-30）

`MetaFormatError` 与 `LocalFontAccessError` 唯一定义于 `entity/error/util.py`，`file_metadata.py`、`local_fonts.py` 只导入并抛出同一类型；所有调用方统一 `from entity.error import X`，不从 util 业务模块间接导入异常。标准库/第三方异常来源不变。所有 origin仓库自定义异常（含内部控制信号）的定义与显式导出规则见 [异常定义包文档](../entity/error/DEV-README.md)；私有 `_SourceUnavailable` 仅从 `entity.error.session_export` 显式导入且不公开。

异常保留原 `ValueError` 家族、字段、构造与异常链，不强行改 BaseModel，不改变元数据解析错误、字体拒绝或快速失败语义。本包新增 `entity.error` 依赖，异常定义包在运行时仅依赖标准库，不反向导入 util 或具体业务实现；其 `system.py` 仅在 `TYPE_CHECKING` 下从 `entity.puretype.resource_cleanup` 导入 `CleanupWarning` 供类型检查，不构成运行时依赖，不通过业务 System 取得数据，也不引入 Application 装配依赖。

异常不进 easysave/typeref，存储 key 未变。本次仅源码迁移与文档同步，未运行测试、实际导入、构建、校验或应用；用户须停机完整部署新包与全部调用方并重启，注意合并复制残留，开发助手AI不操作 workspace。

## 依赖与初始化边界

- 允许标准库、第三方库、已经核实不会反向引入业务实现的 `entity/` 或 `interface/` 子模块，以及本包其他前置辅助模块。
- 检查范围包括模块级、函数内部、平台条件分支和 `TYPE_CHECKING` 中的导入。明确属于运行期的文件I/O入口可在函数内部延迟导入Application/IFileSystem并查询架构；`system_manifest.build_system_manifest`作为明确的装配入口，另允许在函数内部延迟导入并构造具体System，范围以上文说明为准。其余延迟导入不豁免依赖约束。
- 纯转换、启动前和离线函数不导入具体System或查询Application；运行期I/O入口只通过Application.current().get_system(IFileSystem)取得文件服务，不传播FS参数，不捕获架构查询失败后回退直接I/O。模块导入期不查询或缓存服务，不持有业务生命周期、共享业务缓存或后台资源；不因此放宽对entry/subagent/gateway/component/abstract具体实现的依赖。
- `__init__.py` 保持为空，调用方显式导入职责子模块，不建立全包聚合导出、运行时初始化、旧路径代理或 `sys.modules` 别名。
- 项目内依赖按具体函数边界审查：常量、异常、模型与其他util模块须核实无反向依赖，运行期I/O入口另允许上述局部架构查询；不能把整个entity/interface包无条件视为安全依赖。

## 模块地图

| 模块 | 职责 | 项目内依赖 |
|---|---|---|
| `system_manifest.py` | Application装配清单；调用时构造并返回22个有序接口/实现配对，不注册或缓存 | interface契约；TYPE_CHECKING引用framework.AsyncSystem/system.context.RuntimeContext；函数内延迟导入具体System（明确的装配入口例外） |
| `pathutils.py` | 项目根、当前代码副本根与模板路径 | 无 |
| `templates.py` | 模板读取、多Agent模板占位符渲染 | `util.pathutils`；渲染函数内 `entity.constant` |
| `text_codec.py` | 编码探测、解码与 LF 分行/行尾处理 | 无 |
| `text_preview.py` | 不改变原文的逐行展示截断 | `util.text_codec` |
| `media_files.py` | 不读取目标媒体文件的MIME推断与精确媒体分类，保持标准库既有初始化 | `entity.constant`；TYPE_CHECKING引用`entity.puretype.modality.ModalityType` |
| `convert.py` | 枚举、布尔值转换 | 无 |
| `error_utils.py` | 异常组中的端口占用识别，以及可恢复辅助副作用的日志与同步/异步调用包装 | `entity.error` |
| `file_metadata.py` | 同级元数据文本解析；抛出统一 `MetaFormatError` | `entity.error` |
| `local_fonts.py` | 字体路径/MIME校验；抛出统一 `LocalFontAccessError` | `entity.constant`、`entity.error`；运行期I/O函数局部依赖Application/IFileSystem |
| `pkgmgr.py` | 纯候选列表与启动前包管理器探测，Windows 返回显式 `.cmd` 名称 | 无 |

`pathutils.py` 与迁移前处于相同目录深度；`get_agent_dir()` 仍指当前代码副本根，模板仍位于其 `templates/`。路径查询和模板/字体文件读取发生于函数调用，不在包导入时扫描模板或启动服务。启动前/离线调用方使用util.pathutils；运行期需要模板目录的调用方从system.paths导入get_templates_dir，模板正文使用system.templates.read_template，纯渲染仍从util.templates导入。

## 平台限制与既有行为

Windows原子操作的kernel32绑定现位于system/filesystem/_atomic.py；util不再包含原子I/O模块，空包入口不因导入其他辅助函数绑定该DLL。路径/模板/pkgmgr启动前入口保留，不能在这些入口中查询尚未创建的Application。

前次整文件迁移的模板缺失空串、LF/CRLF与元数据展示、字体在线/导出权限及原子重试语义仍保留。物理I/O实现现在由FileSystem承担，日志沿实际定义模块；运行期字体/History helper只在调用时查架构，离线接口保持独立。持久化模型、typeref映射和easysave key未改，当前Application为22个System，FileSystem及依赖方向见本页开头和正式服务文档。

## 调用与部署

前置辅助函数继续显式使用util职责模块。原system下整文件迁移的旧模块不保留兼容转发；新增system.paths/templates/pkgmgr仅作为内部查架构的运行期入口。消息层默认离线模板依赖仍为entity.messages → util.templates → util.pathutils，运行期客户端通过template_reader传入system.templates.read_template；消息模型和纯格式转换器不导入Application或运行期入口。模板纯渲染另依赖entity.constant。

部署须同步完整批次的辅助模块和所有调用方。启动入口的合并复制不保证清除目标侧旧文件，已有运行进程也不会自动替换已加载模块。用户应完成整批部署并重启对应进程后验收。已生成技能不会因预置技能源变化自动覆盖，需要用户定向同步对应技能脚本并保留其他修改；开发助手AI不处理运行时副本或已生成技能。

## 验收状态

本次仅实施源码并做文件、导入和差异的只读静态审阅；未运行测试、实际导入、校验、构建或应用。正式运行验收由用户完成，不在 origin仓库添加测试源、夹具或测试入口。
