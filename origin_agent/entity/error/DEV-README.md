# entity/error/ — 异常定义包

本包是 origin仓库自定义异常的唯一定义位置，包括业务拒绝、生命周期失败、资源清理状态和内部控制信号。集中的是类型定义；抛出、捕获、分类和传输转换仍归业务模块，不建立统一捕获器或统一业务基类。

## 定义与导入要求

- 按职责子模块定义，公共类型在 `__init__.py` 和 `__all__` 显式导出，调用方统一 `from entity.error import X`。
- 私有 `_SourceUnavailable` 只从 `entity.error.session_export` 显式导入，不进入公共入口。
- 标准库、框架和 SDK 异常仍从原来源导入，不重复定义同名类型。
- 异常继承适合语义的 Exception 家族，不强行改 BaseModel，不放 puretype，不加入 easysave/typeref。
- 修改定义须同步所有抛出/捕获方，保持需要保留的构造、字段、错误文本和异常链；不能因集中类型而扩大捕获、重试或降级范围。

`system.py` 中的 `ScriptBindingChangedError` 继承 `SandboxError`，表示启动前脚本或工作目录的授权目标已变化或消失。调用方须先于一般沙盒错误捕获该类型，映射为 `binding_changed`，不得当作已创建进程的退出结果。

## 模块地图

| 模块 | 职责与代表类型 |
|---|---|
| `abstract.py` | LLM/MCP/mod：UnsupportedModalityError、LLMEmptyResponseError、LLMAPIStatusError、LLMStreamInterrupted、InvalidMcpUrlError、OAuthNonInteractiveError，以及 ModConfiguration/Request/BudgetExceeded/SourceChanged/TemplateError |
| `entry.py` | History 兼容、ToolInterrupted、媒体访问/冲突/预览/转发和 MainAgentIdentityConflictError |
| `gateway.py` | GatewayPortBusyError、AgentspaceSendTimeout、AgentspaceConnectionClosed、SessionAccessError、SessionOperationError、SessionArchiveEffectsError |
| `session_export.py` | 唯一 SessionExportError 及其公共子类、私有 _SourceUnavailable |
| `subagent.py` | CharacterProfileError；SubAgentPresentationError 保留同步展示投影或登记的原异常，由子运行或启动边界接收，不伪成功 |
| `system.py` | Runtime/资源清理、Shell、Sandbox、Profile、元数据、搜索、Agentspace、会话变量/视觉/文件记录、动态端点与目标异常 |
| `util.py` | MetaFormatError、LocalFontAccessError |

运行期仅依赖标准库，不导入 Application、具体 System、Loop、Gateway 或 util；system.py 仅在 TYPE_CHECKING 下引用纯类型 CleanupWarning。模块名称表示职责，不表示反向依赖业务包。

## 错误分类边界

