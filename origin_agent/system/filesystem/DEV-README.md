# FileSystem — 通用物理文件 I/O

## 服务与依赖

Application 通过 `IFileSystem` 槽位持有唯一 `FileSystem`。接口继承 `ILoggableSystem`，只依赖 Logger；不继承 `IDPRuntimeSystem`，不查询 Application、Runtime 或 Sandbox。Runtime 是它的消费者，依赖方向为 `Runtime → FileSystem → Logger`。

所有 I/O 方法同步执行，调用方保留原有线程、取消和等待策略。服务不拥有线程池、后台任务、缓存或额外锁，唤醒和注销均无资源操作。返回的文件流、fd、目录扫描上下文由调用者关闭；调用者必须在自己的业务关闭准备期间等待文件工作完成。

P5修正失败启动的架构查询时序：Application在失败回收准备期间保持STOPPING，等失败awake准备、真实工具工作及所有System准备全部完成后才置FAILED，再进行原根级联和最终资源清理。准备期间可经current查询仍绑定FS，但Runtime继续拒绝新业务；准备失败/取消沿原hold/硬截止保留依赖，不在finally提前终态。FileSystem自身没有新增Runtime依赖、准备任务或服务缓存。

## 模块地图

| 模块 | 职责 |
| --- | --- |
| `service.py` | 唯一服务实现，显式委托内部能力 |
| `_paths.py` | 物理路径解析、元信息、目录扫描、复制移动和可执行文件探测 |
| `_streams.py` | 流/fd、普通读写/追加、编码探测和 LF 分页计行 |
| `_atomic.py` | Windows 共享删除读取、原子替换、独占创建和无覆盖转移 |
| `_easysave.py` | 通用 easysave 存取及外层临时模型发布 |

辅助模块是无状态函数，不创建备用服务。公开实现入口只有包内显式导出的 FileSystem；消费者使用 interface.filesystem 的窄接口。

## 普通 I/O 与流

完整签名以[接口声明](../../interface/filesystem.py)为准，[service.py](service.py)逐项委托内部实现：

| 能力 | 主要入口 |
| --- | --- |
| 路径/元信息 | resolve、exists、is_file/is_dir/is_symlink、stat/lstat/fstat、access、which |
| 枚举 | iterdir、glob/rglob、walk、scandir；保留原顺序、链接和dirnames裁剪语义 |
| 目录/转移 | mkdir/unlink/rmdir/rmtree、chmod/link、rename/replace/touch、copy_file/copy_tree/move |
| 流与文本 | open_binary/open_text、read_bytes/read_text/read_decoded_text、read_lines/count_lines、write_bytes/write_text/append_text |
| fd与临时文件 | mkstemp、open_fd、fdopen_binary/fdopen_text、close_fd、fsync |
| 原子/独占 | read_bytes_shared_delete、replace_atomic、write_text_atomic、create_text_exclusive、move_file_no_replace、copy_tree_no_replace、move_tree_no_replace |
| 类型保留存取 | contains、load、save、save_model_atomic；EasySaveConfig与业务版本由调用方提供 |

路径参数为 `str | Path`，表示宿主物理路径，沿用已有相对路径语义。普通操作不自动解析逻辑命名空间、创建父目录或改成原子写入。纯路径拼接继续由调用方执行，涉及磁盘的 resolve/stat/扫描通过服务完成。

`read_text` 使用文本流换行处理；`read_decoded_text` 从字节探测编码并保留原换行，strict_utf8 用于编辑。read_lines 只按 LF 分页，limit 小于等于零时返回全文，count_lines 保留末尾 LF 的原有计行约定。write_text/append_text 的 newline 显式传递，默认 None；需要保留原换行的 Sandbox 写入将传空字符串。open_text另接收可选keyword-only buffering: int = -1，直接透传stdlib open；-1为原默认，MCP显式传1保留stderr行缓冲。此P4补参不新增模式、资源或错误降级，普通调用默认行为保持。

scandir 返回上下文管理器，目录项通过 IFileSystemEntry 延迟查询元信息，保持标准库缓存和链接跟随语义。walk 返回可裁剪的 dirnames 列表，不隐式排序。copy_file 默认 copy2，允许目录目标并返回真实落点；preserve_metadata=False 使用 copyfile 的文件目标规则。move 保留 shutil 的跨设备回退。

## 原子能力

