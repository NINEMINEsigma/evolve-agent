# Evolve Agent

Evolve Agent 是一个具备代码进化能力的 AI Agent 运行时。项目 Agent 可以在授权沙盒中修改 **slow 仓库**，验证通过后请求进化；启动入口会备份当前 **fast 仓库**、提升 slow 仓库并重启。若运行副本异常退出，**fallback 仓库**可以接管修复。

项目提供 Web 界面，集成交互式工具调用、多 Agent 协作、多模态会话、长期任务和扩展机制。

## 核心能力

- **代码进化与故障修复**：通过 `fork:` 修改进化目标，验证后执行 fast → fallback 备份和 slow → fast 提升；运行异常时由 fallback 修复 fast。
- **工具与沙盒**：提供文件、Shell、LSP、浏览器、定时任务等工具，并通过逻辑命名空间限制项目 Agent 的文件访问范围。
- **多 Agent 协作**：支持普通主会话、多 Agent 主会话、独立子 Agent 和一次性临时 Agent。
- **会话与多模态**：保存正式 History，支持图片、音频、视频、上下文压缩、会话旋转、分支、合并与离线导出。
- **审批与目标模式**：提供手动、脱手和 YOLO 三种审批模式；目标模式可关联 TODO，并在会话空闲时继续执行。
- **可扩展架构**：支持自定义工具、上下文钩子、功能指导、技能、MCP 和多种 LLM 客户端。

## 进化如何工作

1. `run.py` 不直接运行 `origin_agent/`，而是初始化并运行 fast 仓库，默认位于 `workspace/fast_agent_space/`。
2. fast 模式中的项目 Agent 通过 `fork:` 读写 slow 仓库，默认位于 `workspace/slow_agent_space/`。
3. 修改通过正式验证后，项目 Agent 请求进化。当前进程以约定退出码结束，`run.py` 先将 fast 备份到 fallback，再将 slow 提升为 fast 并重启。
4. fast 异常退出时，启动入口可运行 fallback，由它修复指定的 fast 修复目标后再次启动。

这里的“热交换”是**复制运行副本并重启进程**，不是同进程代码热加载。备份和提升采用合并复制，目标目录中的独有文件不会被自动清除。

## 从源码运行

### 环境要求

- Python 3.10+
- pnpm 或 npm，用于构建 Web 前端；优先使用 pnpm，不可用时回退 npm
- Windows 上需确保 `pnpm.cmd` 或 `npm.cmd` 位于 `PATH`
- 首次安装依赖和构建前端时需要联网

Windows x64 的 `SearchFiles` / `Grep` 高性能路径已内置 ripgrep，无需单独安装 `rg`。

### 安装

```bash
git clone --recurse-submodules <repo-url> evolve-agent
cd evolve-agent
git submodule update --init --recursive
python -m pip install -r requirements.txt
```

### 首次启动

```bash
python run.py --force_init
```

启动入口会准备运行副本，并在 fast 仓库内安装、构建前端。启动日志会输出 WebPage URL；默认网关地址为 `http://127.0.0.1:8765`。

打开 Web 界面后，在「模型配置」Tab 中创建并选择 LLM Profile。内置客户端包括：

- `openai_client`：Chat Completions
- `responses_client`：Responses API
- `anthropic_client`：Anthropic
- `lmstudio_client`：LM Studio

模型、人格和审批 Profile 均在应用内配置，不属于 `run.py` 的启动参数。

> **谨慎使用 `--force_init`**：它会删除并重建 slow 与 fallback 仓库，同时合并覆盖 fast 仓库；fast 中独有的文件仍会保留。重置或升级前请备份进化成果、配置、会话和业务数据。

### 常用命令

```bash
# 使用默认启动配置
python run.py

# 打开 rich TUI，选择或编辑启动配置
python run.py --interactive

# 加载已保存的配置
python run.py --load my-config

# 保存一组启动配置并启动
python run.py --save my-config --gateway_host 127.0.0.1 --gateway_port 8765

# 临时覆盖已加载配置，强制重新构建前端
python run.py --load my-config --frontend_force_build

# 重置运行副本；请勿把 force_init 长期保存为 true
python run.py --load my-config --force_init
```

