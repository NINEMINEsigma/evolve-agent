# Custom Hooks — 上下文扩展

`custom_hooks/` 是 Evolve Agent 的上下文扩展点。Loop首次需要消息扩展或钩子系统提示词时加载合法Python钩子，声明按实例缓存。消息回调在既定消息构造或重新生成入口收集，将结果附加到对应用户消息末尾；可选的 `hook_system_prompt` 则在每次系统提示词组装时单独收集为独立system消息，不刷新消息扩展。

本文只描述钩子接口、调用机制与通用约定，不登记当前目录中的具体钩子或其专属内容。下列文件名和内容均为独立教学示例，不代表已安装扩展。

---

## 第一次运行

1. 在 `custom_hooks/` 下新建一个 `.py` 文件，文件名不要以下划线开头。
2. 实现 `hook_tag_name` 和 `hook_message`（或 `hook_fixator`）。
3. 启动或重启 `python run.py --load <config_key>`。
4. 发送一条消息，观察 LLM 是否收到了你附加的上下文。

最小教学示例（假设文件名为 `custom_hooks/my_first_hook.py`）：

```python
from datetime import datetime


def hook_tag_name(**kwargs) -> str:
    return "turn_time"


def hook_message(session_id: str = "", workspace: str = "", **kwargs) -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
```

如果当前只有这一个 hook，用户发送 `"现在几点了"` 时，实际发给 LLM 的内容会变成：

```text
现在几点了
<|im_turn_time_start|>2026-07-05 12:00:00<|im_turn_time_end|>
```

---

## 后续如何运行

- Loop首次收集消息扩展或系统提示词时，`origin_agent/entry/agent_support/messages.py` 扫描 `custom_hooks/*.py` 并加载合法hook，以 `MessageHookDefinition` 按Loop实例缓存回调声明；返回的系统提示词文本不跨组装缓存。
- 新增、修改或删除 hook 后，需要**重启**进程才能生效（加载结果按 loop 实例缓存在进程内存中）。
- 不需要手动注册，也不需要修改核心源码。
- 加载失败以 ERROR 级别记录文件名并跳过该模块；消息回调收集失败以 WARNING 级别记录对应 tag。钩子系统提示词的执行异常沿现有请求边界传播，详见下节。

---

## 如何修改

### 必备函数

每个 hook 脚本必须定义：

- `hook_tag_name(...)` —— 返回一个字符串标识符，用于生成标签 `<|im_{tag}_start|>` / `<|im_{tag}_end|>`。
- `hook_message(...)` 或 `hook_fixator(...)` 至少一个 —— 返回要附加的上下文字符串。

### 推荐签名

```python
def hook_tag_name(**kwargs) -> str:
    ...


def hook_message(session_id: str = "", workspace: str = "", **kwargs) -> str:
    runtime_ctx = kwargs.get("runtime_ctx")
    ...
```

调用方会优先以关键字参数形式调用：`fn(session_id=..., workspace=..., runtime_ctx=...)`。因此推荐用默认参数 + `**kwargs` 接收 `runtime_ctx`。

旧的两参数签名 `def hook_message(session_id, workspace)` 仍然兼容：仅关键字参数绑定失败时回退到两位置参数调用；函数内部抛出的TypeError不会再次调用该函数。

### 可选的钩子系统提示词

合法消息hook可以额外实现 `hook_system_prompt(session_id: str = "", workspace: str = "", **kwargs) -> str`，返回解释该hook的常态说明。旧hook不需要补写；仅定义此函数而没有必备消息契约的文件仍不会加载。

调用方沿用上述关键字参数和两位置参数兼容规则：`runtime_ctx` 通过关键字传入，`workspace` 是 `RuntimeContext.workspace`。普通主会话、随意聊聊和普通子Agent传自身session_id；多Agent全部参与者传当前主会话session_id，不另传角色参数。普通子Agent取得说明不表示其用户消息开始收集message/fixator回调；临时Agent保持无系统提示词，也不会因本契约加载hook。

该函数必须是无副作用的同步文字构造，不更新计时、首次标记、History或外部文件，不调用 `hook_message` / `hook_fixator` 获取说明。系统提示词组装也可能由只读上下文入口调用，不保证与实际模型HTTP请求一一对应；Provider/SDK重试复用已构造请求，不再次收集。收集器不提供阻止扩展自身副作用的运行时隔离。

返回值及错误策略：

| 情况 | 行为 |
| --- | --- |
| 未定义函数 | 兼容旧hook，不追加说明 |
| 返回None、空串或全空白字符串 | 不追加说明 |
| 返回非空str | 去掉首尾空白，按文件名顺序各自作为独立system消息；不合并或去重正文 |
| 属性存在但不可调用（包括显式None），或被识别为异步函数 | 定义错误，沿原加载边界记录ERROR并跳过整个模块 |
| 返回数字、布尔、列表、对象或awaitable | 抛含文件名和hook_system_prompt的TypeError，不转字符串、不等待；返回的原生coroutine在拒绝前关闭 |
| 回调执行抛异常 | 不在说明收集器内捕获、重试或伪装空说明，沿原异常类型和现有请求/生命周期边界传播 |

