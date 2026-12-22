# desktop/ — 桌面启动器

独立 Electron 桌面壳负责配置编辑、Python环境准备、通过根 run.py 启动后端及展示后端Web前端，不维护第二套聊天界面。桌面对象由Electron主进程持有，不加入项目Application/System。

## 模块职责

| 模块 | 职责 |
|---|---|
| src/config-fields.json、field-defs.js | 十二项启动字段/中文文案、纯解析/校验/CLI生成 |
| src/config-manager.js | easysave JSON方案结构、投影、合并保存与启动配置 |
| src/main.js、preload.js | 窗口/托盘、单实例、IPC、统一异步退出与有限桥接 |
| src/launcher-controller.js | 唯一启动状态、取消/超时/退出裁决、端口准入、完成屏障 |
| src/backend-manager.js | 显式解释器执行run.py、真实结束、可销毁健康轮询 |
| src/python-runtime-manager.js | 发布资源、租约、诊断、独立Python/固定venv与成功记录 |
| src/runtime-env.js、owned-process.js | 环境隔离、真实spawn/close所有权、有界取消、脱敏日志 |
| renderer/config.js、log.js | 快照驱动的表单/日志，保留草稿和取消/错误操作 |
| runtime/release-spec.json | 唯一人工规格：uv0.9.8、CPython3.12.12、Windows x64、固定PyPI |
| runtime/requirements-runtime.in | 根requirements加pip/setuptools/wheel |
| runtime/requirements-win-x64.lock及meta | 开发者明确生成的完整锁与输入/产物摘要 |
| runtime/probe_environment.py | 隔离诊断，不导入origin/third或创建应用资源 |
| scripts/prepare-runtime-assets.ps1 | 固定uv与许可证、锁刷新、最小发布/开发资源 |
| scripts/prepare-frontend.ps1 | 复制已有前端产物，不构建前端或准备Python |

## 配置模型与编辑

config.py::Config是Python依据，config-fields.json是桌面唯一字段描述；二者人工同步，不为读取字段执行config.py。

| 字段 | 默认值 |
|---|---|
| workspace_path | workspace |
| fast_agent_space_path / slow_agent_space_path | fast_agent_space / slow_agent_space |
| agentspace_path_name / logs_path_name | agentspace / logs |
| mcp_config_path_name | mcp_config.json |
| gateway_host / gateway_port | 127.0.0.1 / 8765 |
| console_log | true |
| force_init / frontend_force_build | false / false |
| merge_concat_threshold | 50000 |

配置方案使用桌面壳绘制的选择菜单，方向键和 Home/End 移动焦点，Enter/Space 确认，Escape 返回触发按钮；停用状态沿用启动准入。没有已存方案时展示空状态，新建入口仍可用。布尔字段保留 HTML 复选框语义并使用桌面壳样式。

路径原样保存，不探测存在性或转换绝对/相对；由启动工作目录及config/run组合解释。端口1–65535，merge阈值非负安全整数；整数输入允许符号/首尾空白，不允许小数/指数/部分截断。持久化和IPC要求实际类型，不把字符串当bool/number。旧llm_*不进入表单/CLI，模型在应用内配置；Python路径是独立桌面设置。

field-defs共用selectKnownValues、parseFieldInput、validateConfigValues/assertConfigValues、formatFieldError、buildCliArgs。prepareLaunch合并默认、已存及临时覆盖并验证，CLI和网关连接使用同一有效值。页面即时校验后主进程再次校验，不能信任前端；不强加console_log=true。

配置沿easysave JSON顶层方案名、__root、`config, Config`、__value读取。缺文件列表为空，坏JSON/根类型/方案结构/已知字段类型明确失败；缺已知字段可补默认，方案缺失不能补造。新建同名拒绝，保存完整有效字段并保留其他方案、未知字段与节点；临时覆盖不写文件。直接JSON写入不承诺原子替换/跨进程事务，失败保留内存草稿但不回滚文件副作用；隐藏旧密钥不等于删除。

布尔CLI显式输出true/false；config接受大小写不敏感true/false、1/0、yes/no、on/off、y/n。console_log需值，force_init/frontend_force_build裸开关=true，省略不覆盖存储值。

## Python环境与安装布局

空Python路径使用桌面托管环境，仅用户点击启动才准备。非空手动路径只读诊断，要求Python3.12/x64与必要依赖，不安装或修改外部环境。没有系统/Conda解释器回退，不复制开发venv、不改全局PATH或注册Windows Python。

| exe同级路径 | 内容 |
|---|---|
| runtime/uv/ | uv.exe、MIT/Apache许可证 |
| runtime/release.json、requirements-win-x64.lock、support/probe_environment.py | 随包核对资源，探针在asar外 |
| runtime/python/ | uv管理的独立基础Python，子目录不猜测 |
| runtime/venv/ | 唯一固定项目环境，不带版本/hash/UUID |
| runtime/cache/{uv,python,pip}/、runtime/tmp/ | 下载/依赖缓存与临时文件 |
| runtime/state.json | schemaVersion=2成功记录，安装根、解释器/前缀/基础路径、版本、平台、架构、readyAt |
| runtime/prepare.lock | 覆盖准备和后端整个运行活动的租约 |

state严格限定venv及venv/Scripts/python.exe，不保存environmentKey/generationId/发布hash。先真实探测目录写入，拒绝不可写、链接/junction或越界，不自动提权/改ACL/转AppData。TEMP/TMP/TMPDIR和默认pip/uv缓存指向内部；此约定不构成Electron或第三方程序的完整文件沙盒。

