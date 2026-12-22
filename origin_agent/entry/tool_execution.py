"""Shared batch admission before an assistant tool-call message is committed."""

from __future__ import annotations

from interface.tool_registry import IToolRegistry
from entity.history_type.A1V1.message_models import retain_tool_call_parts
from entity.puretype import ToolCallsDiscardedOutput
from entity.puretype_after import LLMResponse
from util.assistant_content import build_reply_parts
from interface.agent_output import IAgentOutputTerminal


async def accept_tool_batch(
    response: LLMResponse,
    registry: IToolRegistry,
    output_terminal: IAgentOutputTerminal,
    session_id: str,
    stream_id: str
    ) -> LLMResponse:
    """Retain only the declared accepted prefix, independent of approval outcome."""
    decision = registry.plan_tool_batch(response.tool_calls)
    if decision.discarded:
        await output_terminal.publish(ToolCallsDiscardedOutput(
            session_id=session_id, stream_id=stream_id,
            tool_call_ids=[call.id for call in decision.discarded],
        ))
    parts = response.reply_parts
    if parts is None:
        parts = build_reply_parts(response.content, response.reasoning_content, response.tool_calls)
    accepted = {call.id for call in decision.accepted}
    return response.model_copy(update={
        "tool_calls": decision.accepted,
        "reply_parts": retain_tool_call_parts(parts, accepted),
    })