不支持无参调用兜底或异步说明协议。普通主会话沿现有预处理错误展示，多Agent说明异常从request_provider传播并终止该次级联，普通子Agent沿现有run异常与finally收尾；各自错误界面不承诺相同。

说明收集器完全不调用tag/message/fixator回调，也不套用户消息后缀标签。说明应自行标明解释对象及采集边界；它不写入History、不改变动态后缀的可见性，也不修复多Agent既有动态后缀发送缺口。新增或修改后须配套部署后端并重启进程，不提供热更新。

### 收集时机与压缩、继承摘要

主会话前端输入（队列source为ws）被消费为独立顶层用户消息时，以及显式重新生成时，会执行消息扩展收集；动态端点、Cron等自动投递及工具结果嵌入输入不经过该入口。恢复执行、读取历史和工具循环续轮不因为旧消息存在而重新执行消息回调。钩子系统提示词仍在适用Loop的系统提示词组装入口单独收集。

2026-11-04起，主会话的自动滑动窗口压缩、`CompressHistory`、超限旋转、终结后单源继承及多源继承，新建顶层Role.USER摘要时都收集一次。统一通过 `BaseAgentLoop.extend_summary_message_context` 返回保留原角色、正文和可见性的副本，仅设置两类后缀。原 `build_compression_summary_message` 保留签名并委托一次：自动路径在摘要生成成功后、工具路径在链摘要准备及原中断检查成功后，均在首次修改History之前执行。

旋转和单源/多源继承在新会话索引与变量/Profile等初始化材料就绪后、初始History保存前，用**新会话ID**收集，保存成功后才沿原流程归档父会话。多源继承的唯一摘要不逐父调用；旋转通过来源Loop绑定方法作为必需强类型回调，不提前切换来源身份或创建目标运行Loop。初始化中的构造/保存失败继续原清理及传播，不提前归档。仅创建继承时不调用mod准备或模型，下一请求仍只匹配原正文。

不对辅助摘要模型输入、Role.TOOL工具链摘要或其他非目标输入新增扩展，不覆盖其他消息后缀，不回填已存在摘要。

一次指每条实际新建摘要调用一次收集器，不是强制每个hook返回全文。钩子自身的首次加载标记、计时或其他外部状态保持，不提供重置或强制重载；状态与History不构成跨文件事务，保存失败不自动重试或回滚钩子副作用。原单hook异常日志跳过行为保持，新增摘要构造本身不添加捕获或重试。

自动滑窗原有截断方向及实时历史失效问题未在本次修复；在备份后的可丢弃会话验收，自动路径通过重新加载History核对后缀。具体边界见 `origin_agent/entry/DEV-README.md` 和任务 `.tasks/2026-11-04_1_compression-summary-context.md`。本次没有修改具体hook，也未运行测试、校验、导入、构建或应用。

### `hook_message` 与 `hook_fixator` 的区别

| 函数 | 消息字段 | 发送给LLM的条件 | 保存约定 |
|---|---|---|---|
| `hook_message` | `dynamic_message_suffix` | 仅该消息被识别为最后用户消息时附加 | 沿现有消息保存管线，不承诺物理磁盘排除 |
| `hook_fixator` | `message_suffix` | 随可见消息附加，后续轮次仍保留 | 作为正式History固定后缀保存 |

压缩摘要通常插入历史头部，因而其动态结果通常不会发送；新会话仅有继承摘要时可满足最后用户消息条件，后续新增输入或旋转移动触发消息后该条件可改变。多Agent请求的既有动态发送缺口未修复。固定结果仍随可见摘要发送；收集器不会把动态结果固化、转移到其他用户消息或在后续请求中重收集。

`hook_fixator` 的标签格式为 `<|im_{tag}_fixator_start|>` / `<|im_{tag}_fixator_end|>`。

### 返回值约定

- 返回非空字符串：附加该内容。
- 返回空字符串或 `None`：该 hook 本轮不产生上下文。

---

## 完整示例

以下为独立教学示例（假设文件名为 `custom_hooks/time_gap_hook.py`），演示动态后缀与固着器的区别，不代表目录中存在该扩展。时间间隔只表示同一hook的两次记录调用；自动输入可能在两次调用之间持续交谈，不能据此认定对话中断。

