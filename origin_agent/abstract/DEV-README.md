# abstract/ — 抽象层

## extools目录说明收窄（2026-11-09）

内置WebFetch模块移除后，`tools/toolsets_meta.py`中extools的description仅保留归档和diff用途，不再向模型宣告网页抓取。TOOLSET发现、加载、权限与其他工具集保持原样；无接口或存储变化。部署须同时定向清除旧工具文件并重启，具体边界见[内置工具开发文档](../buildin_tools/DEV-README.md)。未运行导入、测试、校验、构建或应用。

## 工具发现器接口导入（2026-11-09）

tools/discover.py的ToolDiscoverySystem构造函数复用模块顶层已有的13个接口导入，移除重复局部导入及过时循环依赖注释；System依赖声明、发现/预热顺序和函数内Application查询保持。abstract/mcp/client.py中纯注解接口继续TYPE_CHECKING，不改变interface对具体工具实现的反向类型导入边界。仅源码/文档与只读差异审阅，未运行实际导入、校验、测试、构建或应用。

## 工具时间元信息的正式模型接口（2026-11-06，适配类型化结果）

OpenAI／Anthropic转换器沿既有get_content／as_content读取正式ToolResultMessage，不直接将权威content当作最终Provider文本。工具消息在该读取边界从独立call_meta生成局部模型副本，application_time为带三位毫秒和UTC偏移的本地文本，不重复发送application_time_ms；数值耗时／偏移及其他键保留。辅助to_summary_dict沿message_to_plain_text读取正式正文及嵌入消息，默认不包含调用元信息，不经过get_content；各Provider不重复实现时间格式化。

权威call_meta仍保留数值绝对毫秒，前端通知／历史提取从该正式字段读取；有序正式正文和embedded_messages保持独立。旧History v1/v2先在加载边界迁移为v3，不在运行期解析正文dict、旧JSON或媒体尾部TextBlock恢复元信息。外部客户端插件应遵守正式消息接口，直接发送content会绕过元信息及嵌入消息投影。时间格式不额外改变工具注册、schema参数、Provider转换源码或第三方依赖；本次合并后的类型化结果和History v3契约见下节及util与entry文档。未运行实际导入、模型、测试、校验、构建或应用，用户人工验收见任务2026-11-06_3。

## FileSystem访问与最终交付（2026-11-08）

