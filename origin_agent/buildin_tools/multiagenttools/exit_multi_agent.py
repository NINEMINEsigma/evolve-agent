"""
将当前多 Agent 协作模式会话退出回普通模式。

退出后 MultiAgentLoop 被替换为 ParentAgentLoop，共享对话历史保留。
multiagent 工具集重新可用，可正常使用 run_subagent / chat_subagent 等。
"""

from __future__ import annotations

from interface.session_manager import ISessionManager

import logging
from typing import Any

from abstract.tools.tool import (
    TypedTool, BaseToolSet, TypedToolExecution, ToolHandlerResult, ToolPostprocessEffect,
    tool_result,
)
from entity.puretype import ExitMultiAgentState, Role, ToolAvailability, ToolDangerLevel
from util.tool_results import error_output, output_from_data
from entity.constant import SYSTEM_CHARACTER_NAME
from entity.messages import CharacterConversationMessage
from entry.multi_agent_loop import MultiAgentLoop
from entry.parent_agent_loop import ParentAgentLoop
from system.application import Application

logger = logging.getLogger(__name__)


async def _prepare_exit_multi_agent(execution: TypedToolExecution[ExitMultiAgentState]) -> ToolHandlerResult[ExitMultiAgentState]:
    """退出多 Agent 协作模式，回到普通模式。

    预期参数: 无
    """
    session_id = execution.context.session_id
    app = execution.context.app

    # 获取当前 MultiAgentLoop
    _multi_loop = app.get_system(ISessionManager).get_loop(session_id)
    if _multi_loop is None:
        return ToolHandlerResult[ExitMultiAgentState](output=error_output(f"No active loop found for session {session_id}"))
    elif isinstance(_multi_loop.loop, MultiAgentLoop):
        multi_loop = _multi_loop.loop
    else:
        return ToolHandlerResult[ExitMultiAgentState](output=error_output(f"Current loop is not {MultiAgentLoop.__name__}; already in normal mode"))

    # 目标Loop构造和真实替换必须晚于本工具结果的严格保存。
    return ToolHandlerResult[ExitMultiAgentState](
        output=output_from_data(tool_result(
            success=True,
            mode="normal",
            message=f"Session {session_id} exited multi-agent mode, back to normal mode",
        )),
        state=ExitMultiAgentState(),
    )


class ExitMultiAgentTool(TypedTool[ExitMultiAgentState]):
    def __init__(self) -> None:
        super().__init__(
        state_type=ExitMultiAgentState,
        name="ExitMultiAgent",
        toolset="multiagent",
        availability=ToolAvailability.MULTI_AGENT,
        danger_level=ToolDangerLevel.safe,
        schema={
            # 退出多 Agent 协作模式，回到普通模式。
            #
            # ## 功能
            # 将当前 MultiAgentLoop 替换为 ParentAgentLoop。
            # 共享对话历史保留不变，用户可继续以普通模式对话。
            # multiagent 工具集（run_subagent、chat_subagent 等）重新可用。
            #
            # ## 前置条件
            # - 当前会话必须处于多 Agent 协作模式。
            #
            # ## 调用效果
            # - 当前 MultiAgentLoop 被中断并替换为 ParentAgentLoop。
            # - 共享对话历史保留，无缝继续。
            # - multiagent 工具集重新可用。
            #
            # ## 返回
            # ```json
            # { "success": true, "mode": "normal", "message": "..." }
            # ```
            #
            # ## 何时使用
            # - 用户明确要求退出多 Agent 模式时。
            # - 需要回到普通模式使用 run_subagent 等工具时。
            #
            # ## 副作用 / 注意
            # - 当前会话的 loop 从 MultiAgentLoop 替换为 ParentAgentLoop。
            # - 正在进行的级联响应会被中断。
            # - 共享历史保留，普通主Agent沿原可见性规则读取；退出后不继续多Agent级联。
            # - 工具结果提交后切换，旧级联完整收尾后由普通模式主Agent自动接续。
            # - 本工具为批次末项，接续仍可正常调用普通模式工具。
            "description": """Exit multi-agent collaboration mode and return to normal mode.

## Prerequisites
- The current session must be in multi-agent collaboration mode.

## Effect
- The current MultiAgentLoop is interrupted and replaced with a ParentAgentLoop.
- The shared conversation history is preserved, allowing seamless continuation.
- The multiagent toolset (run_subagent, chat_subagent, etc.) becomes available again.

## Returns
```json
{ "success": true, "mode": "normal", "message": "..." }
```

## When to Use
- When the user explicitly asks to exit multi-agent mode.
- When you need to return to normal mode to use run_subagent and similar tools.

## Side Effects / Notes
- The session loop is replaced from MultiAgentLoop to ParentAgentLoop.
- Any in-progress cascade response is interrupted.
- Shared history is preserved and the main Agent continues under the existing visibility rules; the old multi-agent cascade does not continue.
- The mode switches after the tool result is committed. After the old cascade finishes cleanup, the main Agent automatically continues from the committed history in normal mode without another user message.
- This tool ends the accepted tool batch; later calls in the same batch are discarded. The continued main Agent may use normal-mode tools as needed, subject to the existing history visibility rules.""",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
        is_async=True,
        accepts_following_calls=False,
    )

    async def handle(self, execution: TypedToolExecution[ExitMultiAgentState]) -> ToolHandlerResult[ExitMultiAgentState]:
        return await _prepare_exit_multi_agent(execution)

    async def after_handle(self, execution: TypedToolExecution[ExitMultiAgentState]) -> ToolPostprocessEffect:
        if execution.state is None:
            return ToolPostprocessEffect()
        context = execution.context
        multi_loop = context.loop
        if not isinstance(multi_loop, MultiAgentLoop):
            raise TypeError("Exiting multi-Agent mode requires the original multi-Agent Loop")
        manager = context.app.get_system(ISessionManager)
        current = manager.get_loop(context.session_id)
        if current is None or current.loop is not multi_loop:
            raise RuntimeError("Session Loop changed during normal-mode preparation")
        parent_loop = ParentAgentLoop(
            app=context.app, session_id=context.session_id,
            frontend_sink=multi_loop.get_sink(),
            history_store_dir=multi_loop.history_store_dir,
            main_identity=multi_loop.main_agent_identity,
        )
        parent_loop.set_session_manager(manager)
        parent_loop.load_history(multi_loop.history)
        parent_loop.load_toolsets(list(multi_loop.get_loaded_toolsets()))
        await manager.replace_loop(context.session_id, parent_loop, continue_reply=True)
        return ToolPostprocessEffect(loop_replaced=True, stop_current_round=True)


TOOLSET = BaseToolSet(name="multiagent", tools=(ExitMultiAgentTool(),))
