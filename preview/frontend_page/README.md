# Evolve Agent 独立前端预览

## 统一 Agent Loop 协议与路由预览（2026-12-21）

预览的模拟会话记录已移除 `loop_type` 与持久化 `agents` 名单：`SessionInfo` 投影新增 `fixed_builtin`、`loaded_toolsets_locked`、`loaded_toolsets`，所有主会话种子（含空会话、归档、随意聊聊、目标页种子与新建/合并会话）使用同一套执行语义。主会话向界面展示的 `agents` 仅由 WS 状态投影（`history_sync.agents`）作为只读运行时名单返回，值为 `main-agent` 加全部有效角色档案（`Research`、`Design`、`Editor`）；它不写入会话记录。子会话保持各自单一 Agent。

路由标签 `@visible(...)` / `@response(...)` 在预览内存中旁路解析并保留正文原文。用户消息无标签时默认全体可见、仅主 Agent 响应；Agent 回复无标签时默认全体可见、无响应者；支持 `all`/`all-agents` 与 `none`/`null`，`@response(all)` 展开为全体已加载 Agent，`@response(none)` 清空响应队列；未知角色被忽略，不改投主 Agent。模拟器按“发起者 pending 集合清空后将发起者回调一次”的规则维护串行级联，默认演示场景为 `/?scene=multi`：在输入框发送 `@response(Design) 请评审发布方案`，可观察 Design 首轮回复（正文保留 `@visible(all-agents)` 与 `@response(Research)`）、Research 回复（保留 `@response(none)`）以及 Design 被自动回调一次后的汇总；消息行与实时消息携带可见/响应元数据。输入框的 `@` 标签菜单和只读名单展示复用正式前端共享组件，本工程不改写 `origin_agent/frontend/`。

随意聊聊种子以 `fixed_builtin: true`、`loaded_toolsets_locked: true` 与加载白名单工具集表达锁定；不可删除、终结、重生成摘要及修改超限处理方式均由 `fixed_builtin` 字段判断，不由会话 ID 推断；固定会话不在普通会话列表中，超限处理读取为原地压缩、不可编辑、修订号 0。其他会话 `fixed_builtin: false`，默认 `loaded_toolsets_locked: false`。预览辅助面板的场景选择使用项目样式菜单与键盘导航（Arrow/Home/End/Escape），临时会话导航提示使用项目样式通知区域，不再使用原生下拉弹层或系统弹窗。

以上均为固定内存模拟，不接真实模型、磁盘或网络。协议与正式前后端须成组更新；预览已与正式前端共享组件按同一协议同步（`fixed_builtin`、`loaded_toolsets_locked`、`loaded_toolsets`、只读运行时 Agent 名单与 `@` 路由标签两级菜单）。输入框不再保存受众/响应角色选择：未使用路由标签时默认全体可见、仅主 Agent 响应。开发助手AI未运行安装、构建、类型检查、测试、截图或应用；人工验收清单见 [COVERAGE.md](COVERAGE.md)。

## 子会话聊天展示

在 `/?scene=showcase&tab=subagents` 选择 Research，可展开用户消息的固定和动态上下文扩展。使用底部子会话输入栏发送，预览返回该目标的投递回执，展示模型等待气泡，再显示预写回复并回到空闲。Design 保持已完成、不可直投。数据和媒体只在页面内存中往返；子会话不写主 History、不选主会话 Profile，也不启动真实模型。

## 活动会话的历史分页

预览复用正式前端的骨架读取、历史分页和实时行合并。模拟骨架为本次返回的脚本回复和工具卡提供live_history_links，种子消息没有实时关联。正常回复与保存的中断片段沿同一规则投影。工具结果落在另一页时，该页仍返回锚定原请求的卡片，覆盖范围按本页索引计算。所有数据都在当前页面内存中。

在完整聊天场景发送一条回复，可启用“强制调用工具”观察模拟工具卡。在回复仍在输出时切走再切回，检查旧正文是否随内容页返回显示，以及流结束后同一条回复是否只显示一次。真实长工具链、占用预检耗时与服务器重启后的History读取需要在正式应用验收。

## 会话超限处理方式

