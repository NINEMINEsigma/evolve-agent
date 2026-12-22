"""Read a page of dialogue from the current main-session History."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import TYPE_CHECKING

from entity.error import LifecycleFailure
from entity.history_type import (
    AssistantReplyMessage, EmbeddedUserMessage, History, SystemStatusMessage, ToolResultMessage, UserMessage,
)
from entity.puretype import Role, SessionConversationItem, SessionConversationPage, SessionConversationRequest
from interface.runtime_system import IRuntimeSystem
from util.message_content import content_blocks_to_plain_text, message_to_plain_text

if TYPE_CHECKING:
    from entry.base_agent_loop import IMainSessionLoop


def _conversation_rows(
    history: History,
) -> Iterator[tuple[int, int | None, UserMessage | AssistantReplyMessage | EmbeddedUserMessage | SystemStatusMessage]]:
    for history_index, message in enumerate(history.iter_messages()):
        if isinstance(message, (UserMessage, AssistantReplyMessage, SystemStatusMessage)):
            yield history_index, None, message
        elif isinstance(message, ToolResultMessage):
            for embedded_index, embedded in enumerate(message.embedded_messages):
                yield history_index, embedded_index, embedded


def read_session_conversation(
    loop: IMainSessionLoop, request: SessionConversationRequest,
) -> SessionConversationPage:
    runtime = loop.loop.app.get_system(IRuntimeSystem)
    if asyncio.get_running_loop() is not runtime.loop:
        raise LifecycleFailure("Conversation reads require the owning runtime loop")
    items: list[SessionConversationItem] = []
    total = 0
    end = request.index + request.length
    for history_index, embedded_index, message in _conversation_rows(loop.loop.history):
        content = (
            content_blocks_to_plain_text(message.content)
            if isinstance(message, EmbeddedUserMessage) else message_to_plain_text(message)
        )
        # 正文为空的条目不占用对话序号；上下文扩展不参与正文投影。
        if not content.strip():
            continue
        index = total
        total += 1
        if not request.index <= index < end:
            continue
        if isinstance(message, SystemStatusMessage):
            items.append(SessionConversationItem(
                index=index, history_index=history_index, embedded_message_index=None,
                role="system", character_name=None, content=content,
            ))
            continue
        items.append(SessionConversationItem(
            index=index, history_index=history_index, embedded_message_index=embedded_index,
            role="assistant" if message.role == Role.ASSISTANT else "user",
            character_name=message.character_name, content=content,
        ))
    return SessionConversationPage(
        session_id=request.session_id, index=request.index, length=request.length,
        total_conversation_messages=total, next_index=end if end < total else None,
        messages=items,
    )
