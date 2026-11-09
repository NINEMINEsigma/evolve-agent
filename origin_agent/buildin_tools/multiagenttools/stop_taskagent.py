"""强制停止运行中的 taskagent。

模块声明顶层 ``TOOLSET`` 对象，由 ToolDiscoverySystem 发现并注册。
父 Agent 通过此工具强制终止指定 taskagent 会话，不保存历史。
"""

from __future__ import annotations

from interface.subagent_orchestrator import ISubAgentOrchestrator

from typing import Any

from abstract.tools.tool import (
    TypedTool,
    BaseToolSet,
    TypedToolExecution,
    ToolHandlerResult,
    tool_error,
    tool_result,
)
from util.tool_results import output_from_data
from entity.puretype import ToolAvailability, ToolDangerLevel


async def _handle_stop_taskagent(args: dict[str, Any]) -> dict:
    """强制停止 taskagent。

    预期参数：
        session_id: str — 要停止的 taskagent 会话 ID
    """
    session_id: str = str(args.get("session_id", "")).strip()
    parent_session_id: str = str(args.get("_session_id", "")).strip()

    if not session_id:
        return tool_error("'session_id' is required and must not be empty")
    if not parent_session_id:
        return tool_error("'_session_id' is required and must not be empty")

    try:
        from system.application import Application
        orch = Application.current().get_system(ISubAgentOrchestrator)
        result = await orch.stop_taskagent(
            parent_session_id=parent_session_id,
            session_id=session_id,
        )
        return tool_result(result.model_dump(mode="json", exclude_none=True))
    except Exception as exc:
        return tool_error(f"Failed to stop taskagent: {exc}")


class StopTaskAgentTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
        state_type=type(None),
        name="StopTaskAgent",
        toolset="multiagent",
        schema={
            # 强制终止一个运行中的 taskagent 会话。
            #
            # ## 前置条件
            # 必须知道要停止的 taskagent 会话 ID，从 run_taskagent 的返回值获取。
            #
            # ## 调用效果
            # 停止指定 session_id 的 taskagent，不保存任何历史。
            # 已经完成的 taskagent 不能再次停止。
            #
            # ## 返回
            # ```json
            # {"success": true, "session_id": "..."}
            # ```
            #
            # ## 何时使用
            # - taskagent 执行时间过长需要提前终止时。
            #
            # ## 副作用/注意
            # - 终止后不保存历史，无法恢复。
            # - 终止是不可逆操作。
            "description": """Forcefully terminate a running task agent.

## Prerequisites
You must know the session_id of the task agent to stop. Obtain it from the run_taskagent return value.

## Effect
Stops the task agent identified by session_id. No history is saved. An already-completed task agent cannot be stopped again.

## Returns
```json
{"success": true, "session_id": "..."}
```
On failure:
```json
{"success": false, "error": "..."}
```

## When to Use
- A task agent is taking too long and must be terminated early.

## Side Effects / Notes
- No history is saved; the task agent cannot be resumed.
- Termination is irreversible.""",
            "parameters": {
                "type": "object",
                "properties": {
                    "session_id": {
                        "type": "string",
                        # 要停止的 taskagent 的会话 ID。
                        "description": "Session ID of the task agent to stop.",
                    },
                },
                "required": ["session_id"],
            },
        },
        is_async=True,
        danger_level=ToolDangerLevel.safe,
        availability=ToolAvailability.MAIN,
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(await _handle_stop_taskagent(execution.arguments)))


TOOLSET = BaseToolSet(name="multiagent", tools=(StopTaskAgentTool(),))
