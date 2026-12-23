# Evolve Agent — AGENTS.md

## 开始之前

一切开始之前必须先阅读 `.gitignore`、`config.py`、`run.py`，再按下述顺序阅读开发文档，**先文档后代码**：

1. **根目录开发文档三件套（必须先读，缺一不可）**：
   - `DEV-README.md` — 总体设计目标、源码与运行时布局、模块地图、端到端数据流、扩展点。
   - `DEV-glossary.md` — 项目术语表（三位一体口径：开发者/用户、开发助手AI、Evolve Agent）。沟通、文档与 prompt 一律使用登记术语：Agent 一律大写、五仓库规范称谓（origin/fast/slow/fallback 仓库、工作空间）、审批三模式（手动/脱手/YOLO）、前端「导航栏」专指左侧 Sidebar 等；新增术语先登记后使用，退役词禁用。
   - `DEV-class_relationships.md` — 统一 Agent Loop 类关系与组合图、System 槽位表、protected 字段归属表、跨类/跨模块外部访问清单与前端状态所有权。
2. **子包文档再代码**：`origin_agent/` 各子包目录下带有该包的开发文档（`abstract/`、`component/`、`entry/`、`frontend/`、`gateway/`、`subagent/` 均有 `DEV-README.md`）。深入某个目录的代码前先读其 `DEV-*` 文档；修改该目录代码后若行为或约定发生变化，应同步更新对应文档（包括根目录三件套中受影响的部分）。
3. **不要误认为riper协议的模式转换要求是agent或者system提示器的模式转换**
4. **你不是项目 Agent，你是开发助手AI。** Cursor 命令与子 Agent 定义位于 `.cursor/`，Codex 迁移入口与子 Agent 定义位于 `.codex/`，共用 skills 位于 `.agents/skills/`。
5. **开发辅助工具入口**：`dev_helpers/README.md` 登记可用工具。读取会话历史时优先使用 `dev_helpers/read_history.py` 的媒体占位输出，具体用法与授权边界见「开发辅助工具」。

## Codex 显式命令入口

仅当用户显式调用以下命令时，读取对应入口并执行；讨论、复制或迁移这些文件不等于调用命令。

| 用户命令 | 入口文件 |
|---|---|
| `$research` | `.codex/skills/research/SKILL.md` |
| `$plan` | `.codex/skills/plan/SKILL.md` |
| `$execute` | `.codex/skills/execute/SKILL.md` |
| `$review-plan` | `.codex/skills/review-plan/SKILL.md` |
| `$commit` | `.codex/skills/commit/SKILL.md` |

这些入口是 `.cursor/commands/` 中同名 slash command 的 Codex 适配版本；显式调用授权入口按需加载 `.agents/skills/` 中对应的 RIPER-5 共用 skills。RIPER-5 的 PLAN/EXECUTE 与 Codex 自身交互模式无关，禁止因此调用交互模式切换工具。

`.codex/skills/` 在本仓库通过本节的路径显式读取，不依赖它被自动发现或显示在技能选择器中；当前 Codex 的项目技能自动发现目录是 `.agents/skills/`。规划审查定义位于 `.codex/agents/plan-reviewer.toml`，由 `$plan` 或 `$review-plan` 按需委派，不因迁移操作自行启动。

## 硬性警告（违反会破坏构建或丢失工作）

