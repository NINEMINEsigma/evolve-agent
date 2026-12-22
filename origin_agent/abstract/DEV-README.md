# abstract/ — 抽象层

本层提供 LLM、工具、发现、技能、插件、功能指导和 MCP 协议。接口与纯转换不依赖具体客户端/工具；实际运行期服务仍有明确 System 所有者，不将“抽象层”理解成全部函数都无 I/O。

## 模块地图

| 目录/模块 | 职责 |
|---|---|
| `llm/client.py`、`history_context.py`、`retry.py` | History 客户端接口、请求上下文契约、空响应重试 |
| `tools/tool.py` | BaseTool、TypedTool、执行对象、结果与后处理效果 |
| `tools/registry.py`、`discover.py`、`toolsets_meta.py` | 唯一注册表、AST 发现、工具集说明 |
| `discovery.py` | 常规源码包的严格实例发现 |
| `skills/` | frontmatter、加载、编辑与附属文件管理 |
| `plugins/discover.py` | 插件目录和简化元信息发现 |
| `mods/` | 严格功能指导读取、关联、关键词与模板 |
| `mcp/` | MCP System/Core、传输、内容映射、schema 与 OAuth |

运行期自有文件操作经 FileSystem：System 自身查询，叶对象/辅助函数在实际入口查询 Application，不传播或缓存服务。纯格式转换只接可选 `template_reader` 回调，默认离线 reader；模块导入/纯解析不查询架构。importlib、SDK transport 和已打开流内部操作由原库/所有者负责。异常统一从 entity.error 导入。

## LLM 客户端契约

`BaseLLMClient(ABC)` 定义 `chat(history, …)`、`chat_stream(history, …)` 与 async aclose。两条请求入口直接接收正式 History，context 是本次请求的可选上下文，character 是角色身份。客户端通过 `prepare_context` 按协议准备隔离视图，再将其编码为对应请求。需要用原始回复正文回放时，具体客户端提供回复来源；预处理、正式请求和重试复用同一来源，调用方和客户端包装层不传入来源。具体实现、工厂和编解码器见[内置 LLM 客户端](../llm_clients/DEV-README.md)。

`require_tool_call=False` 是两个请求入口的 keyword-only 参数。true 用 Provider 原生能力要求该逻辑请求至少一个任意工具调用，内部重试/续传保留值，不添加响应修复、专门重试或执行成功保证。reasoning effort 按完整 Profile 的客户端政策传递，不在共享层擅自改写。

媒体必须忠实发送；协议无法表达时明确 UnsupportedModalityError，不能静默删块或用普通文字代替。内置客户端直接抛出请求异常；流式 SDK HTTP 状态错误归一为 LLMAPIStatusError，并以 cause 保留 SDK 原始异常。Anthropic 非流式入口回退到流式收集时沿用直接抛出的异常。兼容旧式 `StreamChunk.error/error_code` 的消费路径仍保留。上层不依赖 SDK 异常族。

llm_clients.factory 用 Profile 标识选择内置实现，包装 EmptyResponseRetryClient。system.llm_clients 的 Scope 持有返回实例。Provider 流支持 aclose，外层由消费侧关闭，装饰器关闭自己持有的内层流。

各内置实现按 Profile 的 default_headers 和 client_kwargs 初始化 SDK，重复或未知参数自然报错，max_retries 只控制 SDK 自身重试。

Profile 选择器展示内置工厂目录。旧配置引用未登记名称时须重新选择客户端。