```python
import json
from datetime import datetime
from pathlib import Path


def hook_tag_name(**kwargs) -> str:
    return "turn_time"


def hook_fixator(session_id: str = "", workspace: str = "", **kwargs) -> str:
    from interface.filesystem import IFileSystem
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    # 仅示例：把首次启动标记写进持久化历史
    flag_path = Path(workspace) / "flag.json"
    if filesystem.exists(flag_path):
        runtime_flag = json.loads(filesystem.read_text(flag_path, encoding="utf-8"))
        if __file__ not in runtime_flag:
            return "No startup marker has been recorded for this hook."
    return ""

def hook_message(session_id: str = "", workspace: str = "", **kwargs) -> str:
    from interface.filesystem import IFileSystem
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    cache_path = Path(workspace) / "session_cache" / session_id / "turn_cache.json"
    now = datetime.now()

    if not filesystem.exists(cache_path):
        filesystem.mkdir(cache_path.parent, parents=True, exist_ok=True)
        filesystem.write_text(cache_path, json.dumps({"last_turn_time": now.isoformat()}, ensure_ascii=False))
        return "No previous invocation time is available for this hook in this session."

    cache_data = json.loads(filesystem.read_text(cache_path, encoding="utf-8"))
    last_time = datetime.fromisoformat(cache_data["last_turn_time"])
    interval_seconds = int((now - last_time).total_seconds())

    cache_data["last_turn_time"] = now.isoformat()
    filesystem.write_text(cache_path, json.dumps(cache_data, ensure_ascii=False))

    if interval_seconds > 3600:
        hours = interval_seconds // 3600
        minutes = (interval_seconds % 3600) // 60
        return f"Time since the previous recorded invocation of this hook for this session: {hours}h {minutes}m."
    return f"Time since the previous recorded invocation of this hook for this session: {interval_seconds} seconds."
```

---

## 运行时信息

通过 `kwargs.get("runtime_ctx")` 可以拿到 `RuntimeContext` 单例，常用字段包括：

- `workspace` —— 工作区根目录。
- `agentspace` —— 当前 agent 的命名空间路径（`Path`）。
- `fork_path` —— 当前 fork 路径。
- `mode` —— 当前运行模式。
- 其他完整字段以源码 `system/context.py` 中 `RuntimeContext` 的定义为准。

例如：

```python
def hook_message(session_id: str = "", workspace: str = "", **kwargs) -> str:
    runtime_ctx = kwargs.get("runtime_ctx")
    if runtime_ctx is None:
        return ""
    agentspace = runtime_ctx.agentspace
    ...
```

### 导入内部模块

运行期物理文件I/O在实际读取/保存函数内部通过`Application.current().get_system(IFileSystem)`获取服务，接口与Application的导入也放在函数体内。纯路径拼接、JSON/文本处理和标签函数不查询架构；不向钩子或内部helper增加FileSystem形参，不另存服务缓存，也不在架构查询失败时回退直接文件操作。普通读写、追加、原子替换按各自业务语义选择，不因统一入口改变状态版本或与History的提交关系。

hook 脚本以 `importlib.util.spec_from_file_location` 动态加载，加载时机不一定在
`sys.path` 注入 agent 根目录之后。因此 **内部模块的运行时导入必须写在函数体内**，
不能放在文件顶部：

```python
def hook_message(session_id: str = "", workspace: str = "", **kwargs) -> str:
    from entity.constant import UPLOAD_FILENAME_TIME_FORMAT
    from system.application import Application
    from interface.session_manager import ISessionManager
    ...
```

写在文件顶部的内部运行时导入会让整个文件加载失败（`ModuleNotFoundError`），
该 hook 从此不再出现在上下文里，且只有一条加载失败日志。

**类型注解例外**：只为标注类型而导入的类可以放在 `TYPE_CHECKING` 块里，
运行时不会执行，因此不破坏动态加载：

```python
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from system.context import RuntimeContext


def hook_message(
    session_id: str = "",
    workspace: str = "",
    runtime_ctx: "RuntimeContext | None" = None,
    **kwargs,
) -> str:
    ...
```

注意：这会让 hook 与 `origin_agent` 源码耦合。如果源码路径或接口变更，hook 也需要同步更新。

### 查询运行时系统必须用接口槽位

`Application` 只按接口注册系统，例如 `ISessionManager`、`IAgentspaceService`。
用具体实现类查询（如 `get_system(SessionManager)`、`get_system(AgentspaceService)`）
会抛 `RuntimeError: System ... is not registered`，导致该 hook 每一轮都静默返回空串：

```python
from interface.session_manager import ISessionManager
sm = Application.current().get_system(ISessionManager)   # 正确
```

### 路径基准

`hook_message(session_id, workspace, ...)` 的 `workspace` 是 `RuntimeContext.workspace`，
即 `workspace/` 根目录（不是 `workspace/agentspace/`）。启动标记 `flag.json` 与
会话缓存目录 `session_cache/` 都在该根目录下；读写这些文件时要允许文件缺失，
否则一次 `FileNotFoundError` 会让整块上下文被丢弃。

---

## 注意事项

- 文件名不要以 `_` 开头，否则会被跳过。
- 单个脚本可以只定义 `hook_message`，或只定义 `hook_fixator`，或同时定义两者。
- 消息回调异常沿原WARNING日志跳过策略；新说明回调执行异常直接传播，定义错误沿ERROR加载失败策略。应按这两条管线分别判断失败，不假设所有hook异常都会被吞掉。
- 如果需要持久化状态，建议放在 `workspace/session_cache/` 下，避免污染仓库源码。
- 修改 hook 后需要重启进程才能生效。
- 内部模块导入必须写在函数体内，且运行时系统一律按接口槽位（`ISessionManager` 等）查询。