普通覆盖、追加、原子替换及独占创建是不同 API。Windows 共享读取保留 READ/WRITE/DELETE sharing，句柄、fd 和借用流的所有权分别处理，清理失败以原异常或异常组传播。replace_atomic 保留 MoveFileExW 的 replace/write-through 和 5 次尝试，初始退避 0.005 秒；其他平台使用 os.replace。

write_text_atomic 沿用固定同级后缀 `.tmp`，没有新增唯一临时文件、fsync 或失败自动清理保证。create_text_exclusive 保留 x 模式、flush/fsync。无覆盖文件移动保留独占预占与身份复核；目录复制保留 symlinks=True 和原回滚策略。

通用默认分页行数、替换尝试次数、首次延迟和临时后缀集中在 `entity/constant/filesystem.py`，由常量包显式再导出。FILESYSTEM_ATOMIC_TMP_SUFFIX保留普通文本默认.tmp；FILESYSTEM_INTERNAL_ATOMIC_TMP_SUFFIX保留历史内部标记.agentspace.tmp。已有AGENTSPACE_ATOMIC_TMP_SUFFIX从窄模块引用后者，职责和数值保持；纯常量依赖单向，物理实现不导入Agentspace常量。

## easysave

调用方提供 EasySaveConfig，包括物理 path 和自身 make_config 类型映射。通用层不导入 entity.typeref 或业务模型。contains/load/save 支持库原有配置；load 先 contains，无 key 时用 stat 区分 FileNotFoundError 与 KeyError，损坏、权限和后续竞争错误不降级。这些独立检查不构成事务。

save_model_atomic 只接受非空 key、BaseModel 和未压缩 JSON 配置。读取原字节以保留其他 key，仅缺文件时以空 JSON 初始化；唯一同目录临时文件通过 config.model_copy 继承完整类型配置，嵌套 easysave.save 完成后再发布。失败只清理自己的外层临时文件并保留清理异常，成功后无尾部操作。直接传模型，不先 model_dump。

外层mkstemp后缀使用FILESYSTEM_INTERNAL_ATOMIC_TMP_SUFFIX（.agentspace.tmp），恢复退役util.easysave_io的原策略；prefix仍为目标名加点，嵌套产物继承该标记。Watcher继续按包含标记过滤，普通.tmp/.bak/.es用户文件不新增忽略。IFileSystem/save_model_atomic签名、正式文件/key及业务提交/清理策略保持，不自动清理此前残留临时文件。

Profile 与工具循环配置保留各自 seed、备份检查、清理和内存提交顺序，以 FileSystem 的基础方法组合；不会因为公共保存方法存在而改写这些业务策略。普通 save 保留 easysave 正式目标可能已更新后才报告清理失败的语义。

## 迁移状态与验收

P5的84—99项针对R1两处偏差实施源码和文档修正，仍待用户确认与重新REVIEW，不将只读审阅写成运行验收通过。具体状态/取消/错误边界及8组待用户验收见任务P5；E15/E16/R1历史只追加修订，不覆盖原结论。

任务 `2026-11-08_1_filesystem-system-extraction` 的清单1—83及细分项已实施，P3架构查询与P4文本流参数补充已落实。普通System通过自身get_system(IFileSystem)获取服务，非System运行期I/O函数/叶对象在操作时查询Application架构，不传递或缓存FS实例。Store、导出、发现器和编排上下文保持业务签名；共享模型只接业务template_reader回调，模型字段及存储key没有变化。FileSystem不反向依赖Application、Runtime、Sandbox或业务typeref。

存储、Sandbox与11工具、Agentspace/视觉/变量/导出、搜索/发现/技能/mod、MCP/OAuth、Cron/动态端点、网关/上传/静态文件、Loop/子Agent、进化/前端/多Agent、归档/差异/浏览器/自动化及已知宿主调用方均按清单委托或核对原接口。业务算法、版本、权限、身份/预算、锁、提交/恢复和资源退出仍由原层负责；实际调用与例外分类见任务E15。源码、文档和差异审阅完成不表示已运行验收或部署。