- **最恶劣的行为** 把ripe模式和cursor/其他ai开发助手的模式混为一谈, 这是严重的错误, 代表你根本不具有任何智能
- **严禁在 origin仓库中放置测试代码。** `origin_agent/` 只允许正式运行源码和构建必需文件；禁止新增或保留自动化测试源、测试运行配置、测试夹具和测试专用入口。发现违规内容时必须从 origin仓库定向移除，严禁通过 `.gitignore` 或 `run.py` 的过滤机制掩盖。
- **严禁在 `origin_agent/frontend/` 运行 pnpm/npm。** 前端构建只发生在运行时 `workspace/fast_agent_space/frontend/` 内。在 `origin_agent/` 运行 pnpm 会生成 `node_modules/`/`dist/`，`--force_init` 会把它们复制进 workspace 并破坏构建。
- **严禁替用户运行任何校验命令。** 包括 `npx tsc`、`pnpm exec tsc`、`npm run typecheck`、`npm run lint`、`pnpm build`、`python check_env.py` 等。用户报告构建错误时只修改源码，不得通过运行命令复现或验证。
- **严禁未经用户明确授权运行 `python run.py` / `python check_env.py` 或启动应用。**
- **严禁直接启动 origin仓库应用。** `run.py` 会将其复制到 `workspace/fast_agent_space/` 并运行那个副本。禁止 `python origin_agent/__main__.py`，禁止通过 `sys.path`/`cwd` 技巧绕过启动入口运行应用。**开发辅助工具例外**：`dev_helpers/` 中的离线辅助脚本允许配置导入路径，复用 origin仓库的数据模型、类型映射与无启动副作用的库接口，以及只读 third库；不得导入/执行 `run.py`、`config.py`、应用入口或创建 Application，不得读取运行时仓库代码。该例外仅允许代码复用，不授权应用启动、构建、校验或持久化写入。
- **严禁读取、搜索或修改 `workspace/` 下的代码文件。** 它们是 `origin_agent/` 的可丢弃运行时副本。非代码文件（日志、JSON、`.lock`）只读不写。细则见「保护 workspace 目录」。
- **Git 只读。** 只允许 `git diff` 和 `git log`。所有写操作（`add`、`commit`、`push`、`checkout`、`branch` 等）必须由用户本人执行。
- **严禁批量编辑脚本。** 只做有针对性的、可逐条审查的修改。
- **严禁自作主张推进代码进度。** 如果不知道要干什么，最好什么都不要干。
- **前端语法感知可能不准确。** `origin_agent/frontend/` 不在仓库根目录，编辑器对前端的语法/类型分析未必可靠；需要测试或构建验证时停下来通知用户。
- **未经明确批准不得切换 RIPER-5 模式。** 尤其严禁未经用户许可从 RESEARCH/PLAN 跳到 EXECUTE。

## 界面样式规则

- 项目自己绘制的界面不得露出浏览器或操作系统的默认控件样式。正式 Web 前端、独立预览、离线阅读器和桌面壳遵守同一规则；新增或修改界面时逐项检查受影响的控件、弹层与错误状态。
- 允许保留 HTML 元素的语义、焦点、键盘和媒体播放能力；可见外观须由项目样式或共享组件完整提供。原生下拉弹层、默认折叠箭头、浏览器音视频控件等不能仅给外壳换颜色；无法完整覆盖的可见控件须替换为项目组件，并保留键盘操作、清晰的焦点与选中/禁用状态。
- 操作系统或浏览器独占的界面（文件选择、权限提示、系统级离页确认）不属于项目绘制范围；项目自己的确认、设置与预览不得把系统弹窗当作普通界面。不得靠全局 `appearance: none` 隐藏控件而不提供可操作的替代外观。

## 代码风格

- **最大复用性与解耦优先。** 代码编写遵守最大复用性和解耦原则，而不是最小增量。
- **快速失败（Fail-Fast）+ 只崩溃软件（Crash-only software）**
- **严禁在传给 `easysave.save()` 前先 `.model_dump()` 降级 BaseModel。** easysave 会保留类型并重建实例（见下文「easysave 序列化」小节）；先转 dict 会丢失类型，违背设计。
- **代码文件中除注释外只使用英文**
- **模型响应所有权**：模型输出由模型拥有。系统可以解析路由标签并执行路由，但不得清洗、删除、规范化、改写、替换或重新生成模型响应正文；模型响应进入 History、实时输出和后续上下文时必须保持原样。提示词只能指导模型是否输出标签，不能由系统后处理补偿提示词或代替模型修改响应。
- **路由解析是旁路行为**：`@visible(...)` / `@response(...)` 只作为模型响应中的旁路协议解析；解析结果不能回写或改变被解析的响应正文。任何显示、History、导出和模型上下文投影都不得以系统擅自清洗后的响应替代原响应。