`--load`、`--save` 和 `--interactive` 三者互斥。无参数启动不会提示输入配置键，而是使用默认配置和显式 CLI 覆盖值。

布尔参数支持 `true/false`、`1/0`、`yes/no`、`on/off` 和 `y/n`；`--force_init`、`--frontend_force_build` 可省略值，表示 `true`。

## 启动配置

启动配置由 [`config.py`](config.py) 定义，可通过 CLI 或 `--interactive` 保存到被 Git 忽略的 `config.json`。结构示例见 [`config.json.example`](config.json.example)。

| 字段 | 默认值 | 说明 |
| --- | --- | --- |
| `console_log` | `true` | 是否向控制台输出日志 |
| `workspace_path` | `workspace` | 运行时根目录 |
| `fast_agent_space_path` | `fast_agent_space` | fast 仓库目录名 |
| `slow_agent_space_path` | `slow_agent_space` | slow 仓库目录名 |
| `agentspace_path_name` | `agentspace` | 工作空间目录名 |
| `logs_path_name` | `logs` | 日志目录名 |
| `mcp_config_path_name` | `mcp_config.json` | MCP 配置文件名 |
| `gateway_host` | `127.0.0.1` | Web 网关监听地址 |
| `gateway_port` | `8765` | Web 网关端口 |
| `merge_concat_threshold` | `50000` | 会话合并时直接拼接摘要的字符阈值 |
| `force_init` | `false` | 启动时重新初始化运行副本 |
| `frontend_force_build` | `false` | 忽略前端构建签名缓存并强制构建 |

## Windows 桌面端

[`desktop/`](desktop/) 提供独立的 Electron 启动器，用于编辑启动配置、准备 Python 环境、管理后端生命周期并展示同一套 Web 前端。

- 当前基线为 **Windows x64、CPython 3.12.12、uv 0.9.8**。
- Python 路径留空时，启动器在安装目录的 `runtime/` 内准备独立 Python 和唯一固定的 `runtime/venv/`，无需预装 Python、Conda 或 uv。
- 首次准备需要联网，并请选择可写安装目录；启动器不修改系统 `PATH`，不注册全局 Python，也不会自动改装到 AppData。
- 已有成功环境可离线诊断并复用，不会因依赖锁或发布资源变化而自动升级、迁移或另建。
- 手动填写 Python 绝对路径属于高级选项：仅诊断 Python 3.12 x64 及依赖兼容性，不修改该外部环境。
- 关闭窗口只会隐藏到托盘；真正退出请使用托盘菜单。

移动安装目录、处理遗留锁、重建环境以及开发打包均需按专门流程操作，详见[桌面开发文档](desktop/DEV-README.md)。

## 目录说明

以下运行目录使用默认配置名：

| 路径 | 用途 |
| --- | --- |
| `origin_agent/` | origin 仓库，正式源码的唯一持久化真相源 |
| `workspace/fast_agent_space/` | fast 仓库，当前运行副本 |
| `workspace/slow_agent_space/` | slow 仓库，项目 Agent 的进化目标 |
| `workspace/.fallback/` | fallback 仓库，备份运行体和修复入口 |
| `workspace/agentspace/` | 工作空间，项目 Agent 的通用文件与资源目录 |
| `workspace/sessions/` | 会话索引、History、目标和用量等持久化数据 |
| `workspace/logs/` | 运行日志与 `evolution.status` |
| `custom_tools/` | 自定义工具扩展 |
| `custom_hooks/` | 上下文钩子扩展 |
| `custom_mods/` | 按需加载的功能指导 |
| `pre-skills/` → `skills/` | 预置技能源与首次启动生成的运行技能目录 |
| `third/` | 只读 Git 子模块 |
| `desktop/` | Electron 桌面启动器 |

`workspace/` 中的代码是生成或进化得到的运行副本。常规源码开发应修改 `origin_agent/`，不要直接编辑 fast、slow 或 fallback 仓库。

## 扩展机制