Sandbox动态空间保存仍使用空JSON seed及原finally清理，读取明确检查版本key。路径/模板/pkgmgr的运行期入口已内部查询架构，保留util启动前/离线读法，不按Application可用性动态回退；实体消息/纯格式转换通过业务reader保持独立。搜索、发现、技能/mod的算法与读取策略保持。MCP的stderr句柄仍由Core持有关闭，OAuth的受限权限、fsync/原子替换、凭据JSON与mtime/到期恢复保持，返回流关闭不查架构。Cron保留日志追加内容及日志→任务保存→结果投递次序；动态端点保留v2优先/legacy冻结及写后发布；会话索引保留copy2备份/恢复、严格主索引证据与创建失败rmdir清理，不新增自动回滚。上传保留硬链接/copy2与原Base64条件，静态路径/摘要和页面读取内部查架构；公共文件/ZIP在Sandbox授权后用FS完成原探测/遍历，框架响应与zipfile内部读取归库边界。Loop与子Agent保留原History key/直接模型保存、模板缓存与纯渲染、钩子导入身份及关闭顺序；进化/前端工具原命令和结果策略保持，字体/Profile等既有接口核对完成。归档保留源/目标授权和原覆盖顺序，差异根按原基准在业务调用解析；浏览器/自动化保留原资源/媒体库边界，模板匹配原始字节经FS再解码。记忆钩子保留五区字节/BOM与独立标记JSON策略，原子写沿用原默认后缀。旧util/atomic_io.py与util/easysave_io.py已删除，不留兼容实现；连同工具旧filesystem/read_forward/session_variables/list_uploads四个入口，均须成组部署并定向清除旧文件。

77—80源码审阅的保留项如下，不代表运行通过：

| 类别 | 明确保留的操作及边界 |
| --- | --- |
| 正式物理实现 | system/filesystem的Path/os/shutil/easysave调用；目录项元信息仍在scandir上下文内由IFileSystemEntry代理。 |
| 已获得能力 | Sandbox绑定对象和目录项的检查/读取，以及调用方持有FS返回流/fd后的读写/flush/关闭；不重新解析授权目标。 |
| 启动前/离线 | 根run/config、__main__的前端构建/日志/启动标记，util.pathutils/templates/pkgmgr离线入口，消息模型默认reader、dev_helpers/raw_load及离线技能脚本。 |
| 库内部 | logging handler、importlib、watchdog、FileResponse/StaticFiles、zipfile/tarfile/py7zr、Pillow/Playwright内部读写；BytesIO/wave和纯编解码不读物理文件。 |
| 非磁盘目标操作 | join/name/suffix/relative_to、CWD/home/expanduser环境路径构造、absolute/normpath/normcase/commonpath、字符串/日期replace、会话exists、ShellState.touch及网络transport.open。 |
| 范围外宿主钩子 | custom_hooks/time_hook.py、session_meta_hook.py、recent_uploads_hook.py、client_info_hook.py不引用退役入口，按FS-D4/FS-D6保留原直接I/O；不将它们标为已迁移。 |

关闭链只读审阅确认业务在依赖解绑前准备：真实工具工作结束、主/子History提交，MCP/Watcher/Timer/Cron/导出资源等待仍沿原所有者；失败准备保留绑定依赖。FileSystem无自有工作，Runtime注销后只更新内存，MCP日志关闭只用已持有流；没有新增关闭后架构查询或背景I/O保证。

未运行测试、导入、编译、类型检查、lint、构建、应用、模型请求或实际文件功能验收。以下部署及验收由用户执行，开发助手AI没有操作运行时副本。

## 整批部署与回滚

P5修订需配套同步system/application.py、entity/constant下filesystem.py/agentspace.py/__init__.py及system/filesystem/_easysave.py和本次文档。不能将引用新常量的实现与旧常量包混用；不要求因此修改Watcher调用方、11工具、前端或正式数据。继续按下述整批交付边界由用户部署和回滚，开发助手AI未操作运行时副本。

1. 停止现有进程，备份当前代码、宿主扩展、进化内容与持久化数据，再按用户既有部署流程成组同步正式源码及本次适配的宿主扩展。接口、FileSystem包、全部消费者、工具新目录、常量和两份LLM客户端/记忆钩子须保持同一版本。
2. 所有可能执行、提升或承担修复的代码副本均需配套。普通重启不会自动同步origin仓库；run.py的合并复制，包括fast仓库force_init，不能保证清除旧文件。仅由用户定向清理下表对应旧文件，保留新filesystem目录和持久化数据。
3. 本任务没有修改前端源码或持久化结构/key，不要求因此单独重建前端或重写History/Profile/目标数据；保留原启动构建缓存政策。完成配套后由用户自行重启与验收，开发助手AI未运行启动、构建或校验命令。
4. 回滚时成组恢复接口、服务、调用方、工具和宿主扩展，按备份策略处理数据；不混用新服务与旧工具入口，也不依赖兼容转发。旧ReadForward加载记录不自动改写，当前工具归filesystem；已有History保持。