Responses 请求声明、流式终态与工具续轮见[内置客户端协议说明](../llm_clients/DEV-README.md#responses-协议)。

## 空响应重试

正式加载器统一装饰 Agent、元数据、审批与媒体请求。最多 3 次底层调用（初次+两次），退避 1 秒、2 秒；原参数不变，不追加空 assistant、续传提示，不重放工具或消耗额外工具循环轮次。

chat 仅在正文和本地函数调用均为空时重试。纯推理不算有效完成。耗尽抛 LLMEmptyResponseError。

流式正文、思考、工具增量即时透传，同一逻辑 stream 中空尝试的思考可连续展示，但不写成新的重试输入。finish 暂存到自然结束且内层关闭成功；有效输出前暂存 usage，空尝试的 usage/finish 丢弃。即使字段暂存后 chunk 为空也透传一次，保留真实到达进展。只有工具参数片段却没有完整调用且正文为空时直接失败，不重试可见工具卡片。

显式 error、直接异常、解析错误、取消与关闭失败不属于空响应重试。只有内层关闭成功才再试。SDK 自身重试可叠加，不能据此推导固定 HTTP 次数或总耗时；六路模态探测各有预算，持续空失败不写能力缓存。

## 正式消息转换

OpenAI 转换器逐消息按类型/角色可见性转换，批量接口复用单条逻辑。Anthropic 直接从正式消息生成 Messages：system 提至顶层，工具调用为 tool_use，结果为 user 中 tool_result，reasoning 为 thinking；图片忠实映射，不支持的音视频明确失败，不经 OpenAI 中间格式降级。

客户端通过工具消息的 get_content 取得有序正文、独立 call_meta 和 embedded_messages。模型副本把绝对毫秒换为带毫秒/UTC偏移的可读时间，耗时/偏移数值保留，权威 call_meta 不变。to_summary_dict 使用纯文本投影。

模板读取器仅沿请求编码与续传路径传递，不进入 JSON。HistoryContext 负责媒体策略和请求级视图；内置客户端按实际 Provider 结构登记媒体节点并在发送前计量，不把实例 ID 写入 Provider 正文，也不额外抓取 URL。完整正文计量与自动后缀选择位于 `abstract/llm/payload_budget.py`。

## 类型化工具与四阶段

`BaseTool.create_execution` 创建公共执行对象。`TypedTool[S]` 将具体状态与 `TypedToolExecution[S]` 的 before/handle/after 关联；handle 返回 `ToolHandlerResult[S](output=ToolOutput(...), state=...)`。无状态为 None；有状态必须是声明的具体模型，构造和发布均验证，错误输出不能携带状态。Registry 只调公共 invoke，不读取具体 state。

四阶段为 before_handle → handle → Loop 提交正式工具结果 → after_handle。`ToolOutput` 属于消息后纯类型，包含有序正式块、`is_error`、Read 的 `user_blocks` 和 RecallMod 的 `loaded_mod_names`。后两者是执行材料，不随工具结果字段持久化。普通 JSON 由 `StructuredDataBlock` 持有，文本和媒体使用正式块；后处理可替换结果正文，但不能新增后续用户消息或登记。旧正文暗字段只允许在旧 History 迁移边界处理。

工具交付结果时检查业务效果，错误结果不能发布功能指导或后续用户消息。后处理若另行提供替换结果，在接收替换时检查其效果。已构造的块在复制、提交准备和展示时直接使用。

`plan_tool_batch` 在审批/执行前按 accepts_following_calls 选接受前缀；after 效果不能回头决定批次边界。调用级结果、状态、History 引用、取消事实与进化意图不放共享工具、Application 或持久化。

`history_updated` 在立即刷盘成功后标记（压缩工具在提交边界完成刷盘后标记），由 ToolPostprocessor 唯一发送独立通知，和 after 返回效果分开以保留取消前已提交事实。system_message 与 completion_message 各有用途，不保证网络可靠确认。工具进化意图由专属 after 在结果提交并立即刷盘成功后消费，不给通用提交增加进化特判。

## Registry 与执行所有权

ToolRegistry 经 IToolRegistry 唯一持有工具对象、工具集元数据、成员索引 `_tool_names_by_toolset`、检查缓存和执行器。不设全局 registry 或元数据镜像。

主要入口为 register_tool/register_toolset、get_tool/get_toolset、dispatch/async_dispatch、async_postprocess、get_definitions_for_loaded_toolsets、get_toolset_catalog。分布式 TOOLSET 用 merge=True；MCP 同名替换显式 replace=True。每个声明对象只 preheat 一次，预热错误失败，不启动可选浏览器/LSP，也不替代 check_fn。

可见性由会话级已加载工具集 `loaded_toolsets`、工具 `check_fn`、危险等级与审批规则共同决定；`main_agent_only` 在定义、审批前、执行和业务提交处按真实角色校验，动态沙盒管理工具只对主 Agent 开放。普通子会话的越权调用沿用父主会话审批策略，临时子会话以显式危险等级上限（safe）限制授权且不进入审批，临时子会话不含系统提示词。可用性检查缓存 TTL 为 30 秒；加载工具集不扩大权限，默认仅加载 core。

同步 handler 由唯一 ThreadPoolExecutor 执行，copy_context 保留上下文，原生 Future 在开始前登记。同步 dispatch 不在事件循环线程调用。异步完整请求由 TaskOwner.run_request 持有，Runtime 同步准入及开始前复查；取消包装等待不代表线程退出。真实完成与结果交接后才移除记录，迟到执行失败/生命周期失败仍报告。

关闭先 close_dispatch、取消请求、wait_idle 等真实同步工作，再持有独立关闭 task 在线程调用 executor.shutdown(wait=True)；超时保留资源，不能清表或 wait=False 冒充完成。`cancel_requested` 是单调用线程安全事实，文件记录器在必要保存前结合 Loop 中断采样，已保存成功记录保留，取消后迟到目标不提交；这不是线程结束证据。

## 两种发现机制

工具发现严格读取 AST，只识别顶层固定名 TOOLSET，路径排序导入并显式注册。拒绝 register_tools、旧全局 registry/UIEventRouter、导入期注册以及读取/语法/导入/注册错误；辅助模块可无 TOOLSET。顺序为 buildin_tools 的 tools→extools→multiagenttools→automation→browser，再可选 custom_tools、独立 component.mcp_tools 和固定元数据。内置根缺失失败，只有可选 custom_tools 缺失可跳过。

ToolDiscoverySystem 保存唯一已注册模块集合，正常模块缓存不替代显式注册，不 reload 或修改 sys.modules。失败不提供半套工具服务，清理只释放自己加入的导入路径和发现记录，条目归 Registry。

`StrictDiscovery` 则用于常规本地源码包的按类型实例收集，继承 framework 的身份去重，不取代工具 AST 规则。根须普通 __init__.py，拒绝 namespace/zip/二进制包。每层确定性排序并预检所有候选、合法名称和导入歧义，拒绝 foo.py 与 foo/__init__.py 同名；忽略非 .py、__pycache__、隐藏目录，合法下划线模块仍导入。代码包目录拒绝链接/reparse，专用包不混资源目录。

逐层预检不是全树事务，已发生导入不回滚；导入/回调失败传播，不改 sys.path/sys.modules。同一实例别名只收集一次，不负责优先级、路由或父对象绑定；Gateway 负责后续装配。

## 技能、插件与功能指导

skills 解析 SKILL.md YAML frontmatter，加载/编辑技能和 references/templates/scripts/assets；根由 Sandbox 选择，运行期 I/O 查询 FileSystem。插件扫描按目录优先级、同名首个获胜，要求插件初始化文件并解析简化 plugin.yaml，按既定类型模式识别，不建立运行期业务单例。

mod 使用独立严格协议，不复用技能的宽松路径、脚本展开或未知变量置空；正文通过 `StructuredDataBlock` 或带模式的用户上下文扩展传递。目录不是工具权限，读取不会自动 LoadToolset。规范见 [mods](mods/DEV-README.md) 和 [custom_mods](../../custom_mods/DEV-README.md)。

## Agent 级 MCP

客户端配置为以服务器名为键的 JSON 对象。值既可以是单项对象，也可以是同名 MCP 配置，例如 `{"mc":[{"agent_name":"Eve","command":"server-a"},{"agent_name":"Fantuan","command":"server-b"}]}`。单项对象省略 `agent_name` 为全局；数组必须非空，每项均指定不同角色，不混入全局项。重复 JSON 键按文档错误处理，归属冲突拒绝该名称整组；传输配置或连接失败只跳过对应实例。角色名必须是无首尾空白的非空字符串，不能降为全局。按实际 `character_name` 区分大小写精确匹配，不解析 Profile、会话 ID、主槽位、通配符或历史别名；角色未出现不阻塞连接。主 Agent 按本次请求已应用的 SOUL 身份快照匹配，`main-agent` 只匹配该名称，不代表所有主 Agent。切换 SOUL 或刷新身份后，下一请求按新角色名重新筛选；即使旧工具集仍在会话加载集合中，也不沿用旧角色权限。同名角色跨会话享有相同范围，但每个会话的 `LoadToolset` 意图仍独立。工作空间文件、历史和凭据权限不因此改变。

`MCPServerSpec` 按服务器名与角色名生成稳定实例键，不使用数组下标。全局保留原键，角色实例用 `ea-role-` 前缀加两者的摘要。服务器名不允许首尾空白；全局名称清洗为 OAuth 文件名后不能以该内部前缀开头。连接、OAuth、断路器、注册与 `loaded_toolsets` 依实例分开。模型和 History 仍用 `mcp-mc`、`mcp_mc_<tool>` 等公开名；在同一主会话加载某个角色的 `mc` 不加载另一角色的 `mc`。旧版 Agent 级 MCP 的裸加载记录不授予角色实例，升级后重新加载，OAuth 可能需重新授权；不猜测或移动旧凭据。

每个 `MCPServerTask` 持有本次 `MCPToolSet` 声明，普通工具和资源/提示词辅助操作共用范围。日志使用配置名，限定角色的实例附加 `[agent=角色名]`，不输出内部注册键或整串工具名；注册日志只记工具数量，动态变化也按公开名报告。`BaseToolSet.is_visible_to` 是无 I/O 的角色判定，普通工具集默认通过；无身份只能取得全局 MCP。Registry 在同一锁内按角色捕获声明和成员，模型定义、系统目录、LoadToolset 动态说明和查询共享此限制，角色判断不走 `check_fn` 缓存。动态说明通过 `schema_overrides_for_actor` 取得角色，默认兼容无参回调。执行前按角色和工具对象身份复检。

归属变更按移除旧服务、再建立新连接处理；重新连接失败不恢复旧范围。关闭只注销自身声明，工具列表更新仍使用当前声明；旧执行及重试绑定原连接实例，不按名称改投。归属不变时，修改其他连接参数仍需先停用并刷新、再启用并刷新或重启。`MCPRefresh` 串行应用共享配置，按调用角色投影报告，删除按旧范围，新增、失败与状态按新范围。内部 `status()` 保留完整诊断。

## MCP 内容、schema 与生命周期

MCP 支持 stdio、HTTP/StreamableHTTP、SSE、OAuth 2.1 PKCE、server sampling、工具列表变化和可配置并发。MCPTool 为无状态类型化工具，工具调用及四类资源/提示词辅助操作返回 ToolOutput，按原序映射 content 后附结构化数据和独立顶层元信息。外部 annotations/_meta 只是 JSON，不改变权限。

工具结果同时含 structuredContent 及其JSON文本副本时，仅保留正式结构化数据块一次。去重只针对完整TextContent正文，解析后按键排序比较JSON，忽略空白和对象键顺序；布尔值与数字、字符串与数字保持区分。说明文字、不同JSON、媒体、资源内容、原content索引对应的annotations/_meta、顶层meta及isError均保留。没有structuredContent时不进行去重。

Base64 非空严格验证；图片 MIME 支持 png/jpeg/webp/gif/bmp/tiff/svg+xml，音频 wav/mpeg/mp3，资源 blob 另支持 mp4。精确匹配、不转码、不抓 URI，未知二进制失败，不返回部分成功；isError 独立保留。必需 SDK 类型缺失明确失败。

发 tools/call 前仅 MCP 边界剥离 TOOL_INTERNAL_ARG_KEYS，内置 handler 的内部参数保持。`normalize_mcp_input_schema` 深拷贝并按 JSON Schema 结构位置递归，不把业务参数名误作关键字；保留本地引用重写、nullable 折叠、required 清理。additionalProperties 保留 bool/schema，标准类型文本转 schema，其他无效值按既定规则降为 true 并只记录路径/类别；不修改实际调用参数。工具发现与 sampling 共用它。

MCPSystem 唤醒读取并校验配置，缺文件独占创建空 JSON；此时不连接服务器。Application 在网关就绪、Runtime 进入 RUNNING 后激活 MCPSystem，由其 TaskOwner 后台发起首次连接和工具发现，不阻塞应用启动。内置工具目录已先完成注册，MCP 工具在各服务器发现完成后才可用；连接本实例 `/mcp` 不需要特殊的配置名称或固定延时。手动 refresh 先等待首次连接结算再读取最新配置，取消 refresh 不取消首次连接。单 server 配置/连接失败（含 401/超时）记录失败摘要并跳过，不影响已连接服务器；停止、取消和生命周期错误传播。管理、RPC、通知和连接任务按 MCP 明确的传输/认证/协议错误类型声明预期错误边界，取消后迟到的相同错误不升级为全应用故障，未知错误和混合异常组内的未知成员仍上报。后台工具列表刷新失败记录摘要而保留原目录；接收的外部消息校验/传输错误以及迟到响应对不上待处理请求 ID 的协议错误记录并请求该连接重连。运行期重连耗尽只终止该服务连接，保留对象/工具与失败状态供查询，工具调用返回不可用；用户 refresh 会先等待旧连接真实清理，再重新建立已结束的连接任务。status/refresh 明确显示 errors，成功发现/刷新清除对应失败。刷新原子替换同名工具，仅注销消失项，MCPToolSet 不持连接。

`MCP 配置Tab` 编辑 RuntimeContext 指定的工作空间内配置文件；它只保存 JSON，不触发连接、工具发现或 OAuth。运行状态继续由 MCPSystem 持有，通过现有 MCPRefresh 工具或重启重新加载。前端与网关边界见[端点文档](../gateway/apis/DEV-README.md)。

MCPCore 持服务器、专用 loop/thread、stdio 进程、stderr、断路器与 OAuth Manager。stderr 为 append 行缓冲共享流，打开失败走连接错误边界；关闭已有流不再查架构。OAuth 目录0700、独占临时文件0600、flush/fsync与原子发布，按到期/mtime恢复；关闭不删凭据，明确重新授权才删除。OAuth本机HTTP回调的单客户端断连或读取期限超时只结束该请求，监听线程继续等待合法回调；未知handler错误仍传播。

close_admission 拒绝新工作，stop_calls 等真实业务任务/交接结束；纯传输释放可交 Runtime 登记器，持久化/内部协议/必要交接失败不降级。停止中的已知外部传输错误只结束本连接；stdio 只有在进程、Job和全部流均已真实释放后才拆除关闭期间的明确断管/已关闭流错误，其他释放失败仍为LifecycleFailure。Windows Proactor关闭回调复用system的窄兼容恢复，不能全局忽略ConnectionResetError。cleanup_pending 明确尚未确认释放，不代表刷新全部成功。所有权和取消规则与 [system](../system/DEV-README.md) 一致。

## 开发要求

扩展用公开接口，禁止工具之间导入私有实现或依赖隐式全局实例。新增数据模型按消息依赖分层，业务校验放业务模块；更新客户端/工具协议时同步内置、MCP、宿主和调用方。DEV 文档维护当前契约，执行进度与验收记录不在本文追加。
