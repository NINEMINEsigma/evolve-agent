# util/ — 前置辅助模块

本包提供可在 Application 装配前导入的辅助函数。纯转换、启动前和离线入口可独立调用；明确属于运行期的 I/O 入口调用时要求架构可用。前置不等于无 I/O，也不要求整体提前初始化。

## 依赖与初始化要求

- 依赖限于标准库、所需第三方库、已核实无反向业务依赖的 `entity/`、`interface/` 子模块及其他前置辅助模块。审查包含函数内部、平台分支和 `TYPE_CHECKING` 导入。
- 模块导入不查询 Application、不创建连接、不缓存服务、不拥有业务生命周期或后台资源。
- 运行期文件入口在函数内部延迟导入 Application/IFileSystem，经 `Application.current().get_system(IFileSystem)` 查询服务；不传播或缓存服务实例，不在架构查询失败后回退直接磁盘 I/O。
- `system_manifest.build_system_manifest` 是明确的装配入口例外，允许在调用时导入并构造具体 System；此例外不扩展到其他辅助函数。
- `__init__.py` 保持为空，调用方显式导入职责子模块，不增加旧路径代理或 `sys.modules` 别名。

## 模块地图

| 模块 | 职责与调用边界 |
|---|---|
| `system_manifest.py` | 构造 Application 的接口/实现清单，只有调用时导入具体实现 |
| `system_lifecycle.py` | 通过显式传入的架构和装配清单筛选失败唤醒实例 |
| `pathutils.py` | 启动前/离线的项目根、当前代码副本根与模板目录查询 |
| `templates.py` | 启动前/离线模板读取及纯多Agent模板渲染 |
| `pkgmgr.py` | 纯包管理器候选列表及启动前 `shutil.which` 探测 |
| `text_codec.py` / `text_preview.py` | 编码探测、解码、LF 分行和不改变原文的展示截断 |
| `convert.py` | 枚举和布尔值转换 |
| `error_utils.py` | 异常组端口占用识别、明确可恢复辅助副作用的调用包装 |
| `file_metadata.py` | 同级 `.meta` 文本解析 |
| `local_fonts.py` | 字体路径与格式白名单校验；实际文件检查要求运行期 FileSystem |
| `media_files.py` | 统一文件 MIME 推断、媒体分类与单文件预算选择 |
| `dynamic_endpoint_urls.py` | 动态端点名称规范化、路径段编码及地址作用域说明 |
| `time_format.py` | Unix 秒/毫秒和带时区 ISO 的本地时间展示 |
| `tool_result_metadata.py` | 模型可读的工具时间元信息副本 |
| `message_content.py` | 正式内容转换、位置遍历、隔离复制和纯文本投影 |
| `tool_results.py` | 正式工具输出、错误、验证和工具消息构造 |
| `history_storage.py` | 选择磁盘 key，按版本读取，交由 entity.history_type 转为当前 History |
| `json_value.py` | 有限、无环JSON校验与类型敏感值比较；类型别名仍归entity/puretype/json_value.py |
| `llm_client_options.py` | Header字符串字典与SDK初始化JSON对象结构校验，不解释参数名称或SDK语义 |
| `llm_profile_graph.py` | 保留环、共享节点与根顺序的完整 Profile 图复制和比较 |

## 装配与生命周期辅助

`build_system_manifest(context)` 返回 22 个有序「接口类型、实现实例」配对。顶层只导入接口契约，framework/RuntimeContext 类型仅供类型检查；调用时延迟导入具体实现并创建新实例。不注册、不唤醒、不查询 Application、不缓存 System。依赖图校验、注册、唤醒与关闭由 Application 和 framework 负责，清单不是第二个服务注册表。

`collect_failed_awake_systems(architecture, systems)` 按清单顺序返回 tuple：实例属于 `IDPRuntimeSystem`、同一槽位仍登记同一实例、`system_slot` 非空且尚未唤醒。函数只读取传入架构的公开 `has_system` 和接口属性，不执行清理、注销或状态变更，不依赖具体实现。Application 在失败启动分支调用它后自行协调准备阶段。

`contains_port_busy(error: BaseException) -> bool` 识别直接的 `GatewayPortBusyError` 或嵌套 `BaseExceptionGroup` 中任意匹配成员，短路返回；不遍历 cause/context，不负责退出码策略。

## 启动前、离线与运行期 I/O

