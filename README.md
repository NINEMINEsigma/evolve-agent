# Evolve Agent

一个具备自我代码进化能力的人工智能代理.Agent 在运行时通过工具链读取自身源码副本、修改进化目标、验证并触发 **fast-slow 热交换**——编排器自动备份当前版本并替换为新代码, 重启后以进化后的形态继续运行.若进化后运行异常, 系统会自动进入 fallback 模式, 由备份修复当前副本.

## Windows 桌面端

桌面安装包默认自动准备Python环境：Python路径留空，点击“启动”后，随包uv会在**安装目录内部的`runtime/`**下载固定Python并安装本应用依赖。用户无需预装Python、Conda或uv；只管理唯一固定的`runtime/venv/`，已有成功环境后续离线诊断并复用，不因依赖、工具链或发布资源变化自动升级、迁移或另建。安装与下载缓存、安装临时文件均在内部，不修改系统PATH、不注册全局Python，也不会找不到时改装到AppData。

请选择可写的安装目录；受保护的Program Files目录可能无法准备环境。首次准备需要联网，界面显示安装阶段和日志，支持取消启动。关闭窗口只隐藏，真正退出请使用托盘菜单；清理未确认时会保留锁并禁止再次启动。手动填写Python绝对路径属于高级选项，只检查其兼容性，不替该外部环境安装依赖。

手动移动安装目录后由用户自行负责旧环境：启动器会明确报错，不自动迁移或另建。确需重建时，退出全部相关进程，自行检查并删除安装目录的`runtime/venv/`及对应`runtime/state.json`，再点击启动。旧版多环境state也需要人工处理，不会自动转换或删除旧`runtime/envs/`。没有成功记录但已有未知venv目录时，同样提示用户检查，禁止覆盖。不能把普通开发venv复制给其他机器作为独立Python。更新、移动、卸载前请退出全部进程并备份配置和会话。异常退出留下的`runtime/prepare.lock`须先人工确认相关进程已结束，再按日志精确处理；启动器不会凭PID或时间自行删锁。

从源码开发桌面端时，在`desktop/`由开发者亲自依次运行`pnpm.cmd run runtime:lock`、`pnpm.cmd run prepare:dev`，再用`pnpm.cmd start`打开启动器。发布构建前还须按既有流程准备前端产物，再执行`pnpm.cmd run build`。普通构建拒绝缺失或过期的依赖锁，不隐式更新依赖；上述准备/打包操作须串行并先退出桌面实例。详细步骤与验收见[桌面开发文档](desktop/DEV-README.md)。

当前桌面支持基线为Windows x64、uv0.9.8和CPython3.12.12。源码改造已完成，发布锁、运行资源、安装包与实际运行验收仍需开发者准备，静态审阅不代表安装包已经可用。

## 源码部署的环境要求

- Python 3.10+
- pnpm 或 npm（前端构建依赖, 优先 pnpm, 不存在时回退 npm）
- Windows 上需确保 `pnpm.cmd` 或 `npm.cmd` 在 PATH 中
- Windows x64 的 `SearchFiles` / `Grep` 高性能路径已随项目内置 `ripgrep`, 无需额外安装 `rg`; 其他平台不作为内置 `ripgrep` 保障范围

## 安装

克隆仓库并拉取子模块：

```bash
git clone <repo-url> --recurse-submodules
git submodule update --init --recursive
```

安装 Python 依赖：

```bash
pip install -r requirements.txt
```

## 快速启动

```bash
# 交互式创建或选择配置
python run.py

# 使用 rich TUI 向导选择/编辑配置（分组面板 + 字段校验）
python run.py --interactive

# 加载已保存的配置键
python run.py --load <config_key>

# 保存当前命令行参数为新配置键
python run.py --save <config_key> --llm_model deepseek-v4-flash

# 强制重新初始化 workspace（首次运行或需要重置时）
python run.py --load <config_key> --force_init
```

`--interactive` 模式提供基于 `rich` 的可视化配置向导：列出已有 profile 供选择, 按分组（审批模型 / Workspace / 网关 / 运行时）逐项编辑, 内置字段校验（端口范围、温度区间、枚举值等）, 编辑完成后可选择是否保存.CLI 参数可与 `--interactive` 组合使用, 作为各字段的初始覆盖值.

启动后WebPage URL将被打印在启动日志的末尾.

### 常用 CLI 参数

## 配置项

`config.py` 中的主要字段与默认值：

