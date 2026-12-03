"""Prepare tool chain replacements and collect removed call IDs from a History snapshot."""

from __future__ import annotations

from typing import TYPE_CHECKING

from entity.history_type import AssistantReplyMessage, HistoryMessage, ToolResultMessage
from entity.puretype_after import ToolChainReplacement
from entry.agent_support.tool_chain_compress import (
    build_compressed_chain_messages,
    chain_to_summary_input,
    detect_compressible_chains,
)

if TYPE_CHECKING:
    from interface.session_metadata_service import ISessionMetadataService


async def prepare_tool_chain_replacements(
    messages: list[HistoryMessage],
    *,
    session_id: str,
    metadata_service: ISessionMetadataService,
    start_index: int = 0,
    excluded_tool_call_ids: set[str] | None = None
    ) -> list[ToolChainReplacement]:
    """从 start_index 起准备全部替换材料；失败与取消直接传播。

    ``excluded_tool_call_ids`` 中的任一 ID 命中一条链时整条链跳过：当前调用
    所在链因此保持原样（例如 CompressHistory 保护本轮），而传入空集合时
    全历史扫描包含本次调用自身（CompressToolChains）。
    """
    replacements: list[ToolChainReplacement] = []
    spans = detect_compressible_chains(
        messages, start_index=start_index, excluded_tool_call_ids=excluded_tool_call_ids,
    )
    if not spans:
        return replacements

    reserved_ids = set(collect_tool_call_ids(messages, [(0, len(messages))]))
    reserved_ids.update(message.tool_call_id for message in messages if isinstance(message, ToolResultMessage))
    for span in spans:
        chain_messages = messages[span.start:span.end]
        summary = await metadata_service.generate_tool_chain_summary(
            session_id, chain_to_summary_input(chain_messages),
        )
        assistant, result = build_compressed_chain_messages(
            chain_messages, summary, reserved_tool_call_ids=reserved_ids,
        )
        reserved_ids.add(result.tool_call_id)
        replacements.append(ToolChainReplacement(start=span.start, end=span.end, messages=[assistant, result]))
    return replacements


def collect_tool_call_ids(
    messages: list[HistoryMessage],
    ranges: list[tuple[int, int]],
) -> tuple[str, ...]:
    """收集给定半开区间 [start, end) 内 assistant 消息携带的全部 tool_call_id。

    压缩 after 用它告诉前端哪些实时工具卡片因链被替换或轮次被截断而消失。
    区间按构造互不重叠，仅按历史顺序拼接。
    """
    collected: list[str] = []
    for start, end in ranges:
        for message in messages[start:end]:
            if isinstance(message, AssistantReplyMessage):
                collected.extend(call.id for call in message.get_tool_calls())
    return tuple(collected)
