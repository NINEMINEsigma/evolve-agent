"""Detect complete tool chains and build their synthetic summary pairs."""

from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence

from entity.constant import COMPRESSED_TOOL_CHAIN_CALL_NAME, TOOL_CHAIN_COMPRESS_MIN_CHARS
from entity.history_type import (
    AssistantReplyMessage, AudioBlock, HistoryMessage, ImageBlock, IMediaBlock, ReplyBodyPart,
    ReplyToolCallPart, ToolResultMessage, VideoBlock, index_tool_pairs,
)
from entity.puretype import ToolChainSpan
from entry.agent_support.history_summary import messages_to_text, tool_call_arguments_text
from util.message_content import iter_message_blocks, message_to_plain_text, text_content_blocks
from util.tool_results import make_tool_result_message, output_from_data


def _message_size(message: HistoryMessage, calls: Sequence[ReplyToolCallPart] = ()) -> int:
    """Estimate source character count without serializing inline media payloads."""
    size = len(message_to_plain_text(message, include_tool_metadata=True))
    for _, block in iter_message_blocks(message):
        if isinstance(block, ImageBlock):
            size += len(block.image_url)
        elif isinstance(block, AudioBlock):
            size += len(block.data) + len(block.format)
        elif isinstance(block, VideoBlock):
            size += len(block.video_url)
        if isinstance(block, IMediaBlock) and block.forward_result_content is not None:
            size += len(block.forward_result_content)
    return size + sum(len(tool_call_arguments_text(call)) for call in calls)


def detect_compressible_chains(
    messages: Sequence[HistoryMessage],
    min_chars: int = TOOL_CHAIN_COMPRESS_MIN_CHARS,
    excluded_tool_call_ids: set[str] | None = None,
    *,
    start_index: int = 0,
) -> list[ToolChainSpan]:
    """Find complete chains wholly in the requested range, using full History pairing."""
    pairs = index_tool_pairs(messages)
    paired_results = {result for _, result in pairs.values() if result is not None}
    excluded = excluded_tool_call_ids or set()
    spans: list[ToolChainSpan] = []
    start: int | None = None
    size = 0
    has_real_call = False
    complete = True

    for index, message in enumerate(messages):
        calls = message.get_tool_calls() if isinstance(message, AssistantReplyMessage) else []
        if not calls and not isinstance(message, ToolResultMessage):
            if start is not None and complete and has_real_call and size >= min_chars:
                spans.append(ToolChainSpan(start=start, end=index))
            start = None
            continue
        if start is None:
            if not calls:
                continue
            start = index
            size = 0
            has_real_call = False
            complete = start >= start_index
        if not complete:
            continue
        if isinstance(message, ToolResultMessage):
            complete = index in paired_results
        else:
            complete = all(pairs[call.id][1] is not None and call.id not in excluded for call in calls)
            has_real_call = has_real_call or any(call.name != COMPRESSED_TOOL_CHAIN_CALL_NAME for call in calls)
        if complete:
            size += _message_size(message, calls)

    if start is not None and complete and has_real_call and size >= min_chars:
        spans.append(ToolChainSpan(start=start, end=len(messages)))
    return spans


def chain_to_summary_input(chain_messages: Sequence[HistoryMessage]) -> str:
    """Render a chain using the shared per-call and per-result preview limits."""
    return messages_to_text(chain_messages)


def build_compressed_chain_messages(
    chain_messages: Sequence[HistoryMessage],
    summary: str,
    *,
    reserved_tool_call_ids: Collection[str],
) -> tuple[AssistantReplyMessage, ToolResultMessage]:
    """Replace a chain with one non-callable placeholder and its paired result."""
    first = chain_messages[0]
    if not isinstance(first, AssistantReplyMessage) or not first.get_tool_calls():
        raise TypeError("Tool chains must start with an assistant tool call message")

    tool_names = [
        call.name for message in chain_messages if isinstance(message, AssistantReplyMessage)
        for call in message.get_tool_calls()
    ]
    call_count = len(tool_names)
    call_id = f"compressed_chain_{uuid.uuid4().hex}"
    while call_id in reserved_tool_call_ids:
        call_id = f"compressed_chain_{uuid.uuid4().hex}"
    assistant_message = AssistantReplyMessage(
        character_name=first.character_name,
        visible_characters=first.visible_characters,
        parts=[
            ReplyBodyPart(blocks=text_content_blocks(f"[Compressed tool chain: {call_count} call(s)]")),
            ReplyToolCallPart(
                id=call_id,
                name=COMPRESSED_TOOL_CHAIN_CALL_NAME,
                arguments={"tool_calls": call_count, "tools": tool_names},
            ),
        ],
    )
    result_message = make_tool_result_message(
        output_from_data({
            "compressed_tool_chain": True,
            "tool_calls": call_count,
            "tools": tool_names,
            "summary": summary,
        }),
        character_name=first.character_name,
        tool_call_id=call_id,
        call_meta=None,
    )
    return assistant_message, result_message
