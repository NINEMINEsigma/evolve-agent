# 预览覆盖与人工验收

状态：源码已编写；以下运行验收全部**待用户执行**。开发助手AI未运行安装、启动、类型检查、构建、测试或截图命令。

## 统一 Agent Loop 协议与路由人工验收（2026-12-21，待用户执行）

- 会话记录字段：`/api/sessions` 与新建/合并会话记录不含 `loop_type` 与持久化 `agents`；包含 `fixed_builtin`、`loaded_toolsets_locked`、`loaded_toolsets`。所有主会话（showcase、empty、multi、approval、question、archived、随意聊聊及各目标页种子）记录同一语义；随意聊聊 `fixed_builtin=true`、`loaded_toolsets_locked=true` 且 `loaded_toolsets` 为白名单，其他种子为 `false` 与默认工具集；随意聊聊不出现在普通会话列表。
- 只读运行时名单：WS `history_sync.agents` 对每个主会话返回 `main-agent`、`Research`、`Design`、`Editor`；新建/合并会话同样返回该名单；该字段不作为会话记录持久化字段；子会话仅展示自身单一 Agent。
- 路由标签：在 `multi` 场景输入 `@response(Design) 请评审发布方案`（或按 `@` 选择 `@response(...)` 后在展开的 Agent 列表中多选 Design 并插入），依次观察 Design 首轮回复、Research 回复与 Design 自动回调一次；Design 回复正文保留 `@visible(all-agents)` 与 `@response(Research)`，Research 正文保留 `@response(none)`；消息行标出可见与响应角色，History 重载后仍可见且只出现一次。
- 默认与边界：发送无标签消息时默认全体可见、仅 `main-agent` 回复；`@response(all)` 触发全体已加载 Agent 按序响应，`@response(none)` 不产生回复；`@visible(all)` / `@visible(all-agents)` / `@visible(Research)` 保留正文标签并更新可见角色；未知角色被忽略且不回退主 Agent；级联步数有界，不无限循环。
- 字段驱动的保护：随意聊聊 `DELETE /api/sessions/{id}`、`terminate`、`regenerate-summary` 以及 `PUT /api/sessions/{id}/context-limit` 返回 403 `colloquy_operation_forbidden`；`GET context-limit` 固定返回 `compress`、修订号 0、`editable=false`；归档会话写入返回 403 `session_archived`；其他非固定会话可按修订号正常读写。窗口内写入相同 revision 后旧 revision 返回 409。
- 共享组件集成：正式前端与预览共享组件已按同一协议同步，按本清单复核 `@` 路由标签两级菜单、`/` 技能与文件引用、只读运行时名单、默认路由、固定会话只读状态与消息角色标签在 `/?scene=...` 各场景的可用性；预览不提供 `loop_type`，输入框无角色按钮，未使用路由标签时默认全体可见、仅主 Agent 响应。
- 预览辅助面板：`controls=1` 的场景选择为项目样式菜单，支持点击、方向键、Home/End、Escape 与焦点可见，无原生下拉弹层；临时会话导航提示为项目样式通知，无系统弹窗。320/390px 与桌面检查面板滚动、菜单溢出、焦点和关闭恢复。所有操作仅改变页面内存，不调用模型、不读写磁盘。

## 子会话聊天展示人工验收（待用户执行）

- 在 `/?scene=showcase&tab=subagents` 打开 Research，验证正文不含后缀、默认收起的详情可分别查看固定和动态扩展；Design 已完成且不能发送，不显示等待。
- 从 Research 输入栏发送文字和有序媒体；观察该目标的接收回执、同款三点气泡、随后单条完整回复和空闲状态。连续投递只串行回复，不把消息或活动写入主会话。切回聊天Tab复核主历史未变。
- 在等回复时切 Tab、重连或切换会话；状态以当前快照为准。用窄屏、键盘和减少动画偏好查看展开和占位行为。真实模型错误、工具审批、停止与回放竞态需要在正式应用验收。

## 会话超限处理方式人工验收（待用户执行）

