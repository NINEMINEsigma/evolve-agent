# system/approval/ — 审批系统

## 归属与模块

`ApprovalSystem` 经 `IApprovalSystem` 装配，显式依赖 Profile Store、FileSystem，继承 Runtime 依赖。它唯一持有模式 Store、后端管理器、白名单和 TaskOwner；叶对象不是 System，导入不创建运行实例。业务经 Application 的接口槽位取得服务。

| 文件 | 职责 |
|---|---|
| `system.py` | System 生命周期、模型请求、只读叶对象属性 |
| `manager.py` / `backend.py` | 审批 Profile 状态、后端、客户端 Scope 与退役 |
| `mode_store.py` | 会话模式缓存、恢复、普通/strict 保存、初始化与继承 |
| `allowlist.py` | 参数精确匹配的工具白名单 |
| `policy.py` | needs_approval、MAIN_SESSION_POLICY、SUB_SESSION_POLICY |
| `core.py` | 统一确认出口与拒绝结果 |
| `executor.py` | 主会话分流和调用参数批准标记 |
| `handsfree.py` | 模式公共入口、脱手请求与文本决策解释 |
| `__init__.py` | 显式公共导出；不聚合 System、Store、Manager 实例 |

纯类型在 `entity/puretype/approval.py`，异常从 `entity.error` 导入。接口对具体叶类型仅 TYPE_CHECKING 引用。当前公共包为 `system.approval`，不提供 `component.approval` 兼容入口。

## 生命周期与 I/O

awake 构造唯一叶对象与 TaskOwner。模型请求经 `run_request` 登记；关闭先封闭准入、取消并等待真实审批请求，再关闭后端 Scope。System 使用继承的 runtime，不缓存 Runtime；绑定期间执行 `virtual_prepare_shutdown`，解绑后只核对准备结果。

Store 在实际文件操作通过私有只读属性查询 FileSystem，不传递或缓存服务。白名单仍是 JSON，model_dump 只用于 JSON 编码；easysave 直接接收 BaseModel。审批模板通过运行期路径入口和 FileSystem 读取，缺失/I/O失败传播，不改用缺失返回空串的模板策略。

## 审批 Profile 与输入

唯一实际后端为 `ProfileApprovalBackend`，从根对象 approval_profile 引用取配置；没有自动本地模型检测、独立模型进程或本地/远程双后端。后端持有无 SDK 导入副作用的 LLMClientScope，每次在 Store 共享锁内复制完整 Profile 图，在副本上应用审批温度/输出/空 reasoning 参数策略，完整配置相同则复用客户端。invalidate 退役旧代际，不停止已经开始的请求；真实 SDK 释放由 Runtime 清理登记器跟踪。

审批模型只接收单次工具名、参数 schema、实际参数和 reason；不调用消息钩子/固着器，不读用户 History 或上下文扩展。reason 是调用 Agent 自述，Role.USER 封装不改变来源，不能当作已核实授权、系统事实或审批指令。schema description 是调用 Agent 的工具说明，不能自行扩展审批前提。

模型返回普通文本决策：DENY/REJECT/拒绝/否决优先，ALLOW/APPROVE 允许一次。空响应、缺标记、后端不可用和普通请求失败按系统拒绝处理；停止、取消和生命周期失败传播。拒绝结果保留 model/user/parent_agent/system 来源。

## 主会话审批策略

所有主会话参与者（含固定内置会话）共用 ToolExecutor → execute_with_approval。

前端未连接时，向用户请求确认直接返回系统拒绝，不创建持久挂起等待；已连接后断开也会拒绝该会话的挂起确认。GetSessionMeta 向 Agent 暴露当前审批模式与当前会话前端 WebSocket 连接状态，供非 YOLO 模式主动发起 critical 工具前判断；连接状态不证明用户正在观看。

| 模式 | safe | write | dangerous | critical |
|---|---|---|---|---|
| 手动 | 直接执行 | 直接执行 | 白名单或用户确认 | 用户确认，不使用白名单 |
| 脱手 | 直接执行 | 白名单或模型审批 | 白名单或模型审批 | 用户确认，不使用白名单 |
| YOLO | 直接执行 | 直接执行 | 直接执行 | 直接执行 |