正式命令菜单复用useSessionContextLimit，预览以每个PreviewSession的contextLimitMode/contextLimitRevision模拟GET/PUT `/api/sessions/{id}/context-limit`。普通种子默认旋转，multi种子展示原地压缩，随意聊聊以 `fixed_builtin: true` 固定原地压缩且不可修改，归档只读；固定保护由显式字段驱动。新建/继续/合并显式重置rotate/0，不复制来源或模板的已改设置。同一页面内修改保留，刷新预览恢复种子；不将此演示当作正式持久化。

模拟端点同步必需字段、枚举/安全整数、额外字段拒绝、revision比较与no-store；同值写也递增，旧revision返回409。只改变页面内存，不执行实际摘要、工具或旋转，不访问真实会话/工作空间。命令菜单未知写入、切会话与键盘/窄屏交互仍须用户验收，见COVERAGE；实际压缩失败中断与多Agent历史/计时需要在正式应用另行验收。

## 模型配置JSON选项

模拟客户端目录提供 responses_client。预览中的 POST/PUT 将模型配置保存在内存中。人格字段复用正式选择列表，虚拟工作空间提供 SOUL.md（默认）和 SOUL_Review.md；`GET /api/llm/soul-files` 每次从虚拟文件树筛选，刷新可反映虚拟新建、改名和删除，保存时复核实际选择。

模型种子和模拟POST/PUT必含default_headers字符串字典及client_kwargs JSON对象。模型配置Tab复用正式两个JSON文本框、空白视为空对象的解析和内容比较；非法结构按PreviewValidationError标准422定位到字段，不回显输入。保存、复制、刷新仅在页面内存中往返，不初始化SDK、不校验SDK关键字或重名、不请求端点。只读详情仅显示设置状态，编辑JSON可见原值；不要在预览填写真实密钥。新字段协议与正式前端必须配套，具体待验收场景见COVERAGE。

## 媒体发送策略

预览复用正式媒体输入 Tab：种子和新媒体默认自动，可在详情选择不转发或固定转发。模拟端点在内存做策略比较及全会话三态聚合；编辑仅在同位置、同类型且原载荷相同时保留媒体 ID 和策略。预览不调模型，也不模拟请求字节计量。

## 按Agent的上下文用量

预览PreviewSession持有与正式协议同构的usage快照（version/revision/token_usage/agents），握手与轮次同步复用它。multi场景展示main-agent与Design的不同占用/模型上限，Research为null；普通/随意聊聊/归档各有独立测量，空会话没有伪造请求数据。回复仅更新实际模拟响应者，历史编辑/删除/重生成使各角色测量为空并递增revision，累计保留；新会话独立初始记录。顶部使用28px原布局、主Agent长条/百分比；多Agent tooltip保留标题/主百分比/已用/剩余/会话累计，仅在进度区域逐行列出名称/进度条，不展示模型信息，没有记录的角色不显示，有记录的行按占用比例从大到小排序，最多五行后内部纵向滚动。未知与已测零分开，待用Profile不改变已测比例。

以上都是固定内存演示；不读取真实会话、工作空间或模型。协议与正式前后端成组更新，预览不兼容旧双标量用量。320/390px、多角色tooltip内部纵向滚动、悬停/键盘/触摸/隐藏清理及迟到revision场景须由用户自行验收；源码同步不表示已构建或运行通过。

## 头像会话归属适配（2026-11-09）

虚拟/api/characters/avatars要求session_id，通过唯一PreviewStore查现有虚拟会话，并按其已提交Profile提供身份、SOUL同级meta来源及头像条目。模拟SYSTEM身份通知与正式DTO一致，供当前会话generation/owner/revision守卫消费；不访问真实SOUL、运行文件、后端或模型。默认演示角色仍为main-agent，不模拟读取用户人格文件。

正式前端及预览源码须配套构建；开发助手AI未运行安装、校验、测试、构建或应用，用户自行验收，见任务2026-11-08_5。

## Agentspace图片预览适配（2026-11-08）

文件编辑器直接复用正式多媒体组件。第6个明确替换点`services/agentspaceMediaApi.ts`由`src/adapters/agentspaceMediaApi.ts`提供：只从现有模拟agentspaceApi读取当前虚拟SVG正文，创建本次组件独立持有的Blob URL，并在取消、切换、刷新或关闭时释放。重命名、修改、删除和恢复继续沿唯一虚拟Store，不请求真实`/files/ws/`，不读取宿主文件。

