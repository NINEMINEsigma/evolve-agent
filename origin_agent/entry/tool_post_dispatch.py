"""工具结果准备与通知分离；仅消息写入History，预订/通知保持进程内。"""

from __future__ import annotations

from interface.runtime_system import IRuntimeSystem
from interface.tool_registry import IToolRegistry

import asyncio
from typing import TYPE_CHECKING, Protocol
from collections.abc import Awaitable, Sequence
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

from entity.history_type import EmbeddedUserMessage, ToolCallMeta, ToolResultMessage, UserMessage
from entity.puretype import (
    HistoryUpdatedOutput,
    SystemMessageOutput,
    ToolResultOutput,
)
from entity.constant import SYSTEM_CHARACTER_NAME
from entity.puretype_after import ReservedToolInputs, ToolOutput, ToolResultNotification
from abstract.tools.tool import ToolExecution, ToolPostprocessEffect
from entry.agent_support.multimodal import (
    extract_tool_embedded_messages,
    project_message_display_content,
)
from util.tool_results import make_tool_result_message, check_error_result_effects, copy_result_block

if TYPE_CHECKING:
    from entry.agent_loop import AgentLoop
    from interface.agent_output import IAgentOutputTerminal


class ToolInputInjector(Protocol):
    def __call__(self) -> ReservedToolInputs: ...
    def bind_result(self, message: ToolResultMessage) -> None: ...
    def mark_appended(self, message: ToolResultMessage, history_index: int) -> None: ...
    def mark_persisted(self) -> None: ...
    def abort(self) -> None: ...


class PreparedToolResult(BaseModel):
    """带业务方法的临时提交对象；不交给easysave。"""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    message: ToolResultMessage
    notification: ToolResultNotification | None = None
    execution: ToolExecution | None = None
    follow_up_messages: list[UserMessage] = Field(default_factory=list)
    loaded_mod_names: tuple[str, ...] = ()
    stop_current_round: bool = False
    _injector: ToolInputInjector | None = PrivateAttr(default=None)

    def bind_injector(self, injector: ToolInputInjector | None) -> None:
        self._injector = injector
        if injector is not None:
            injector.bind_result(self.message)

    def mark_appended(self, history_index: int) -> None:
        if self._injector is not None:
            self._injector.mark_appended(self.message, history_index)

    def mark_persisted(self) -> None:
        if self._injector is not None:
            self._injector.mark_persisted()

    def abort(self) -> None:
        if self._injector is not None:
            self._injector.abort()

    def update_result_payload(self, output: ToolOutput) -> None:
        """Update the stored result and notification without losing input reservations."""
        check_error_result_effects(output)
        if output.user_blocks or output.loaded_mod_names:
            raise ValueError("Postprocessing replacements must not add user follow-ups or mod registrations")
        replacement = make_tool_result_message(
            output, tool_call_id=self.message.tool_call_id,
            character_name=self.message.character_name, call_meta=None,
        )
        self.message.content = replacement.content
        self.message.is_error = replacement.is_error
        notice = self.notification
        if notice is not None:
            notice.display_content = project_message_display_content(self.message)
            notice.embedded_messages = extract_tool_embedded_messages(self.message)
            notice.is_error = self.message.is_error
        if self.execution is not None:
            self.execution.result = output

    async def emit(self, output_terminal: "IAgentOutputTerminal") -> None:
        notice = self.notification
        if notice is None:
            return
        await output_terminal.publish(ToolResultOutput(
            session_id=notice.session_id,
            tool_name=notice.tool_name,
            tool_call_id=notice.tool_call_id,
            content=notice.display_content,
            is_error=notice.is_error,
            character_name=notice.character_name,
            tool_call_meta=notice.tool_call_meta.model_dump(),
            embedded_messages=notice.embedded_messages,
            consumed_client_message_ids=notice.consumed_client_message_ids,
        ))