RunScript 在执行器中传入服务端生成的 `review_args`。手动和脱手审批查看相同的操作、逻辑路径、完整最终源码、编辑、解释器策略、工作目录或 Shell、参数和等待限制；白名单也匹配这些材料，不能仅凭路径放行。批准标记只写回原调用参数，准备版本保留在本次 ToolContext。YOLO 仍需完成准备、权限及版本复核。

免审批不绕过 scope、工具加载、参数、沙盒或业务准入。允许后设置 `_pre_approved/_approval_action`；仅非脱手、非 critical 的 allow_always 写白名单。白名单按工具名和规范化参数精确匹配，排除内部参数 `_session_id/_pre_approved/_approval_action` 及 reason，不代表该工具全部参数组合获准。

普通子Agent用 SUB_SESSION_POLICY：手动/脱手时 write、dangerous、critical 都需审批，手动交父Agent，脱手交审批模型，YOLO免审批；子会话保留自身白名单策略。临时Agent以显式 `max_tool_danger_level=safe` 限制授权且不进审批。

## 模式保存与恢复

模式由服务端按主会话保存，浏览器不持久化。用户新请求脱手而 Profile 不可用时返回手动；恢复已保存脱手不检查 Profile 可用性，Profile 删除/清空不批量改模式，实际请求不可用时拒绝。YOLO 不依赖审批 Profile。

`ApprovalModeStore` 用唯一 RLock 保护缓存与 I/O，文件为 sessions/<sid>/approval_mode.es，key 为 v1，稳定名 `v1::SessionApprovalModeState`。

- 缺文件返回手动，不创建。
- 已有文件先 contains，缺 key 明确 warning 后手动，不 load、不写盘。
- 有 key 使用同一配置 load，保留缺字段兼容并核对根和 mode 类型；解析/I/O/损坏/类型错误 warning 后保守手动。此明确策略不扩展到其他存储。
- 普通 set_mode 先更新内存、后尽力保存，失败 warning 不回滚、不自动恢复备份；contains/load 是独立读取，不是快照。
- `set_mode_strict` 先以 BaseModel 原子保存，成功才发布内存，供目标启动和 strict 会话创建/延续使用。

普通新建、人工分支/合并与随意聊聊默认初始化手动；互联MCP 与同实例通信内置 CreateSession 直接初始化YOLO，不先保存手动再切换。内置 CreateSession/TerminateSession 为 critical，SendSessionMessage 为 dangerous，均仅主 Agent 可用；发起会话按自身审批模式执行，目标会话保持自身模式。SessionManager.create/create_with_context接受keyword-only approval_mode（必须为ApprovalMode，默认MANUAL），创建前核验类型；strict路径直接set_mode_strict指定模式，保存失败沿原创建清理/异常组规则处理，不伪报YOLO成功。自动延续继承来源模式；永久删除后忘记缓存。`set_handsfree_mode/is_handsfree_mode/disable_all_handsfree_modes`为公共业务兼容函数，显式disable_all_non_manual_modes不由Profile生命周期自动调用。模式模型及v1 key不变。

## 目标与调用元信息

StartGoal 在手动/脱手仍为 critical 用户确认；非 YOLO 要求审批 Profile。手动先 strict 切脱手再存目标，目标失败显式恢复，双失败并组；关闭目标不恢复模式。

`ApprovalResult/Outcome.infrastructure_failure` 只标审批基础设施失败，正常 deny 不标。活动目标遇此失败，由 ToolExecutor 先提交拒绝结果，再停止本轮并关闭目标；普通工具业务失败不自动扩大。

ToolCallMeta 由执行层采集，主会话审批前取绝对毫秒，子/临时Agent在获批后执行前采集且审批耗时为 0。文本时间从同一值派生，耗时仍是数值毫秒。正式工具消息从独立 call_meta 生成模型副本，不从正文提取或重附 `_meta`，不改变审批判定。

## 开发要求

审批输入、来源和权限必须显式，不恢复 hooks_context/extra_context。定义、实现、调用方及宿主扩展成组部署；合并复制旧包残留由用户定向处理，不删除会话模式、白名单或 History。修改持久化语义须升级 key。开发助手AI不代跑审批请求、校验、构建或应用。