| 字段 | 默认值 | 说明 |
|------|--------|------|
| `gateway_host` | `127.0.0.1` | Web 网关地址 |
| `gateway_port` | `8765` | Web 网关端口 |
| `console_log` | `True` | 是否在控制台输出日志 |
| `force_init` | `False` | 强制重新初始化 workspace |
| `frontend_force_build` | `False` | 强制重新构建前端（跳过签名缓存） |
| `workspace_path` | `workspace` | workspace 根目录 |
| `fast_agent_space_path` | `fast_agent_space` | fast 副本目录 |
| `slow_agent_space_path` | `slow_agent_space` | slow 副本目录 |
| `agentspace_path_name` | `agentspace` | agent 工作目录名 |
| `logs_path_name` | `logs` | 日志目录名 |
| `mcp_config_path_name` | `mcp_config.json` | MCP 配置文件名 |
| `merge_concat_threshold` | `50000` | 会话合并摘要截断阈值 |

> `--load` / `--save` / `--interactive` 三者互斥.无参数时交互式提示输入配置键.

> 审批模型（脱手模式）通过前端「模型配置」抽屉选择一个已有 LLM Profile 作为审批 Profile，无需在启动配置中设置。

## 进化流程

在对话中, agent 可通过对fork空间的变更完成自我进化

验证通过后 agent 以退出码 `-1` 退出, `run.py` 自动执行 slow→fast 交换并重启.前端在检测到 `build_hash` 变化时会自动刷新.

> 实际进化修复案例可参考[导出会话](.docs/c10b894cd4c1_2026-08-09-16-53-02.html), 其中展示了 agent 在运行时自主定位并修复多模态图片传递丢失等 bug 的完整过程.

## 扩展机制

DEV 文档和 README（包括 `custom_*` 目录自身的 README）只说明扩展机制、公共接口与通用约定，不登记这些目录当前提供的具体工具、客户端、钩子或模型，也不记录其专属参数、协议、行为与验收信息。下列示例仅用于说明接口，不代表实际扩展清单。

### custom_tools

在 `custom_tools/` 目录下编写 `.py` 文件, 声明模块顶层固定名称 `TOOLSET = BaseToolSet(...)`, 其中持有 `TypedTool[S]` 实例; 启动时由 AST 扫描顶层 `TOOLSET` 自动发现并注册（`abstract/tools/discover.py`）.

**发现规则**：

- 递归扫描 `custom_tools/` 下所有 `.py`（支持子目录, 如教学路径 `<package>/<module>.py`）.
- 仅识别**模块顶层**的 `TOOLSET` 声明, 一个模块只能声明一个; 函数体内的注册不会被识别.
- 退役协议直接失败: 顶层 `register_tools` 函数、`registry.register()` 顶层调用、`abstract.tools.ui_event_router` 导入与导入期注册都会让发现终止.
- 跳过文件名以 `_` 开头的文件（如教学文件名 `_shared.py`, 用作共享逻辑）、`__init__.py` 与 `registry.py`.
- 沙盒命名空间 `custom_tools:` 对 agent 只读.

**`TypedTool[S]` 主要参数**（模块级 `TOOLSET` 中的每个工具实例）:

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `name` | `str` | — | 工具唯一名称 |
| `state_type` | `type[S]` | — | 具体状态模型类；无状态工具为 `type(None)` |
| `toolset` | `str` | — | 工具集分类，由扩展自行命名; 必须与所属 `BaseToolSet.name` 一致 |
| `schema` | `dict` | — | OpenAI 格式, 含 `description`（英文）与 `parameters` |
| `is_async` | `bool` | `False` | 为 `True` 时工具主体与后处理用 `async def`, 由事件循环 await |
| `danger_level` | `ToolDangerLevel` | `safe` | `safe`/`write`/`dangerous`/`critical`; `dangerous` 及以上需审批, `critical` 只能由用户亲自批准 |
| `availability` | `ToolAvailability` | `EVERY` | 可用范围: `MAIN`(主 agent) / `SUBAGENT`(子 agent) / `MULTI_AGENT` / `TASKAGENT` / `EVERY`(全部) |
| `accepts_following_calls` | `bool` | `True` | 同批后续调用接收声明; `False` 时同一模型响应中其后的 tool calls 在审批与执行前视为未发生 |
| `no_timeout` | `bool` | `False` | 长阻塞工具设为 `True` |

**四阶段方法**（定义在工具实例上, 每次调用由工厂创建独立的 `TypedToolExecution[S]`）:

- `before_handle(execution)` — 工具调用前, 在审批通过后、主体之前准备本次调用（默认空实现）.
- `handle(execution) -> ToolHandlerResult[S]` — 工具主体，显式返回output及可选具体state（抽象方法，必须实现）。
- `after_handle(execution) -> ToolPostprocessEffect` — 工具调用后处理, 仅在结果提交 History 后执行（默认空效果）.
- `BaseToolSet.preheat()` — 工具集注册时对每个声明执行一次的可用性检查, 不启动重量资源.

工具对象在导入期只创建无连接、无 Application 查询的实例; 需要在执行时取运行时服务, 通过 `execution.context.app.get_system(...)` 取得.

**结果辅助函数**（`util/tool_results.py`）：