在`/agentspace/`打开`assets/cover.svg`可查看图片和灯箱。修改演示内容时，先改名为`cover.txt`，跨类别关闭后从新路径作为文本打开、修改SVG正文并保存，再改回`cover.svg`重新打开，确认显示新内容；媒体面板本身只读。随后分别验证目录/同类改名、删除、恢复和快速切换的Blob释放。

本工程只承诺上述虚拟SVG演示，不新增音视频种子或二进制虚拟存储；其他演示媒体明确提示不支持，不伪装播放成功、不转发真实后端。音视频解码/进度和文件流需在正式应用由用户验收。开发助手AI未运行安装、检查、测试、构建或应用；用户自行构建本预览工程，验收状态仍为待执行。

## 目标页修订与展示地址（2026-11-05）

目标Tab复用正式五读取通道和独立中性视觉组件，不加载Lieflat Charts模板、token、字体或图表库。预览以自有PreviewGoalsData唯一根维护TODO/目标/日志；七路查询显式投影正式DTO，summary先于动态目标路径，分页/冻结快照/双向日志游标及重复取消按正式契约处理。目标页首次必要数据ready才完成预览准备；这些均为源码约定，未实际构建、运行或截图验收。

以下地址使用既有scene=showcase和明确的种子白名单，不接受未知Tab/会话：

| 内容 | 地址 |
|---|---|
| 当前运行目标 | `/?scene=showcase&tab=goals` |
| 真正空会话 | `/?scene=empty&tab=goals` |
| 独立TODO和全会话日志 | `/?scene=showcase&session=preview-goals-todos&tab=goals` |
| 120项TODO、61个历史目标、306条日志 | `/?scene=showcase&session=preview-goals-long&tab=goals` |
| 归档报告与冻结待办 | `/?scene=archived&tab=goals` |
| 可跳转延续来源快照 | `/?scene=showcase&session=preview-goals-source&tab=goals` |
| 延续已删除的来源快照 | `/?scene=showcase&session=preview-goals-deleted&tab=goals` |

所有条目均为有限固定展示数据，页面刷新恢复；不调用真实模型、不启动自动继续、不读写宿主文件。全量图形从模拟服务端摘要取得，取消不当作完成，取消空中断回执不表示真实进程已全部停止。用户自行在本预览目录安装/构建/运行；开发助手AI未执行。人工验收含任务V57—V76及COVERAGE，不能据预览成功推断生产持久化/故障恢复通过。

## 会话关系列表协议（2026-11-05）

预览内部PreviewSessionInfo为正式SessionInfo去掉continuations的类型，不保存反向列表；种子只保留parents来源关系，旧continuation删除。PreviewStore.listSessions在可见会话中按全部parents派生延续、去重并按创建时间/ID升序，深拷贝响应且必含continuations，供原正式导航栏展示全部分支。新建/多源合并只存父ID，删除目标后下一响应自然更新，未改其他模拟端点或回执。

预览与正式前端的新协议配套，不对旧字段降级或自动补空；全部材料仍只在页面内存中，不读写真实会话文件或调用后端。用户自行构建/刷新，开发助手AI未运行安装、类型检查、测试、构建或应用。关系展示人工验收见COVERAGE及任务2026-11-04_2；既有媒体ID限制不在本次修复范围。

## Read 媒体配置协议同步（2026-11-03）

预览模型种子新增 `force_read_media_as_user: false`，模型配置 Tab 直接复用正式 checkbox 与只读状态。预览 POST/PUT 通过既有 `flag` 校验必需 bool，缺失、null、字符串和数字沿原标准422错误返回；复制、保存与刷新只改变当前页面内存，不调用真实模型、后端或宿主文件。

该开关在正式应用约束新 Read 的媒体交付；预览没有真实 Read 或能力探测，不能用界面成功保存证明媒体路由通过。此次仅源码适配与只读审阅，未安装、启动、构建、类型检查、运行测试或应用；其他既知预览问题保持原范围。

本目录用于产品展示和官网截图。它直接复用 `../../origin_agent/frontend/src/main.tsx` 及其真实组件、样式、图标、中文文案、消息渲染器和 Monaco 编辑器，**不是另画的相似页面**。

HTTP、聊天 WebSocket 与服务端事件订阅均由浏览器内固定演示逻辑处理。无需 Python、Gateway、模型服务、真实 API Key 或运行时工作空间。所有演示业务数据只在内存中存在，刷新恢复初始数据。

## 用户自行启动

开发助手AI没有执行安装、类型检查、构建、启动或运行验收。以下命令需用户自行运行，并且只在本目录运行：