- 普通/空会话命令菜单读取后显示旋转；multi种子显示原地压缩；随意聊聊由 `fixed_builtin` 固定原地压缩且禁用，归档会话只读。
- 菜单打开读取权威设置，模拟回复期间仍可切换，成功回执后再更新显示；快速连点只产生一次PUT。
- 同一页面切换会话再返回保留选择，新建/继续/合并一律rotate/0；刷新预览重置为种子，不声称正式持久化通过。
- 同revision连续写仅第一次成功、后续409；非法枚举、缺字段、bool/小数revision、额外字段标准422；固定/归档写入403，缺失会话404。
- 通过浏览器延迟/故障场景观察GET/PUT超时、断连和坏响应：不乐观翻转、不自动重发；uncertain禁写且可显式重读，迟到结果不污染新sid。
- 切会话、重连、写入中关菜单/重开与StrictMode后无旧状态/finally串话；读取失败不伪默认，关闭通知后菜单仍可重读。
- 桌面及320/390px检查长文案折行、菜单滚动、原生switch键盘操作、禁用与重新读取按钮；菜单外NoticeBanner归属当前会话。
- 正式应用另行验收：多Agent摘要全体可见、压缩失败中断且不旋转、工具已压缩后的null测量不重复处理、计时重映射和累计用量保留。预览不执行模型，不能证明这些路径通过。

## 模型配置JSON选项人工验收（待用户执行）

- 模型配置Tab出现两个JSON文本框，Header仅字符串值，SDK额外参数允许嵌套JSON；空白保存为空对象。
- 新建默认空对象，复制保留原值且编辑不影响来源；保存和刷新往返完整对象，缺字段或非法类型标准422。
- 非法文本保留草稿并标记字段错误；只改缩进/对象键顺序不误报未保存或外部冲突，数组顺序、true与1变化能够区分。
- 保存/uncertain禁用文本框；保存结果确认复用内容比较，不因网络对象引用不同误判。
- 详情只显示设置状态，不显示Header、SDK参数值；编辑态可见JSON，禁止输入真实凭据。
- 320px/390px和桌面检查全宽文本框、键盘焦点、帮助/错误关联、纵向resize及无整页横向溢出。
- 全部操作仅内存，不调用SDK或真实后端；重名/未知SDK参数不会被预览提前拒绝，真实SDK初始化和v2.2持久化须在正式应用由用户另验收。

## 目标页修复与人工验收（2026-11-05，待用户执行）

- URL入口：goals位于预览Tab白名单，四个GOAL_PREVIEW_SESSION_IDS可作为session参数；未知Tab/会话仍拒绝，bootstrap继续核对实际种子存在。
- 七路协议：summary不被动态详情吞掉；detail不泄漏内部全量todo_ids/final_todos；会话TODO及运行关联TODO按revision，冻结快照immutable；历史目标limit后才派生末页cursor。
- 日志：after_sequence=0合法；before/after互斥、through依赖after；按目标/闭区间过滤之后判has_more，空匹配也推进到through，before末页cursor=null。
- 类型与所有权：正式前端只提供查询DTO，预览内部模型自定义；TODO/日志只有goalState一个根，Store共享关联顺序/冻结快照和摘要投影，重复取消不影响后来目标。
- 展示：120项/61目标/306日志检查跨三页清单及历史/日志末页；仅TODO场景也有全会话日志，归档报告和来源/已删除延续分别展示真实只读状态。
- 请求：同通道重复点击不重发/重复追加，409只一次核对重读，失败保留旧页且局部提示；切会话/目标/Tab和隐藏恢复后的迟到结果不污染当前页。
- 历史增量：已确认末页后同首屏刷新仍保持null；增加超过一页新目标时从新首屏边界重新遍历，保留旧缓存不跳过缺口。
- 可视化：仅服务端全量四状态，未知≠0/取消≠完成，分页不改变分母；独立原生实现，无模板复制/第三方图表/字体请求。
- 安全与可访问性：报告/日志Markdown不执行原始HTML；查看前后TODO、删除/取消原因/完整排序事实；320px/760px/桌面无整页溢出，键盘和减少动画可用。
- 准备：data-goals-load-state=ready才完成目标页准备，首次数据失败显式报错，后台刷新保留已确认内容，不以Tab按钮状态替代数据成功。
- 本列表只说明待人工核对的契约，未运行类型检查、Lint、构建、测试、预览或截图；生产Cron/主轮次中断/持久化恢复仍须用户另验，见任务V57—V76。

## 会话关系协议人工验收（2026-11-05，待用户执行）