| 能力 | 启动前/离线入口 | 运行期入口 |
|---|---|---|
| 路径查询 | `util.pathutils` | `system.paths` |
| 模板正文 | `util.templates.read_template` 等 | `system.templates.read_template` |
| 包管理器探测 | `util.pkgmgr.detect_package_manager` | `system.pkgmgr.detect_package_manager` |

双方显式选择入口，不根据 Application 是否存在动态回退。路径基准使用 `util.pathutils.__file__`，`get_agent_dir()` 指当前代码副本根。纯 `render_multi_agent_prompt` 和 `package_manager_candidates()` 可共用；包管理器优先 pnpm、回退 npm，Windows 使用 `.cmd` 名称。

角色修饰与模板读取由 llm_clients.message_view 处理。运行期客户端提供 template_reader，同一次请求内复用模板内容，回调不进入消息或持久化。

`local_fonts.resolve_local_font(..., strict_reparse=False)` 与 `reject_reparse_components(path)` 在纯参数检查后查询 FileSystem。在线字体保留相对路径规则；导出要求绝对路径并拒绝链接/reparse。字体格式白名单仍归 `LOCAL_FONT_ALLOWED_EXTENSIONS`，MIME 使用 `guess_file_media_type` 统一推断。HANDLE、流等物理资源规则见 [FileSystem](../system/filesystem/DEV-README.md)。本包不提供原子 I/O 的另一套实现。

## 正式内容与 History

外部 wire 内容在解析时转换为消息块。块字段约束属于构造它的模型。`message_content.text_content_blocks()` 将非空纯文本转为单个 `TextBlock`，将空文本转为空列表，返回 `list[FormalBlock]`。`single_text_block_text()` 只读取恰好含一个普通 `TextBlock` 的列表，不折叠 `ModTextBlock`，供模型请求和展示共用。`copy_message_content()` 深复制正式正文块列表或结构化回复，保留具体类型，拒绝裸正文。`tool_results` 将已有工具输出组装成正式消息；如果某个操作要求恰好一个结构化块，只在该操作检查这个前提。

History 读取流程：

1. 运行时经 contains 依次选择 A1V1、v3、v2、v1。离线 select_history_key 使用同一顺序。已选格式不合约时失败，不回退；v4～v6 不再支持。
2. `load_history_file(path)` 在调用内部查询 FileSystem，使用逐版本配置解码。文件存在却无受支持 key 时明确失败。
3. `normalize_loaded_history` 按 key 确认根类型，再交给当前版本的转换入口。各版本类型位于 `entity/history_type/` 下的同名目录，到 A1V1 的转换在 `A1V1/migration.py`。转换保留共享消息、媒体及末用户引用。v1 补入 mod 字段，v2 保留原值。
4. v1～v3 的非工具消息在迁移时将裸字符串转为文本块列表，将裸字典转为单个 `StructuredDataBlock`，已有块列表原样保留。旧工具结果只解释明确的字典、尾部和字符串嵌入格式；冲突字段、未知块和遗留 `_user_blocks` 拒绝，不从普通正文猜测媒体。
5. v1～v3 的固定和动态旧后缀分别迁移。None 和空串进入空列表；非空字符串原样保存为一个 `legacy_context` 标签的块，不拆分。消息身份和末用户引用通过 memo 重连；旧 key 保留冻结快照。
6. 已选 A1V1 时检查正式正文和两类上下文扩展块列表，正文为裸字符串或字典即失败，独立的 `last_user_message` 同样检查。不自动转换这些 A1V1 正文，也不回退到旧 key。

easysave 通过 model_construct 和字段赋值还原对象，解码边界核对各块声明的字段。上下文扩展块以 `stored_tag` 和 `stored_text` 持久化，用 `tag:` / `text:` 前缀隔开 easysave 的引用语法，业务投影只去除一层对应前缀。读写两侧检查块类型、字段、前缀和内容；不改变恢复对象图身份。写盘入口还确认媒体 ID 唯一及本地调用位置与调用对应。

加载不写盘、不做工具配对清理。纯转换不要求 Application；开发辅助单快照 `raw_load` 复用这些接口并严格处理未知字段，运行期仅 v1 允许忽略明确退役的未知字段。

## Profile 对象图

`clone_profile_graph(Sequence[LLMProfile])` 先为可达节点建立清空三个引用的独立副本，深复制普通字段，再按身份重连 image/audio/video 引用。保持顺序、重复根、自引用、互引用和共享节点，不改变源图。