1. 进入 `D:\evolve-agent\preview\frontend_page`。
2. 执行 `pnpm.cmd install`（也可用 `npm.cmd install`）。
3. 执行 `pnpm.cmd dev`（或 `npm.cmd run dev`）。
4. 浏览器打开 `http://127.0.0.1:4178/`。

默认仅监听本机。端口固定且启用 strictPort；端口被占用会报错，不自动换端口，更不会终止其他程序。开发环境关闭 HMR，修改源码后手动刷新。

**请勿在 `origin_agent/frontend/` 安装依赖或构建。** 预览的依赖与输出仅保存在本目录的 `node_modules/`、`dist/`。

## 常用截图地址

| 展示内容 | 地址（附在站点域名之后） |
|---|---|
| 完整聊天 | `/?scene=showcase` |
| 空会话 | `/?scene=empty` |
| 多Agent路由协作 | `/?scene=multi` |
| 审批输入栏 | `/?scene=approval` |
| 多题提问 | `/?scene=question` |
| 归档会话 | `/?scene=archived` |
| 会话视觉定制 | `/?scene=visual` |
| 初始引导 | `/?scene=onboarding` |
| 目标与待办 | `/?scene=showcase&tab=goals` |
| 资源/任务 | `/?scene=showcase&tab=resources` |
| 文件修改 | `/?scene=showcase&tab=changes` |
| 媒体输入 | `/?scene=showcase&tab=media` |
| 会话变量 | `/?scene=showcase&tab=variables` |
| 子会话 | `/?scene=showcase&tab=subagents` |
| 角色档案 | `/?scene=showcase&tab=characters` |
| 会话网页 | `/?scene=showcase&tab=site` |
| 模型配置（三个分页） | `/?scene=showcase&tab=llm` |
| MCP 配置 | `/?scene=showcase&tab=mcp` |
| 动态沙盒空间 | `/?scene=showcase&tab=sandbox` |
| 独立文件编辑器 | `/agentspace/` |
| 显示截图辅助面板 | `/?scene=showcase&controls=1` |

空会话没有媒体、变量、子会话或网页时，相应 Tab 按正式能力规则禁用。请求进入禁用 Tab 会明确报错，不伪造内容或绕过正式组件。

`session` 可指定预设演示 ID，例如 `/?scene=showcase&session=preview-main` 或随意聊聊 `/?scene=showcase&session=____buildin_colloquy__`。新建/合并产生的临时会话只存在于当前标签页，不能在新标签页恢复；会显示说明。预设会话的新标签页会继承场景，但不会同步另一个标签页的临时编辑。

## 截图方法

默认页面不显示预览面板、常驻横幅或水印，保持正式 UI。故障发生时例外显示独立错误区域，避免误把断开的界面当作完成品。

建议固定 Chrome/Edge 版本、操作系统字体、100%浏览器缩放和设备像素比。桌面可采用 1920×1080 或1440×900，移动端可采用390×844，另检查320px窄屏。

添加 `controls=1` 后可以切换场景、重置、定格动画与媒体，再隐藏面板取图。定格只暂停 CSS/Web Animations、以当前位图覆盖 Canvas、暂停媒体和辅助事件投递；**不是整个 DOM 的截图或时钟冻结**。不保证跨刷新拿到相同 Canvas 动画帧。流式回复或初始引导尚在进行时，先等待其结束；审批/提问稳定等待态可拍摄。

浏览器开发者控制台也可等待 `window.__EVOLVE_PREVIEW__.ready`，通过其 `state` 确认就绪，并调用 `reset()`、`freeze()`、`resume()`。这些接口只控制演示，不访问真实数据。

每次加载仅重置预览自己的存储命名空间 `evolve_preview_v1:`；不会清空浏览器存储或改写正式应用的 `evolve_*` 偏好。

## 固定交互边界

