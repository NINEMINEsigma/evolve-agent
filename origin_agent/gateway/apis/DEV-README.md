# gateway/apis/ — API端点组件

本包承载网关具体 HTTP/WS 端点。每个具体类独立文件，继承 APIComponent，由唯一 GatewaySystem 通过 framework 组件关系持有；组件不是 System、Agent工具或持久化模型。协议与业务责任见 [网关文档](../DEV-README.md)。

## 职责目录

| 目录 | 职责 |
|---|---|
| pages/ | 首页、SPA兜底 |
| system/ | 健康、全局循环配置、MCP 配置定位 |
| sessions/ | 列表、标签、元数据、状态、能力、资源、删除/分支/合并、文件记录 |
| characters/ | 会话头像、角色档案 |
| interactions/ | 审批、Ask、中断、厌恶 |
| session_export/ | 离线导出快照、资源、复核、阅读器产物 |
| session_goals/ | 目标概要、TODO、列表、详情、日志、取消 |
| history/ | 骨架、内容页、资源、媒体、修改、重新生成/恢复 |
| shells/、cron/、dynamic/ | 长期资源用户操作、动态端点调用 |
| uploads/、files/ | 宿主文件选择器、public文件、字体、下载、目录ZIP |
| sandbox_spaces/ | 动态沙盒空间管理 |
| profiles/ | Profile CRUD、内置客户端目录、各全局用途引用 |
| agentspace/ | 版本化文件操作、垃圾桶、锁、独立编辑器SSE |
| skills/、websocket/ | 技能列表、聊天连接生命周期 |

## 发现、绑定与路由装配

具体模块在类定义后创建一个无参实例，通常名为 api；发现只依赖类型，不依赖变量名。包入口不聚合具体端点，不维护中央导入/注册清单。模块构造只建立 framework 内存字段，不查询 Application、不建立连接、不保存请求状态。

GatewaySystem.display_apis 使用 StrictDiscovery 扫描受信任的常规 Python 源包，按名称确定性遍历，复用 framework 按类型枚举与对象身份去重。同一对象别名只收一次，不同对象的重复路由另行拒绝。

扫描忽略非 .py、__pycache__ 与隐藏目录，合法下划线辅助模块仍导入。其他目录必须是合法非关键字包名且有普通 __init__.py；不支持 namespace 包、资源目录或目录链接。每层完整预检后才导入该层子项，foo.py 与 foo/__init__.py 同名直接失败并报告双路径。读取、stat、导入、回调错误传播；逐层预检不是全树导入事务，不回滚已有模块副作用。自有物理访问内部查询 IFileSystem，importlib 加载归标准库。

priority 必须是真正 int，bool 拒绝；默认0，较小先展示，同值保持发现顺序。必须恰好一个1000末尾声明，当前为 SpaFallbackAPI，其他组件均小于1000。此规则只属于 Gateway，不自动判断 URL 具体程度或验证 SPA 行为。

System 先全部 add_component 绑定，再逐个 display；_api_assembly_started 保证一次装配。已绑定模块实例不能重绑，不 reload、克隆或自动解绑恢复。build_router_app(gateway) 在 Gateway awake 内使用现有 self，不能反查尚未 awake 的槽位或 fastapi_app；完成组件装配、路由检查后 include_router，再挂载 assets。失败终止启动，不服务部分路由。

display 显式声明路径、方法、name、response_model；handler 保持 FastAPI 可检查的真实签名，参数模型运行期导入。不得通过类名拼 URL、__signature__ 或统一 async 包装隐藏接口。ServeWorkspaceFileAPI 和 DownloadDirectoryZipAPI 保持同步 def，由框架线程池运行；文件 GET/HEAD 共组件但分别登记，HEAD 在前。

validate_api_routes 拒绝同文本路径同 HTTP 方法或同 WS 登记，仅接受 APIRoute/APIWebSocketRoute。不同方法、协议、GET/HEAD 共路径允许，name 不要求全局唯一。不识别参数名不同的等价模板、正则交叠或通配遮蔽，作者须明确 priority。/assets 由 FrontendStaticFiles 挂载，与公共文件和 SPA 共用 MIME 推断；它和框架文档入口不属于组件路由，不固定端点数量。

## 请求与资源边界

Request、WebSocket、session_id、订阅、Future、结果均为调用局部，不能放组件字段。真实任务归 Gateway TaskOwner、FrontendSink、Agentspace、导出叶服务或所属 System。固定结构的 JSON 成功响应使用具体返回类型并显式登记同一 `response_model`。已有 BaseModel 时直接返回，端点需附加字段时使用明确的响应模型；抛出的 HTTP 异常不属于成功返回类型。二进制/文件/流式响应不套 JSON 外壳。