## 模型响应与路由标签边界

这是 Evolve Agent 的根本设计约束，优先级高于提示词优化和界面展示便利：

1. 模型生成的响应正文、标签和有序回复部件属于模型响应事实，系统不得操纵。
2. 路由解析只产生独立的可见性、响应对象和级联调度数据；它不能修改模型响应。
3. 一对一对话可以通过提示词要求模型省略路由标签；如果模型仍然输出标签，系统必须原样保留。
4. 禁止新增任何响应清洗器、标签移除器、正文替换器或“等价默认值”归一化逻辑。
5. History、实时输出、导出和后续模型上下文必须使用原始模型响应，不得使用系统改写版本。



`workspace/` 下的代码文件只是 `origin_agent/` 的运行时副本，修改不会持久化到源码，读取也没有参考价值；非代码文件可能含调试所需上下文，可读但不可写。

| 类型 | 读取 | 修改 |
|---|---|---|
| **代码文件**（`.py`/`.js`/`.ts`/`.jsx`/`.tsx`/`.rs`/`.go`/`.java`/`.c`/`.cpp`/`.h`/`.hpp`/`.rb`/`.php`/`.swift`/`.kt`/`.scala`/`.sh`/`.bat`/`.ps1` 及任何可执行脚本/源码） | ❌ 禁止 | ❌ 禁止 |
| **非代码文件**（`.log`/`.lock`/`.json`/`.yaml`/`.yml`/`.toml`/`.csv`/`.txt`/`.ini`/`.cfg`/`.conf` 等） | ✅ 允许 | ❌ 禁止 |

行为约束：

1. **禁止搜索** — 不要通过搜索或 grep 等手段探查 `workspace/` 目录下的内容。
2. **禁止引用** — 不要将 `workspace/` 中的路径作为代码证据或上下文引用；引用日志内容时需注明来源是运行时日志。
3. **例外** — 仅当用户明确、具体地要求操作 `workspace/` 下某个文件时，先确认意图后再执行；默认严格遵守上述规则。

## 仓库布局

```
dev_helpers/          ← 开发者与开发助手AI辅助脚本（先读该目录 README.md）
origin_agent/          ← origin仓库（源码真相源，编辑这里）
workspace/             ← 整个目录被 gitignore
third/                 ← 只读第三方源码（easysave、framework），直接随本仓库跟踪
custom_hooks/          ← 上下文钩子扩展点（见「记忆与上下文钩子」）
origin_agent/llm_clients/ ← 内置 LLM 客户端与请求上下文构建
custom_models/         ← 保留目录（*.gguf 被 gitignore）；当前无运行时接入
custom_tools/          ← 自定义工具（AST 扫描自动发现）
pre-skills/ → skills/  ← run.py 首次启动时拷贝生成 skills/（/skills/ 被 gitignore）
desktop/               ← Electron 桌面壳（独立 package.json；node_modules/dist 被 gitignore）

其他 gitignore：/docs/、/temp/、/.tasks/、/config.json（含密钥）、custom_models/*.gguf
```

根目录另有 `SOUL.md`（agent 人格档案，首次启动复制到 agentspace）、`GENE.md`、`config_tui.py`（`--interactive` TUI）、`config.json.example`、`scripts/migrate_v0_to_v1.py`（会话存储 v0→v1 迁移）、`.docs/`（示例与引用资料）。

## 开发辅助工具（dev_helpers/）

`dev_helpers/` 专供开发者与开发助手AI使用，不是项目 Agent 的运行时工具，也不属于 origin仓库。使用前阅读 `dev_helpers/README.md`，优先复用 origin仓库和只读 third库的现有接口，避免重复实现序列化协议和模型字段；仅在辅助脚本中实现媒体占位、分页与展示预算等开发用途逻辑。