- 任意输入可回显，回答和工具步骤使用预写脚本；不存在模型推理。
- 模型配置和用途引用可修改，仅影响当前页面，不连接输入的端点。预设端点使用 `.invalid`。请勿输入真实密钥。
- MCP 配置Tab 默认显示模拟服务器列表，点击「编辑」后通过虚拟工作空间的版本化接口读写示例。离开 MCP 配置Tab 后，悬停或聚焦其右侧按钮可查看已读取或确认保存的配置计数；首次打开前显示尚未读取，悬停本身不触发读取。刷新页面恢复示例；不会运行命令、连接服务器或读取真实配置。
- 手动/脱手/YOLO 切换、工具审批和多题提问只改变演示状态，不代表真实授权。
- 文件树和编辑内容是虚拟工作空间，保存、版本冲突、重命名、垃圾桶和锁都是本地演示，不读写宿主目录。
- Shell 与 Cron 操作只改变演示条目，不启动、停止或执行真实进程/任务。
- 录音按钮使用本地生成的固定音频，不请求麦克风或摄像头。用户主动选择、拖入或粘贴的文件只在浏览器内处理，不上传。
- 会话网页和 Agent 舞台层使用本地静态内容。默认场景不开启聊天区自定义样式；`visual` 场景单独展示视觉定制。
- 网页下载为本地展示网页 ZIP；会话导出为**明确标记的演示内容包**，不是正式完整离线导出，也不是真实会话备份。
- 性能遥测沿用正式本地组件，不把预设数据冒充性能测评结果。

## 独立构建和部署

用户自行执行 `pnpm.cmd build`（或 `npm.cmd run build`）。该命令检查本工程及其引用的正式模块，再执行本工程 Vite 构建，不调用 `run.py` 或正式前端的第二次离线阅读器构建。

用户自行执行 `pnpm.cmd preview` 可在 `http://127.0.0.1:4179/` 查看生产构建。

开发时需要同一宿主仓库中的 origin前端源码；**构建后的 `dist/` 可独立托管**，无需源码、Python或模型服务。不支持 `file://` 双击入口。使用域名根路径托管，静态服务器需把 `/agentspace/*` 回退到 `index.html`，并正确提供脚本、Worker、字体与资源 MIME。

`index.html` 在脚本之前带基础 Content-Security-Policy；开发/预览服务器同时提供同值响应 Header。独立静态主机可设置以下 Header，与页面策略保持一致：

`default-src 'self'; script-src 'self' 'unsafe-inline' blob:; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; media-src 'self' data: blob:; worker-src 'self' blob:; frame-src 'self' blob: data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'none'`

内联脚本/样式与 Blob 的允许项是可信正式组件的兼容需要；此方案不承诺安全执行任意恶意脚本。策略限制外部请求，业务路由仍由模拟层拒绝回源。iframe和Worker是独立执行域，不能假定继承顶层JavaScript模拟。

## 维护与验收

源码复用意味着 origin组件更新会影响预览。适配映射仅登记六个明确模块，缺失协议或资源会显示错误，不回退到真实后端。版本升级后按 [COVERAGE.md](COVERAGE.md) 重新人工验收。

目前仅完成源码编写与定向只读复核。视觉像素一致性、依赖解析、生产构建、CSP/Worker、音频与各场景的实际运行结果均须用户验收，不能用相同组件或相同CSS替代运行结论。

- 会话 TODO 与目标页使用内存模拟的七路查询/取消协议，只展示演示记录；不调用真实目标服务、模型或无限自动继续。取消按钮只改变当前预览目标、日志和活动快照，不能证明正式审批或中断流程通过。

## HTTP协议同步（2026-10-31）

正式前端已统一HTTP错误解码，预览同步采用非2xx的detail业务对象（code/message及完整附加字段）与标准422字段列表，不再双写顶层error或将业务detail退为字符串。模拟输入校验与状态拒绝分别使用PreviewValidationError/PreviewHttpError；未知模拟故障继续reportPreviewFault并500，不伪造业务成功。正常取消、空资源、部分成功和Shell pending保持。

文件锁423携locks，版本冲突409保留current_version（含null）及path；交互过期404，不声称未消费请求已经resolved。模拟回执需与正式前端成功DTO匹配。WS仍输出原错误帧，SSE仍原事件，不能套HTTP外壳；不增加真实后端、设备或宿主文件操作。正式导出REST仍被演示导出hook替代，预览不能证明正式source/proof验证链已通过。

已知既有范围外限制：预览媒体种子使用session-id-cover、新增媒体使用preview-media-N，而正式媒体解码要求32位十六进制ID。该身份不匹配在本轮没有改种子/身份生成方法，可能使预览媒体场景报协议错误，不能宣称所有预览场景可用。正式后端媒体身份链路与此不同，应在正式应用人工验收。本轮未安装、启动、构建或运行校验，源码同步不等于预览构建通过。
