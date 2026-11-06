# util/ — 前置辅助模块

## 工具时间文本与元信息副本（2026-11-06，当前约定）

`time_format.py`提供`format_unix_timestamp(timestamp: float) -> str`与`format_unix_milliseconds(timestamp_ms: int | float) -> str`，单位分别固定为Unix秒／毫秒，不猜单位或解析字符串。运行机器本地时区按原瞬间从UTC转换，不缓存当前偏移；文本为`YYYY-MM-DD HH:MM:SS ±HH:MM`，毫秒入口增加固定三位`.mmm`，历史偏移中的秒完整保留。秒入口先取数学下界到整秒，毫秒入口先取数学下界到整毫秒后用整数商余拆分，防止负小数向零截断及微秒舍入进位。两入口共用私有`_format_local_datetime`，0是合法纪元，缺失值语义由工具承担。

上述两个Unix入口只接受有限int／float，bool和其他类型抛TypeError，非有限float抛ValueError；平台日期／时区范围错误原样传播，不回退当前时间或伪造默认日期。模块只依赖标准库datetime／math，无业务依赖、I/O、时区配置或全局缓存，格式字面量只私用于格式函数。

`format_iso_timestamp(timestamp: str | None) -> str | None`用于已有带时区ISO的工具展示：None保持，其他非str类型TypeError；标准库fromisoformat解析失败或utcoffset为None时ValueError，不猜时区。解析后转UTC并减去Unix纪元，以timedelta整日及非负整秒取得所在秒，再复用format_unix_timestamp；不用浮点timestamp／total_seconds，不把负小数向零截断或将微秒舍入进下一秒。Z／正负偏移表示同一瞬间时产生同一宿主本地文本，0仍是合法纪元，超出平台支持范围真实失败。Cron工具只将此函数用于输出副本，服务ISO及其微秒不改，新增人工验收见任务2026-11-06_3的V43—V56。

`tool_result_metadata.py`的`project_tool_result_time_metadata(payload: dict[str, Any]) -> dict[str, Any]`仅对顶层`_meta`字典中明确存在的`application_time_ms`生成独立顶层／元信息副本：模型副本以带偏移的`application_time`表达绝对时刻，移除重复的绝对毫秒键，时长、相对偏移及其他键保持。输入原字典不改；没有该键或元信息不是字典时原样返回，不推断未知数据。`project_tool_result_time_text(text: str) -> str`只解析完整JSON对象，解析失败、非对象或无变化保留原文；仅捕获JSONDecodeError，非法日期／类型／范围错误传播。

元信息模块只依赖标准库json／typing及time_format，不导入entity、正式消息或业务实现，供`ToolResultMessage.get_content`生成模型读取副本，不作为HTTP／持久化编码器。两个模块均不导入Application、不拥有生命周期，util包入口保持空。权威content、前端机器元信息及easysave版本保持；配套部署及V01—V42人工验收见任务2026-11-06_3。未运行实际导入、测试、校验、构建或应用。

## 类型保留模型的原子发布（2026-11-04，基础实施）

新增`easysave_io.save_model_atomic(key: str, path: Path, data: BaseModel) -> None`，供目标存储后续提交复用。目标原字节复制到唯一同目录临时文件，保留其他key；仅目标缺失时初始化空JSON容器。直接把BaseModel传给easysave，嵌套保存和清理全部返回后再用已有replace_atomic发布，成功后不执行多余清理或日志。失败仅删除本次外层临时文件，主失败和清理失败以异常组同时保留；不扫描未知备份、不自动业务重试。

新模块依赖easysave、pydantic、entity.constant、entity.typeref及util.atomic_io，不依赖System/Loop/Application。typeref经消息类型的既有util.templates路径不反向导入本模块；util包入口仍不聚合。现有Profile保存未迁移，不宣称跨文件事务、跨进程协调或外层目录fsync保证。未运行实际导入、测试、校验、构建或应用。

## 完整LLMProfile对象图（2026-11-05）

llm_profile_graph.py公开clone_profile_graph(Sequence[LLMProfile])与same_profile_graph(left,right)。复制先为每个可达节点生成三个已知引用清空的独立副本，再深复制其完整普通字段，最后按身份重连image/audio/video引用；源图不修改，输入顺序、重复根、自引用、互引用和共享节点保持。比较使用双向身份配对和清空引用后的BaseModel值比较，禁止直接比较带环根或dump/JSON降级。

