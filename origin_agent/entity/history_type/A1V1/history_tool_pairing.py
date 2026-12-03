"""Pair tool results with the ordered calls in their own assistant reply."""

from collections.abc import Sequence

from .message_models import AssistantReplyMessage, HistoryMessage, ToolResultMessage


def index_tool_pairs(messages: Sequence[HistoryMessage]) -> dict[str, tuple[int, int | None]]:
    pairs: dict[str, tuple[int, int | None]] = {}
    open_calls: set[str] = set()
    open_character: str | None = None
    for index, message in enumerate(messages):
        if isinstance(message, ToolResultMessage):
            call_id = message.tool_call_id
            if not call_id:
                raise ValueError("History tool result is missing a call ID")
            if call_id not in open_calls or message.character_name != open_character:
                continue
            reply_index, result_index = pairs[call_id]
            if result_index is not None:
                raise ValueError("Duplicate result for a History tool call")
            pairs[call_id] = (reply_index, index)
            continue

        open_calls.clear()
        open_character = None
        if not isinstance(message, AssistantReplyMessage):
            continue
        open_character = message.character_name
        for call in message.get_tool_calls():
            if not call.id or call.id in pairs:
                raise ValueError("Invalid or duplicate History tool call ID")
            pairs[call.id] = (index, None)
            open_calls.add(call.id)
    return pairs
