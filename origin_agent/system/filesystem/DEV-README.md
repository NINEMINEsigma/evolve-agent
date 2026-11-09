# FileSystem — 通用物理文件 I/O

## 服务与依赖

Application 通过 `IFileSystem` 槽位持有唯一 `FileSystem`。接口继承 `ILoggableSystem`，只依赖 Logger，不继承 `IDPRuntimeSystem`，不查询 Application、Runtime 或 Sandbox。依赖方向为 `Runtime → FileSystem → Logger`。

所有方法同步执行，调用方负责线程、取消、等待以及返回流/fd/目录扫描上下文的关闭。服务没有线程池、后台任务、缓存或业务锁，唤醒/注销不执行资源操作。业务关闭准备必须在依赖解绑前等待文件工作；失败启动在准备完成前保持 STOPPING，以保留架构查询能力，Runtime 仍拒绝新业务。

## 模块与公开能力

| 模块 | 职责 |
|---|---|
| `service.py` | 唯一服务实现，显式委托内部无状态函数 |
| `_paths.py` | 路径、元信息、枚举、目录、复制移动和可执行探测 |
| `_streams.py` | 流/fd、普通读写/追加、编码、LF 分页计行 |
| `_atomic.py` | 共享删除读取、原子替换、独占创建及无覆盖转移 |
| `_easysave.py` | 通用类型保留存取与外层临时模型发布 |

完整签名见 [IFileSystem](../../interface/filesystem.py)，消费者优先导入窄接口。辅助模块不创建备用服务。

| 能力 | 主要入口 |
|---|---|
| 路径/元信息 | resolve、exists、is_file/is_dir/is_symlink、stat/lstat/fstat、access、which |
| 枚举 | iterdir、glob/rglob、walk、scandir |
| 目录/转移 | mkdir/unlink/rmdir/rmtree、chmod/link、rename/replace/touch、copy_file/copy_tree/move |
| 流/文本 | open_binary/open_text、read_bytes/read_text/read_decoded_text、read_lines/count_lines、write_bytes/write_text/append_text |
| fd/临时文件 | mkstemp、open_fd、fdopen_binary/fdopen_text、close_fd、fsync |
| 原子/独占 | read_bytes_shared_delete、replace_atomic、write_text_atomic、create_text_exclusive、move_file_no_replace、copy_tree_no_replace、move_tree_no_replace |
| 类型保留存取 | contains、load、save、save_model_atomic |

## 普通 I/O 语义

路径参数 `str | Path` 是宿主物理路径，保留相对路径语义。普通操作不解释逻辑命名空间、不自动创建父目录、不自动变成原子写。纯路径拼接留在调用方，磁盘解析/扫描通过服务完成。

`read_text` 使用文本流换行处理；`read_decoded_text` 从字节探测编码并保留原换行，strict_utf8 用于编辑。`read_lines` 按 LF 分页，limit ≤ 0 返回全文；`count_lines` 保留末尾 LF 计行规则。write/append 的 newline 默认 None，需要保留原换行的 Sandbox 写入传空字符串。`open_text` 的 keyword-only `buffering=-1` 原样透传，MCP 传 1 保留行缓冲。

scandir 返回上下文管理器，`IFileSystemEntry` 延迟查询元信息，保留标准库缓存与链接跟随语义。walk 的 dirnames 可裁剪，不隐式排序。copy_file 默认 copy2，可接受目录目标并返回真实落点；`preserve_metadata=False` 使用 copyfile 的文件目标规则。move 保留 shutil 跨设备回退。

## 原子能力与 Windows 资源

覆盖、追加、原子替换、独占创建是不同 API，不互相替换。Windows `read_bytes_shared_delete` 请求只读数据访问并允许 READ/WRITE/DELETE sharing；它不请求删除权限、不回退普通 open、不绕过外部独占句柄，也不保证最新路径快照。

HANDLE 在 `open_osfhandle` 成功前归函数持有；成功后由 CRT fd 持有，`closefd=False` 的流借用 fd。各阶段只释放一次，流失败仍尝试关闭 fd；多失败按发生顺序组成标准异常组，不因 EBADF 重试。非 Windows 使用普通字节读取。Watcher 可将明确观察性 OSError 投影为无版本，保存调用方不能借用该降级策略。