**读取会话历史时优先使用 `read_history.py`，避免直接把含媒体Base64的 `history.es` 放进上下文。** 用户授权读取具体会话后，在仓库根目录先运行 `python dev_helpers/read_history.py --session <精确会话ID> --summary` 查看消息数与媒体位置，再用 `--start <0-based索引> --limit <条数>` 读取小范围正文；非默认部署/子会话可用 `--path <指定history.es>` 或 `--sessions-root <会话根>`，不扫描目录或猜测会话ID。

该脚本复用 `third/easysave.raw_load()`、`origin_agent/entity/typeref.py::make_config()`、正式 `History` / 媒体类型和 `History_Version`，还原真实模型后只输出带媒体占位符的 JSON。保留工具调用配对原状，不调用会清理未配对工具调用的 `SessionStore.read_history()`；不写回历史，不启动应用，不调用模型。默认单文字字段4000字符、总输出24000字符；文字截断明确报告，总输出超限快速失败，可通过参数调整有限上限。模型导入禁写字节码，避免生成源码目录的 `__pycache__`。

只读取受信任的本地项目历史：easysave按存储类型导入模块，不是处理任意外来 `.es` 的安全沙盒。工具存在不代表获得运行时文件读取、自动化校验或应用启动授权；仍遵守本文件的 workspace保护和用户授权要求。详见 `dev_helpers/README.md`。

## 启动与生命周期

> 本节涉及的 workspace 内部目录（fast/slow 空间、agentspace、logs）与 `SOUL.md` 均按**默认配置名**描述；实际名称由 config.py 参数（`workspace_path`、`fast_agent_space_path`、`slow_agent_space_path`、`agentspace_path_name`、`logs_path_name`、`mcp_config_path_name`）决定，只有 `.fallback/` 为 run.py 硬编码固定名。

- `python run.py`（无参数时使用默认配置和显式 CLI 覆盖值）；`--load <key>` / `--save <key>` / `--interactive` 互斥。`config.json` 用 easysave 按 key 存多份 `Config`，存密钥且被 gitignore。关键配置：`gateway_host/port`、`force_init`、`frontend_force_build`、`merge_concat_threshold`。模型、人格与审批模式在应用内配置；脱手模式的审批 Profile 实例引用通过前端「模型配置」Tab 选择已有 LLM Profile，不通过启动参数配置。
- **`--force_init`**：`true` 时 run.py 重置 workspace 空间，但**三个空间处理方式不同**：`slow_agent_space/` 与 `.fallback/` 先 `rmtree` 删除再 `copytree`（干净重置，旧残留清除）；`fast_agent_space/` **从不删除**，仅 `copytree(..., dirs_exist_ok=True)` 合并覆盖—— origin 中同名文件覆盖 fast，fast 中独有文件原样保留。同时**删除 origin 与 fast 的 `frontend/pnpm-lock.yaml`**（force_init 分支与首次初始化分支都做，run.py 154-173）。`enable_fallback = force_init == False`：force_init 为 true 时 fallback 修复流程被禁用（fallback 已被重置成与 fast 同源，拿它修无意义），fast 崩溃时直接退出。非 force_init 且 fast 尚未初始化（缺 `__main__.py`）时，也会执行同样的首次复制。持久化开发用 `force_init: false`。
- 每次启动 run.py 还会：把根目录 `SOUL.md` 复制到 agentspace（两者都不存在则创建空文件）；`skills/` 不存在时从 `pre-skills/` 复制；只读收集宿主 `git remote -v` 结果，经 `--git_remotes` 注入 system prompt。
- run.py 永不执行 `origin_agent/`，而是循环运行 `workspace/fast_agent_space/__main__.py`（`--mode fast --evolve <slow>`）：
  - 退出码 `0` → 正常停止
  - 退出码 `-1` / `4294967295` → 进化成功：fast→.fallback 备份、slow→fast 提升、重启。**备份与提升均为 `copytree(dirs_exist_ok=True)` 合并覆盖，不再先 rmtree**（避免前端 `node_modules`/`dist` 重新下载安装；目标侧独有旧文件残留）。各阶段（backup/swap/complete）追加写入 `workspace/logs/evolution.status` 供前端展示。
  - 其他 → 进入 fallback：`.fallback` 缺失时先从 origin 补齐，仍无 `__main__.py` 则退出；否则运行 `.fallback/__main__.py --mode fallback --fix_fork <fast> --fix <logs/fast_agent_runtime_error.log>` 修复。修复成功（退出码 0）回到循环重启 fast，失败则退出（日志见 `logs/fallback_agent_runtime_error.log`）。