确切退役源文件如下，运行时副本只清理其对应相对路径：

| 已删除的旧源路径 | 最终入口 |
| --- | --- |
| origin_agent/buildin_tools/tools/filesystem.py | tools/filesystem/下的独立工具与共享辅助模块 |
| origin_agent/buildin_tools/tools/read_forward.py | tools/filesystem/read_forward.py |
| origin_agent/buildin_tools/tools/session_variables.py | tools/filesystem/read_session_variables.py |
| origin_agent/buildin_tools/tools/list_uploads.py | tools/filesystem/list_uploads.py |
| origin_agent/util/atomic_io.py | interface.filesystem及system/filesystem/_atomic.py等正式实现 |
| origin_agent/util/easysave_io.py | IFileSystem.save_model_atomic及system/filesystem/_easysave.py |
| custom_tools/read_forward.py | origin_agent/buildin_tools/tools/filesystem/read_forward.py，沿既有内置filesystem声明 |

本次适配的宿主范围是两份custom_llm_client与dream_memory_hook；上表原宿主ReadForward退役与已有内置化修改一并保留。time_hook、session_meta_hook、recent_uploads_hook、client_info_hook四个宿主钩子按已确认范围保留原直接I/O，不属于已迁移声明。

## 用户人工验收

在用户备份后的环境中逐项执行；下表均为待验收场景，开发助手AI未代跑。

| 场景 | 应核对的行为 |
| --- | --- |
| 装配与发现 | 22个System按依赖唤醒，FileSystem只依赖Logger；工具发现仅加载11个filesystem工具，无旧模块或同名ReadForward冲突。 |
| Sandbox与绑定 | 原逻辑前缀/权限保持；只读源可复制到可写目标，Move只读源在目标父目录创建前拒绝；目录链接只展示元信息，独立越界正文读取拒绝；绑定后不因动态映射变化改读另一目标。 |
| 文本与写入 | Read分页/计行/编码/行尾及.meta保持，Write普通覆盖/追加、PatchEdit严格匹配与歧义、Copy/Move/Delete实际落点和修改记录保持；SearchFiles/Grep原后端/回退及限额保持。 |
| 其他filesystem工具 | ReadSessionVariables与ListUploads原参数/结果保持；ReadForward保留有序重复媒体、完整指定Profile快照、单文件20/25/50 MiB及最终JSON45 MiB预算、唯一末尾prompt和原客户端收尾。 |
| 原子与Windows共享 | 普通覆盖、append、独占x和无覆盖转移不混用；原原子替换重试/失败清理保持，共享删除读取不阻挡原子替换，同时不承诺内容快照或解除外部独占锁。 |
| easysave与配置 | 直接保存模型并恢复真实类型/引用图；contains后选择原版本，未知key/损坏新图明确失败；Profile/目标/审批各自备份/严格或尽力保存与内存发布顺序保持。 |
| 目录业务 | Agentspace编辑/冲突/锁/垃圾桶恢复、Watcher版本、变量/视觉的身份与预算、字体及导出边界保持，无新增链接/reparse政策或背景扫描。 |
| Cron/端点/索引 | Cron日志内容/格式及保存顺序、端点v2优先/legacy冻结/写后发布、普通索引备份重建与严格原主索引恢复证据保持。 |
| MCP/OAuth | 配置缺失与错误政策、stderr追加/行缓冲、OAuth权限/独占临时文件/fsync/原子发布/mtime恢复保持；停止后凭据不被删除。 |
| 模板与扩展 | 运行期模板/路径/pkgmgr内部查询FS；离线消息格式化与技能辅助脚本仍无需Application，chat/stream/resume回调不泄入消息JSON；记忆五区快照/标记顺序保持，其他四钩子行为保持。 |
| 工具与媒体 | 归档/差异原过滤/覆盖/限额、浏览器与窗口截图目录、Unicode图片读取/模板匹配结果保持，第三方codec/进程政策不变。 |
| 关闭与失败启动 | 主/子History、真实工具工作、Cron Timer、Watcher/Observer、MCP/日志及导出执行器在依赖解绑前收尾；失败不伪报释放，关闭已有流不重新查询FS，现有硬截止政策保持。 |
