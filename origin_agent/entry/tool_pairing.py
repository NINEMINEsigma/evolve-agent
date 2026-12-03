"""Shared tool-call pairing helpers for interruption and batch truncation."""

from __future__ import annotations

from entity.history_type import AssistantReplyMessage, History, ToolResultMessage, index_tool_pairs
from entity.puretype import ToolCallRequest
from util.tool_results import error_output, make_tool_result_message


def interrupted_tool_result(
    tool_call: ToolCallRequest,
    character_name: str,
    phase: str
    ) -> ToolResultMessage:
    """Build a paired result for an accepted tool call that did not execute."""
    return make_tool_result_message(
        error_output(
            "Tool call interrupted by user", _interrupted=True, _interrupted_phase=phase,
        ),
        character_name=character_name,
        tool_call_id=tool_call.id,
        call_meta=None,
    )


def collect_unexecuted_tool_results(
    history: History,
    accepted_tool_calls: list[ToolCallRequest],
    executed_tool_call_ids: set[str],
    character_name: str,
    phase: str
    ) -> list[ToolResultMessage]:
    """Return interruption results for accepted calls without a stored result."""
    messages = tuple(history.iter_messages())
    pairs = index_tool_pairs(messages)
    open_reply_index = next(
        (index for index in range(len(messages) - 1, -1, -1) if not isinstance(messages[index], ToolResultMessage)),
        None,
    )
    if open_reply_index is None:
        return []
    reply = messages[open_reply_index]
    if not isinstance(reply, AssistantReplyMessage) or reply.character_name != character_name:
        return []
    return [
        interrupted_tool_result(tool_call, character_name, phase)
        for tool_call in accepted_tool_calls
        if pairs.get(tool_call.id) == (open_reply_index, None)
        and tool_call.id not in executed_tool_call_ids
    ]