- 入口链：`__main__.py`（CLI 解析 + 前端构建 + 日志，`asyncio.run` 结束后解除关闭硬截止）→ `main.py::App`（创建唯一 Application、平台信号处理、等待关闭、退出码映射）→ `system/application.py::Application`（继承 `AsyncArchitecture` 的进程级单例；`start()` 构造 22 组接口/实现配对并在校验依赖图后串行注册，framework 按依赖就绪唤醒，全部注册且网关就绪后标记 RUNNING 并开放业务输入；`shutdown()` 先停止业务、提交并全量刷盘 History，再由 framework 从 FileSystem 根级联注销，`Application.current()` 访问）。
- 前端在 agent 目录内由 `_build_frontend()` 用 `<pkg_mgr> install && <pkg_mgr> run build`（`CI=true`，包管理器优先 pnpm 回退 npm，由 `util/pkgmgr.py` 检测）构建；构建失败返回退出码 1 触发 fallback。构建结果按 `.frontend_build_signature.json` 签名缓存跳过，`--frontend_force_build` 可强制重建。

## 沙盒命名空间（system/sandbox.py）

所有工具文件操作必须使用逻辑前缀，禁止裸路径/`..`/绝对路径；子进程调用同样经 `Sandbox.run()` 路由（按会话登记活动进程，中断路径用 `kill_active(session_id)` 终止整棵进程树）。

> 下表「映射」列为**默认配置名**：`fork:`/`ws:`/`fix:` 的物理根由 RuntimeContext 的 `fork_path`/`agentspace`/`fix_path` 决定（对应 config 的 `slow_agent_space_path`/`agentspace_path_name` 及 run.py 硬编码的 `.fallback`），权威映射以 `namespace_bases()` 为准。

| 前缀 | 映射 | fast 模式 | fallback 模式 | 用途 |
|---|---|---|---|---|
| `fork:` | `workspace/slow_agent_space/` | rw | — | 读写进化代码 |
| `fix:` | `workspace/.fallback/` | — | rw | 修复目标 |
| `ws:` | `workspace/agentspace/` | rw | rw | 通用 I/O |
| `skills:` | 仓库根 `skills/` | rw | rw | 技能读写 |
| `third:` | 仓库根 `third/` | ro | ro | 第三方源码 |
| `custom_hooks:` | 仓库根 `custom_hooks/` | ro | ro | 自定义钩子 |
| `custom_tools:` | 仓库根 `custom_tools/` | ro | ro | 自定义工具 |
| `custom_mods:` | 仓库根 `custom_mods/` | ro | ro | 功能指导原文件 |

只读源允许复制到已授权的可写目的，但不可移出或重命名；Move 的源和目标均需写权限，工具入口在创建目标父目录前拒绝只读源。普通 `custom_mods:` 读取不渲染模板、不递归关联或建立 ModTextBlock 来源，不替代 RecallMod，也不计入固着器去重。只读约束属于标准 Sandbox 文件 API，不是操作系统 ACL，不授权用 Shell 绕过。

**没有 `self:` 命名空间** — agent 不能读取或修改自身运行时副本，进化完全通过 `fork:`/`fix:` 实现。权限模型为 `_PERMISSIONS`（mode × namespace → Access 列表），`namespace_bases()` 是 ns→物理根的唯一映射来源（`resolve()` 与 LSP 反向映射复用）；`Namespace` 枚举定义在 `entity/constant/sandbox.py`。

## 工具注册与发现