`replace_atomic` 在 Windows 使用 MoveFileExW replace/write-through，5 次尝试、初始退避 0.005 秒；其他平台使用 os.replace。`write_text_atomic` 使用固定同级 `.tmp`，不额外承诺唯一临时名、fsync 或失败自动清理。`create_text_exclusive` 使用 x 模式并 flush/fsync；无覆盖文件移动独占预占并复核身份，目录复制保留 symlinks=True 与既定回滚策略。

通用常量在 `entity/constant/filesystem.py`：默认分页 100 行；普通后缀 `FILESYSTEM_ATOMIC_TMP_SUFFIX=.tmp`；内部后缀 `FILESYSTEM_INTERNAL_ATOMIC_TMP_SUFFIX=.agentspace.tmp`。Agentspace 常量窄引用内部值，依赖单向。Watcher 只过滤内部标记，不扩大为所有 `.tmp/.bak/.es`。

## easysave 与提交

调用方提供 `EasySaveConfig`（含物理 path、类型映射）和版本 key；物理层不导入业务 typeref。load 先 contains，无 key 时用 stat 区分缺文件和缺 key；损坏、权限及后续竞争错误传播。检查不是事务，业务层仍须执行自身版本选择策略。

`save_model_atomic` 接受非空 key、BaseModel、未压缩 JSON 配置。读取原字节保留其他 key，只有缺文件才初始化空 JSON；创建唯一同目录临时文件，通过 config.model_copy 保留完整类型配置。直接把模型交给 easysave，内层保存/清理全部成功后再发布。失败仅清理自己的外层临时文件并保留清理异常；成功后无尾部操作。后缀为 `.agentspace.tmp`，prefix 为目标名加点，嵌套产物继承标记。

普通 save 仍可能在正式目标已更新后报告库清理失败。Profile、全局工具循环配置、目标和审批保留各自业务锁、seed、备份、版本与内存发布策略；公共函数不提供跨文件/跨进程事务，也不自动扫描恢复备份。

## 消费者边界

System 显式声明 FileSystem 依赖，用自身 get_system 查询。非 System Store、Watcher、发现器、MCP/OAuth、导出及独立运行期入口在实际 I/O 时查 Application，不传递或缓存服务。Sandbox 工具只用 Sandbox/绑定对象，不直接查询 FileSystem。已有流/fd 的操作和关闭不需要再次查询架构。

以下边界允许各自原有 I/O：启动前入口与离线 util/dev_helpers；日志、importlib、watchdog、FileResponse/StaticFiles、归档和媒体库内部；宿主扩展按自身协议执行的文件操作。纯路径和编解码操作不等于磁盘读取。不能因此宣称全部外部库或宿主扩展都经 FileSystem。

## 部署兼容边界

服务、接口、消费者、常量、工具目录和运行期客户端 reader 必须配套。合并复制不会删除旧模块，用户部署时须定向处理以下冲突入口，保留数据和本地进化内容：

| 不再提供的入口 | 当前入口 |
|---|---|
| `buildin_tools/tools/filesystem.py` | `buildin_tools/tools/filesystem/` 独立工具模块 |
| `buildin_tools/tools/read_forward.py` / 宿主 `custom_tools/read_forward.py` | `buildin_tools/tools/filesystem/read_forward.py` |
| `buildin_tools/tools/session_variables.py` | `buildin_tools/tools/filesystem/read_session_variables.py` |
| `buildin_tools/tools/list_uploads.py` | `buildin_tools/tools/filesystem/list_uploads.py` |
| `util/atomic_io.py` / `util/easysave_io.py` | IFileSystem 的原子和类型保留方法 |

不提供兼容转发。部署与回滚按完整依赖组进行；旧 ReadForward 工具集加载记录不自动改写，需加载 filesystem。上述路径是兼容边界，不是开发助手AI操作运行时副本的授权。

## 开发与验收要求

新增物理能力保持普通/原子/独占语义差异，完整声明参数和资源所有权；不要把业务预算、权限、恢复或模型版本移入物理层。重点验收文本换行/分页、绑定目标与链接边界、Windows 替换/释放失败、easysave 类型与 key、关闭和失败启动的实际工作退出。开发助手AI只读审阅源码与文档，不代跑校验、构建或应用。