本模块只依赖标准库及entity.puretype.llm，无System、Application、I/O、全局缓存；util包入口保持为空。Store调用方独立维护根成员约束，运行副本复制不要求根身份。新增普通字段自动保留，未来新增Profile引用字段须同步图协议和验收。它不是新的序列化格式，不改变任何easysave key；未执行导入、测试或校验。

## 兼容原子替换的只读接口（2026-11-03，当前约定）

`atomic_io.read_bytes_shared_delete(path: _PathT) -> bytes`提供物理路径字节读取。非Windows沿`Path.read_bytes`；Windows在既有kernel32条件绑定中增加CreateFileW/CloseHandle，完整声明ABI，以GENERIC_READ、FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE、OPEN_EXISTING和FILE_ATTRIBUTE_NORMAL打开。不创建、截断、写入或请求删除权限，不回退普通open、不重试、不绕过其他独占句柄；路径正规化与既有原子替换一致，不提供新长路径保证。

句柄只属于调用局部：open_osfhandle成功前由函数持有HANDLE，失败只尝试CloseHandle一次并核对返回值；成功后由函数统一持有CRT fd，流通过`os.fdopen(..., closefd=False)`借用。流构造失败仍由函数关闭fd；成功则先关流再关fd，流关闭失败仍继续尝试关闭fd，各资源至多一次关闭，不因EBADF重试。msvcrt仅在读取函数通过非Windows早退后局部导入，ctypes也在该处显式局部导入，避免静态分析把函数外平台条件绑定判断为可能未绑定；无新增包依赖、业务依赖、后台资源或util包入口导出。

原操作及必要释放均成功才返回bytes；单失败原样抛出，多失败按发生顺序组成标准BaseExceptionGroup。CloseHandle失败立即取得WinError，释放失败记录阶段、路径和原异常，不含文件内容；失败不宣称已释放，也不安排后台重试。直接调用方必须处理真实异常；watcher单独保留非权威版本观察的OSError→None，并对纯I/O异常组记录后作相同投影，混合组仍完整传播。共享删除许可仅避免本读者阻挡替换，不是事务快照、权限提升或外部占用修复。

既有写入/移动函数、重试次数与策略不变；仅源码与只读差异审阅，未运行实际导入、测试、校验、构建或应用。Windows ABI、部分流构造及释放失败人工验收见任务`2026-11-03_2_profile-save-sharing-violation.md`的V06—V10/V18及R1扩展。

## History版本读取（2026-11-01）

新增history_storage.py：select_history_key显式v2优先/legacy v1回退，仅无v2时允许v1，未知key拒绝；load_history_file逐key contains后load；normalize_loaded_history核对正式对象并对v1仅在内存置旧输入processed=true、清空新mod字段，不解析正文重建加载记录。无Application、System、Loop依赖，无写盘或配对清理。

新增依赖为已核实无反向依赖的entity.messages、entity.typeref、相关常量及easysave；messages不依赖history_storage，util包入口仍为空。运行时v1跳过退役未知字段、v2严格，开发辅助单快照raw_load两版均严格，二者差别明确记录而不伪装成同一兼容承诺。旧key冻结项不用于错误恢复，新保存只写v2。

该模块可被主/子History恢复及开发辅助读取复用，不是新的存储协议。未运行校验、导入、构建或应用。

本包承载无需 Application 装配即可导入和复用的辅助函数模块。前置辅助模块的规范定义见根目录 `DEV-glossary.md`；“前置”表示依赖方向，不等于所有函数无 I/O，也不表示把本包整体提前初始化。

## 异常定义包（2026-10-30）

`MetaFormatError` 与 `LocalFontAccessError` 唯一定义于 `entity/error/util.py`，`file_metadata.py`、`local_fonts.py` 只导入并抛出同一类型；所有调用方统一 `from entity.error import X`，不从 util 业务模块间接导入异常。标准库/第三方异常来源不变。所有 origin仓库自定义异常（含内部控制信号）的定义与显式导出规则见 [异常定义包文档](../entity/error/DEV-README.md)；私有 `_SourceUnavailable` 仅从 `entity.error.session_export` 显式导入且不公开。

异常保留原 `ValueError` 家族、字段、构造与异常链，不强行改 BaseModel，不改变元数据解析错误、字体拒绝或快速失败语义。本包新增 `entity.error` 依赖，异常定义包在运行时仅依赖标准库，不反向导入 util 或具体业务实现；其 `system.py` 仅在 `TYPE_CHECKING` 下从 `entity.puretype.resource_cleanup` 导入 `CleanupWarning` 供类型检查，不构成运行时依赖，不通过业务 System 取得数据，也不引入 Application 装配依赖。