class ToolPostprocessor:
    """Invocation postprocessing shared by main, multi, sub and task Loops."""

    def __init__(self, loop: AgentLoop) -> None:
        self._loop = loop
        self._runtime = loop.app.get_system(IRuntimeSystem)
        self._cancel_cleanup_tasks: set[asyncio.Future] = set()

    async def _await_phase(self, operation: Awaitable[ToolPostprocessEffect]) -> ToolPostprocessEffect:
        # 复用有界取消交接，不把包装 await 的结束冒充真实工作完成。
        from entry.tool_executor import cancel_tool_wait

        task = asyncio.ensure_future(operation)
        cancel_wait = asyncio.create_task(self._loop.cancel_event.wait())
        try:
            done, _ = await asyncio.wait({task, cancel_wait}, return_when=asyncio.FIRST_COMPLETED)
            if task in done and not task.cancelled():
                return task.result()
            raise asyncio.CancelledError
        except asyncio.CancelledError:
            await cancel_tool_wait(task, self._cancel_cleanup_tasks, self._runtime.record_failure)
            raise
        finally:
            cancel_wait.cancel()
            await asyncio.gather(cancel_wait, return_exceptions=True)

    async def after_committed(
        self, prepared: PreparedToolResult, output_terminal: "IAgentOutputTerminal",
    ) -> ToolPostprocessEffect:
        execution = prepared.execution
        effect = ToolPostprocessEffect()
        if prepared.stop_current_round:
            self._loop.fail_active_goal("Approval infrastructure failed; the goal was stopped.")
            effect.stop_current_round = True
            effect.completion_message = "The goal failed because the approval service was unavailable."
        if execution is not None and execution.body_completed_normally:
            if execution.result_message is not prepared.message or execution.history_index is None:
                raise RuntimeError("Tool postprocessing requires a committed result")
            registry = self._loop.app.get_system(IToolRegistry)
            try:
                effect = await self._await_phase(registry.async_postprocess(execution))
                if execution.context.is_interrupted:
                    raise asyncio.CancelledError
                if effect.suppress_tool_result_event and (
                    not execution.history_updated
                    or execution.tool_call_id not in effect.discarded_tool_call_ids
                ):
                    raise RuntimeError("Suppressed tool results require a committed History replacement")
                if effect.replacement_result is not None:
                    if not any(message is prepared.message for message in self._loop.history.iter_messages()):
                        raise RuntimeError("Cannot replace a tool result removed from History")
                    prepared.update_result_payload(effect.replacement_result)
                    self._loop.mark_history_dirty()
                    if execution.history_updated:
                        await self._loop.flush_history_now()
            except BaseException as original:
                # 已保存的结构变更不能因取消丢失after返回效果而漏发失效通知。
                if execution.history_updated:
                    try:
                        await output_terminal.publish(HistoryUpdatedOutput(
                            session_id=execution.context.session_id,
                        ))
                    except BaseException as notification_error:
                        raise BaseExceptionGroup(
                            "Tool postprocessing and History notification failed",
                            [original, notification_error],
                        )
                raise
            if execution.history_updated:
                await output_terminal.publish(HistoryUpdatedOutput(
                    session_id=execution.context.session_id,
                ))
            if effect.system_message is not None:
                if execution.context.is_interrupted:
                    raise asyncio.CancelledError
                await output_terminal.publish(SystemMessageOutput(
                    session_id=execution.context.session_id, content=effect.system_message,
                ))
        if not effect.suppress_tool_result_event:
            await prepared.emit(output_terminal)
        return effect


def prepare_tool_result(
    output: ToolOutput, *, tool_name: str, application_time: str, application_time_ms: int,
    approval_duration_ms: int, invocation_start_offset_ms: int, invocation_duration_ms: int,
    end_time_offset_ms: int, session_id: str, tool_call_id: str, character_name: str,
    input_injector: ToolInputInjector | None = None,
    execution: ToolExecution | None = None,
    extra_embedded_messages: Sequence[EmbeddedUserMessage] = (),
) -> PreparedToolResult:
    try:
        meta = ToolCallMeta(
            application_time=application_time, application_time_ms=application_time_ms,
            approval_duration_ms=approval_duration_ms, invocation_start_offset_ms=invocation_start_offset_ms,
            invocation_duration_ms=invocation_duration_ms, end_time_offset_ms=end_time_offset_ms,
        )
        reserved = (
            input_injector() if input_injector is not None
            else ReservedToolInputs(messages=(), consumed_client_message_ids=())
        )
        message = make_tool_result_message(
            output, tool_call_id=tool_call_id, character_name=character_name,
            call_meta=meta, embedded_messages=(*reserved.messages, *extra_embedded_messages),
        )
        check_error_result_effects(output)
        if output.loaded_mod_names:
            from buildin_tools.tools.mods import RecallModTool

            if execution is None or type(execution.tool) is not RecallModTool or not execution.body_completed_normally:
                raise ValueError("Only committed RecallMod results may register loaded mods")
        follow_up: list[UserMessage] = []
        if output.user_blocks:
            follow_up.append(UserMessage(
                character_name=SYSTEM_CHARACTER_NAME,
                content=[copy_result_block(block, tool_call_id) for block in output.user_blocks],
                visible_characters=[character_name],
            ))
        prepared = PreparedToolResult(
            message=message,
            notification=ToolResultNotification(
                tool_name=tool_name, session_id=session_id, tool_call_id=tool_call_id,
                character_name=character_name, display_content=project_message_display_content(message),
                is_error=message.is_error, tool_call_meta=meta,
                embedded_messages=extract_tool_embedded_messages(message),
                consumed_client_message_ids=list(reserved.consumed_client_message_ids) or None,
            ),
            execution=execution, follow_up_messages=follow_up, loaded_mod_names=output.loaded_mod_names,
        )
        prepared.bind_injector(input_injector)
        return prepared
    except BaseException:
        if input_injector is not None:
            input_injector.abort()
        raise