共用前置条件、Profile投影、专属异常映射、有界导出读取放 api_support；仅一个端点使用的删除 scope、WS初始化、SSE编码留在端点。通知从 gateway.notifications 导入，静态产物路径/hash 使用 frontend_assets，server 仅保留工厂。公共文件、SPA、`/assets`、本地字体、离线导出阅读器及导出资源共用 `util.media_files.guess_file_media_type(path, charset=True)`；扩展名优先查统一 `HTTP_MIME_TYPES`，未登记才调用标准库，未知格式回退 `application/octet-stream`，不依赖操作系统注册表补全已登记类型。

sessions/merge、branch、terminate是 `gateway.session_lifecycle` 的HTTP适配器，与互联MCP调用相同业务函数，并经Gateway TaskOwner.run_request管理完整请求。合并不依赖已有浏览器Loop；终结按需加载目标。SessionOperationError与SessionAccessError经api_support的明确code表转换，保留来源/配置名称字段；未知错误不转普通业务拒绝。人工合并/分支默认手动、采用首来源配置；MCP的YOLO和全局缺省策略由其创建入口传入。

新 /api、/dynamic 业务先经原生 ASGI 中间件要求 RUNNING；提交前经历 await 则按业务边界复检，不持准入锁跨 await/磁盘/模型。只有前置503带 request_accepted=false；在途失败可能已提交，不承诺回滚。格式/字段/参数错误用标准422，明确业务拒绝保留 code 和版本/路径/锁/proof 等专属信息，未知错误传播。已建流不因入口规则中断旧输出。

`GET /api/mcp/config-location` 沿用网关业务准入，仅返回运行时配置指向的工作空间相对路径，不另设监听地址或 Host 限制。未配置、目标位于工作空间外或不符合编辑路径约定时明确拒绝。接口不读写配置正文，也不调用 MCPSystem。配置 Tab 复用 Agentspace 的 GET read/POST write 与锁、版本比较、路径授权。读取返回 `AgentspaceFileSnapshot`，写入返回 `AgentspaceWriteResponse`，即同一组快照字段外加顶层 `operation_id`；两个文件响应均使用 `Cache-Control: no-store`。这不改变通用 Agentspace 接口的访问权限。

模型配置POST/PUT在display中通过route_class_override选择api_support/profile_routes.py的ProfileConfigurationRoute（继承GatewayAPIRoute），不改全局路由类或handler真实签名。它在Pydantic调用handler之前的验证边界投影RequestValidationError，仅保留loc/type及固定无值msg，不附带input/ctx/url/body。handler内再经api_support/profiles.validate_profile_client_options检查必需default_headers/client_kwargs的结构与有限JSON值，失败标准422且不写Store。该边界不验证SDK参数名称、重名或连通性，不吞SDK异常，不扩展到其他端点。

`GET /api/llm/soul-files` 返回 `SoulFilesResponse`（`files: list[str]`）和 `Cache-Control: no-store`。由 Profile Store 读取当前工作空间根目录的默认 SOUL.md 和符合 `SOUL_<名称>.md` 的普通文件名，不返回正文、元数据或物理路径。Profile 创建/更新沿同一目录检查，所选文件不在当前列表中时在提交前返回409/profile_conflict；已存旧引用不因此改写。未知文件访问错误传播。

## 关键端点契约

重新生成在截断前检查 Profile，截断提交后运行模型。主 Agent 或其他参与者生成失败返回 `regeneration_failed`（502），会话主动中断返回 `regeneration_interrupted`（409）。失败详情的 `history_status_written` 表示同一错误原因已提交为系统状态。活动结束后同步已提交的 History 和用量。截断可能已成功提交，调用方使用返回的错误语义和同步事件收尾。

sessions/context_limit_get与context_limit_update分别提供GET/PUT `/api/sessions/{session_id}/context-limit`，由自动发现绑定，不设手动路由清单。真实async handler只调用ISessionManager同步设置接口，不创建Loop、模型或后台任务。响应四字段session_id/mode/revision/editable，no-store；PUT必需mode和expected_revision并拒绝额外字段。回复期间可写，归档/固定内置会话写入403、缺失404、版本冲突409、字段422，存储失败不伪默认或成功。错误映射复用api_support.sessions的明确机器码表。