- 归档种子的延续由showcase的parents派生，响应始终有continuations，无单值continuation。
- 同一归档来源多次创建延续、参与多源合并时，原导航栏两种列表入口都展示全部目标；按创建时间/ID升序，最近活动不改变顺序。
- 删除子会话后下次listSessions不再列该延续；删除父会话不修改其子记录的历史parents，只过滤失效导航。
- 内部PreviewSession.info无continuations，重复列表投影不改变种子/内部状态；随意聊聊仍不在普通列表。
- 使用当前正式前端校验新协议；不运行真实MCP、模型或索引写入。源码适配不代表生产持久化、hook或故障注入验收通过。

## 真实界面来源

正式 `src/main.tsx → App.tsx` 保持原样；Header、Sidebar、Layout、TabRail、TabStage、聊天虚拟列表、消息/工具/Markdown、输入栏、弹窗、初始引导和文件编辑器均引用 origin前端。适配仅发生在 storage、媒体API URL、Agentspace媒体来源、会话网页ZIP、录音hook和会话导出hook六个明确模块。

### Agentspace图片预览覆盖（2026-11-08）

| 内容 | 来源/操作 | 状态 |
| --- | --- | --- |
| 只读SVG与灯箱 | `/agentspace/`中的`assets/cover.svg`，模拟read取得当前正文并生成独立Blob URL | 待执行 |
| 修改后预览 | 改为cover.txt、文本编辑保存、改回cover.svg并重新打开；媒体面板不提供编辑 | 待执行 |
| 同类/目录改名、删除、恢复 | 原虚拟Store/SSE及正式标签状态机；来源不按旧固定路径缓存 | 待执行 |
| 取消/快速切换/重试/关闭 | 每次来源租约释放自身Blob URL，无真实/files/ws或外部请求 | 待执行 |
| 音视频解码/进度及正式文件流 | 本工程无音视频种子，未知演示媒体明确失败；必须在正式应用单独验收 | 正式应用待验收 |

第6个适配点为services/agentspaceMediaApi.ts；sourceBridge与tsconfig登记精确别名。无宿主文件读取、转码、设备请求、真实模型或新增后端。源码适配及只读审阅不表示构建/运行通过，详见任务2026-11-08_4的V28a/V29及正式V01—V34。

## 展示与操作矩阵

| 区域 | 场景/入口 | 操作与数据边界 | 运行验收 |
|---|---|---|---|
| 顶部栏/左侧导航栏/右侧Tab | showcase | 原UI、会话标题/模型/上下文/心跳、搜索/标签/新建/切会话 | 待执行 |
| 主聊天/轮次导航条 | showcase | 全历史骨架/内容页来自同一内存消息表；工具结果配对 | 待执行 |
| 输入栏/流式回复 | showcase或empty | 输入回显、固定回答；中断/重新生成/强制调用工具 | 待执行 |
| 多Agent路由协作 | multi | 全体可用 Agent、默认路由与 `@` 标签级联/回调、角色可见性、子会话反馈 | 待执行 |
| 手动/脱手/YOLO | 输入栏右侧 | 内存状态与权威模拟回执，无真实审批模型 | 待执行 |
| 审批/提问 | approval/question | 原输入栏变形、允许/拒绝/选择/分页/提交 | 待执行 |
| 空/归档会话 | empty/archived | 原空态和只读状态、归档可分支 | 待执行 |
| 目标与待办 | tab=goals | 原组件及七路内存协议、取消只变当前预览，不运行模型 | 待执行 |
| 资源 | tab=resources | 本地图片/下载，演示Shell停止、Cron触发/取消 | 待执行 |
| 文件修改 | tab=changes | 严格同revision摘要与目录树，固定记录 | 待执行 |
| 媒体输入 | tab=media | 独立图片实例与本地资源，发送开关只改内存 | 待执行 |
| 会话变量 | tab=variables | 固定数值/进度条/仪表/文本与原始JSON | 待执行 |
| 子会话/角色档案 | tab=subagents/characters | 固定角色和反馈，真实展开/切换 | 待执行 |
| 会话网页 | tab=site | 原首次激活加载/刷新/全屏/新标签页/本地ZIP | 待执行 |
| 模型配置 | tab=llm | 原三个分页/草稿/CRUD/用途/运行配置，全内存 | 待执行 |
| 动态沙盒空间 | tab=sandbox | 原CRUD，目录选择返回固定示例，不访问宿主 | 待执行 |
| 文件编辑器 | /agentspace/ | 原Monaco/目录树/文本保存/冲突/重命名/垃圾桶/固定锁 | 待执行 |
| 会话视觉 | visual | 本地静态stage/site/CSS，默认场景不改产品样式 | 待执行 |
| 初始引导 | onboarding/命令菜单 | 原十一项步骤，覆盖十二项Tab，预览专属存储 | 待执行 |
| 录音/上传 | 输入栏 | 固定音频无设备请求；主动文件输入不上传 | 待执行 |
| 会话导出 | 命令菜单 | 原弹窗与明确标记的演示ZIP，不冒充正式离线导出 | 待执行 |
| 截图辅助 | controls=1 | 默认隐藏、重置、场景选择、动画/媒体定格 | 待执行 |

