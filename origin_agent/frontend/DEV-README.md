# frontend/ — Web前端

React、Vite、TypeScript实现聊天、审批、主/子会话管理、资源视图和独立Agentspace编辑器。具体依赖版本以package.json为准。导航栏专指左侧Sidebar；顶部栏、右侧Tab栏、轮次导航条分别命名。

## 界面外观

所有项目绘制的可见控件按根目录 [界面样式规则](../../AGENTS.md#界面样式规则) 使用项目样式。保留 HTML 的交互语义不等于保留浏览器外观：下拉弹层、播放器、提示和错误折叠等也要检查。可复用的控件优先复用；旧界面仍有默认外观时，不能据此为新增界面开例外。

正式前端和离线阅读器共用 `form-controls.css` 的复选框、折叠标题和进度条样式，按控件启用，保留原元素的语义。`ConfirmationDialog` 使用项目窗口、遮罩和按钮样式，默认聚焦取消按钮；浏览器只提供模态焦点管理和 Escape 取消。项目内确认不调用系统弹窗，系统级离页提示仍使用 `beforeunload`。

## 模块与状态归属

| 模块 | 唯一职责/状态 |
|---|---|
| App.tsx、Layout.tsx | 页面组合、结构布局、覆盖层、Tab上下文 |
| hooks/useWebSocketConnection.ts | 连接/心跳/退避重连、连接代际、原始消息入口 |
| hooks/wsMessageDecoder.ts、features/chat/streamEventGuards.ts | 判别联合与正式载荷校验 |
| hooks/useWebSocket.ts | 连接与业务桥接，组合输入目标Controller，分流已验证事件 |
| features/chat/chatRuntimeStore.ts | 高频骨架/正文/live统一行、草稿、pending、活动、折叠/滚动/资源 |
| features/chat/chatRuntimeController.ts | REST页/骨架、请求去重/取消/代际、重载与正典交接 |
| hooks/useSessionStore.ts | 全局会话列表与标签的主动/周期同步、低频元数据、交互队列、审批权威状态、资源Scope |
| hooks/useSubagentManager.ts | 子快照/反馈、当前epoch逐ID运行确认 |
| features/inputTargets/ | 子会话直投资格与共享投递状态（投递通知、投递材料、子会话快照与直投阻断） |
| utils/sessionInfo.ts | 会话记录严格解码（fixed_builtin/loaded_toolsets_locked/loaded_toolsets）与固定内置会话 ID 定位 |
| hooks/useLlmProfiles.ts、useSessionLlmSelection.ts、useLlmProfileEditor.ts | 全局目录/引用、每会话待用名称、内存编辑草稿 |
| features/tabs/useTabSystem.ts | Tab状态、唯一site/能力/文件修改/目标数据Hook |
| features/tabs/TabDataContext.tsx | characters/sandbox/media/variables/mcp各一份Hook，供Tab和预览共享 |
| features/characterAvatars/ | 当前会话头像映射、身份owner/revision与同步 |
| features/sessionContextLimit/ | Layout唯一持有当前会话超限选择及GET/PUT请求、不确定状态，供命令菜单展示 |
| hooks/useAgentspace.ts | 独立编辑器文件树、文本/媒体标签、锁/冲突、SSE |
| services/ | HTTP错误/截止、API、页面内事件总线、Monaco环境 |
| constants/、各功能JSON资源 | 共享尺寸/时间/键名、正式中文文案 |

不为预览、隐藏Tab或相同业务再创建一份请求状态。ref与React值发布同一快照；异步成功、失败和finally均核对归属，Abort不能代替代际判断。中文界面文案放JSON等资源，代码除注释外使用英文。

## 布局、导航与引导

app-layout纵向为常驻28px Header与app-body，后者横向为Sidebar和main-content。桌面导航栏使用边缘抽屉，在右键菜单、搜索框聚焦或会话重命名期间钉住，不随鼠标离开热区自动收回。所有主会话顶部都保留原长进度条和右侧百分比，不显示角色名或增加第二行；主条按当前会话已应用主身份查找，不猜名单第一项/最近响应者；已加载角色多于一个时仅扩展tooltip内的多角色列表。主界面TabStage与右侧TabRail同层，锁定时整体替换SessionLockOverlay。审批入口在输入栏，命令菜单在Tab栏底部。侧栏普通会话列表与关系簇排除 fixed_builtin 会话，固定内置会话通过专用按钮进入，标题与保护状态读取会话 fixed_builtin 字段。

Tab注册表包含chat/goals/resources/changes/media/variables/subagents/characters/site/llm/mcp/sandbox。新增Tab同时更新注册、能力派生、唯一数据Owner、预览和引导分组，不复制计数常量。默认聊天，切会话render即屏蔽旧激活状态；禁用不切换，当前项变禁用则回聊天。TabStage以visibility保留外层挂载，Site iframe首次明确点击才创建，不因悬停或reloadKey预加载。

TabRail桌面44px、移动40px，上部图标可滚动、footer固定。悬停/聚焦仅对启用且非当前项显示只读预览；无请求、刷新、切Tab或额外轮询，资源倒计时仅显示期间本地tick。useAnchoredHoverPreview管理开启250ms/关闭120ms、Escape抑制、几何夹逼及成对清理；PopupLayer内tooltip无交互/焦点陷阱/aria-live。

角色档案按roleplay/task展示真实提示词/引用/错误，配置来自全局接口，运行状态仅当前会话。资源Tab含资源/Shell/Cron/动态端点，动态端点key为[agent_name,name]组合，显示后端已编码相对URL。Shell cleanup未完成保留行，HTTP200不等于释放；Cron触发回执不等于执行，不能伪增计数。

引导由Layout唯一useOnboardingTour管理，完成标记evolve_onboarding_completed不版本化。开屏退场、会话ready/可见且无活动/交互/覆盖层才自动尝试；一次启动消费本页资格。完成/跳过/关闭/Escape才写标记，中断不写。每步before统一切展示，2秒总预算等待目标真实可见且两帧稳定；准备期可跳过。导航栏/输入临时钉住不写偏好、不聚焦或改草稿。完整面板步骤居中，其他定向；切会话/断线/锁定/隐藏/外部模态中断，迟到租约失效。退出仅同会话恢复起始Tab/焦点，不激活Site或进行业务写入。

## 输入、目标与投递状态

聊天Tab的输入栏固定投递主会话；子会话Tab的底部输入栏只投递当前打开的子会话。旧会话目标选择不再读取或保存，不支持在输入栏混投。主会话的输入栏布局不受子会话存在或子投递等待影响。非空普通主会话统一沿用输入栏抽屉布局，输入框上不显示常驻 Agent 按钮或角色芯片行；消息工具栏只保留可见角色文字标签与操作按钮，不显示逐角色可见性圆点行。

SessionStore持 WS 握手/状态投影的只读运行时 Agent 名单，名单只用于可见性与路由菜单展示，不作为会话持久字段；主会话加载全体可用 Agent（含主 Agent），子会话只加载单个 Agent。输入框不提供常驻角色按钮，也不在浏览器存储保存受众/响应选择：未使用路由标签时消息默认全体已加载 Agent 可见、仅当前主 Agent 响应，发送时省略 visible_characters/response_characters 字段，由后端默认规则与标签旁路解析决定路由。

输入框 @ 提及菜单只提供路由标签两级智能填充：第一级选择 @visible(...) 或 @response(...)，第二级展开只读运行名单 Agent 列表（含全体/无人与各 Agent）供多选或单选；方向键移动、空格/点击勾选、Enter/Tab 或“插入标签”确认、Escape 关闭。选择第一级后输入框保留 @ 并可在第二级继续输入过滤 Agent。确认生成 @visible(...) 或 @response(...) 文本并以不可编辑的富文本 chip 插入正文，消息与历史保留标签原文，紧邻退格/删除整块移除 chip。@ 不再用于引用文件；/ 菜单同时提供技能与工作空间文件引用，保持原不可编辑 chip 与目录下钻语义。`MessageRoleTags` 在气泡底部只显示可见角色标签，无人可见与全部角色分开显示。

SubagentManager持逐ID可交互确认。新epoch清运行确认，旧running缓存仅供展示；实时事件确认自身ID，完整快照受epoch/requestSequence/wsRevision保护，过期最多补取一次，失败可手动重试。子会话发送只依赖所属主会话连接与该子会话当前可投递状态，不等主角色名单或模型配置，不创建主活动，也不改投。已结束、不可交互或已归档时只读。子会话复用富文本输入、媒体粘贴和正式投递回执；已打开的输入栏各自保留内存草稿和媒体，切换主会话清除。

严格user_message_delivery与独立mainConsumption合并在pendingMessages。回执和回显可乱序；主回显/工具消费证明主接受+消费，部分子失败可与主等待并存。30秒仅将未确认接收目标标未知，已接受长等待不算投递超时；断线丢消费回显显示消费未知，不按正文猜ID、不重发。失败/超时也发页面操作通知，输入栏收起仍可见；唯一可取消deadline timer不持正文。

同sid历史失效保留pending，真切会话/新聊天清除，不持久化。InputDeliveryNotices默认折叠，展开复用MessageBody/附件与既有灯箱。无等待的终态最多10条/12,582,912 UTF16单元（估算24MiB），超大单条释放content保留4096字符预览，旧终态按预算回收；真实待消费保护，此预算不代表全部浏览器内存。关闭提示不撤销输入。

输入栏与历史消息编辑器将待发送音视频保留为有序附件标记；预览按钮打开使用公共 `MediaPlayer` 的项目窗口。播放器不进入草稿 HTML 或发送正文，旧草稿在还原时转换原生播放栏；附件顺序、资源类型和提交格式不变。

输入栏非空普通桌面会话使用hidden/peek/open抽屉，底部/悬停/聚焦和活动交互钉住；空会话/触摸保持完整。任务进度不阻止收起，审批/Ask有热区提示。Ask按题保存选项+文本草稿，切页复用RichInput，末页整表提交或跳过；Confirm先原因后参数。`/` 目录选择继续下钻，文件才插引用；查询中Enter/Tab不误发，路径内 `/` 不重复触发引用菜单；路由标签 chip 与引用 chip 均可整块退格/删除移除。

一次强制工具由chatRuntimeStore.requireToolCall持有，不持久化。空闲主发送成功即消费，send=false/同步异常保留；重生成发出Promise后消费，后续失败不恢复。忙碌补充、仅子、resume/ask/confirm不消费。真切会话重置，同sid重载/重连保留；服务端可能因状态延迟按普通补充处理，前端不据此恢复开关。

`stream_done.discard` 在提交缓冲增量后立即移除对应临时 Agent 行，失败原因沿正式系统消息显示。

所有主会话（含固定内置会话）的流式 HTTP 请求失败由系统状态气泡显示。实时回显、历史页和离线阅读器将后端提交的状态作为纯文本展示；可用时包含上游说明及请求 ID，长文本在气泡内换行，不使用 HTML 或 Markdown 渲染。旧状态只显示当时保存的内容，不补读运行日志。

重新生成失败且 `history_status_written` 为 true 时，前端主动同步已提交的 History，从系统状态显示错误。其他失败继续使用操作提示。

## WebSocket、HTTP与活动

useSessionStore唯一持有带sid的usage快照，ref与state同步发布；useWebSocket是HISTORY_SYNC、SYSTEM、重生成截断和历史修改HTTP的唯一用量接收入口，统一严格守卫后按sid/revision准入。相同修订幂等，迟到快照拒绝；真切会话/旋转同步清空，同sid重连保留。坏统计不阻断合法History同步，不落聊天气泡；修改HTTP坏成功响应保留已知值并报告，不自动重放写请求。

ContextProgressBadge按只读运行名单与已应用主身份显示，旧改名/退出角色不展示；null或上限未知为破折号，测得0显示0%，比例只用最近真实请求记录的max_context_tokens。tooltip始终保留标题、主Agent百分比、已用/上限、剩余与会话累计，未知不退化为普通文字；已加载角色多于一个时只扩展进度区域为每行名称与条的列表，仅显示有最近请求记录的角色并按占用比例从大到小排序，默认五行限高并在内部纵向滚动。标题/统计区不收缩，列表在视口剩余预算内收缩；坏列表不丢弃已有统计。角色行不额外插模型名或明细，不意味着移除原卡片统计。features/usage将当前名单投影为仅含角色与两个计数的DOM载荷，正式模型中的model仍保留用于其他查询。

useGlobalTooltip仍拥有唯一DOM浮层：仅可见context变体接受鼠标，250ms关闭窗口支持跨越宿主间隙，进入浮层不重置滚动；焦点、ArrowDown进列表、Escape关闭/还焦抑制和触摸点外关闭沿同一effect处理。关闭立即删除可聚焦内容、活动宿主和timer并断开Observer；同sid改名/名单变化也通过完整宿主key退役旧卡片。MutationObserver仅在context或消息角色提示打开期间监听宿主断开，消息角色提示另监听当前宿主的 `data-tooltip` 属性，不建立轮询。消息角色提示支持聚焦、Escape与触摸，保留普通提示的80ms关闭窗口和鼠标穿透。其他tooltip保留原80ms/鼠标行为，全部新增监听器在卸载成对清理。

连接实例+代际先拒绝旧消息，再解码。stream_delta/done、history_updated、tool_calls_discarded、投递回执等正式协议严格守卫，非法载荷只输出固定脱敏诊断；其他非流事件沿其具体校验边界，不声称全部强校验。工具增量为顶层对象，不JSON.parse(content)；非空stream/session、有限数值及实际字段约束按后端模型，不能额外收紧允许空id/负index。

StreamFrameBuffer按帧提交已验证增量，done先flush；content缺失保留累计、空串明确空。切会话、断线、旋转、重连和已确认截断清理旧帧。history_sync.processing两种值均权威。普通断线按当前连接已确认sid退避重连，4004停止重连；旋转同时更新URL和恢复目标。占用预检、握手拒绝复核及活动轮询使用轻量status，跳过视觉资源读取。超时/409不当删除。审批模式只有专用权威回执更新，不写浏览器存储，Profile广播不重置模式。

主活动每1秒查询，连接/恢复可见立即查，断线/隐藏停止。乐观空行被activity_id收编，再由stream_id原子换键；一活动可有多流，工具等待不重复造空气泡，终态清语义空占位。请求scope和活动代际拒绝迟到结果。

梦境记忆自动审查沿同一主活动快照接收 `reviewing_memory`，不新增连接或轮询。当前会话确认该阶段时，顶部栏右上侧在模型徽章旁显示独立记忆图标；断线、切会话或审查结束后撤下，不创建等待气泡。记忆回顾沿正式系统状态消息路径展示，内存 History 提交后刷新可读取，随懒持久化周期或退出刷盘后重启可读取。

httpErrors统一business结构化detail、validation标准422、其他http；不兼容旧顶层error/字符串业务detail，不展示错误HTML。422显示loc/msg，不泄露input/ctx。JSON请求截止覆盖响应体/解析/DTO，检查同步解析前后耗时但不能中断JSON.parse。多数关键请求15秒，Abort/Timeout独立。只有request_accepted=false或明确专项拒绝能排除提交；未知503/超时/坏成功可能已写，保留草稿/旧快照并按专项规则核对，不自动重放。

Confirm/Ask按kind+request_id同步登记首次payload/scope，在途去重；不确定只能用户重试同payload。清理已提交项只detached，不再发相反deny/跳过或假装abort撤回；终态核对身份/代际。过期404结束待办不宣称本次回答接受。资源结果/通知绑定Scope，TagEditor明确成功才关闭，提及失败不缓存空列表。

## 聊天行、History与滚动

主会话消息列表在右侧预留原生纵向滚动条的位置。消息超过一屏时可拖动滑块浏览历史；轮次导航条位于滚动条右侧。

已有会话通过占用检查且WS接受后立即取完整骨架。新会话先取得服务端sid。骨架携带同次投影的live_history_links，依逻辑顺序与关联一次安装。尾页及可见页独立读取，同代成功页立即合并正文并登记实际返回的半开区间。按结果索引带回的跨页工具卡可以更新其锚点行，页外锚点不计页覆盖。Virtuoso仅挂载附近内容，离屏iframe/Mermaid/播放器可正常卸载重建。ChatLiveFooter展示等待、尾页与尾部同步错误及120px底部留白。

REST骨架、WS关联及带实际索引的user/system回显共同提供明确行身份。已有实时行保留renderId，骨架先收到关联时用已知live ID，普通历史沿row_id。关联冲突隔离并输出固定诊断，其余历史照常显示；旧服务缺关联仍可读。关联行在有效流式内容期间使用实时正文，结束后采用正式页正文，保留用户折叠选择。工具卡按tool_call_id聚合，正式结果优先，暂缺结果的历史页无法覆盖已知运行状态或终态。tool_calls_discarded只清执行前丢弃的实时卡片。成组部署正式前后端可获得REST与WS乱序下的稳定交接。

history_updated先flush/cancel旧帧，再切历史代际，保留草稿、pending、活动、显示偏好及指令后新流。同sid重连在接受连接时建立新代际，完整读取以恢复断线期间可能遗漏的结构更新；断线未提交片段不可恢复。history_sync合并权威状态、计数与尾部请求提示，完整assistant回显触发已保存尾部补读，前端不由该回显生成额外消息。每代一次完整骨架请求、同范围页请求去重，骨架发布即放行可见页和资源索引。骨架、内容页和尾部同步失败各自重试，已发布正文保持可见。

regenerate_trim是局部已确认截断：严格校验会话、safe integer、keep_count关系及suffix，收到确认才失效旧请求/帧并保留前缀，不能按钮点击即删。工具结果索引须可证明，否则失效重取。保留草稿/新活动，不回滚文件/变量/Shell/Cron。请求失败不恢复旧回复或清实际活动，只能清本请求仍provisional且语义空占位；缺目标user才补全初始化。

useChatScrollController统一initializing/following/detached/returning，按帧合并读取scroller物理底部，包括live和留白；用户滚动/高度操作取消旧追底，布局变化不解除离底。nestedScroll以当前scroller为边界逐层查询工具详情、收起内容、思考、扩展及嵌入小气泡/整组的方向消费能力，内层到边界后继续查外层，由浏览器原生滚动链交接，不人工改新气泡的scrollTop。有内部消费者的滚轮/滚动键不改变主聊天追底；原生表单、链接、音视频及组合键保持自身操作。嵌入组内touchstart无论是否溢出都只登记单指触点，非零实际位移后才判断消费者，轻触短气泡不解除追底；其他区域保留原起点准入。单指跟踪只归当前effect，结束/取消/多指/切代际清理。已满足主聊天底部阈值时继续向下滚动，直接保持或恢复following并清除旧用户意图窗口，不依赖位置变化产生scroll事件，输入栏保持底部展开状态；向上滚动仍解除追底。回底按钮常驻，近距平滑、远距先载尾页后定位，带会话/动作代际。快速滚动占位保持Virtuoso给定原height，不能替换为估计骨架高度。

`MessageRoleTags` 在气泡底部常显可见角色标签，长名单省略，悬停、聚焦或触摸查看完整名单；不显示指定响应标签。全体引用显示为全部角色，不用当前名单替换历史角色；无人可见单独显示。无指定响应角色时不从受众猜测响应者；History 的 `requires_response` 只标记用户消息，不作为实时「待响应」状态。聊天Tab通过 `SingleChatPrimaryContext` 传递已连接且名单/身份已确认、仅加载单一角色的主会话主角色名。用户消息有明确受众且当前主角色既非发送者、也不在受众中时显示不可见提示。比较的是当前已应用身份，不是历史回复者或待用模型。多角色主会话、独立子会话及身份未确认时不作此提示，不改变投递或重新生成。

普通长回复结束时仅视口有正面积交集者保留展开，用户收起优先，滚出不自动折叠；工具卡默认折叠，与普通长消息入口互斥。RoundNavRail使用过滤后user行、骨架摘要、同一视口参考线判当前轮与跳转，远距先载页；条杠坐标固定，文字以覆盖层展开。历史/live水平内边距保持同起点。

system角色用户消息显示偏好仅过滤Role=user且角色名system，主/子/嵌入共用；不改History/模型/索引，分页按原索引，不为隐藏跨度拉全页。握手欢迎仅无索引且非业务状态时隐藏。资源Tab依据完整History资源索引，不依赖已载正文。

## 工具内容、子会话与渲染

tool_result必含is_error:boolean，正文原生块保序，parseToolResult显式接收错误标志；embedded_messages只取独立字段，不从正文_queued_messages或尾JSON恢复。耗时来自call_meta，媒体与嵌入输入独立展示；RecallMod 正文在结构化工具结果中展示，不使用独立的 mod 消息块。JSON模式仅切请求/结果预览，不隐藏嵌入、附件、耗时，不额外取内部字段。工具本地日期文本不作为REST日期解析源：Shell/端点REST仍Unix秒，Cron仍带时区ISO，调用元信息数值仍number。

工具调用卡片标题在结果正文到达后常显字符数；含图片、音频或视频时显示「N 个多模态块 + M 字符」。计数基于前端收到的结果正文，在 JSON 美化前按 Unicode 码点统计文字，不计媒体载荷、调用参数或嵌入用户消息，不代表模型 token 或当前上下文占用。正文缺失不显示统计，空正文显示 0 字符。实时聊天、历史页、独立子会话与离线阅读器共用计数和展示规则，不改变传输或存储格式。

嵌入用户消息由EmbeddedToolMessages在工具详情之外唯一展示为小型气泡；ToolCallCard及普通孤立工具结果共用该组件，成功/失败均保留有效输入。每条气泡最大240px、含标题的整组最大640px，变量集中在variables.css；标题不收缩，整组列表和每条气泡分别滚动并可键盘聚焦，短内容不占满高度。每条完整content按原顺序交MessageBody，文字保持现有纯文本能力，图片/音频/视频随所属消息进入同一气泡，保留灯箱，音视频使用项目播放控件且不自动播放。单条音频宽320px且不超过气泡宽度。发送者/source/timestamp保留并可折行，system用户消息沿现有偏好筛选，全隐藏时不留空组。

嵌入气泡不形成新History行、messageIndex或user轮次，不带独立编辑/删除/重新生成操作。组件顶层useId与过滤前原索引派生内部key/媒体消息ID，避免同一renderId从live交接到历史时因message.id变化重建媒体；工具详情折叠及原始JSON切换也不卸载嵌入组。真实离屏卸载、切会话或整体历史失效仍按既有生命周期，不持久化内部滚动/播放状态。独立子会话反馈当前没有携带嵌入数组，组件复用不等于扩展该传输协议。

子会话的实时回显、REST 快照和恢复回放使用正式用户行索引及有序正文块。固定和动态上下文扩展经 `MessageBody` 的同一默认收起详情展示，不进入复制正文或轮次导航条摘要；mod 评估结果原位更新对应用户行。`Read` 作为后续用户消息交付的媒体也按正式追加实时回显，沿原 system 角色显示偏好。

子会话在已确认的模型等待期间复用 `ChatWaitingBubble`，工具执行、审批、空闲、已结束及连接未确认时不显示；这不是 History 行，既不计数也不进入轮次导航条。主会话 Footer 仍沿原条件显示相同组件。

同一连接先按 `publication_sequence` 隔离早于已安装快照或已接纳更新的帧；权威快照覆盖同一父会话缓存，不以正文前缀猜测身份。实时正式 user 按 History 索引合并，工具按 (role,tool_call_id) 合并，其他反馈顺序追加。断线后保留可读消息，等待视为未知，直到当前代际确认。仅过滤精确role=status且content字符串started的旧启动通知，不trim/折大小写或影响其他正文；先清反馈再建索引。启动状态为running+空反馈，不造气泡；状态仅running/completed/terminated，无排队上限。

MarkdownRenderer复用Markdown、GFM、代码、Mermaid、HTML与KaTeX；公式规范化不改行内/围栏代码，未闭合公式保留文字，未知命令降级，长块公式局部横滚。HTML走既有SafeHtml隔离边界；目标报告等安全Markdown不启用raw HTML。

聊天正文块、工具结果和嵌入消息的结构化音视频使用公共 `MediaPlayer`。`MediaPlaybackControls` 同时供媒体输入详情和 Agentspace 文件预览使用，提供播放/暂停、进度、静音、音量及支持时的视频全屏；音视频元素保留解码、事件和资源解析，不启用浏览器控制栏或自动播放。独立前端预览和离线阅读器复用相同组件；离线资源仍经过原解析器，不回源。此路径和下节直接渲染的 Markdown 媒体分开。

### Agent 正文播放器

直接渲染的 Markdown 音视频使用公共项目控件：在线仅替换声明了 `controls` 的媒体，无 `controls` 的媒体保持原有播放入口；离线保留播放能力、不启用自动播放。只有普通 Agent 正文播放器应用 `agent-media.css`，标记由渲染器写入，附件、工具与审批内容及独立隔离的 HTML 不使用该皮肤。音频默认最大宽 440px，视频在宽度和高度限制内保留 16:9 展示区。折叠、复选框、进度条和量值条保留 HTML 语义，使用项目外观。

在 `ws:sessions/<session_id>/chat-style/index.css` 中，可以在有效规则内设置变量或直接设置 CSS 属性：

```css
[data-chat-media-player="audio"] {
  --chat-style-media-audio-max-width: 400px;
  --chat-style-media-play-button-color: #a78bfa;
}

[data-chat-media-player="video"] {
  box-shadow: none;
}
```

使用示例中的精确选择器时，只含声明或注释、无嵌套的规则也作用于当前主会话的独立子会话。可附加 `:focus-within`，或用空格追加 `[data-player-part="panel"]`、`play`、`current-time`、`duration`、`timeline` 中的一个部件选择器。顶层以及 `@media`、`@supports`、`@container` 内的上述叶子规则可用。其他选择器、规则内嵌套及仅设在 `.chat-area` 上的祖先变量不扩张到独立子会话。

原先精确匹配的 `audio[controls][data-chat-media="audio"]` / `video[controls][data-chat-media="video"]` 叶子选择器会映射到项目播放器，`:focus-visible` 映射到 `:focus-within`。旧 Chromium 音频部件选择器会映射到对应的项目部件；剩余时间部件映射到总时长。转换不改写 `@supports` 条件，也不保证依赖浏览器内部布局的声明效果完全相同。新样式请使用项目属性。在线内联样式仍应用于播放外框；离线不保留媒体内联样式。

| 变量后缀（统一前缀 `--chat-style-media-`） | 默认值 | 用途 |
|---|---|---|
| `audio-max-width` | `440px` | 音频最大宽度 |
| `audio-height` | `44px` | 音频高度 |
| `video-max-width` | `760px` | 视频最大宽度 |
| `video-max-height` | `75vh` | 视频限高及等比宽度上限；填非负 CSS 长度，不用 `none` 或百分比 |
| `border-color` | `rgba(var(--accent-rgb), 0.46)` | 标准外框及 Chromium 音频 enclosure 边框 |
| `radius` | `12px` | 外层和 Chromium 音频 enclosure 圆角 |
| `shadow` | `0 8px 24px rgba(var(--accent-rgb), 0.13)` | 外层阴影 |
| `audio-surface` | `transparent` | 未启用增强的音频外层背景 |
| `audio-panel` | `linear-gradient(135deg, rgba(var(--accent-rgb), 0.20), var(--bg-elevated) 68%)` | Chromium 音频 enclosure 渐变 |
| `video-background` | `#000` | 视频展示区和留边背景 |
| `play-button-color` | `var(--accent)` | Chromium 音频播放按钮背景 |
| `time-color` | `var(--text-white)` | Chromium 音频时间文字 |
| `timeline-color` | `rgba(var(--accent-rgb), 0.24)` | Chromium 音频时间轴背景 |
| `focus-color` | `var(--accent)` | 可见焦点轮廓 |

## 会话列表、终结与Profile

`stream_delta.reply_part` 按 `(index, kind, part_index)` 追加文字，`reply_parts` 交付完整终态；同一回复中思考在前、正文在后的片段归入同一消息气泡，正文之后再次出现的思考片段另起分段。摘要段落按输出项内的 `part_index` 组成摘要思考链，普通 reasoning 仅作为无摘要时的回退展示。History、子会话和离线阅读器用同一展示组件按顺序排列正文与思考。

命令菜单提供“超限处理：旋转/原地压缩”，fixed_builtin 会话显示固定原地压缩且禁用，归档只读；显示与禁用状态以 GET 返回的 mode/editable 为权威，前端不按会话 ID 推断保护。活动回复期间可切换。useSessionContextLimit只在Layout持有一份，首次ready、重连ready上升沿和菜单打开读取GET /api/sessions/{id}/context-limit；不轮询、不落浏览器存储、不依赖聊天高频store。切sid当次render隐藏旧状态，异步成功/失败/finally按sid/generation/token复核；StrictMode清理成对，菜单关闭不取消在途保存，写入中重开在结算后补一次读取。

PUT携显式目标mode及expected_revision，成功回执校验sid/mode/基线revision+1后才更新显示，快速连点只发一个请求，读取不跨写覆盖。专属403/404/409或明确校验拒绝保留旧值并允许重读；超时、断连、坏成功或未知5xx标记uncertain、禁写、通过NoticeBanner通知，用户可显式重读。GET只证明当前事实，不证明旧PUT结束；下一次写入使用新读revision，服务端比较保证迟到旧写和新写不能同时覆盖同一版本。取消/切会话不宣称撤销已提交写入，不自动重发；新会话默认旋转，同会话其他更新保留既有值。读取失败和未读状态不伪装默认选择。

useSessionStore 统一查询 `/api/sessions` 和 `/api/tags`：保留握手、轮次同步、占用检查和用户操作后的主动查询；页面可见期间额外在上一轮读取结算后间隔3秒自动同步，不依赖当前主会话的 WebSocket 或活动状态。互联MCP、同实例通信、其他页面等入口创建、终结、删除或修改主会话后，导航栏从权威列表更新，会话关系、标签及当前会话归档状态随同更新，不切换当前会话或重载 History。页面隐藏时停止自动同步并取消后台读，恢复可见立即补读，卸载释放请求、计时器和监听。两种资源分别仅保留一个有效读请求；主动查询取代旧读，后台同步跳过已有读，本地已确认的列表修改取消并失效旧读。旧响应和finally不得覆盖新读或本地提交。严格解码失败及网络错误保留已有快照，后台失败每段连续故障仅记一次诊断，不用重复操作提示打扰用户；主动查询仍显示原有错误提示。内容不变时保留原引用。此同步只读，不重试任何写操作。

SessionInfo严格解码必含continuations:string[]、fixed_builtin、loaded_toolsets_locked、loaded_toolsets及既有字段，拒绝缺失/非法或已退役 loop_type/agents 字段，不填假默认。loaded_toolsets_locked 当前没有工具集管理界面，仅作为会话字段保留供后续受限入口使用。会话簇仅按parents建边，getRelatedSessions按响应顺序解析/去重/过滤缺失，展示全部延续；不额外存反向权威图。固定内置会话不进入普通会话列表和关系簇。置顶/活跃排序与关系顺序独立。展开的簇内成员使用虚拟列表，同时只显示有限条目并在簇内滚动；当前会话所在的簇保持展开，当前会话条目自动滚动到可见区域；存在隐藏条目的一侧显示渐隐遮罩，未到底部时在底部显示“还有更多”提示。

手动终结独享timeoutMs=null，保留Abort/HTTP/解码错误；同步按sid登记唯一请求和terminating状态。有效成功先失效旧列表并本地归档已有条目，再独立刷新列表/标签，读取失败不撤销成功。切会话不取消已提交终结或跳回，通知有页面代际；失败只额外补一次列表，不重发终结或建立终结专属轮询。固定内置会话不提供终结、归档、继续此会话或删除入口，菜单仅保留非破坏操作。没有有效成功回执不等于后端已停。永久删除先经项目确认窗口；仅HTTP明确成功才移除，删当前转固定内置会话。

模型配置三页为模型配置、全局配置引用、全局运行配置，保持挂载与草稿；选择字段复用 `ChoiceField`，选项按需要分组，方向键移动焦点，Enter/Space 确认，Escape 关闭并归还焦点。选择前不修改草稿或发起保存。模型按客户端/端点/Profile分组，单详情展开，连接/生成/多模态/人格常显分区。推理深度值原样提交，Provider拒绝沿错误链；不由前端按客户端猜过滤。密钥不进只读详情或浏览器存储。

人格分区复用 ChoiceField，只从 `GET /api/llm/soul-files` 返回的实际文件中选择，SOUL.md 标记默认，新建预选 SOUL.md，复制保留原选择。useLlmProfiles 唯一持有目录及读请求，进入编辑或回到正在编辑的模型配置页时刷新，提供手动刷新；新请求取消旧请求并核对归属。加载/失败时目录未知，不冒充空列表；空列表、旧不合规或已缺失的值有明确字段错误，保存禁用直到选定有效文件。刷新不改变草稿，也不自动选其他文件；保存端点再次核对实际目录。文件正文、同级 meta、身份应用与持久格式不变。

待用Profile只由顶部主徽章选择，每sid键evolve_session_llm_profile:<encoded id>，本地明确选择优先，无值才读服务端指针。空sid不继承，读取失败不写空，不读旧全局键；新会话按新ID恢复。发送主目标/重生成才提交，resume不使用待用值。外部变更不覆盖编辑草稿，网络不确定先确认，成功后刷新失败不再创建。

连接分区提供default_headers与client_kwargs两个独立JSON文本框：Header仅字符串键值，额外参数仅SDK初始化而非每次模型请求。草稿保留原文，空白按空对象解析；非法JSON或顶层非对象显示字段错误，保存/uncertain均禁用。新建不继承选项，复制深隔离并保留值；响应缺任一字段明确失败，不补空掩盖部署混用。只读详情仅显示设置状态，编辑态可见原JSON，帮助文案提醒凭据截图风险，不新增日志或浏览器持久化。sameLlmProfile/sameLlmProfileDraft按JSON内容比较，对象键顺序/缩进不算变化，数组顺序与bool/number差异保留；非法草稿算脏。SDK重名和未知参数不在前端预判，保存不证明连接可用。旧KSCC名称可能在原配置的编辑选项中保留，但不表示服务端还能加载，用户自行改选。

force_read_media_as_user为必需bool，新建false/复制保留，复选框保留 HTML 语义、使用项目外观，保存/uncertain禁用；严格拒绝响应缺字段。它约束新 Read 交付，不替代 History 媒体发送策略。Profile删除提示当前请求及其工具批次保留副本，下一请求用替代或因无配置停止，不说整个长回复继续旧模型。

全局审批/元数据/图片音频视频引用各有独立状态，保存即提交；审批引用与模式独立，缺后端不自动改手动。运行配置页独立Hook，激活读取无轮询，三字段严格解码；常态仅标题/实际有效值输入/保存与恢复默认。空白/null恢复默认，未读不硬编码90。脏草稿、busy、uncertain保刷新保护，单请求+代际；不确定禁写且用户显式重读，GET不证明旧PUT终止。

## MCP 配置Tab

首次激活时定位运行时配置文件，沿用网关业务准入和 Agentspace 版本化文本接口，不另限制网关监听地址。`TabDataProvider` 唯一持有 `useMcpConfig`，由 MCP 配置Tab 和右侧Tab预览小窗共享已读取的配置状态。默认按全局共享、各角色专属、归属有误分组，组标题显示图标、角色名或范围及配置数，行内展示服务器名、传输类型与配置启用状态。同名 MCP 配置用同一个键下的非空数组，每项指定不同 `agent_name`，列表和预览按实例计数。单项对象省略 `agent_name` 为全局；重复 JSON 键、无效或重复的角色归属拒绝保存。编辑提示说明主 Agent 按所选 SOUL 的 `.meta` 中 `[character_name]` 匹配，`main-agent` 是默认角色名而非主 Agent 通配符。用户看到整份配置的列表，不显示命令、地址、凭据或本机路径，也不把配置状态当作连接状态；点击编辑才显示原始 JSON。确认缺文件、空配置、格式错误和读取失败分别展示。保存前检查 JSON 与基本服务器结构，复核位置并比较已读取版本；文件锁、冲突和保存结果不明只在相关操作时提示，冲突或结果不明保留草稿并要求重新读取，不自动覆盖或重试。普通 Tab 切换不清草稿；取消编辑或重新读取会丢弃脏草稿时，先通过项目确认窗口询问，关闭窗口保留草稿。配置不进浏览器持久存储。悬停或聚焦非当前 MCP 配置Tab 按钮时，仅展示已读取或确认保存的服务器总数、配置启用/停用/有误数量，以及未读取、读取中、缺文件、格式错误、读取失败或旧快照提示；不读取文件、不刷新、不使用未保存的草稿，不向预览传递服务器名称、配置内容或文件路径。运行中的连接由现有 `MCPRefresh` 工具或重启重新加载，不随保存自动更新。

## 目标、文件修改、媒体与变量Tab

目标由useTabSystem唯一useSessionGoals，以实际ws.sessionId归属；summary单在途、结算后2秒、隐藏暂停。todos/history/detail/goalTodos/journal五通道各有epoch/controller/loading/error/stale，summary成功不抹页错误。分页保持同revision连续前缀，409只补summary和0页一次；历史首屏headIds与遍历游标分开，变化后不跳缺口。日志固定summary上界，coveredThrough/after/through/before独立，空筛选也推进覆盖，每动作最多五页。

目标页所有宽度紧凑单列：当前目标及关联TODO、全量四状态概览、默认收起历史条目、收起全部会话日志。无独立会话TODO卡；当前目标按in_active_goal和revision筛选，保留未过滤分页前沿，旧关联不能当新事实。关闭/来源快照在历史条目，运行目标不重复清单。同一时刻只展开一目标或全部日志，展开状态与Hook选择分离，不因刷新自动展开。独立TODO仍在全量计数及goal_id=null日志。状态紫/青蓝/绿/黄/红配文字数量，不只靠色；报告安全Markdown。取消先在项目确认窗口固定当前目标 ID，提交前复核仍为当前可取消的目标；切换会话、离开目标 Tab 或目标变化时丢弃未确认的操作。目标终态与真实interrupt分开，POST不重发。查询15秒、取消30秒；data-goals-load-state标必要首载，后台保旧页。

文件修改协议允许 RunScript 的 create/modify，表示工具直接保存的脚本及实际新建的父目录，不代表 Python 进程产生的其他文件。仅重跑不计修改。`features/sessionFileChanges/types.ts` 和 `api.ts` 同步维护工具名及操作校验，不增加独立控件。

文件修改Hook串行3秒摘要，激活时顺序取得同revision全部可见分页才替换树，隐藏暂停/取消；404清空，其他错误保过期快照。目录优先自然排序，真实目录有徽章，合成父目录不计数；新增绿、修改黄、原有删除红、新增后删除隐藏。Copy/Move长源目标路径在操作信息独占行折行，名称单行省略。只读，不提供打开/diff/撤销，预览仅用摘要。

媒体/变量Tab仅能力确认有内容才启用，未知/失败不伪空；同sid后台刷新保已确认能力。媒体页100个独立实例，图片延迟加载，视频缩略图临近视口才加载元数据，音频显示图标；详情使用项目播放控件，浏览器媒体元素仅负责解码与播放，不启用其控件或自动播放。详情使用项目样式的三选项按钮组保存自动、不转发和固定转发，窄屏可换行；确认前仍显示旧策略，保存中不接受重复操作且保留焦点。错误详情保留 HTML 折叠语义，箭头和展开内容用项目样式；文件名使用项目提示。非乐观 PUT 带期望策略，失败或不确定时保留状态并核对。归档只读，处理中可改下一请求。相册与预览展示已存策略，不预测当前实际发送；按三态聚合全 History 而非当前页，远程载荷列未知数而不是零。详情切sid/页/Tab/删除关闭，播放器释放，Modal焦点恢复不抢隐藏页。

变量激活读完整池，事件1秒去抖，无新增连接/轮询；失败保同会话过期值，404清。Agentspace事件的path/new_path可能因发送时exclude_none而省略，前端类型声明为可选；变量事件匹配和编辑器路径失效处理只对字符串执行路径操作，缺失/null不命中，空字符串仍保留根目录语义。number/bar/gauge、percent与clamp只影响展示，真实越界值保留；输入/meta/constraint问题分开，scan_complete=false明确提示。不执行字符串HTML/Markdown，卡片原始JSON复用JsonView；用户只读，修改通过Agent或编辑器。服务端预算失败不能前端静默截断。

## 会话视觉与头像

sessionVisualApi无状态HEAD，entry成功立即发布最终URL；site/chat_style再独立mode=1目录版本，stage仅entry。模式头必须匹配；200还必须带非空版本，不跨模式比较。已识别的可选入口缺失以204返回，前端记为missing且不附错误，保留轮询以发现后续部署；意外404仍按请求失败处理，不伪装未部署。目录失败保入口/已载网页CSS并报告更新错误；入口缺失/403清可用，其他错误可保旧快照标错，不折为missing。每Hook唯一effect、代际、controller、poll/debounce；单链有限重验，失败至少5秒、目录失败至少15秒，事件/可见恢复不绕过截止，手动刷新可重置。旧finally不改新状态。此探测协议须前后端成组部署。

监听源.meta/目录和已解析ws目标，忽略.git内部但不忽略根删除；非ws靠轮询。页面隐藏不发自动请求，切会话render隐藏旧URL。完整目录基线提交才触发更新，不保证跨请求快照。Site首次点击挂iframe，切Tab保留，切sid重建；可用网页不常驻展示后台探测错误。CSS加载与入口/目录错误独立，真实GET/转换成功才清加载错；PostCSS作用域、相对url重写，禁止@import。

头像Sync挂实际ws.sessionId，待用Profile不驱动身份。store只保存当前映射/generation/owner/revision/刷新版本，layout effect和selector双重核对归属。HTTP必需session_id，身份变化清旧，URL附刷新版本；实际meta/父目录移动删除/头像/characters事件复用总线，resync废弃请求。SYSTEM身份是元数据，不渲染正文；无活跃会话返回null，离线阅读器不挂在线Hook。

## Agentspace编辑器

文件树目录优先自然排序，单击永久标签，同名显示最短父路径；唯一useAgentspace持文本/媒体联合。文本保草稿/SHA256/冲突，媒体固定isDirty=false/conflict=null，无文本read/write/DiffEditor，保存禁用。锁按权威具体路径，只限制命中项。

文本保存expected_version；HTTPS/localhost优先WebCrypto，普通HTTP用纯TS SHA256。干净外改重载、脏保草稿进DiffEditor。关闭脏项保存/不保存/取消，离页原生确认，无跨刷新草稿恢复。用户删除进ws:.trash，恢复冲突.restored-N，永久清理确认，不改变工具Delete语义。唯一SSE不可用提示降级并保手动刷新。目录与文本读取只按自身请求代次和路径代次失效；锁、垃圾桶、其他路径等无关全局事件只更新各自状态，不得静默丢弃在途读取使目录停在加载态；resync或命中路径的事件另行触发重读。

媒体扩展名集中agentspaceMedia：图片png/jpg/jpeg/gif/webp/avif/bmp/ico/svg，音频mp3/wav/ogg/oga/flac/aac/m4a/opus/weba，视频mp4/m4v/webm/ogv/mov。ogg按音频/webm按视频，浏览器决定解码；其他沿文本/415，不嗅探转码或Office/PDF/HTML预览。仅活跃媒体HEAD15秒，再浏览器GET同源逐段编码/files/ws，visual_raw=1及revision；HEAD不是下载总预算/快照。失败明确、用户重试，无模型/缓存/自动重试。

图片img/棋盘/现有灯箱，SVG不iframe执行；音视频用公共 `MediaPlayer`，仅预载元数据，视频内联播放，不启用浏览器控件或自动播放。切换/改名/关闭/卸载取消HEAD、暂停清src并释放effect自身租约，迟到租约直接释放。SSE只增媒体previewRevision，resync全失效，不读非活跃正文。

本地rename与SSE moved共用applyPathMove，先失效两侧/后代请求；同类保标签重载，跨类干净关闭提示重开，脏文本保模式/草稿。operation_id防重，在失效前早退；无ID事件不宣称文件对象事务身份。文本快照/冲突核对kind/id/path/epoch/generation。关活动标签优先右再左。Monaco统一由main启动前配置，同源Vite Worker，无CDN，拒绝时沿库降级。

## 导出、性能遥测与公开样式

离线导出捕获已恢复空闲主History，不依赖在线DOM/过滤/折叠，含思考/扩展/工具/嵌入；不含独立子会话、变量、Site或普通下载附件。确认敏感内容后有界收资源、ZIP准备、服务端verify成功才下载。切sid/锁定/活动取消；明确不可用资源占位，未知故障/整体超限全失败，不截历史冒成功。

离线聚合工具卡片及普通孤立工具结果均复用同一嵌入小气泡组件和240px/640px样式，默认展示全部嵌入消息。媒体继续通过MessageRenderEnvironment解析归档资源和缺失占位，不导入在线store、不增加在线回源或新导出格式。已生成的离线归档不会追溯变化，用户重新构建阅读器并导出后取得新展示。

只收内联及允许同源文件/字体，不代理跨源或自动回源；CSS/HTML/经典脚本有限静态依赖，不执行脚本发现。chat style即使在线暂停也收，stage重新运行不恢复内存。offline阅读器独立Vite固定viewer.js/css，复用渲染/公开样式，不导App/Router/chat store/Monaco；归档含index.html/manifest/README，file://可开，无CDN/Gateway依赖。受支持脚本无allow-same-origin隔离，CSP不宣称完整恶意代码沙盒。

主 History 中直接渲染的 Markdown 播放器复用在线默认皮肤和归档后的会话覆盖；独立子会话不在导出范围。继续净化媒体内联 `style`，不放宽资源策略：直接 `src` 未归档时显示占位，不能解析的子 `<source>` 被移除但不替换整个播放器，不能解析的 `poster` 被省略。已导出的 HTML 内嵌旧阅读器和样式；部署后须重新导出才能看到新皮肤。

预算：原History64MiB、响应96MiB、20,000消息/40,000行、单资源32MiB、资源128MiB/1,024项/16层、归档输入192MiB；单请求30秒、全程180秒。取消释放请求/队列/ZIP worker/Blob URL，专项source/proof验证后才做缺失占位。

性能遥测默认关闭，最多5000条结构/耗时事件，不记录正文/附件/参数/密钥，关闭释放observer/timer。

公开CSS根.chat-area，稳定data-chat-scope为message/bubble/content/reasoning/tool-call/tool-detail/embedded-messages/embedded-message/code/attachments/toolbar/meta/waiting；embedded-messages表示工具结果的嵌入消息组，embedded-message表示局部单条气泡，不作为顶层message枚举。单条嵌入气泡的data-message-role=user、data-character-name为实际发送者；顶层data-character-hovered沿原联动，不将局部气泡混入顶层角色悬停。内部类名不承诺兼容。功能CSS限所属作用域，主题变量集中，不将界面实现细节塞入产品流程。

tooltip通过document捕获覆盖Portal，先instanceof Element/Node检查再closest；max-content宽≤320px与视口，布局尺寸测量后避让，Context变体252px，安全距10px、触发/箭头距16px。不承诺打开期间动态观察或超高滚动。命令菜单共享button.context-menu-item，窄屏完整折行、短视口滚动，桌面36px/触摸44px，按钮重置不改div菜单项。

## 独立预览与开发要求

preview/frontend_page直接复用正式入口/组件/样式/资源，在独立工程精确替换storage、媒体URL、Site ZIP、录音、导出及编辑器媒体来源租约等适配点；HTTP/WS/SSE在正式模块求值前内存模拟。固定材料不读真实会话/工作空间，不调模型/设备/进程；原生媒体/iframe/Worker使用登记资源。正式代码不加预览分支，偏好独立前缀；详情见根preview文档。

严禁在origin_agent/frontend运行pnpm/npm或放测试源码。前端安装/构建发生于运行时副本，由用户执行；普通重启不自动同步origin，force_init合并fast也不是无损或干净部署。包/协议变更需成组部署并刷新。tsconfig对历史测试残留及退役MediaInputCard的精确排除仅用于运行副本构建防御，不授权origin留测试或扩大目录排除，正式import仍参与编译。

本次将共享播放控件从 `features/sessionMedia/MediaPlaybackControls.tsx` 移入 `components/primitives/`。使用合并覆盖部署时，用户须在运行副本的 `frontend/src/features/sessionMedia/` 定向清理旧 `MediaPlaybackControls.tsx`；否则 TypeScript 仍会检查旧文件，而旧文件引用的媒体 Tab 专用播放文案已经迁出。离线阅读器与独立预览须重新构建，旧导出文件不会自动更新。

IDE对嵌套前端的类型感知不能当验证结论。开发助手AI不运行类型检查、lint、测试、构建或应用；维护直接更新相应设计主题，运行验收由用户执行并记录于任务材料，不追加到本设计文档。
