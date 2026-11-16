"""Pure sliding-window boundaries and message-metrics projection."""

from __future__ import annotations

from typing import Any

from entity.messages import BaseMessage, CharacterConversationMessage, ToolResultMessage
from entity.puretype import Role


def select_sliding_window_cutoff(
    messages: list[BaseMessage],
    *,
    ratio: float,
) -> int | None:
    """Select a user boundary without splitting or discarding incomplete tool pairs."""
    user_indices: list[int] = []
    calls: dict[str, list[int]] = {}
    results: dict[str, list[int]] = {}
    for index, message in enumerate(messages):
        if isinstance(message, CharacterConversationMessage):
            if message.role == Role.USER:
                user_indices.append(index)
            if message.tool_calls:
                for call in message.tool_calls:
                    calls.setdefault(call.id, []).append(index)
        elif isinstance(message, ToolResultMessage):
            results.setdefault(message.tool_call_id, []).append(index)
    if not user_indices:
        return None

    # 非法配对所在位置及其后不能进入被摘要前缀；尾部保持原样，不做清洗。
    invalid_start = len(messages)
    required_ends: dict[int, int] = {}
    for call_id in calls.keys() | results.keys():
        call_indices = calls.get(call_id, [])
        result_indices = results.get(call_id, [])
        if (len(call_indices) != 1 or len(result_indices) != 1
                or result_indices[0] <= call_indices[0]):
            invalid_start = min(invalid_start, *call_indices, *result_indices)
            continue
        start = call_indices[0]
        required_ends[start] = max(required_ends.get(start, 0), result_indices[0] + 1)

    target = int(len(messages) * ratio)
    last_user = user_indices[-1]
    candidates: list[int] = []
    required_end = 0
    for index, message in enumerate(messages):
        if index > last_user or index > invalid_start:
            break
        if (index >= 2 and index >= required_end
                and isinstance(message, CharacterConversationMessage)
                and message.role == Role.USER):
            candidates.append(index)
        required_end = max(required_end, required_ends.get(index, 0))
    if not candidates:
        return None
    return next((index for index in candidates if index >= target), candidates[-1])


def remap_prefix_message_metrics(
    metrics: dict[str, dict[str, Any]],
    *,
    cutoff: int,
    message_count: int,
) -> dict[str, dict[str, Any]]:
    """Keep tail metrics at their new indices after inserting one prefix summary."""
    remapped: dict[str, dict[str, Any]] = {}
    for key, value in metrics.items():
        if not key.isascii() or not key.isdecimal():
            continue
        index = int(key)
        if str(index) == key and cutoff <= index < message_count:
            remapped[str(1 + index - cutoff)] = value
    return remapped
