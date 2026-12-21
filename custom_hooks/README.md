# Custom Hooks — 上下文扩展

`custom_hooks/` 是 Evolve Agent 的上下文扩展点。消息钩子在指定的输入或重新生成入口收集，结果作为上下文扩展块附在正式用户消息上。可选的 `hook_system_prompt` 在适用的系统提示词组装入口独立运行，不收集消息扩展。

本文只描述通用接口和教学示例，不登记当前目录中的具体扩展。

## 声明和发现

在 `custom_hooks/` 下添加普通 `.py` 文件，文件名不以 `_` 开头。声明至少一个同步消息回调：

| 回调 | 返回 | 承载字段与用途 |
| --- | --- | --- |
| `hook_message` | `ContextExtensionBlock` 或 `None` | 收集器转为 `ExtensionMode.Lastest`，随用户消息保存，沿现有末用户路径发给模型 |
| `hook_fixator` | `ContextExtensionBlock` 或 `None` | 收集器转为 `ExtensionMode.Fixator`，随用户消息保存，沿可见消息的固定后缀路径发给模型 |

两类块都随 History 保存；不产生块用 `None`，即便是空字符串也不再是合法返回值。普通钩子不需要单独声明 `hook_tag_name`；即使旧模块保留该函数，也不会调用它。使用 `ContextExtensionBlock.from_text(tag=..., text=...)` 返回一个块。标签以 ASCII 字母或下划线开头，后续只允许 ASCII 字母、数字、下划线或连字符；`legacy_context` 仅用于支持版本的旧历史迁移，不能由钩子返回。正文必须为非空字符串，原文不清理首尾空白。动态投影使用 `<|im_{tag}_start|>` 和 `<|im_{tag}_end|>`，固定投影使用 `<|im_{tag}_fixator_start|>` 和 `<|im_{tag}_fixator_end|>`。钩子只返回原文，不自己加包装。

```python
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from entity.messages import ContextExtensionBlock


def hook_message(session_id: str = "", workspace: str = "", **kwargs) -> "ContextExtensionBlock | None":
    from entity.messages import ContextExtensionBlock

    return ContextExtensionBlock.from_text(
        tag="turn_time",
        text=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )
```

如果只有上例一个钩子，在适用的末用户消息路径上，模型收到的上下文类似：

```text
现在几点了
<|im_turn_time_start|>2026-07-05 12:00:00<|im_turn_time_end|>
```

`origin_agent/entry/agent_support/messages.py` 按文件名顺序发现模块，Loop 按实例缓存回调声明，不缓存正文或系统说明。调用优先传入 `session_id`、`workspace`、`runtime_ctx` 三个关键字参数，推荐使用默认值和 `**kwargs`。旧的两参数签名仍兼容：只有关键字参数绑定失败时才改用两个位置参数；函数内部抛出的 TypeError 不会触发二次调用。

同一模块先收集动态结果，再收集固定结果。合法块在交付时复制；不同回调返回同一标签也不去重。加载失败记录 ERROR 并跳过模块。消息回调失败、返回非块、块非法或使用迁移保留标签时，收集器只记录文件名、回调名和静态错误分类，不记录标签值、正文、异常原文、异常链或堆栈。已收集的结果保留，跳过该模块尚未执行的回调，继续下一模块。消息回调必须同步，不等待 awaitable。新增、删除或修改钩子都需完整重启；部署时宿主钩子与正式运行源码须成组更新。

## 可选的钩子系统提示词

合法消息钩子可以额外实现 `hook_system_prompt(session_id: str = "", workspace: str = "", **kwargs) -> str | None`。仅声明该函数的模块不是消息钩子。系统说明使用相同的参数绑定规则，独立收集，不调用消息回调、不给用户消息加标签、不落入 History。

该函数必须是无副作用的同步文字构造：不读写计时或首次标记、不修改文件或 History。所有主会话（含固定内置会话）和普通子Agent的适用系统提示词入口传自身会话 ID；不增加角色参数。普通子Agent收取说明不代表其用户消息会收集两类扩展。临时Agent无系统提示词。说明也可能在只读请求准备时组装；同一模型请求重试复用已构造视图。钩子接口不隔离扩展自身副作用。

| 情况 | 行为 |
| --- | --- |
| 未定义、返回 None 或空白文字 | 不追加说明 |
| 返回非空 str | 去掉首尾空白，按文件顺序各自作为独立 system 消息，不合并或去重 |
| 属性存在但不可调用（包括显式 None），或为异步函数 | 沿加载边界记录 ERROR 并跳过模块 |
| 返回其他类型，包括 awaitable | 抛出含文件名和回调名的 TypeError；不转换或等待，原生 coroutine 先关闭 |
| 回调抛出异常 | 保留原异常与现有请求/生命周期边界，不降级为空说明 |

## 收集时机及保存

主会话前端输入被构造成顶层用户消息时，以及显式重新生成时，沿原路径收集。Cron、动态端点及嵌入式用户补充不走该入口。读取历史、恢复执行和工具续轮不会因为旧消息存在而重跑消息钩子。

主会话自动压缩、`CompressHistory`、超限旋转及单源或多源继承在创建顶层用户摘要时各收集一次。`extend_summary_message_context` 只替换两组扩展，保留原角色、正文和可见性。旋转与继承使用新会话 ID，在初始 History 保存前收集；多源继承不逐父收集。辅助摘要模型输入、工具链摘要和既有摘要不因此重采集或回填。压缩摘要通常不是最后用户消息，其动态结果通常不发送；新会话的继承摘要则可能符合发送条件。主会话参与者请求（mode=multi）不发送动态后缀，不能宣称已补齐。

钩子外部状态（例如首次加载标记或计时文件）与 History 不构成跨文件事务。一次收集不要求钩子总返回全文；普通 History 修改只在内存提交并登记脏，周期或立即边界落盘失败不重跑钩子，也不回滚钩子副作用。新安装、部署或回滚前，应备份会话历史；格式和读写顺序见 [History 契约](../DEV-README.md#模型存储与扩展开发)。

## 运行时上下文与导入

在 `kwargs.get("runtime_ctx")` 中可取得 `RuntimeContext`。`workspace` 参数等于 `RuntimeContext.workspace`，是运行时根，不是用户文件所在的 `RuntimeContext.agentspace`。优先用 `runtime_ctx.agentspace` 构造相关逻辑，在缺少必要上下文或无需产出时返回 `None`。时间或首次加载示例状态需要能处理文件不存在的情况。

钩子由 `importlib.util.spec_from_file_location` 加载，内部运行时导入放在函数体内；仅类型注解用 `TYPE_CHECKING` 和前向引用。实际物理 I/O 在对应函数中通过 `Application.current().get_system(IFileSystem)` 取得文件服务，不传递或缓存服务，不在架构查询失败后回退直接访问磁盘。查询其他运行时系统时也使用公开接口槽位（例如 `ISessionManager`，不是其具体实现类）。

系统调用和输入/文件状态不能因为模块导入或常态说明而改变。普通读写、追加及原子替换的选择由钩子自己的业务约定决定，不由块格式改变。