## 请求覆盖

实现文件：`src/transport/sessionRoutes.ts`、`configRoutes.ts`、`fileRoutes.ts`、`contracts.ts`；模拟入口：`http.ts`、`websocket.ts`、`eventSource.ts`、`install.ts`。

| 接口组 | 正式调用方 | 返回/写入约束 |
|---|---|---|
| /sessions、/tags及会话元数据 | useSessionStore/useWebSocket | SessionInfo、固定标题/标签/摘要；内存归档/删除/合并 |
| /sessions/:id/status、llm-profile | useWebSocketConnection/useMainSessionActivityPolling/useSessionLlmSelection | SessionRuntimeStatus、SessionLlmProfileState |
| history/skeleton、page、resources | features/chat/historyApi | 原History*ResponseDto，同一History索引 |
| messages、regenerate、resume、interrupt、disgust | useWebSocket | 原变更回执、history_updated/regenerate_trim，有限脚本 |
| confirm、ask | useSessionStore | 固定待办幂等消费，不执行模型/工具 |
| tool-resources、subagents、shells、cron-tasks | useWebSocket、ResourcesTab | 原资源DTO、配对所属会话 |
| tab-capabilities、file-changes | useSessionTabCapabilities/useSessionFileChanges | 原严格解码器，不添加非约定字段 |
| history/media、variables | useSessionMedia/useSessionVariables | 原媒体/变量 DTO；媒体页模拟三态策略和全 History 聚合，媒体资源改为本地预览 URL，不模拟请求字节预算 |
| llm/profiles、llm/clients | useLlmProfiles | 原Profile目录与CRUD回执，密钥不写存储 |
| approval/metadata/toolchain-summary/modality profile | useLlmProfiles | 原用途状态、模拟广播，不连模型 |
| agent-loop/settings | features/agentLoopSettings/api | 原三字段AgentLoopSettingsState |
| characters、sandbox-spaces、skills | 对应正式hook/API | 原角色/沙盒DTO，技能固定 |
| agentspace CRUD/trash/locks/SSE | agentspaceApi/useAgentspace/RichInput | 原文件DTO与版本，虚拟内容不落盘 |
| file-picker、file_upload | useUploadManager | 固定选择回执或用户本地文件内存处理 |
| 会话视觉HEAD | useSessionVisualResource | 最终本地URL、版本Header，未部署404 |
| /ws/chat | useWebSocketConnection | 内存握手/消息/心跳/关闭，非原生网络连接 |
| /api/agentspace/events | 正式编辑器 SSE 客户端 | 内存EventTarget，关闭撤销订阅 |

未知接口、外部fetch、未知WebSocket/SSE与未登记导航均拒绝并显示预览故障，不以空响应伪装成功。会话export REST被适配hook替代，出现此类请求属于漏接错误。

## 用户人工验收步骤