异常不进 easysave/typeref，存储 key 未变。本次仅源码迁移与文档同步，未运行测试、实际导入、构建、校验或应用；用户须停机完整部署新包与全部调用方并重启，注意合并复制残留，开发助手AI不操作 workspace。

## 依赖与初始化边界

- 允许标准库、第三方库、已经核实不会反向引入业务实现的 `entity/` 或 `interface/` 子模块，以及本包其他前置辅助模块。
- 检查范围包括模块级、函数内部、平台条件分支和 `TYPE_CHECKING` 中的导入；延迟导入不豁免依赖约束。
- 不导入 `system/`、`entry/`、`subagent/`、`gateway/`、`component/` 或 `abstract/` 的具体实现，不通过 `Application.current()` 查询 System，不持有业务生命周期、共享业务缓存或后台资源。
- `__init__.py` 保持为空，调用方显式导入职责子模块，不建立全包聚合导出、运行时初始化、旧路径代理或 `sys.modules` 别名。
- 当前项目内依赖为 `entity.constant`、`entity.error`、`util.pathutils` 和 `util.text_codec`。异常定义包及常量包不反向引入业务实现；不能把整个 entity/interface 包无条件视为安全依赖。

## 模块地图

| 模块 | 职责 | 项目内依赖 |
|---|---|---|
| `pathutils.py` | 项目根、当前代码副本根与模板路径 | 无 |
| `templates.py` | 模板读取、多Agent模板占位符渲染 | `util.pathutils`；渲染函数内 `entity.constant` |
| `text_codec.py` | 编码探测、解码与 LF 分行/行尾处理 | 无 |
| `text_preview.py` | 不改变原文的逐行展示截断 | `util.text_codec` |
| `convert.py` | 枚举、布尔值转换 | 无 |
| `error_utils.py` | 可恢复辅助副作用的日志与同步/异步调用包装 | 无 |
| `file_metadata.py` | 同级元数据文本解析；抛出统一 `MetaFormatError` | `entity.error` |
| `local_fonts.py` | 字体路径/MIME校验；抛出统一 `LocalFontAccessError` | `entity.constant`、`entity.error` |
| `pkgmgr.py` | 包管理器探测，Windows 返回显式 `.cmd` 名称 | 无 |
| `atomic_io.py` | 跨平台原子替换、独占创建、无覆盖文件/目录操作及允许删除共享的字节读取 | 无 |

`pathutils.py` 与迁移前处于相同目录深度；`get_agent_dir()` 仍指当前代码副本根，模板仍位于其 `templates/`。路径查询和模板/字体文件读取发生于函数调用，不在包导入时扫描模板或启动服务。需要模板目录的调用方直接从 `util.pathutils` 导入 `get_templates_dir`，不通过模板读取模块间接取得。

## 平台限制与既有行为

`atomic_io.py` 在 Windows 的模块导入分支通过 `ctypes.WinDLL` 绑定 `kernel32`，这是保留的现有行为。它符合依赖方向约束，但不是零导入副作用模块；导入其他辅助模块不会因空包入口顺带绑定该 DLL。

本次整文件迁移保持函数签名、默认值、返回值、专用异常及错误处理策略。模板缺失返回空串、Read 的 LF/CRLF 与元数据展示、字体在线/导出权限及原子写入重试均未改变。日志对象名称自然随定义模块变为 `util.*`；不修改日志级别或正文。不改变持久化模型、typeref 映射、easysave key 或 20 个 System 的装配。

## 调用与部署

正式源码及扩展统一使用 `util.<模块>`。原 system 下十个模块已移除，不保留兼容转发。消息层的模板依赖为 `entity.messages → util.templates → util.pathutils`，模板渲染另依赖 `entity.constant`；本包不反向导入消息类、类型映射或纯类型聚合入口。

部署须同步完整批次的辅助模块和所有调用方。启动入口的合并复制不保证清除目标侧旧文件，已有运行进程也不会自动替换已加载模块。用户应完成整批部署并重启对应进程后验收。已生成技能不会因预置技能源变化自动覆盖，需要用户定向同步对应技能脚本并保留其他修改；开发助手AI不处理运行时副本或已生成技能。

## 验收状态

本次仅实施源码并做文件、导入和差异的只读静态审阅；未运行测试、实际导入、校验、构建或应用。正式运行验收由用户完成，不在 origin仓库添加测试源、夹具或测试入口。
