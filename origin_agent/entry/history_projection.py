"""将 History 投影为前端全历史骨架、历史内容页与资源索引。"""

from __future__ import annotations

import json
import re
from typing import Any

from entity.constant import HISTORY_SKELETON_USER_EXCERPT_CHARS
from entity.history_type import (
    AssistantReplyMessage,
    HistoryMessage,
    ImageBlock,
    ReplyToolCallPart,
    StructuredDataBlock,
    SystemStatusMessage,
    TextBlock,
    ToolResultMessage,
    UserMessage,
    index_tool_pairs,
)
from entity.puretype import (
    HistoryRowLink,
    MessageMetrics,
    Role,
    SessionHistoryContentRow,
    SessionHistoryDownloadResource,
    SessionHistoryImageResource,
    SessionHistoryResourcesResponse,
    SessionHistoryRowKind,
    SessionHistorySkeletonRow,
    SessionHistoryToolCard,
    SessionHistoryToolCardStatus,
)
from entry.agent_support.multimodal import (
    content_to_text,
    extract_tool_call_meta,
    extract_tool_embedded_messages,
    project_message_display_content,
)
from entry.stream_history_link import tool_card_live_id
from llm_clients.message_view import message_suffixes
from util.assistant_content import reply_display_parts, reply_reasoning_text
from util.message_content import iter_message_blocks, message_body

_MARKDOWN_IMAGE_RE = re.compile(r"!\[(.*?)\]\(([^)]+)\)")


def history_row_id(
    history_index: int,
    row_kind: SessionHistoryRowKind,
    tool_index: int | None = None,
) -> str:
    """返回一个骨架代际内稳定的前端投影行 ID。"""
    if row_kind == SessionHistoryRowKind.tool_card:
        if tool_index is None or tool_index < 0:
            raise ValueError("tool_index is required for tool_card rows")
        return f"history:{history_index}:tool:{tool_index}"
    return f"history:{history_index}:message"


def _character_name(message: HistoryMessage, fallback_character: str) -> str | None:
    if isinstance(message, SystemStatusMessage):
        return None
    return fallback_character if message.character_name is None else message.character_name


def has_visible_history_message_row(message: HistoryMessage) -> bool:
    """判断带工具调用的 assistant 是否还应显示普通消息行。"""
    if not isinstance(message, AssistantReplyMessage) or not message.get_tool_calls():
        return True
    if reply_reasoning_text(message.parts):
        return True
    body = message_body(message)
    if isinstance(body, str):
        return bool(body.strip())
    if isinstance(body, dict):
        return True
    return any(not isinstance(block, TextBlock) or block.text.strip() for block in body)