用量载荷统一为usage: TokenUsageRecord，不保留旧双标量。握手仍在身份通知await后重查当前Loop并捕获；轮次/恢复/重新生成/旋转同步发送完整快照，角色null保持。历史编辑、整轮删除、单条删除成功返回usage；重新生成截断通知携带失效后的快照，最终同步携最新revision。历史变更与必要用量保存不是跨文件事务，存储失败不能伪装空统计或成功。该协议未增加公开查询端点，部署须同步正式前端与预览。

- websocket/chat 在 receive 前 bind_round_done_callback，重连可直接收到 Loop 接续结束同步。握手先发当前主身份，await 后重新查询注册 Loop，再同步捕获并序列化名单、活动、History数与用量。`agents` 为当前主会话只读运行时已加载 Agent 投影（主 Agent + 全部有效角色档案），不是会话持久字段；当前 Loop 缺失不捏造名单，历史材料可沿首次捕获值。身份通知省略 agents 不清除已确认名单。
- websocket/chat 在初始Agentspace事件发送结束后复核连接准入，经Gateway一次创建并登记转发任务；启动拒绝先撤销订阅，应用停止时以1001收尾，其他启动异常传播。确认断连只结束转发。慢消费者超时或未知转发故障的后台关闭尝试按连接最多安排一次，走共享可选关闭边界，未知关闭故障仍上报。端点 finally 回收订阅，只有当前登记仍指向本次连接时才解除该会话的连接登记和交互。
- characters/avatars 必需 session_id；只读已加载 Loop，归档可读，不隐式恢复。同步捕获已应用身份，再将 Sandbox、身份和真实 ID 传线程，响应 no-store，包含会话归属。
- sessions 列表使用 SessionListResponse/SessionView，每项必含 continuations 与 `fixed_builtin`/`loaded_toolsets_locked`/`loaded_toolsets`；关系来自 parents，包含固定内置会话（侧栏普通列表由前端过滤），延续按创建时间/ID排序。不输出旧单值 continuation、loop_type 或持久 agents。
- sessions/subagents 直接返回编排器同步捕获的 `SubAgentSnapshotResponse`，保留同次 History 投影的 `publication_sequence`；空集合也附水位，不重新构造或补猜序号。
- sessions/status 的可选布尔查询参数 include_visual_resources 默认为true。false跳过视觉资源线程读取，visual_resources返回null。存在、占用、活动和删除中的判断沿原服务。
- history/skeleton 返回完整骨架或按start_index截取的后缀，并携带同次投影的live_history_links。无明确关联时返回空数组，关联不写盘。一旦WS接受且sid已知，前端即可发起读取。history/page按请求索引区间返回正文及相关跨页工具卡。
- history/resume 是用户手动恢复入口，不用于模式自动接续；不追加 user 或更新 Profile。
- dynamic 使用框架已解码三元路径。content/message 至少有非空白文字或合法媒体，空 content 回退 message；都空时在 lookup/前缀/入队前422。最终准入复检到 push 无 await；202只证明队列接收，失效目标409，缺失404。
- session_goals 全部 async，在主循环访问 ISessionManager.goals，不把可变缓存传线程。取消先提交目标终态再中断已捕获轮次，不能影响后来目标。
- uploads 保留硬链接→copy2、逐文件结果、选择器取消空结果和提交前准入复检。宿主来源物理路径不等同 Sandbox逻辑路径。
- files 的 visual_probe=entry/1 HEAD 仅对已识别、完成路径核对的可选视觉入口将文件缺失返回204，回显X-Session-Visual-Probe且不带版本/正文；可用时仍为200并带模式与版本。普通文件访问（含GET探测）缺失仍404，403/409/503与未知故障保持原错误边界，禁止将所有404统一改为成功。前端以204表示missing，协议须成组部署。

## 文件访问与维护

Gateway 声明 IFileSystem 依赖，组件通过 parent_system 查询；Store、发现器和运行期 helper 保持业务签名，在实际 I/O 内查询，不传递或缓存 FS。files 先经 Sandbox 授权再执行自有检查/遍历，ZIP 保留链接与 reparse 过滤、逐文件授权、累计预算；库内部 FileResponse/StaticFiles/zipfile 访问由库负责。导出字体 strict_reparse=True，在线字体沿在线规则。

新增端点先核对所属业务服务与本目录，登记必要术语/类型/常量；新增常规包提供 __init__.py。保持真实签名、局部状态与既有资源所有权，同步协议消费者和文档。内置发现仅启动时发生；完整部署并重启才生效。合并复制会保留已移动/删除旧端点，须由用户保护进化内容后定向处理。开发助手AI不操作运行时副本，不运行测试、校验、构建或应用。