1. origin目录与宿主根都没有node_modules时，仅本目录安装依赖，执行构建，确认TS与Vite分别解析正确、只有一份React/Zustand。
2. 未启动Python/Gateway/模型时打开所有截图地址，确认无业务HTTP/WS/SSE实际回源，无外网请求；本地静态模块/字体/Worker/图片加载正常。
3. 同浏览器、视口、字体、数据和展开状态下与正式前端对照截图，检查尺寸、留白、颜色、图标、工具卡片、浮层、换行与移动布局。
4. 检查会话切换/重置/新标签页/快速切Tab/StrictMode，防止重复消息、错误会话归属、过期响应或订阅残留。
5. 发送、中断、重新生成、审批、提问、模型、媒体、沙盒和文件操作逐项执行；刷新恢复种子，不影响真实存储/文件/服务。
6. 检查所有资源下载、站点ZIP、演示导出ZIP、录音按钮，不出现真实设备授权或后端访问；ZIP内容明确标记演示。
7. 默认页面无辅助面板/水印；隐藏controls后仍显示故障；动画定格不改变布局、心跳健康或声称冻结DOM。
8. 生产dist单独HTTPS托管，确认CSP实际生效，SafeHtml/KaTeX/Monaco Worker可用，/agentspace/刷新不404。

## 已声明的演示限制

- 固定回答和有限状态转换，不复刻全部后端规则。
- 临时会话不能跨标签页恢复；预设会话可以。
- 只有图片媒体种子，不预置伪造视频波形或远程音视频。
- Cron/子会话不设运行中的倒计时种子；动画定格不是DOM快照。
- 会话导出是演示包，不是正式完整离线阅读器。
- 默认无自定义聊天CSS；visual场景显示的样式是会话视觉扩展效果。
- 源码直接跟随origin变化；未经人工验收不能宣称像素一致或可发布。

## HTTP新错误协议验收增补（2026-10-31）

以下均待用户执行，开发助手AI未运行测试/校验/构建/预览应用：
- 非法JSON/必填字段/参数错误显示标准422列表；明确会话/配置/文件拒绝显示结构化detail，旧顶层error不参与成功或业务错误判断。
- 请求失败保留旧列表和草稿；锁423保留locks，版本409保留current_version=null/path；模拟未知故障仍明确500与独立故障诊断。
- Confirm/Ask提交中切会话、中断、重复点击，不发送相反的清理答案；不确定结果只允许同payload主动重试，旧代际不恢复待办/通知。
- Shell/Cron操作以合法回执更新原scope；触发Cron不伪增实际运行次数；无新增轮询、真实资源或网络回源。
- WS错误帧和SSE事件不套HTTP detail结构；HEAD仍无正文，视觉资源最终URL及版本头保持。

已知既有预览媒体ID限制：data/sessions.ts中的session-id-cover与store.syncMessageMedia生成的preview-media-N不满足正式32hex身份约束。本轮协议适配不修改其种子/身份生成，因此媒体Tab场景可能报协议错误，属于未修复的既有预览限制；须另行授权精确修复后才能将该场景标为通过，不应用修改正式解码器放宽规则来掩盖。正式应用的媒体验收及导出proof验收必须独立执行。
# 按Agent用量验收

用户自行验收，开发助手AI未运行安装、类型检查、lint、测试、构建或应用。以下覆盖仅为待验场景，不标记通过。

| 场景 | 预期 |
|---|---|
| empty / showcase / archived | 空测量、已测值与累计分别显示，切会话不闪现旧值 |
| multi | main-agent与Design使用各自占用和分母，Research为空；新响应只更新实际响应角色 |
| 待用模型切换 | 旧测量比例不受待用Profile影响，新响应才更新实际模型记录 |
| 编辑/单条或整轮删除/重生成 | 角色测量失效，累计保留，revision递增；截断通知带快照 |
| 同sid迟到或重复快照 | 低revision拒绝、同revision幂等；真切sid独立接收 |
| 320/390/1440px与长角色名 | 所有模式28px原Header长条，顶部无角色列；Multi浮层每行仅名称/条、五行限高内部纵向滚动，低视口不溢出 |
| context浮层交互 | 鼠标跨间隙进入后可内部滚动，ArrowDown进列表、Escape关闭还焦不重开，触摸点外关闭，隐藏后不拦截点击或保留Tab项 |
| 多Agent保留原卡片信息（UI10） | 标题/主百分比/主占用与上限/主剩余/会话累计始终保留；新增角色行仅名称/条，无记录角色不显示，有记录角色按占用比例从大到小排序，6/20角色时仅列表滚动、统计固定，坏列表不抹掉可用统计 |
| 会话/身份/审批模式/名单变化 | 旧宿主退役即关闭浮层并清timer/Observer；主条只取已应用主角色，不猜第一项 |
| null / 有效零 / 上限0 | 分别显示未知、0%、token数与未知比例，无NaN/Infinity |