`same_profile_graph(left, right)` 使用双向身份配对及清空引用后的模型值比较，client_kwargs 按 JSON 内容区分布尔与数字，忽略对象键顺序并保留数组顺序。default_headers 和 client_kwargs 随快照深复制。Store 独立负责根成员约束，未来新增 Profile 引用字段须同步图协议。

`validate_json_value`从消息层迁出，StructuredDataBlock复用它且保留原TypeError/ValueError与接受范围；允许共享非环容器，拒绝非有限数字和非JSON值，不引入额度或超深数据的特殊降级。`same_json_value`只比较已验证JSON，将int/float作为number但bool独立。类型模块只定义JSONValue/JSONObject，不反向导入这些方法。

## 媒体与动态端点

`guess_file_media_type(path, charset=False)` 是所有文件扩展名 MIME 推断的唯一入口：扩展名不区分大小写，优先读取统一 `HTTP_MIME_TYPES`，未登记格式才使用标准库 `mimetypes.guess_type`，未知为 `HTTP_DEFAULT_MIME_TYPE`。该函数只推断文件类型，不覆盖调用方显式指定的下载、协议或已保存媒体 MIME。`charset=True` 给文本、JSON/XML 结构化后缀和已登记文本 MIME 添加 UTF-8 charset；已有 charset 不重复添加。函数不读取目标媒体，标准库首次 MIME 初始化可能有系统 I/O。

`classify_media_mime(mime_type)` 精确匹配正式常量，返回模态与字节上限或 None，不扩展格式或归一化。`HTTP_MIME_TYPES` 是全项目文件扩展名映射，模态白名单仍独立；Read/ReadForward、网关、本地字体与导出均直接使用统一推断函数，不保留旧路径代理或重复映射。

动态端点辅助函数只依赖标准库、常量、异常和纯类型。名称按约定处理普通空格与斜杠；身份逐段验证后用 `quote(safe='')` 编码，支持中文和字面百分号，不解码预编码输入。不可路由身份抛 `DynamicEndpointInputError`。`0.0.0.0` 仅在生成调用地址时映射 `127.0.0.1` 并声明同机范围，不修改监听、不猜测外部入口。服务在写盘前完成地址校验。

## 时间展示与工具元信息

`format_unix_timestamp` 和 `format_unix_milliseconds` 单位分别固定为秒和毫秒，只接受有限 int/float，拒绝 bool。按原瞬间从 UTC 转运行机器本地时区，不缓存当前偏移。输出为 `YYYY-MM-DD HH:MM:SS ±HH:MM`，毫秒增加固定三位 `.mmm`，历史偏移中的秒保留。先取数学下界，毫秒再用整数商余拆分，避免负小数截断与舍入进位。0 是合法纪元；缺失值由业务适配方解释。

`format_iso_timestamp(str | None)` 保留 None，其他输入须为带时区 ISO 字符串。以 UTC timedelta 的整日/整秒取得所在秒再复用秒格式化，不使用浮点 timestamp 或猜时区。非法类型、日期及平台范围错误真实传播。

`project_tool_result_time_metadata(payload)` 只对明确的 `_meta.application_time_ms` 产生独立副本：模型副本用带偏移的 `application_time` 代替绝对毫秒键，耗时、相对偏移及其他键保持。正式 `ToolResultMessage.get_content` 从独立 `call_meta` 构造该局部材料，不从业务 JSON 或媒体尾部取元信息，权威数据不变。

`project_tool_result_time_text` 是仅解析完整 JSON 对象的低层辅助函数，不是工具正文协议；解析失败、非对象或无变化保留原文，仅捕获 `JSONDecodeError`。时间模块不导入 Application、不拥有生命周期，也不承担 HTTP/持久化编码职责。

## 开发要求

自定义异常统一从 `entity.error` 导入，私有 `_SourceUnavailable` 仅从职责子模块导入；不在 util 重定义。新增函数先明确纯转换、启动前/离线或运行期边界，再选择依赖。涉及实际物理 I/O 的实现统一维护于 FileSystem，业务版本、锁、候选提交与错误策略仍由调用方负责。

文档直接更新所属主题，不追加日期、阶段进度或覆盖说明。公共部署与开发限制见[根开发文档](../../DEV-README.md)。