`LLMAPIStatusError` 保留 HTTP 状态及可选的请求 ID、Provider 错误码/类型、错误说明和参数诊断；参数诊断可为名称或自由文本。客户端用 `raise ... from` 保留原始 SDK 异常。诊断字段与对用户显示的状态文本分开。聊天流只按明确边界选取诊断字段写入运行日志或系统状态，不展开整个 SDK 响应或异常链，显示规则见[流与输出订阅](../../entry/DEV-README.md#流与输出订阅)。

TokenUsageStorageError定义于system.py，继承LifecycleFailure并保留session_id、operation（read/write）、cause与异常链。未知用量JSON版本、字段/数值损坏、读取与必要保存失败均传播，不回退为空或转换成普通模型错误；明确缺文件由Store返回空初始记录。该异常不进入easysave/typeref。

SessionContextLimitStorageError同样定义于system.py并继承LifecycleFailure，保留session_id、operation（read/write）和BaseException cause。超限设置坏key/字段/类型、正式备份冲突及必要存取失败不回退rotate；缺文件默认由SessionStore明确返回。修订号达到安全整数上限的写入也以该错误失败，不溢出。该异常不进入easysave/typeref。修订比较失败为SessionAccessError(CONTEXT_LIMIT_REVISION_CONFLICT)，HTTP明确409，与存储失败区分。

| 场景 | 处理契约 |
|---|---|
| 主Agent身份冲突 | `MainAgentIdentityConflictError(ValueError)` 表示候选主名称与独立参与者冲突，保留原角色表；名单必要保存失败仍是 LifecycleFailure |
| 重新生成 | `RegenerationFailedError` 与 `RegenerationInterruptedError` 区分新回复失败与会话主动中断，由重新生成端点映射 HTTP 状态。失败可标明同一原因已作为系统状态提交 |
| 动态端点 | InputError/ConflictError/NotFoundError 分别表示身份地址拒绝、完整归属重复、归属缺失；不靠通用 ValueError/LookupError 猜测业务原因，不包装格式/I/O意外失败 |
| 主会话访问 | SessionAccessError携code/session_id，表示缺失、归档写入、旋转或终结中队列/History变更等已知拒绝；HTTP/MCP按明确code转换 |
| 主会话业务操作 | SessionOperationError(ValueError)携code及可选session_id/sources/profile_name，供HTTP/MCP共用创建、继承、终结的明确拒绝；来源列表独立复制，不包含完整Profile或任意请求材料，不按错误文字分类 |
| 归档提交后的端点效果 | SessionArchiveEffectsError 继承 LifecycleFailure，携来源/后继会话 ID 和原异常；索引已提交，不能回滚或删除后继 |
| 会话目标 | `SessionGoalsRequestError` 携 code/current_revision；StorageError 表示读取/格式失败；PersistenceFailure 继承 LifecycleFailure，必要保存失败不能转换成普通拒绝 |
| 必要数据提交 | HistoryPersistenceError、SessionFileChangesPersistenceFailure、SessionVariableCleanupFailure 等继承 LifecycleFailure，异常组中的生命周期失败也必须识别 |
| 纯资源清理观察 | ResourceCleanupTimeout 携 warning，表示明确观察超时；不代表所有清理错误可降级或实际释放完成 |
| 内部控制信号 | ToolInterrupted 用于配对中断；AgentspaceSendTimeout 表示单事件发送期限到期，AgentspaceConnectionClosed 表示已明确断连。已登记的聊天转发任务在返回前处理两者，初始事件断连由端点处理 |

mod 配置/模板异常携 mod_name，I/O 和内部错误不一律包装为配置拒绝。动态端点入队前目标不可用由 HTTP 结构化 409 表达；入队后失效用正式系统状态报告。

## 导出异常一致性

`SessionExportError(ValueError)` 只有一个定义。Input、NotFound、NotReady、Capacity、Metrics、Limit、Changed、Timeout、Busy 公共子类直接继承同一个基类，entry 捕获、system 服务和 Gateway 映射必须引用同一族。

`_SourceUnavailable(Exception)` 是独立线程侧内部信号，用 status/code 表示明确资源不可用，不属于公共导出错误族，不充当未知失败降级入口。

## HTTP 边界

HTTPException/RequestValidationError 来自框架。`HTTPErrorDetail` 是纯传输数据而非异常。Gateway 只把明确业务拒绝映射为非 2xx 和结构化 detail，参数校验保留标准 422；导出验证排除原始 bytes 与异常 ctx 对象。HTTP 在途 ApplicationStoppingError 只在路由边界处理，不注册会误接 WS 的全局处理器。

不设置 Exception/RuntimeError/OSError 全局兜底，未知存储、必要保存和内部错误真实传播；合法 pending/部分结果不一律转异常。缺失内部依赖可直接抛标准 RuntimeError。

## 兼容与开发要求

`system/agentspace/errors.py`、`system/lifecycle_errors.py` 不提供兼容入口，旧业务定义位置不能作为公共导入来源。部署须同步定义和调用方并重启，避免模块缓存中的不同异常类对象混用；合并复制残留由用户定向处理。源码审阅不代表运行验收，开发助手AI不代跑校验、构建或应用。