工具模块导出顶层 `TOOLSET` 对象（`BaseToolSet`），其中持有 `BaseTool` 子类实例；模块导入只创建无连接、无 Application 查询的工具对象，不执行工具注册或创建运行时连接。工具实例通过 `before_handle`、`handle`、`after_handle` 实现工具调用前、工具主体和 History 提交后的工具调用后处理；工具集通过 `preheat()` 执行一次注册期预热。

`ToolDiscoverySystem` 按 AST 识别固定名称 `TOOLSET` 声明，按路径排序导入后交给唯一 `ToolRegistry` 注册并预热；Python 模块缓存不替代显式对象注册。旧 `register_tools(registry, ui_events)`、裸 `registry.register()` 顶层注册、全局 UI 路由导入、源码读取/语法/导入/预热/注册错误直接失败；仅可选 `custom_tools/` 不存在时跳过。完整应用装配进度以任务文件为准，中间源码不可启动。

`accepts_following_calls` 是工具实例的内部批次边界声明，默认接受同批后续调用。压缩工具可声明不接受后续调用；该声明在审批和执行前决定，不由 after 返回控制。工具执行材料、History 引用和阶段状态属于单次调用，不得写入共享工具实例、Application 或持久化存储。

## 记忆与上下文钩子（custom_hooks/）

核心中**没有 MemoryManager**；记忆能力由运行时扩展承载：`custom_hooks/` 中的固着器钩子按需注入长期记忆块，`custom_mods/` 中的功能指导负责读写约定。

消息钩子通过 `hook_message()`（非固着器）或 `hook_fixator()`（固着器）返回一个 `ContextExtensionBlock` 或 `None`，无需独立标签回调。动态块和固定块分别随正式用户消息保存；投影为后缀文本，动态块仅在适用的最后用户消息路径发给模型。通用契约见 [custom_hooks/README.md](custom_hooks/README.md)。

## easysave 序列化（`third/easysave/`，只读第三方源码）

easysave 是**类型保留**序列化库，原生支持 pydantic BaseModel。

- **机制**：`save(key, path, data)` 用 BFS 遍历对象图，为每个对象记录 `type_token = "module, ClassName"`；`load(key, path)` 会 import 该类并用 `model_construct()` 重建真正的实例（BaseModel / list / dict / Enum 等），而非裸 dict。
- **直接存 BaseModel 实例**：不要在 `save()` 前先 `.model_dump()` 把 BaseModel 降级为 dict —— 这会丢失类型信息，使存储层退化为普通 dict。直接传 `list[LLMProfile]`、`list[Message]` 等给 `save()` 即可，类型由 easysave 保留。参考 `system/session_store.py`、`system/llm_profile_store.py::save_profiles`。
- **load() 返回即类型实例**：对新格式文件直接复用，无需再 `model_validate`；为兼容旧版误存的 dict 文件，加载侧可用 `isinstance` 短路 + `model_validate` 兜底（见 `load_profiles`）。
- **持久化数据结构变更必须升级 easysave key**：凡是持久化文件的数据结构发生变更（包括字段、嵌套类型、引用关系或存储语义变化），必须迭代 `easysave.save()` / `load()` 使用的 key；不得沿用旧 key 覆盖新格式。读取前必须使用 `contains(key, path)` 确认目标 key 存在，再调用 `load()`；文件存在但对应 key 不存在时，必须按明确的缺失版本/迁移策略处理，不能硬读并让 `load()` 因 key 缺失报错，也不能把未知格式伪装成空数据。

## 类定义规范

