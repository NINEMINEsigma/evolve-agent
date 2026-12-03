"""Pure sliding-window boundaries and message-metrics projection."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from entity.history_type import HistoryMessage, ToolResultMessage, UserMessage, index_tool_pairs


def select_sliding_window_cutoff(
    messages: Sequence[HistoryMessage],
    *,
    ratio: float,
) -> int | None:
    """Select a top-level user boundary while preserving incomplete or orphaned tool messages."""
    user_indices = [index for index, message in enumerate(messages) if isinstance(message, UserMessage)]
    if not user_indices:
        return None

    # 未配对消息及其后的内容只留在尾部，不进入摘要，也不做清洗。
    invalid_start = len(messages)
    required_ends: dict[int, int] = {}
    paired_results: set[int] = set()
    for reply_index, result_index in index_tool_pairs(messages).values():
        if result_index is None:
            invalid_start = min(invalid_start, reply_index)
        else:
            paired_results.add(result_index)
            required_ends[reply_index] = max(required_ends.get(reply_index, 0), result_index + 1)
    for index, message in enumerate(messages):
        if isinstance(message, ToolResultMessage) and index not in paired_results:
            invalid_start = min(invalid_start, index)

    target = int(len(messages) * ratio)
    last_user = user_indices[-1]
    candidates: list[int] = []
    required_end = 0
    for index, message in enumerate(messages):
        if index > last_user or index > invalid_start:
            break
        if index >= 2 and index >= required_end and isinstance(message, UserMessage):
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