| 扩展点 | 入口与用途 | 文档 |
| --- | --- | --- |
| 自定义工具 | 在 `custom_tools/` 中声明模块顶层 `TOOLSET`，启动时通过 AST 发现、注册和预热 | [工具扩展说明](custom_tools/README.md) |
| 上下文钩子 | 通过 `hook_message`、`hook_fixator` 返回 `ContextExtensionBlock`，可选实现 `hook_system_prompt` | [Hook 编写指南](custom_hooks/README.md) |
| 功能指导 | 在 `custom_mods/<name>/` 中提供 `MOD.md` 与元数据，通过 `RecallMod` 或关键词加载 | [功能指导文档](custom_mods/DEV-README.md) |
| 技能 | 在 `skills/` 中提供技能；目录不存在时，首次启动从 `pre-skills/` 复制 | [总体开发文档](DEV-README.md) |
| MCP | 默认编辑 `workspace/agentspace/mcp_config.json`，支持 stdio、HTTP 和 SSE；可通过 `MCPRefresh` 热重载 | [抽象层与 MCP](origin_agent/abstract/DEV-README.md) |
| LLM 客户端 | 在「模型配置」Tab 管理 Profile、请求参数和全局模型引用 | [客户端文档](origin_agent/llm_clients/DEV-README.md) |

`custom_models/` 目前仅是保留的 `.gguf` 模型目录，没有运行时自动接入。

<details>
<summary>自定义工具最小示例</summary>

```python
from abstract.tools.tool import BaseToolSet, TypedTool, TypedToolExecution, ToolHandlerResult
from entity.messages import TextBlock
from entity.puretype import ToolAvailability, ToolDangerLevel
from entity.puretype_after import ToolOutput


# 将给定文本翻译为目标语言
class TranslateTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            name="translate",
            state_type=type(None),
            toolset="custom",
            schema={
                # 将给定文本翻译为目标语言。
                "description": "Translate the given text into the target language.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "The text to translate."},
                        "target_lang": {
                            "type": "string",
                            "description": "Target language code.",
                            "default": "en",
                        },
                    },
                    "required": ["text"],
                },
            },
            danger_level=ToolDangerLevel.safe,
            availability=ToolAvailability.EVERY,
        )

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        text = execution.arguments["text"]
        target = execution.arguments.get("target_lang", "en")
        # 在这里调用实际翻译服务。
        return ToolHandlerResult[None](
            output=ToolOutput(blocks=(TextBlock(text=f"[{target}] {text}"),))
        )


TOOLSET = BaseToolSet(name="custom", tools=(TranslateTool(),))
```

该示例仅演示接口，不代表已安装的扩展。危险等级、可用范围、有状态工具和结果类型等完整约定见[工具扩展说明](custom_tools/README.md)。

</details>

## 安全与数据注意事项

- 默认网关仅监听 `127.0.0.1`。互联 MCP 面向可信内网且不要求令牌，不要把服务直接暴露到不受信网络。
- 沙盒权限属于标准文件 API 的逻辑授权，不是操作系统 ACL，也不授权通过 Shell 绕过边界。
- YOLO 模式会免除包括 `critical` 工具在内的确认。请仅在理解风险时使用，并谨慎审查自定义工具、钩子和 MCP 服务。
- 升级、重置、移动或卸载前，请退出相关进程并备份启动配置、LLM Profile、会话、工作空间和进化成果。
- 合并复制不会清除目标侧旧文件；部署涉及删除或迁移的版本时，需要有针对性地处理残留。

## 开发文档

- [总体架构与模块地图](DEV-README.md)
- [项目术语表](DEV-glossary.md)
- [Agent Loop 类关系与所有权](DEV-class_relationships.md)
- [桌面启动器](desktop/DEV-README.md)
- [前端架构](origin_agent/frontend/DEV-README.md)
- [开发辅助工具](dev_helpers/README.md)

实际的进化修复过程可参考这份[导出会话](.docs/c10b894cd4c1_2026-08-09-16-53-02.html)，其中记录了项目 Agent 定位并修复多模态图片传递问题的过程。