- `output_from_data(data: JSONObject)` — 将普通数据包装为结构化数据块，仅在模型/传输边界编码。
- `error_output(message, **extra)` — 生成明确错误标志及结构化诊断。
- 原样文字/媒体直接构造 `ToolOutput(blocks=(...))`。旧业务辅助tool_result/tool_error仍可产生字典，但不能直接充当handle返回值；旧媒体特殊字段协议已移除。

**完整示例**：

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
                        "target_lang": {"type": "string", "description": "Target language code.", "default": "en"},
                    },
                    "required": ["text"],
                },
            },
            danger_level=ToolDangerLevel.safe,
            availability=ToolAvailability.EVERY,
        )

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        args = execution.arguments
        text = args["text"]
        target = args.get("target_lang", "en")
        # ... 翻译逻辑 ...
        return ToolHandlerResult[None](
            output=ToolOutput(blocks=(TextBlock(text=f"[{target}] {text}"),))
        )


TOOLSET = BaseToolSet(name="custom", tools=(TranslateTool(),))
```

> 工具 schema 的 `description` 用英文, 紧邻其上的注释用中文. 上面的工具仅为接口教学示例, 不代表当前已安装扩展.

有状态工具使用具体BaseModel并令handle/after共用同一泛型，状态只属于单次调用；错误结果不能携带状态。正式媒体可以和文字、StructuredDataBlock混合返回，不需要Base64 JSON正文。History正常保存使用v3，v1/v2只读解码后在内存转换；旧key保留冻结快照。升级须备份会话、配套更新全部工具扩展及前后端并重启；回滚旧软件不能读取v3新增消息，完整回滚须恢复升级前备份。

### custom_llm_client

在 `custom_llm_client/` 目录下编写 `.py` 文件, 暴露 `create_llm_client(runtime_context, profile)` 工厂函数, 返回 `BaseLLMClient` 子类实例.启动时由 `abstract/llm/loader.py` 动态加载.

```python
from abstract.llm.client import BaseLLMClient

class MyClient(BaseLLMClient):
    async def chat(self, messages, tools=None, response_format=None, character=""):
        ...
    async def chat_stream(self, messages, tools=None, response_format=None, character=""):
        ...

def create_llm_client(runtime_context, profile=None):
    return MyClient(...)
```

### custom_models

放置 `.gguf` 模型文件, 可作为审批模型加载.配置项 `approval_model` 指向该目录下的模型文件名.

### custom_hooks

`custom_hooks/` 下文件名不以 `_` 开头的 `.py` 脚本在启动时自动加载.每个脚本必须定义 `hook_tag_name(**kwargs)`（返回标签字符串, 用于生成 `<|im_{tag}_start|>` / `<|im_{tag}_end|>` 标记）, 并至少定义 `hook_message` 或 `hook_fixator` 之一：

- `hook_message`：返回**非持久化**上下文, 仅追加到最新一轮 `UserMessage` 末尾, 不写入历史记录, 下一轮即失效.
- `hook_fixator`：返回**持久化**上下文, 追加到磁盘历史与内存历史, 后续轮次仍保留.标签格式为 `<|im_{tag}_fixator_start|>` / `<|im_{tag}_fixator_end|>`.

两个函数均以关键字形式接收 `session_id`、`workspace`, 并可通过 `kwargs["runtime_ctx"]` 获取 `RuntimeContext` 单例.

完整编写指南见[上下文扩展块hook说明](custom_hooks/README.md).

### skills

运行时 `skills/` 目录用于存放技能.

`pre-skills/` 目录是推荐并且兼容的技能, 初次运行时如果没有skills目录会自动拷贝.

### MCP

配置文件位于 agentspace 目录下, 默认路径 `workspace/agentspace/mcp_config.json`（文件名由 `mcp_config_path_name` 配置项控制）.`mcp` Python 包为可选依赖, 未安装时自动跳过.支持 stdio 与 HTTP/SSE 传输：

```json
{
  "filesystem": {
    "command": "npx",
    "args": ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"],
    "env": {},
    "timeout": 120,
    "connect_timeout": 60
  },
  "remote_api": {
    "url": "https://example.com/mcp",
    "headers": {"Authorization": "Bearer sk-..."}
  },
  "sse_server": {
    "url": "http://localhost:8000/sse",
    "transport": "sse"
  }
}
```

每个条目以名称为键, 必须包含 `command`（stdio）或 `url`（HTTP/SSE）.可选字段：`args`、`env`（环境变量, 支持 `${VAR}` 插值）、`headers`、`timeout`（工具调用超时）、`connect_timeout`（连接超时）、`enabled`（设为 `false` 可临时禁用）.`MCPSystem` 在启动时按配置连接所有 server 并由 `MCPCore` 注册其远程工具（`component/mcp_tools.py` 只以顶层 `TOOLSET` 声明管理工具 `MCPRefresh`）.配置文件不存在时自动创建空配置, agent 可通过 `ws:` 命名空间编辑后调用 `MCPRefresh` 工具热重载, 无需重启.