安装子进程清理继承UV_*后设置UV_NATIVE_TLS=true，使用Windows信任库；不关闭证书或主机名检查、不导入证书。SSL_CERT_FILE/DIR仍可覆盖默认信任，不改变后端或系统环境。失败保留真实原因，不重试latest/PATH解释器或自动安装编译器；允许可信纯Python依赖隔离构建，不宣称全部构建工具完全可复现。

## 状态、取消与退出

backend:launch先校验配置/准入，返回accepted/attemptId只表示接受。get-state和status共享revision、attemptId、status、phase、canLaunch、canCancel、pythonPath、errorCode、detail；页面忽略旧revision，接受应答不覆盖先到失败。preload不开放任意命令/文件写入。

| 状态 | 约束 |
|---|---|
| idle/stopped/cancelled | canLaunch=true才可新启动 |
| preparing | preflight、下载Python、创建环境、安装依赖、诊断；不占健康等待预算 |
| starting | 环境就绪、端口检查、spawn成功后开始120秒健康等待 |
| running | 当前starting、无终止意图、进程仍活跃且健康代际匹配才开会话窗 |
| cancelling | 先登记terminationIntent、废弃健康回调，再停止并等待真实工作 |
| setup_failed | 环境失败，真实清理结束后才可重试 |
| crashed/timeout | 后端失败或未就绪；超时先停后端，再允许重试 |

完成屏障含准备链、端口探测、后端close、健康请求close、租约释放。迟到健康成功、短命进程续体或取消导致退出均不能覆盖终态。OwnedProcess.cancel共用首次调用起10秒观察预算，taskkill最多5秒，固定绝对taskkill.exe与参数，不拼shell。失败/超时保留任务、真实进程和租约，包装Promise完成不能代替释放；脱离进程树的后台任务不由直接子close证明。

窗口X只隐藏，准备继续；托盘退出、backend:kill、before-quit走同一shutdown。清理失败保留壳和日志，可再次显式退出复查，不称作后端优雅业务停机。日志每行16KiB、错误尾64KiB、界面2000行，textContent展示并脱敏；不伪造百分比或倒计时。

## 诊断、成功提交与恢复

探针通过Python -I -B执行，64KiB内单JSON，退出码/errorCode一致：0成功、10缺包、11版本、12前缀、13位数、70内部错误。成功state存在则按记录版本离线诊断并复用；任何诊断/解释器/spawn/JSON/信号失败明确报错，不自动重建。手动环境与基础环境失败不自动重装，新建最终失败不循环安装。

state用同目录临时文件原子替换。仅能清理本次排他创建、未成功提交且真实进程已结束的venv。发替换前标preserve，替换在途/完成后的取消只阻止启动，不能删可能已被state引用的目录；不把原子替换称为断电持久化。

成功环境不因锁、发布规格或路径变化自动升级/另建；随包摘要仍检查完整性。安装根移动明确拒绝，用户退出所有进程后自行处理旧venv/state再准备。旧schema1拒绝自动迁移，未知格式失败；无state但已有venv拒绝认领/覆盖；不扫描/使用/删除旧runtime/envs。

prepare.lock排他创建，记录schemaVersion/attemptId/pid/installRoot/startedAt/token，释放核对自身身份。发布先.runtime-assets.lock后同一runtime租约。强杀遗留锁不按时间/PID猜删，须用户确认进程结束后处理日志中的精确路径。端口预检用独占bind，释放到后端bind仍有竞态；HTTP200没有启动令牌，不能宣称强身份健康认证。

## 开发与发布要求

以下命令仅供开发者在desktop目录执行，开发助手AI不代跑：

1. 首次或依赖/规格变化，`pnpm.cmd run runtime:lock`明确联网核对uv、准备基础Python、生成完整带hash锁及meta，不使用开发环境或freeze替代。
2. `pnpm.cmd run prepare:dev`部署核对后的运行资源；`pnpm.cmd start`只启动Electron，点击启动才准备项目环境。
3. 先按项目运行时流程准备前端产物，再`pnpm.cmd run build`依次prepare:runtime、prepare:frontend、Windows x64打包。普通准备拒绝缺失/陈旧锁，不偷偷重新解析。
4. 准备/刷新/打包前退出全部桌面实例，操作串行，不能并行共享builder输出。

输入摘要按requirements.txt、requirements-runtime.in、release-spec.json顺序拼标签UTF8无BOM、NUL、原始字节、NUL，再SHA-256，不归一化换行。meta的inputSha256/lockSha256必须与实际匹配。固定官方GitHub Release归档先验.sha256，许可证同tag；.NET流式SHA-256，失败非零退出。

互联MCP的 `mcp==1.26.0` 来自根 requirements.txt。用户须在 desktop 目录用上述 `pnpm.cmd run runtime:lock` 重新生成 Windows x64 锁及 meta，再准备运行时或打包，并验证新环境能同时使用对外 MCP 和既有 MCP 客户端。不要手改生成锁或输入摘要。

发布白名单复制.runtime-staging/runtime最小资源，不分发开发Python/venv/cache/state/租约；release-spec另放asar。默认不复制check_env.py和SOUL.md。custom_mods复制到exe同级，保留结构/元数据/关联资源，只排除.git、__pycache__、pyc，不预渲染。升级/卸载/移动前退出并备份配置、会话及业务数据，不能因未列extraFiles就承诺永久保留。

维护时同步配置JSON、协议、准备脚本和打包资源，围绕状态/所有权直接更新本文。运行验收由用户覆盖干净Windows、污染环境、离线复用、取消/退出竞态、锁/损坏记录、搬路径、端口占用、中文长路径和有限资源失败；文档不将源码审阅视作验收通过。