- **尽量使用 BaseModel。** 语义上适合作为数据模型的类应直接或间接继承 `pydantic.BaseModel`。例外：需要自定义元类/Mixin 且 BaseModel 会导致冲突时，以及运行时工具类、异常类、枚举类、ABC 抽象基类等不适合作为数据模型的场景。
- **纯数据类按消息依赖划分为两个包。** 仅含字段、不含任何方法（含 `__init__`、普通方法、类方法、静态方法、property 等）的类，按职责集中定义：不依赖正式消息类的消息前纯类型放入 `entity/puretype/`；依赖 `entity.messages` 正式消息类的消息后纯类型放入同级 `entity/puretype_after/`。两个包分别通过各自的 `__init__.py` 显式再导出；`entity.puretype` 不得直接、间接或仅在 `TYPE_CHECKING` 下依赖 `entity.messages` / `entity.puretype_after`，`entity.messages` 的模块级依赖不得反向导入后期包。前期包不得重新导出后期类型，不使用业务模块的 `model_rebuild` 补装配跨层依赖。
- **带方法/校验器的模型放业务模块。** 需要方法、`@field_validator` / `@model_validator` 校验器或业务逻辑的类不属于 pure type，应放在对应业务模块。

| 场景 | 位置 |
|---|---|
| 消息前纯类型（无方法，不依赖正式消息类） | `entity/puretype/` 包内对应子模块 |
| 消息后纯类型（无方法，依赖正式消息类） | `entity/puretype_after/` 包内对应子模块 |
| 带验证/转换/业务方法的模型 | 对应业务模块 |
| 工具类 / 枚举 | 按职责分散到各模块 |
| origin仓库自定义异常（含内部控制信号） | 异常定义包 `entity/error/`，按职责子模块定义，公共类型由包入口显式导出 |
| 项目级常量 | `entity/constant/` 包内对应职责子模块 |

新增纯数据类时先判断是否有方法；没有则按是否依赖正式消息类，放入 `entity/puretype/` 或 `entity/puretype_after/` 中合适的职责子模块，并在所属包的 `__init__.py` 中再导出。两个时期表示类型依赖顺序，不要求应用启动时手工安排导入。

### 异常集中定义

origin仓库所有自定义异常（含内部控制信号）只在异常定义包 `origin_agent/entity/error/` 定义；当前按 `abstract.py`、`entry.py`、`gateway.py`、`session_export.py`、`subagent.py`、`system.py`、`util.py` 划分职责。公共异常在 `__init__.py` 显式导出，调用方统一 `from entity.error import X`；私有 `_SourceUnavailable` 仅从 `entity.error.session_export` 显式导入，不公开。标准库与第三方异常继续从原来源导入。异常保留原 Exception 家族、构造与继承关系，不强行改 BaseModel，不改变抛出/捕获策略及快速失败语义。

`SessionExportError` 保持唯一类型，所有公共导出子类属于同一族。`system/agentspace/errors.py` 已删除，纯转发 `system/lifecycle_errors.py` 已删除，不保留旧路径兼容入口。异常不进入 easysave/typeref，本次存储 key 未变。用户须完整部署本包和全部调用方并重启，注意合并复制（含 fast仓库 force_init）不会自动清除旧文件；开发助手AI不操作 workspace。本次仅源码迁移与文档同步，未运行测试、实际导入、构建、校验或应用。详细规则见 `origin_agent/entity/error/DEV-README.md`。

### Application全局单例

所有需要维持全局生命周期的对象或者单例由Application实例直接或者间接持有

### 常量集中在 `entity/constant/` 包

项目级常量统一放在 `origin_agent/entity/constant/` 包内，业务模块内禁止散落魔法数字和硬编码字符串。常量按职责分布在子模块中，并由 `constant/__init__.py` 显式重新导出，保持 `from entity.constant import ...` 兼容。各子模块按版本、角色名、超时、I/O 上限、沙盒命名空间、上传、LLM、子 Agent、Cron、会话搜索等职责组织，新增常量放入对应职责子模块，并附中文注释说明用途与单位/取值含义。仅被单一函数私有使用、无复用价值的字面量除外。

## Windows 细节

- Python 命令是 `python`（非 python3）；原生可执行文件调用 `pnpm.cmd` 或 `npm.cmd`（由 `util/pkgmgr.py` 检测，优先 pnpm）；进程树终止用 `taskkill /T /F`；沙盒子进程用 `CREATE_NEW_PROCESS_GROUP`；`add_signal_handler` 不可用，回退 `signal.signal`。