发现、客户端/插件、技能/mod及MCP/OAuth的计划内自有文件操作已委托IFileSystem。System使用自身get_system并声明依赖，运行期helper或叶对象在实际I/O时查询架构，业务参数保持，不传播或缓存FS。纯格式转换仍只接受可选template_reader业务回调，模块导入/纯解析不查询架构；importlib、SDK transport及已持有流的内部操作维持原边界。旧util.atomic_io/easysave_io已退役，接口与服务不得混用新旧版本。整批部署、例外和待用户执行的验收见[FileSystem文档](../system/filesystem/DEV-README.md#整批部署与回滚)，未运行导入、校验、测试、构建或应用。

## MCP与OAuth的FileSystem委托（2026-11-08，阶段10）

MCPSystem显式依赖IFileSystem，在自身get_system下读取配置，缺文件仍按原mkdir和x模式创建空JSON，文档级/单server错误与SDK前提保持。MCPCore和OAuth各对象保持原业务构造参数，不传FS实例；stderr目录/文本流打开及stdio命令的which/文件/可执行探测在实际I/O函数内部查架构。stderr仍为Core持有的共享append流，encoding/errors及buffering=1行缓冲、写头flush和原关闭路径保持；关闭只操作已持有的流，不在解绑后查询服务。原注释中的devnull降级与实际实现不符，现明确打开失败进入原连接错误边界，没有添加降级逻辑。

OAuth JSON helper、McpTokenStorage元信息/存在/删除及Manager的mtime探测也已委托FS，原目录参数、锁和token模型保持。POSIX目录0700、临时文件O_EXCL/0600、原JSON编码、flush/fsync、replace_atomic及失败清理/异常组顺序保持，JSON文件与到期时间/mtime兼容规则未改；SDK模型的model_dump仍用于原JSON协议，不涉及easysave降级。remove_oauth_tokens继续只在明确重新授权入口删除，不在关闭中删凭据。回调HTTP/浏览器、认证、401去重、MCP loop/thread与原真实退出流程不改，未运行连接、OAuth、导入、校验或应用。

## 插件、客户端、技能与mod的文件访问（2026-11-08，阶段9）

plugins/discover.py的scan_plugins/is_plugin_dir/detect_plugin_type/read_plugin_metadata及llm/loader.py的list_llm_clients保持原签名，在实际I/O入口内部查询Application.current().get_system(IFileSystem)。插件目录遍历/元信息/正文读取与resolve、客户端目录探测/glob统一委托；目录优先级、同名首个获胜、类型模式顺序、YAML简单标量解析、客户端名称排序及下划线过滤保持。create_llm_client和importlib自身加载/工厂协议不改；网关调用不加FS实参。

skills/loader.py的load/list、路径/索引/链接文件helper和命令存在检查，以及manager.py的create/update/write_skill_file，同样内部查FS，签名和所有调用保持。文件探测、扫描、读取、目录/占位文件创建与普通覆盖委托FS；分类/排序、禁用项、frontmatter、模板替换、默认进程环境值和原错误策略保持。命令检查仍为原PATH下cmd/cmd.exe存在性规则，不扩大为其他which策略；inline_shell默认和执行策略保持，未执行命令。工具和提示词调用继续由Sandbox选择skills根，网关列表自身的exists通过所属Gateway查询FS。

mods/loader.py的目录/文件类型、身份和有界读取helper已委托FS；公开discover/read函数保持原参数，由实际I/O helper内部查询。缺根、链接/reparse拒绝、编码/预算/变化失败与关联/关键词纯算法保持，system、工具与entry调用不传播FS参数。模块导入和frontmatter/模板/关联/关键词等纯转换不查询Application；运行期文件入口要求架构已就绪，无全局服务缓存。未运行发现、技能、mod、导入、校验或应用。

## 消息模板reader与运行期路径（2026-11-08，阶段7）

llm/formats.py的to_openai_message、messages_to_openai_list及messages_to_anthropic_list增加可选keyword-only template_reader: Callable[[str], str] | None，沿转换链传至CharacterConversationMessage.as_content。OpenAI私有转换器显式接收该回调，只有角色对话分支交给消息方法；普通BaseMessage/系统消息/工具结果不把回调混入格式化kwargs，避免写入JSON或替换文字。默认None使用消息层原离线读法，转换器不查询Application；to_summary_dict仍为无模板的纯摘要投影。两份宿主LLM客户端在chat、chat_stream及resume中显式使用运行期reader，角色/身份前缀缓存和正式模型/key不变。

ToolDiscoverySystem的路径函数改用system.paths并显式依赖IFileSystem；截至阶段8，AST源码读取、目录递归/元信息、公开discover_builtin_tools路径解析及可选custom_tools检查也已委托FS。I/O函数内部查询架构，System直接用自身get_system，不传FS参数或保存能力字段；模块导入不查询架构，原递归顺序、下划线过滤、TOOLSET注册及严格失败规则不改。未运行导入、发现、转换测试、校验或模型请求。

StrictDiscovery同样保持原无参构造，通过私有只读_filesystem属性在实际遍历时查询Application架构，根源文件stat、目录枚举、普通文件/链接/reparse检查全部委托FS。逐层完整预检、名称/歧义拒绝、确定性importlib加载、回调和framework类型收集/身份去重保持；importlib自身内部文件访问不重写。Gateway已显式依赖FS，其display_apis发生在自身awake完成前也只查询已就绪的文件服务，不从Application反查Gateway。插件与LLM客户端发现器的自有I/O现已在阶段9接入，具体边界见本页开头。
## filesystem的指定 Profile 多媒体转发（2026-11-07）

`buildin_tools/tools/filesystem/read_forward.py`以独立TOOLSET把ReadForward加入filesystem，与同目录其他十个工具复用既有递归AST发现与register_toolset(merge=True)，共享唯一Registry。包入口为空，共享下划线模块不声明TOOLSET；工具查询沿Registry显式名称排序。导入只创建无连接TypedTool[None]对象，safe/EVERY、async/no_timeout、接受同批后续调用；不新增发现分支、注册表、包入口聚合导入或System依赖。

原宿主自定义入口已删除，read_forward工具集与别名均不保留。filesystem仍非默认加载；旧会话加载记录原样恢复，仅有旧标记不自动加载新工具集，LoadToolset filesystem后沿原scope/危险等级/运行准入可见。旧扩展若在部署中残留会因同名ReadForward注册直接失败，不能依赖模块缓存绕过。

工具通过公开ToolContext取得Sandbox、ProfileStore与Runtime，完整快照和LLMClientScope保持原资源所有权；结果为正式ToolOutput结构化文字/error，无state或follow-up。共用媒体定义从entity.constant/util.media_files提供，工具之间不导入私有实现。无History/easysave/System/前端协议变化；未运行导入、校验、测试、构建或应用，完整契约和用户验收边界见内置工具文档及任务2026-11-05_2。

## 类型化工具结果与MCP内容（2026-11-07，当前约定）

`BaseTool.create_execution()` 是异构工具的共同工厂，`TypedTool[S]` 将具体状态声明与 `TypedToolExecution[S]` 的before/handle/after关联。`ToolHandlerResult[S]` 是位于tools/tool.py的泛型BaseModel，构造前拒绝字典/非模型state，执行发布时核对精确状态类型；错误结果必须无state。无状态声明用 `TypedTool[None]` / `state_type=type(None)`。Registry只调用公共invoke接口，普通错误转换前清空正文/state，保留真实同步Future、TaskOwner及取消所有权。

`ToolOutput` 位于消息后纯类型包，提供有序正式blocks、is_error和Read专用user_blocks；`ToolPostprocessEffect.replacement_result` 同样为ToolOutput。普通数据使用util/tool_results.output_from_data，原样文字/媒体直接构造正式块，不用字典传输暗约定。`ModTextBlock` 已进入正文；本节替代下文早期附加文本字段描述。

MCPTool为无状态类型化工具，五个操作工厂和认证/会话重试统一返回ToolOutput。content.py按原顺序映射文字、图片、音频、资源链接和嵌入资源，之后附加structuredContent及独立顶层_meta；外部annotations/_meta只作为JSON数据，不影响权限。Base64非空严格校验；图片支持png/jpeg/webp/gif/bmp/tiff/svg+xml，音频wav或mpeg/mp3，资源blob另支持mp4；MIME精确匹配，不转码、不抓取URI、不把未知binary降为文本。isError独立保留，失败不返回部分成功。转换模块仅在启用相应操作时加载，缺必需SDK类型明确失败；sampling范围、超时、重连和一次重试政策保持。未运行SDK、类型检查或服务验收。

## 主Agent专用工具元数据（2026-11-04）

`BaseTool` 新增默认 `main_agent_only=False`；现有工具保持原语义，七项目标工具显式开启。`ToolRegistry._assert_execution_allowed` 在执行前通过公开 `loop.is_primary_agent(context.character_name)` 拒绝非主调用，不能只靠工具schema隐藏。`BaseAgentLoop.filter_tools_for_actor` 供多AgentWorker按真实角色过滤，ShowTool对非主参与者也隐藏管理工具。

core元数据补充TODO/goal用途，工具发现与TOOLSET对象契约不变，无新注册表、依赖或System。仅源码/文档修改与只读审阅，未运行导入、校验、构建或应用。

## 客户端关闭所有权（2026-11-05，当前约定）

BaseLLMClient新增必需async aclose；完成表示自有连接资源关闭，异常传播。EmptyResponseRetryClient显式向Provider委托，不把关闭当作空响应重试。loader仍只构造Provider并包一层Retry，不拥有调用方生命周期；插件负责返回前部分构造失败，调用方经system/llm_clients受控作用域拥有返回客户端。旧插件缺aclose明确失败，不用反射或空实现兼容。

StreamConsumer改为每次consume显式接收ManagedLLMClient，不再持有共享客户端setter。外部读取/关闭等待取消不取消Registry持有的真实关闭任务；原模型错误不误作清理失败。图复制、主/子配置时点及资源归属见system/entry文档；没有新依赖包、System或持久化格式，未运行校验/导入/构建/应用。

## 委派工具集提示词（2026-11-03）

`tools/toolsets_meta.py`中的`multiagent`简短目录描述明确普通子Agent与一次性safe临时Agent的用途，移除不存在的显式注册表述。加载后的usage_guide与常驻原则一致：独立且有实际收益的工作主动委派；临时Agent不适用的授权写入、多轮交流及显式保存History，可考虑普通子Agent，而不是一律要求主Agent自己完成。简单或高度耦合任务仍直接处理。

说明保留反馈前不得再次交流、禁止轮询及真实权限交集，同时明确可继续独立工作、避免重复任务和并发写冲突、处理审批并核对整合结果。同名角色限制改为活跃或启动中，不再暗示等待队列；适合的既有角色可在收到回复后继续使用。加载前显示description、加载后显示usage_guide的机制不变，详细分类仍按mod目录读取。

本次只改提示词文本，不改schema、工具权限、加载策略、注册表、编排器或存储格式。未运行测试、校验、实际导入、构建、应用或模型效果验收。

## mod与类型化工具正文（2026-11-01，当前约定）

新增`mods/`纯本地加载包，严格解析同级meta、可环关联先序遍历、区分大小写关键词与受控模板；完整契约见[mods/DEV-README.md](mods/DEV-README.md)。不复用技能中的宽松路径、脚本展开或未知变量置空行为，技能既有机制不变。

mod正文使用ToolOutput.blocks中的ModTextBlock，与结构化数据同序保存到ToolResultMessage.content；旧附加文本字段仅留在冻结旧模型和迁移器。接口不认识具体mod工具，不新增注册器或System。

功能目录不等于工具定义/权限，主动读取走现有core工具与同步执行器。目录发现或自动准备失败沿现有Loop/队列传播，可能导致主队列FAILURE关闭；没有新恢复器。仅源码实施与只读审阅，未运行校验、构建、导入或应用。

`abstract/` 是 Evolve Agent 的抽象层，定义 LLM 客户端、工具注册表、AST 发现、技能、插件、MCP 客户端等核心抽象。这些模块不依赖具体实现，可被 `buildin_tools/`、保留服务所在的 `component/`、`custom_tools/`、`custom_llm_client/` 等复用。

---

## 文件结构

```
abstract/
├── discovery.py                ← 严格常规源包发现，复用framework按类型收集与身份去重
├── llm/                        ← LLM 客户端抽象层
│   ├── client.py               ← BaseLLMClient 抽象基类
│   ├── retry.py                ← 空响应有界重试装饰器
│   ├── loader.py               ← 动态加载器（create_llm_client 工厂）
│   └── formats.py              ← wire format 转换器（OpenAI / Anthropic）
├── tools/
│   ├── tool.py                 ← BaseTool / BaseToolSet / ToolExecution 运行时契约
│   ├── registry.py             ← 对象工具注册表
│   ├── discover.py             ← AST 自动发现（顶层 TOOLSET）
│   └── toolsets_meta.py        ← 内置工具集元数据对象
├── skills/
│   ├── frontmatter.py          ← frontmatter 解析
│   ├── loader.py               ← 技能加载
│   └── manager.py              ← 技能生命周期管理
├── plugins/
│   └── discover.py             ← 插件发现
└── mcp/
    ├── client.py               ← MCP 客户端
    ├── schema.py               ← MCP 输入 schema 结构位置规范化
    ├── oauth.py                ← OAuth 认证
    └── oauth_manager.py        ← OAuth 管理
```

---

## 通用严格实例发现（2026-10-31）

`discovery.py::StrictDiscovery`是无持久化/共享缓存的运行时工具类，继承`framework.core.discovery.Discovery`。覆写`discover(root, module_fn)`及私有目录递归，继承`collect_vars_from_discover_package(root, typen)`的模块变量类型收集与对象身份去重。动态枚举只发生在发现边界，不反射已知业务字段，不调用会吞错误的父类discover/safe_import_module。

仅支持root.__file__为普通`__init__.py`的本地常规源包；不支持namespace包、zip包或二进制包。每层Path.iterdir按名称排序，读取/stat失败直接传播；忽略非.py文件、__pycache__及隐藏目录，合法下划线模块也会导入。其他子目录必须是合法非关键字名称且含普通__init__.py的代码包，目录符号链接与Windows reparse目录拒绝。专用发现包内不混放资源目录，辅助.py模块允许没有目标类型实例，但仍完整导入。

每层先准备并校验全部候选及完整导入名唯一性，再导入该层子项：同名foo.py与foo/__init__.py直接ValueError并报告模块名和两条源码路径，不依赖对象seen掩盖漏载。根包/祖先模块此前的导入不回滚，源码主动导入的副作用也不撤销；这是逐层预检，不是全树事务。子包先回调再递归，包入口不重复回调。同一对象别名或合法重导出只收集一次，变量名不限。

读取、结构、导入及回调错误原样传播，无日志后继续或默认空结果。不修改sys.path/sys.modules，不reload，重复调用保持正常模块缓存语义。本入口不静态依赖APIComponent/Gateway/Application，不绑定组件、不登记路由，也不知道priority或SPA策略；调用方负责其应用层排序和所有权。

Gateway启动使用此入口收集模块级APIComponent实例，实际装配和display归GatewaySystem。工具的TOOLSET固定声明、AST检查、扫描顺序与MCP生命周期保持原样，不迁入本入口。third只读，无新增依赖或System；未运行实际导入、测试、校验、构建或应用，运行验收由用户完成。

## 异常定义包（2026-10-30）

本层自定义异常统一定义于 `entity/error/abstract.py`：`UnsupportedModalityError`、`LLMEmptyResponseError`、`LLMAPIStatusError`、`InvalidMcpUrlError`、`OAuthNonInteractiveError`。调用方统一 `from entity.error import X`，不从 `llm/client.py`、`llm/formats.py`、`mcp/client.py` 或 `mcp/oauth.py` 等业务模块导入异常；本层使用的生命周期、停止及其他自定义异常也走同一公共入口。标准库/第三方异常仍从原来源导入。

异常继续继承原 Exception 家族，保留构造、字段与异常链；本次不改变客户端错误归一化、空响应重试、MCP 容错、取消和生命周期失败传播，不强行改 BaseModel。所有 origin仓库自定义异常（含内部控制信号）的唯一定义位置、私有 `_SourceUnavailable` 例外及部署边界见 [异常定义包文档](../entity/error/DEV-README.md)。异常不进 easysave/typeref，存储 key 未变。

本次仅源码迁移与文档同步，未运行测试、实际导入、构建、校验或应用。用户须停机完整部署新包与全部调用方并重启，注意合并复制残留；开发助手AI不操作 workspace。

## LLM 客户端抽象层

### `abstract/llm/`

新增的 LLM 抽象层，将 LLM 调用从具体后端解耦。所有 Agent 循环（`ParentAgentLoop`、`MultiAgentWorker`、`SubAgentLoop`）通过 `BaseLLMClient` 接口调用大模型，具体实现由 `custom_llm_client/` 插件提供。

#### `abstract/llm/client.py` — `BaseLLMClient`

抽象基类（继承 `ABC`），声明所有 LLM 后端必须支持的两个接口：

- `chat(messages, tools, response_format, character) -> LLMResponse`：非流式调用，返回完整结构化响应。
- `chat_stream(messages, tools, response_format, character) -> AsyncIterator[StreamChunk]`：流式调用，逐块 yield 增量。

**关键设计**：
- 抽象层不依赖 `RuntimeContext`，保持后端无关。
- `messages` 参数类型为 `list[BaseMessage]`（非 `list[dict]`），子类在发送前自行调用 `to_openai_message()` 或 `messages_to_anthropic_list()` 转换为 wire format。
- `character` 参数为当前运行中的 agent 角色名，用于消息转换时的可见性过滤和前缀修饰。
- 多模态内容块必须忠实转换并发送；客户端或 wire format 无法表达某种模态时应抛出 `UnsupportedModalityError`（第三方实现也可抛出自身明确异常），禁止静默删除、替换为普通文本或伪造成功。
- 客户端把各自 SDK 的 API 状态错误归一化为 `LLMAPIStatusError`（携带 `status_code`，继承 `RuntimeError` 保证既有 `except RuntimeError` 捕获点行为不变）：非流式路径直接转换抛出（`raise ... from` 保留异常链）；流式路径经 `StreamChunk.error` + `StreamChunk.error_code` 传递，`chat()` 的流式回退收集路径据此重建同一类型。上层（探针/转发）只识别 abstract 异常，不依赖具体 SDK 异常族。
- 多模态转发的目标解析由上层传入活动 Profile 与对应全局回退 Profile；活动引用优先、全局引用只补足空引用。明确的 Provider 模态请求失败可转换为转发错误，其他异常必须继续向上抛出。
- 子类必须实现 `_convert_messages()` 将 `list[BaseMessage]` 转换为对应 LLM 后端的 wire format。

#### `abstract/llm/loader.py` — `create_llm_client()`

动态加载器，按名称从 `custom_llm_client/<name>.py` 加载实现模块：

```
create_llm_client(name, runtime_context, profile) -> BaseLLMClient
```

- 通过 `_ensure_namespace_package()` 将 `custom_llm_client/` 注册为命名空间包（无需 `__init__.py`）。
- 调用模块暴露的 `create_llm_client(runtime_context, profile)` 工厂函数构造客户端实例。
- 校验返回值是否为 `BaseLLMClient` 子类，随后统一包装为 `EmptyResponseRetryClient`，公开签名保持不变。插件工厂仍只构造Provider客户端，正式加载器只装饰一次；直接调用插件工厂不具备这层统一保证。
- `list_llm_clients()` 返回目录下所有可选客户端模块名。

#### `abstract/llm/retry.py` — `EmptyResponseRetryClient`

该装饰器在正式加载入口统一覆盖普通模式、多Agent模式、随意聊聊、子Agent、临时Agent，以及元数据、审批与多模态调用。`LLM_EMPTY_RESPONSE_MAX_ATTEMPTS=3` 表示初次请求加最多两次重试，复用 `BACKOFF_BASE` 等待1秒、2秒；每次仍向同一底层客户端传递原请求参数，不追加空assistant/续传提示，不执行或重放工具，不额外消耗工具循环轮数。`chat()` 仅在 `content` 长度为零且 `tool_calls` 为空时重试，思考内容不能代替有效完成；纯工具调用合法，非零长度空白正文保持原语义。耗尽抛出 `entity/error/abstract.py` 中的 `LLMEmptyResponseError(RuntimeError)`（从 `entity.error` 导入），由现有调用错误出口处理。

流式事件语义在本装饰层确定，`StreamConsumer` 继续负责聚合、计时、取消及前端发送：

- 正文、思考、工具调用和工具参数增量实时透传，使用上层原有流标识。各空尝试的思考在同一逻辑流中连续展示并聚合，接受这一展示权衡，但不把它们加入重试输入或单独写成assistant消息。
- 每次尝试的 `finish_reason` 暂存至底层自然结束且关闭成功后才交付。尚无正文或完整工具调用时按原序暂存 `usage`，首次有效输出时释放；失败空尝试的用量与结束原因丢弃。成功用量沿既有统计口径，不代表所有尝试的供应商账单用量。
- 原chunk暂存usage/finish后即使全空仍透传一次，保留真实数据到达进展，使现有空闲超时照常重置；不伪造usage或完成事件。只有工具参数片段却无完整调用且正文为空时明确抛错、不重试，避免重复可见工具卡片。
- `StreamChunk.error` 原样透传并结束；直接异常、解析错误、取消与关闭失败均传播，不纳入空响应重试。返回的Provider迭代器必须支持 `aclose()`，装饰器以 `aclosing` 负责内层流，消费侧仍唯一负责外层流；内层关闭成功后才可重试，不创建后台清理任务。

本层不替代或扩大 Provider 的网络错误重试。单次逻辑调用本层最多3次底层调用、3秒自身退避；底层客户端和 SDK 若另有重试或调用回退，其请求次数、等待与网络耗时会叠加，不能由本层预算推导固定 HTTP 次数或总耗时。本层没有新增硬总截止。六路模态探测分别拥有预算，单调用上界不是整次探测上界。

能力探针以前把无异常的空结果也视为支持；现在持续空时重试耗尽、六路TaskGroup收尾失败且不写支持/不支持缓存，不修改既有异常组传播政策，因此首次媒体请求可能失败。缓存命中仍不请求模型。审批持续空沿既有失败路径拒绝，不默许工具；元数据/转发维持各自原失败出口。仅完成源码与只读审阅，尚未运行校验或应用，场景验收由用户完成。

#### `abstract/llm/formats.py` — wire format 转换器

提供两种 LLM wire format 的消息转换器，供 `custom_llm_client/` 中的具体客户端复用：

**OpenAI 格式**：
- `to_openai_message(message, current_character_agent) -> dict | None`：单条消息转换，按 `isinstance` 分派到三个私有转换器。返回 `None` 表示该消息对当前 agent 不可见。
- `messages_to_openai_list(messages, current_character_agent) -> list[dict]`：批量转换。
- `to_summary_dict(message, current_character_agent) -> dict | None`：生成最小化 `{"role": ..., "content": raw_text}` 用于 prompt 模板（auto-title / auto-tag / summary）。

**Anthropic 格式**：
- `messages_to_anthropic_list(messages, current_character_agent) -> (anthropic_messages, system_text)`：直接从 `list[BaseMessage]` 构建 Anthropic Messages API 格式，无需经过 OpenAI 中间层。
  - system 消息提取到顶层 `system` 参数。
  - 工具调用结果转为 `tool_result` content block，放在 user 消息中。
  - 助手消息的 `tool_calls` 转为 `tool_use` content block。
  - reasoning 内容转为 `thinking` content block。
  - 图片忠实转换为 Anthropic image block；音频和视频无法表达时抛出 `UnsupportedModalityError`，不再替换为文本占位符。

---

### 主会话媒体输入的上层边界

主会话每请求由 `entry.agent_support.multimodal.prepare_main_multimodal_request`固定独立媒体实例开关，发送原块、已验证描述或明确未提供内容的TextBlock；原History媒体始终保留。客户端收到的MediaBlock.as_object仍为原图片/音频/视频wire结构，不携带media_id、开关或内部来源字段，不在格式转换器静默删媒体。

关闭时的描述经ModalityCapabilitySystem.describe_media_block单跳取得，成功与明确不可用分开；网络/认证/超时/未知400/空描述继续失败。活动Profile的对应引用优先，全局仅补空引用；明确活动引用不可用不改全局目标。URL直接由目标客户端协议处理，服务器不额外抓取。

普通主会话准备副本后将last_user_message精确重连，保持当前后缀；多Agent继续None，不附带改变后缀注入。子Agent/临时Agent独立调用未接入主会话控制。以上为源码实施约定，未运行验证。

---

## 工具对象与四阶段执行（2026-10-15）

源码按任务文件 v8 实施对象工具契约：`BaseTool`、`BaseToolSet`、`ToolExecution`、`ToolHandlerResult` 和 `ToolPostprocessEffect` 位于 `tools/tool.py`，为带方法或显式构造的运行时类，不进入 easysave；`ToolBatchDecision` 是消息前纯类型，位于 `entity/puretype/tool.py`。完整任务复核与用户验收仍待完成，不得据此宣称已通过运行验证。

ToolRegistry 的 `_tools` 直接保存 `BaseTool` 对象，工具集元数据直接使用 `BaseToolSet`，运行期成员唯一索引为 `_tool_names_by_toolset`（不从声明 `tuple` 猜测 MCP 当前成员）；`ToolEntry`/`ToolsetEntry` 元数据镜像、函数式 `register`、`get_entry`/`get_toolset_entry` 查询均已删除。`plan_tool_batch()` 在执行和审批前按 `accepts_following_calls` 取接受前缀。`async_dispatch(execution)` 只执行工具调用前的 `before_handle` 与工具主体 `handle`，写回 `body_executed`、`body_completed_normally`、`result` 和 `state`。`async_postprocess(execution)` 托管结果提交后的 `after_handle`；两者复用唯一 TaskOwner、ThreadPoolExecutor 和原生 Future 记录，取消包装等待不代表工作已经退出。

模块级 `TOOLSET` 注册时对每个声明对象执行一次 `preheat()`，异常直接传播；预热不启动浏览器/语言服务器，也不替代运行期 `check_fn`。全部工具来源（核心、扩展、多Agent、浏览器、自动化、自定义工具与 MCP）均已改为 `BaseTool` 子类与顶层 `TOOLSET` 声明，不再有 `HandlerToolAdapter`、`register_tools` 发现分支或 `UIEventRouter`；各来源由并行流程迁移，逐文件最终对照仍在收尾。两种压缩工具、身份刷新、代码验证/进化等专属后处理统一在 `after_handle` 中完成；EvolveCode 在 after 中唯一消费进化标记并请求关闭，通用 History 提交不再包含进化特判。

## 历史更新的调用级材料（2026-10-15）

`ToolExecution.history_updated` 默认为false，`mark_history_updated()`只在结构修改的必要保存成功后调用，材料仍属于单次调用而非共享工具实例。它与after返回效果分离，避免保存成功后的取消丢掉通知事实；`ToolPostprocessEffect.system_message`承载后处理完成的系统通知，原`completion_message`仍只用于进化等assistant收尾。`ToolPostprocessor`唯一消费标记并经Sink发送独立`history_updated`，普通结果追加与批次声明不改变。该标记/系统通知不持久化，错误与取消继续传播，网络送达仍不承诺可靠确认。

## 工具注册表

### `abstract/tools/registry.py`

`ToolRegistry` 已迁移为依赖 `RuntimeSystem` 的 framework `AsyncSystem`，通过 `app.get_system(IToolRegistry)` 取得唯一实例。工具表、工具集元数据、检查缓存及锁均由该实例持有，不再提供模块级 `registry` 单例或兼容代理。

工具模块通过顶层固定名称 `TOOLSET = BaseToolSet(...)` 显式声明；导入模块不取得 Application、不修改注册表。ToolDiscoverySystem 持有本次已注册模块集合并交给唯一 `ToolRegistry`。下文 `registry` 表示运行期经 `app.get_system(IToolRegistry)` 取得的实例，而非可导入的全局对象。

提供：

- `registry.register_tool(tool: BaseTool, *, replace=False)`：按名注册 `BaseTool` 对象，声明 schema、危险等级、`availability` 位掩码等；MCP 动态刷新用 `replace=True` 原子替换同名工具。
- `registry.register_toolset(toolset: BaseToolSet, *, merge=False)`：注册 `BaseToolSet` 对象（名称、描述、usage_guide、是否默认加载）；分布式声明用 `merge=True` 合并元数据，每个声明对象只预热一次。
- `registry.dispatch(execution)` / `registry.async_dispatch(execution)`：接收工具工厂创建的公共执行对象，经invoke接口按同步/异步声明调度，类型化执行内部发布结果和state；同步入口仅允许在非事件循环线程调用，分发前拦截未加载工具。`registry.async_postprocess(execution)` 在History提交后调度after，复用同一TaskOwner与真实同步Future，不读取具体state。
- `registry.get_definitions_for_loaded_toolsets(scope, loaded_toolsets)`：按已加载工具集和 scope 返回工具 schema（渐进式加载核心方法）。
- `registry.get_toolset_catalog(scope, loaded_toolsets)`：返回按当前 Loop 过滤后的工具集目录 `list[ToolsetCatalogEntry]`（`entity/puretype/tool.py` 的只读字段模型：`name`/`description`/`loaded`/`tools`），供系统提示词渲染。
- toolset 别名、schema 覆盖、动态 schema（`check_fn` + 30s TTL 缓存）。
- 按 `availability` 位掩码过滤：`MAIN`（普通模式主Agent）、`SUBAGENT`（子Agent）、`MULTI_AGENT`（多Agent模式）、`TASKAGENT`（临时Agent）、`EVERY`（全部范围）。
- 已加载工具集与 `availability` 是注册表的通用过滤层；具体 Loop可在其上继续施加危险等级等策略。临时Agent的额外策略为 `TASKAGENT ∩ safe`，定义生成与执行期均校验。

注册表按名保存 `BaseTool` 对象，公开字段包含：

- `name`, `toolset`, `schema`
- `before_handle` / `handle` / `after_handle`（同步或异步）
- `is_async`, `danger_level`, `no_timeout`, `accepts_following_calls`
- `availability`：位掩码
- `check_fn` / `requires_env`：运行期可用性与环境检查

工具集元数据由 `BaseToolSet` 对象承载，通过 `register_toolset(toolset, merge=True)` 装载或合并，可用时经 `get_toolset(name)` 查询。`abstract/tools/toolsets_meta.py` 在启动时为所有内置工具集注册简短描述及加载后的使用说明；其中 shell 工具集说明要求跨命令和回复轮次复用 Shell会话，不因单次命令或回复完成而例行调用 `StopShell`。`skills` 工具集已并入 `core`。

### 工具执行与关闭所有权

`virtual_awake` 创建唯一 ThreadPoolExecutor。同步入口仅允许在非事件循环线程调用，同步与异步分发中的同步 handler 均经该执行器运行；`contextvars.copy_context()` 保留调用上下文。原生 Future 在 handler 开始前完成登记，取消异步等待只解除请求等待责任，不删除尚未完成的线程记录；真实完成与结果交接均发生后才回收。取消后迟到的执行失败与明确生命周期失败报告 Runtime，普通请求错误仍交回调用方。

异步分发以 `TaskOwner.run_request` 托管完整 handler 操作，使用 Runtime 的同步接收边界及开始前复查。`close_dispatch` 在 STOPPING 期间仍可调用；`cancel_pending_calls` 取消并等待请求任务与结果交接；`wait_idle` 还等待真实同步工作，不用清表表示结束。超时保留资源并抛出生命周期失败。最终关闭仅在没有活工作时通过独立、受持有的异步任务在线程中执行 `executor.shutdown(wait=True)`；主事件循环不阻塞 join，关闭失败继续传播。

### 会话变量只读注册

`buildin_tools/tools/session_variables.py` 以顶层 `TOOLSET` 声明在 filesystem 工具集注册 safe/EVERY 的同步 `ReadSessionVariables`，不新增工具集、UI 事件或模块实例。其原生工作由 ToolRegistry 既有执行器持有，执行结果由服务主动检查 UTF-8 响应预算，不能把未使用的 get_max_result_size 查询当截断保障。filesystem 仍非默认加载；主/参与/普通子/临时Agent均先通过已有 LoadToolset 加载，临时Agent不获得写权限。usage_guide 说明完整读取、原值/meta/问题结构和主Agent单写者约定。

### `abstract/tools/discover.py`

`discover_builtin_tools(tools_dir, package_prefix, *, registry)` 严格读取并解析候选 `.py`，只识别顶层固定名称 `TOOLSET` 声明，按路径顺序导入后以 `registry.register_toolset(toolset, merge=True)` 注册。辅助模块正常跳过；退役的 `register_tools` 函数、旧全局注册表导入、`abstract.tools.ui_event_router` 导入、导入期注册以及语法/读取/导入/注册错误直接失败。命名冲突未授权覆盖时 ToolRegistry 抛错，不把拒绝注册计为成功。

`ToolDiscoverySystem` 是 framework AsyncSystem，依赖已就绪的工具所需业务系统（包括 MCPSystem），构造不发现工具。`virtual_awake` 按 `tools` → `extools` → `multiagenttools` → `automation` → `browser` 顺序扫描 `buildin_tools/` 下五个子包，再处理可选 custom_tools，随后单独显式注册仍位于 `component.mcp_tools` 的 MCPRefresh，最后登记工具集元数据；缺失内置目录失败，只有不存在的 custom_tools 可跳过。实例保存唯一已注册模块名集合，同一次装配重复注册直接失败。Python 模块缓存照常保留，每次显式调用入口，不重载或修改 sys.modules；宿主根导入路径沿原启动方式加入，只有本次添加的路径才在失败/注销时释放。

发现失败终止启动，不提供半套工具继续服务、不重试注册或创建第二个注册表；已提交条目仍由原 ToolRegistry 持有。最终注销只清除本次发现记录和导入路径，不卸载模块，不重连 MCP。

### UI 事件路由

`abstract/tools/ui_event_router.py` 与 `UIEventRouter` 已删除。工具的后处理不再经独立事件路由，而是在结果提交 History 后通过工具实例的 `after_handle(execution)` 直接向前端 Sink 发送事件（如任务进度），发送任务与取消清理责任仍由所属 Loop 与 FrontendSink 承担。

---

## 调用级取消事实与文件目标统计

`ToolExecution`新增私有`threading.Event`取消事实，通过`mark_cancelled()`和只读`cancel_requested`公开。状态只属于单次非持久化调用，不写入共享工具、Application、History或统计根。ToolRegistry在原生同步等待的CancelledError出口、及async_dispatch包装出口幂等登记，再沿原流程传播取消并交接请求；不清除仍运行的真实Future，不更改既有Owner清理截止。

文件工具的记录器结合该事实与`ToolContext.is_interrupted`，在必要统计保存前采样；已经成功保存的目标保留，取消登记后迟到的目标不再提交。该事实不表示原生线程已经结束，也不把统计转移到History提交后的after_handle：文件操作可以早于History落盘，统计独立保留实际成功目标。

统计保存的`SessionFileChangesPersistenceFailure`继承LifecycleFailure，按既有注册表/Runtime路径使应用失败关闭；一般GET读取失败仍由FastAPI请求边界处理。四阶段执行顺序、工具发现、审批和权限均不变。本次未运行校验或应用。

## 技能系统

### `abstract/skills/`

- `frontmatter.py`：解析 `SKILL.md` 的 YAML frontmatter 元数据。
- `loader.py`：加载技能文件内容。
- `manager.py`：技能的增删改查、frontmatter 脚手架、子目录文件（`references/`、`templates/`、`scripts/`、`assets/`）管理。

技能文件位于运行时 `skills/` 目录，通过 `load_skill` / `list_skills` 工具加载，并作为提示块注入 system prompt。

---

## 插件发现

### `abstract/plugins/discover.py`

- 基于目录扫描插件子目录。
- 要求子目录含非空 `__init__.py`。
- 启发式检测类型：`MemoryProvider`、`ContextEngine`、`ModelProvider`、`ToolProvider`、`ImageGenProvider` 等。
- 读取简化版 `plugin.yaml` 元数据。

---

## MCP 客户端

### `abstract/mcp/client.py`

多 server MCP 客户端，支持：

- **传输**：stdio、HTTP/StreamableHTTP、SSE。
- **认证**：OAuth 2.1 PKCE。
- **Server-initiated sampling**：`sampling/createMessage`。
- **动态工具刷新**：`notifications/tools/list_changed`。
- **并发工具调用**：可开关。
- 凭据脱敏、提示注入扫描、重连退避。
- **内部键剥离**：`_make_tool_handler` 下发 `tools/call` 前剥离 `entity/constant/tools.py::TOOL_INTERNAL_ARG_KEYS`（`_session_id` / `_pre_approved` / `_approval_action`）——这些键由分发层与审批执行器注入 args，严格 schema（`additionalProperties: false`）的外部服务端会拒收；内置工具 handler 依赖主动读取这些键，剥离只发生在 MCP 分发边界，不经公共分发层。

配置入口已迁入 `MCPSystem.virtual_awake()`，`component/mcp_tools.py` 以 `MCPRefreshTool` 与顶层 `TOOLSET` 声明 `MCPRefresh`，不在导入期安装回调或创建连接。远端工具与资源/提示词辅助操作由 `MCPTool`/`MCPToolSet` 接入统一四阶段：`MCPToolSet` 只声明 `mcp-{server}` 元数据、不持有连接，`MCPTool.handle()` 调用无状态 `_make_tool_handler()` factory；刷新经 `registry.register_tool(MCPTool(...), replace=True)` 在锁内原子替换同名工具，只注销新集合已消失的名称（含辅助工具）。`MCPCore` 完整持有服务器表、专用 loop/thread、stdio 进程、stderr 句柄、断路器状态及 OAuth Manager；OAuth 认证任务、回调 HTTP 线程、401 dedup 和 stdio 进程生命周期均经独立静态复核确认闭合。初始阶段任一 server 连接失败（含 401、连接超时、配置校验不通过）只记录错误日志并按名称保留失败摘要，跳过该 server 及其工具，不再中止启动或拆除已连通的 server；只有生命周期错误（停止、取消、`LifecycleFailure`）继续传播。`MCPSystem.status()` 与 `MCPRefresh` 的返回结果会列出被跳过的 server 及原因（`error` 字段 / `errors` 映射），刷新后成功的 server 会清除其失败记录。运行期刷新保留新增/移除结果；`close_admission` 拒绝新工作，`stop_calls` 确认真实业务任务退出。纯传输退出可交给资源清理登记器，但持久化失败、内部协议错误和未完成业务交接不降级。`MCPRefresh` 返回 `cleanup_pending` 列出尚未确认释放的 server，不把该列表当作刷新成功的替代。


`normalize_mcp_input_schema(schema, diagnostic=None)` 是 MCP 工具输入 schema 的 provider 兼容层。它不依赖 MCP SDK、ToolRegistry 或 LLM 客户端，使用深拷贝按 JSON Schema 的结构位置递归处理：`properties`/`patternProperties`/`$defs`/`definitions` 是映射边界，`items`、组合关键字和 `additionalProperties` 才进入子 schema。这样业务参数名为 `properties`、`type` 或 `required` 时不会被误认为结构关键字。

该模块保留本地定义引用重写、nullable union 折叠和 `required` 清理；对 `additionalProperties` 保留布尔值和 schema 对象，标准类型字符串转换为 schema，未知字符串或无效值降级为 `true` 并通过仅含路径与类别的诊断回调记录。`null` 裸字符串不直接生成 `type: "null"`。规范化只改变发送给 LLM 的 schema，不改变随后传给 MCP `tools/call` 的参数字典。

`abstract/mcp/client.py` 的 `_normalize_mcp_input_schema()` 仍是兼容包装入口，MCP 工具发现和 server-initiated sampling 均通过同一实现，避免不同路径产生不一致的 schema。

---

## 与其他模块的关系

`abstract/` 定义接口与通用逻辑，`buildin_tools/`、保留服务所在的 `component/` 和 `custom_*/` 提供具体实现；工具目录与部署边界见 [buildin_tools/DEV-README.md](../buildin_tools/DEV-README.md)：

| abstract | 具体实现 |
|---|---|
| `BaseLLMClient` | `custom_llm_client/<name>.py` 暴露的工厂返回符合公共接口的客户端实例 |
| `to_openai_message()` / `messages_to_anthropic_list()` | 被 `custom_llm_client/` 中的客户端调用 |
| `ToolRegistry` | `buildin_tools/` 五个工具子包、`custom_tools/` 及单独注册的 `component/mcp_tools.py` |
| `SkillManager` | `buildin_tools/tools/skills.py` 中的 `RecallSkill` / `CreateSkill` 工具 |
| `MCPClient` | `component/mcp_tools.py` |
| `PluginDiscover` | 启动时扫描 `plugins/` 目录 |

### 扩展点

- **自定义 LLM 客户端**：在 `custom_llm_client/` 下编写 `.py` 文件，暴露 `create_llm_client(runtime_context, profile)` 工厂函数，返回 `BaseLLMClient` 子类实例。
- **自定义工具**：在 `custom_tools/` 下编写 `.py` 文件，声明顶层固定名称 `TOOLSET = BaseToolSet(...)` 并在其中持有 `BaseTool` 子类实例；ToolDiscoverySystem 按 AST 发现后交给唯一 ToolRegistry 注册并预热，导入模块只创建无连接工具对象、不注册也不取得运行时服务。
- **自定义钩子**：在 `custom_hooks/` 下实现 `hook_tag_name()` 与 `hook_message()`，返回的上下文块会追加到用户消息末尾。

## Reasoning effort passthrough

The LLM Profile editor exposes the common values `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, and `max`. The bundled OpenAI-compatible client forwards these values as `reasoning_effort`. The Anthropic-compatible client uses Anthropic SDK 0.78.0: `none` sends `thinking: {"type": "disabled"}`, while `minimal` maps to `low` and the remaining effort values use `thinking: {"type": "adaptive"}` with `output_config.effort`. Thinking-enabled requests omit custom temperature because Anthropic extended thinking controls that parameter. Provider and model support for adaptive thinking and each effort level remains the authority; unsupported combinations fail through the existing client error path.

## System 接口槽位约定（2026-10-20）

`ToolRegistry`、`ToolDiscoverySystem` 和 `MCPSystem` 分别继承 `IToolRegistry`、`IToolDiscoverySystem` 和 `IMCPSystem`。工具发现使用 `IToolRegistry` 查询注册表，MCP 使用 `IMCPSystem` 作为运行期槽位；具体实现仍负责对象工具注册、发现记录和原生资源清理。抽象层不得通过具体 System 类型查询 Application。

## 客户端单次工具选择契约（2026-10-23）

BaseLLMClient.chat/chat_stream新增keyword-only `require_tool_call: bool = False`；true要求客户端以Provider原生工具选择参数请求任意至少一个工具调用，false保持原请求默认行为。值属于一次逻辑模型调用，客户端不得写入共享实例/全局配置；其内部网络重试、流式续传、非流式到流式回退必须显式保留同一参数。工厂接口不变，外部客户端实现及派生请求构造须同步接收并透传新关键字，不使用反射或静默剥离来兼容旧签名。

EmptyResponseRetryClient两种方法在每次底层调用中保留参数，仍只按原条件重试空响应；StreamConsumer负责从Loop显式转交，不新增响应违约检测、能力探测、补救prompt或重试预算。服务不支持参数或配置冲突时走既有错误出口；工具执行、审批和权限不由此契约保证。子会话及辅助模型默认false，History/Profile/easysave结构不变。源码已实施，尚未运行验证。

## Runtime 依赖继承（2026-10-30）

`IToolRegistry`、`IToolDiscoverySystem`、`IMCPSystem` 统一继承 `IDPRuntimeSystem`，`ToolRegistry`、`ToolDiscoverySystem`、`MCPSystem` 继续只继承各自接口。Runtime 依赖由公共基类自动加入，Logger 依赖继续由 `ILoggableSystem` 加入；具体构造仅声明其他业务依赖，最终依赖集合、注册槽位及发现顺序不变。

`IToolRegistry`、`IMCPSystem` 移除重复抽象 `runtime` 声明，具体实现保留 `_runtime`、唤醒赋值和缓存属性覆写，保证 framework 解绑后的关闭钩子仍使用已有引用；ToolDiscoverySystem 原有局部查询不改。对象工具注册、发现、MCP 连接和原生资源清理行为均不变，不新增依赖或持久化格式。仅完成源码及只读审阅，未运行校验、构建、实际导入或应用。

## Runtime 属性与关闭准备（2026-10-30，当前约定）

Registry/Discovery/MCP统一使用继承`runtime`，删除具体Runtime缓存和覆写；本节覆盖前节保留约定。原关闭主体迁至`virtual_prepare_shutdown`，在架构绑定期间执行，真正`virtual_shotdown`只由公共基类核对准备完成。Application在释放其他工具服务前先封闭Registry、取消请求并等待真实工作；依赖图与对象工具四阶段不改。

Registry的真实Future结算显式接收创建时捕获的`on_failure`及loop；请求释放路径在发布可回收事实前取得能力。executor关闭观察同样预绑定，既有软观察pending仍持有原task/执行器，不能等同物理释放，也不声称Runtime drain覆盖它。MCP停止/关闭观察预绑定失败能力，失败awake从首项外部资源开始由唯一准备任务收尾，部分初始化明确检查已创建对象；必要清理未完成时保持绑定。Discovery仅前移已有记录/导入路径释放。

无新服务槽位、Runtime/架构镜像或持久化格式，不改third、非System MCPCore/Owner注入和既存日志退出限制。仅源码及只读审阅，未运行校验、导入、测试、构建或应用。