def _tool_args(arguments: str | dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    if isinstance(arguments, dict):
        return arguments, None
    try:
        parsed = json.loads(arguments)
    except (json.JSONDecodeError, TypeError):
        return {}, arguments
    return (parsed, None) if isinstance(parsed, dict) else ({}, arguments)


def _user_content_excerpt(message: UserMessage) -> str | None:
    """用户消息空白折叠后的截断摘要，供轮次导航条展示；无文本返回 None。"""
    text = " ".join(content_to_text(message.content).split())
    return text[:HISTORY_SKELETON_USER_EXCERPT_CHARS] or None


def project_history_skeleton(
    messages: list[HistoryMessage],
    fallback_character: str,
    *,
    start_index: int = 0,
) -> list[SessionHistorySkeletonRow]:
    """投影完整 History，并返回锚定索引不小于 start_index 的视觉行。"""
    pairs = index_tool_pairs(messages)
    consumed_results = {index for _, index in pairs.values() if index is not None}
    rows: list[SessionHistorySkeletonRow] = []
    for history_index, message in enumerate(messages):
        if history_index < start_index or history_index in consumed_results:
            continue
        character_name = _character_name(message, fallback_character)
        if has_visible_history_message_row(message):
            rows.append(SessionHistorySkeletonRow(
                row_id=history_row_id(history_index, SessionHistoryRowKind.message),
                history_index=history_index,
                row_kind=SessionHistoryRowKind.message,
                role=message.role.value,
                character_name=character_name,
                is_system_status=isinstance(message, SystemStatusMessage),
                content_excerpt=_user_content_excerpt(message) if isinstance(message, UserMessage) else None,
            ))
        if isinstance(message, AssistantReplyMessage):
            for tool_index, tool_call in enumerate(message.get_tool_calls()):
                rows.append(SessionHistorySkeletonRow(
                    row_id=history_row_id(history_index, SessionHistoryRowKind.tool_card, tool_index),
                    history_index=history_index,
                    row_kind=SessionHistoryRowKind.tool_card,
                    role=Role.TOOL.value,
                    character_name=character_name,
                    tool_index=tool_index,
                    tool_call_id=tool_call.id,
                ))
    return rows


def project_skeleton_links(
    messages: list[HistoryMessage],
    rows: list[SessionHistorySkeletonRow],
) -> list[HistoryRowLink]:
    """Project unambiguous live IDs for the rows in this skeleton response."""
    targets: dict[str, str] = {}
    ambiguous: set[str] = set()
    for row in rows:
        live_id: str | None = None
        if row.row_kind == SessionHistoryRowKind.tool_card:
            if row.tool_call_id:
                live_id = tool_card_live_id(row.tool_call_id)
        else:
            message = messages[row.history_index]
            if isinstance(message, AssistantReplyMessage):
                live_id = message.display_stream_id
        if live_id is None:
            continue
        if live_id in targets and targets[live_id] != row.row_id:
            ambiguous.add(live_id)
        else:
            targets[live_id] = row.row_id
    return [
        HistoryRowLink(live_id=live_id, history_row_id=row_id)
        for live_id, row_id in targets.items()
        if live_id not in ambiguous
    ]


def _message_content_row(
    message: HistoryMessage,
    history_index: int,
    fallback_character: str,
    metrics: MessageMetrics | None,
) -> SessionHistoryContentRow:
    message_suffix: str | None = None
    dynamic_message_suffix: str | None = None
    reasoning_content: str | None = None
    parts = None
    if isinstance(message, UserMessage):
        message_suffix, dynamic_message_suffix = message_suffixes(message)
    elif isinstance(message, AssistantReplyMessage):
        reasoning_content = reply_reasoning_text(message.parts)
        if message.presentation is None:
            parts = reply_display_parts(message.parts)
    conversation = isinstance(message, (UserMessage, AssistantReplyMessage))
    return SessionHistoryContentRow(
        row_id=history_row_id(history_index, SessionHistoryRowKind.message),
        history_index=history_index,
        row_kind=SessionHistoryRowKind.message,
        role=message.role.value,
        character_name=_character_name(message, fallback_character),
        is_system_status=isinstance(message, SystemStatusMessage),
        content=project_message_display_content(message),
        visible_characters=(message.visible_characters or None) if conversation else None,
        response_characters=(message.response_characters or None) if conversation else None,
        message_suffix=message_suffix,
        dynamic_message_suffix=dynamic_message_suffix,
        reasoning_content=reasoning_content,
        reply_parts=parts,
        requires_response=True if isinstance(message, UserMessage) else None,
        tool_call_meta=extract_tool_call_meta(message) if isinstance(message, ToolResultMessage) else None,
        embedded_messages=extract_tool_embedded_messages(message) if isinstance(message, ToolResultMessage) else None,
        is_error=message.is_error if isinstance(message, ToolResultMessage) else None,
        metrics=metrics,
    )


def _tool_card_content_row(
    tool_call: ReplyToolCallPart,
    history_index: int,
    tool_index: int,
    character_name: str,
    result_history_index: int | None,
    result: ToolResultMessage | None,
    metrics: MessageMetrics | None,
) -> SessionHistoryContentRow:
    tool_args, tool_args_raw = _tool_args(tool_call.arguments)
    if result is None:
        status = SessionHistoryToolCardStatus.missing_result
    elif result.is_error:
        status = SessionHistoryToolCardStatus.failed
    else:
        status = SessionHistoryToolCardStatus.succeeded
    card = SessionHistoryToolCard(
        tool_call_id=tool_call.id,
        tool_name=tool_call.name,
        request_args=tool_args,
        request_args_raw=tool_args_raw,
        status=status,
        result_content=project_message_display_content(result) if result is not None else None,
        result_history_index=result_history_index,
        tool_call_meta=extract_tool_call_meta(result) if result is not None else None,
        embedded_messages=extract_tool_embedded_messages(result) if result is not None else None,
        is_error=result.is_error if result is not None else False,
    )
    return SessionHistoryContentRow(
        row_id=history_row_id(history_index, SessionHistoryRowKind.tool_card, tool_index),
        history_index=history_index,
        row_kind=SessionHistoryRowKind.tool_card,
        role=Role.TOOL.value,
        character_name=character_name,
        tool_index=tool_index,
        tool_call_id=tool_call.id,
        content=f"{character_name} ⚡ {tool_call.name}",
        tool_card=card,
        metrics=metrics,
    )


def project_history_content_rows(
    messages: list[HistoryMessage],
    start_index: int,
    end_index: int,
    fallback_character: str,
    metrics_map: dict[int, MessageMetrics] | None = None,
) -> list[SessionHistoryContentRow]:
    """按完整 History 建立配对，并投影命中请求或结果范围的视觉行。"""
    pairs = index_tool_pairs(messages)
    consumed_results = {index for _, index in pairs.values() if index is not None}
    rows: list[SessionHistoryContentRow] = []
    metrics_map = metrics_map or {}
    for history_index, message in enumerate(messages):
        in_range = start_index <= history_index < end_index
        metrics = metrics_map.get(history_index)
        if in_range and history_index not in consumed_results and has_visible_history_message_row(message):
            rows.append(_message_content_row(message, history_index, fallback_character, metrics))
        if not isinstance(message, AssistantReplyMessage):
            continue
        for tool_index, tool_call in enumerate(message.get_tool_calls()):
            _, result_index = pairs[tool_call.id]
            if not in_range and (result_index is None or not start_index <= result_index < end_index):
                continue
            result = messages[result_index] if result_index is not None else None
            if result is not None and not isinstance(result, ToolResultMessage):
                raise ValueError("History tool pair does not point to a tool result")
            rows.append(_tool_card_content_row(
                tool_call, history_index, tool_index, message.character_name, result_index, result, metrics,
            ))
    return rows


def _append_image(
    images: list[SessionHistoryImageResource],
    seen: set[str],
    url: str,
    alt: str,
    history_index: int,
) -> None:
    if not url or url in seen:
        return
    seen.add(url)
    images.append(SessionHistoryImageResource(
        resource_id=f"history:{history_index}:image:{len(images)}", url=url, alt=alt,
    ))


def _scan_markdown_images(
    text: str,
    images: list[SessionHistoryImageResource],
    seen: set[str],
    history_index: int,
) -> None:
    for alt, url in _MARKDOWN_IMAGE_RE.findall(text):
        _append_image(images, seen, url, alt, history_index)


def project_history_resources(messages: list[HistoryMessage], session_id: str) -> SessionHistoryResourcesResponse:
    """提取完整 History 中的图片与下载资源索引，不依赖前端已加载页。"""
    images: list[SessionHistoryImageResource] = []
    downloads: list[SessionHistoryDownloadResource] = []
    image_seen: set[str] = set()
    download_seen: set[str] = set()
    for history_index, message in enumerate(messages):
        has_presentation = False
        scanned_reply_text = False
        if isinstance(message, AssistantReplyMessage):
            has_presentation = message.presentation is not None
            body = message_body(message)
            if isinstance(body, str):
                _scan_markdown_images(body, images, image_seen, history_index)
                scanned_reply_text = True
            elif isinstance(body, dict):
                _scan_structured_resources(body, images, image_seen, downloads, download_seen, history_index)
        for location, block in iter_message_blocks(message):
            if isinstance(block, ImageBlock):
                _append_image(images, image_seen, block.image_url, "", history_index)
            elif has_presentation and not location.presentation:
                # 展示覆盖不隐藏已保存的图片实例，但不提取原回复正文的链接。
                continue
            elif isinstance(block, TextBlock) and not scanned_reply_text:
                _scan_markdown_images(block.text, images, image_seen, history_index)
            elif isinstance(block, StructuredDataBlock):
                _scan_structured_resources(block.data, images, image_seen, downloads, download_seen, history_index)
    return SessionHistoryResourcesResponse(
        session_id=session_id, history_count=len(messages), images=images, downloads=downloads,
    )


def _scan_structured_resources(
    content: dict[str, Any],
    images: list[SessionHistoryImageResource],
    image_seen: set[str],
    downloads: list[SessionHistoryDownloadResource],
    download_seen: set[str],
    history_index: int,
) -> None:
    """只读取既定资源字段，不递归业务 JSON 或重新登记内联媒体。"""
    markdown = content.get("markdown")
    if isinstance(markdown, str):
        _scan_markdown_images(markdown, images, image_seen, history_index)
    download_url = content.get("download_url")
    if isinstance(download_url, str) and download_url not in download_seen:
        download_seen.add(download_url)
        size = content.get("size")
        downloads.append(SessionHistoryDownloadResource(
            resource_id=f"history:{history_index}:download:{len(downloads)}",
            url=download_url,
            filename=str(content.get("filename") or "download"),
            size=size if isinstance(size, int) else None,
        ))
