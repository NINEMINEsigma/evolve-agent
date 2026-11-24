"""LLM wire format converters — default tool functions for building OpenAI protocol dicts.

``to_openai_message()`` is the single entry point. It dispatches by message type
to one of three private converters used by the built-in SDK clients.

Anthropic 转换器 ``messages_to_anthropic_list()`` 直接从 ``list[BaseMessage]``
构建 Anthropic Messages API 格式，无需经过 OpenAI 中间层。
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from entity.error import UnsupportedModalityError
from entity.messages import (
    BaseMessage,
    CharacterConversationMessage,
    CharacterSystemMessage,
    ToolCall as MsgToolCall,
    ToolResultMessage,
    TextBlock, StructuredDataBlock, ImageBlock, MessageBlock,
)
from entity.puretype import AssistantContent, Role
from llm_clients.anthropic_codec import encode_blocks
from llm_clients.chat_reasoning import encode_reasoning_details
from llm_clients.message_view import render_message, request_template_reader
from util.message_content import message_to_plain_text


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def to_openai_message(
    message: BaseMessage,
    current_character_agent: str,
    is_last_user_message: bool = False,
    *,
    template_reader: Callable[[str], str] | None = None,
    **kwargs: Any
    ) -> dict[str, Any] | None:
    """Convert a ``BaseMessage`` to an OpenAI protocol dict.

    Dispatches by ``isinstance``:

    - ``ToolResultMessage``          → ``_toolresult_to_openai_dict``
    - ``CharacterConversationMessage`` → ``_charconv_to_openai_dict``
    - others (``BaseMessage``,        → ``_base_to_openai_dict``
              ``CharacterMessage``,
              ``CharacterSystemMessage``)

    Returns ``None`` when the message is invisible to the current agent
    (the request view returned ``None``).
    """
    if isinstance(message, ToolResultMessage):
        return _toolresult_to_openai_dict(
            message, current_character_agent,
            is_last_user_message=is_last_user_message,
            template_reader=template_reader,
            **kwargs,
        )
    if isinstance(message, CharacterConversationMessage):
        return _charconv_to_openai_dict(
            message, current_character_agent,
            is_last_user_message=is_last_user_message,
            template_reader=template_reader,
            **kwargs,
        )
    return _base_to_openai_dict(
        message, current_character_agent,
        is_last_user_message=is_last_user_message,
        template_reader=template_reader,
        **kwargs,
    )


def messages_to_openai_list(
    messages: list[BaseMessage],
    current_character_agent: str,
    *,
    last_user_message: CharacterConversationMessage | None = None,
    source: str = "",
    template_reader: Callable[[str], str] | None = None,
    **kwargs: Any
    ) -> list[dict[str, Any]]:
    """Convert a list of ``BaseMessage`` to a list of OpenAI protocol dicts.

    ``last_user_message`` 用于标记 ``is_last_user_message=True``，
    使请求视图附加 dynamic_message_suffix。
    传入的对象应与 ``messages`` 列表中的同一个对象引用匹配。
    """
    result: list[dict[str, Any]] = []
    template_reader = request_template_reader(template_reader)
    for m in messages:
        is_last = (
            last_user_message is not None
            and m is last_user_message
        )
        d = to_openai_message(
            m, current_character_agent,
            is_last_user_message=is_last, template_reader=template_reader, **kwargs,
        )
        if d is not None:
            if (isinstance(m, CharacterConversationMessage) and d["role"] == "assistant"
                    and source and isinstance(m.content, AssistantContent) and m.content.source == source):
                details = encode_reasoning_details(m.content)
                if details:
                    d["reasoning_details"] = details
                    if any(detail["type"] != "reasoning.encrypted" for detail in details):
                        d.pop("reasoning_content", None)
            result.append(d)
    return result


# ---------------------------------------------------------------------------
# Summary dict — minimal role+content for prompt templates
# ---------------------------------------------------------------------------


def to_summary_dict(
    message: BaseMessage,
) -> dict[str, Any] | None:
    """Convert a ``BaseMessage`` to a minimal dict for LLM prompt templates.

    Returns only ``{"role": ..., "content": raw_text}``.

    Strips tool_calls, reasoning, ``message_suffix``, ``dynamic_message_suffix``,
    role-prefix and identity-prefix decorations — none of which are useful
    for auto-title / auto-tag / history-summary contexts.

    No visibility filtering — title/tag/summary generation requires all messages,
    including those not visible to the current agent.
    """
    return {"role": message.role.value, "content": message_to_plain_text(message)}


# ---------------------------------------------------------------------------
# Private converters
# ---------------------------------------------------------------------------


def _base_to_openai_dict(
    message: BaseMessage,
    current_character_agent: str,
    *,
    template_reader: Callable[[str], str] | None = None,
    **kwargs: Any
    ) -> dict[str, Any] | None:
    """Convert a plain ``BaseMessage`` (or ``CharacterMessage`` /
    ``CharacterSystemMessage``) to an OpenAI protocol dict.
    """
    content = render_message(message, current_character_agent, template_reader=template_reader, **kwargs)
    if content is None:
        return None
    return {
        "role": message.role.value,
        "content": [block.as_object() for block in content] if isinstance(content, list) else content,
    }


def _charconv_to_openai_dict(
    message: CharacterConversationMessage,
    current_character_agent: str,
    *,
    template_reader: Callable[[str], str] | None = None,
    **kwargs: Any
    ) -> dict[str, Any] | None:
    """Convert a ``CharacterConversationMessage`` to an OpenAI protocol dict.

    Handles:
    - visibility filtering (delegated to ``_base_to_openai_dict``)
    - role override (non-self → ``"user"``)
    - reasoning field injection
    - ``tool_calls`` dict array construction
    """
    raw = _base_to_openai_dict(
        message, current_character_agent, template_reader=template_reader, **kwargs,
    )
    if raw is None:
        return None

    # Non-self messages are delivered as user messages to the target agent
    if current_character_agent != message.character_name:
        raw["role"] = Role.USER.value
        return raw

    # Self: inject reasoning + tool_calls
    if message.character_name == current_character_agent:
        reasoning = message.get_reasoning()
        if reasoning:
            raw["reasoning_content"] = reasoning
        if message.tool_calls:
            raw["tool_calls"] = [{"type": "function", "id": tc.id, "function": {
                "name": tc.name, "arguments": tc.arguments_text(),
            }} for tc in message.tool_calls]

    return raw


def _toolresult_to_openai_dict(
    message: ToolResultMessage,
    current_character_agent: str,
    *,
    template_reader: Callable[[str], str] | None = None,
    **kwargs: Any
    ) -> dict[str, Any] | None:
    """Convert a ``ToolResultMessage`` to an OpenAI protocol dict.

    Injects the ``tool_call_id`` field (OpenAI-specific).
    """
    if not message.is_visible_to(current_character_agent):
        return None
    raw = _base_to_openai_dict(
        message, current_character_agent, template_reader=template_reader, **kwargs,
    )
    if raw is None:
        return None
    raw["tool_call_id"] = message.tool_call_id
    return raw


# ---------------------------------------------------------------------------
# Anthropic 转换器
# ---------------------------------------------------------------------------


def _content_to_anthropic_blocks(content: str | list[MessageBlock] | None) -> list[dict[str, Any]]:
    """Encode formal blocks directly as Anthropic input."""
    if content is None:
        return []
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []

    blocks: list[dict[str, Any]] = []
    for block in content:
        if isinstance(block, (TextBlock, StructuredDataBlock)):
            blocks.append({"type": "text", "text": block.to_text()})
        elif isinstance(block, ImageBlock):
            image = _image_url_to_anthropic_image(block.image_url)
            if image is None:
                raise UnsupportedModalityError("Invalid Anthropic image source")
            blocks.append(image)
        else:
            raise UnsupportedModalityError(f"Anthropic input cannot represent {type(block).__name__}")
    return blocks


def _image_url_to_anthropic_image(url: str) -> dict[str, Any] | None:
    """将 OpenAI image_url 格式转换为 Anthropic image block。

    支持 base64 data URL（``data:image/png;base64,...``）和普通 URL。
    """
    if not url:
        return None

    if url.startswith("data:"):
        match = re.match(r"data:([^;]+);base64,(.+)", url)
        if match:
            media_type = match.group(1)
            data = match.group(2)
            return {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": media_type,
                    "data": data,
                },
            }
        return None

    return {
        "type": "image",
        "source": {"type": "url", "url": url},
    }


def _tool_call_to_anthropic_tool_use(tc: MsgToolCall) -> dict[str, Any]:
    """将 entity 的 ``ToolCall`` 转为 Anthropic ``tool_use`` block。"""
    if isinstance(tc.arguments, str):
        raise ValueError(f"Anthropic requires object arguments for tool call {tc.id!r}")
    return {
        "type": "tool_use",
        "id": tc.id,
        "name": tc.name,
        "input": tc.arguments,
    }


def messages_to_anthropic_list(
    messages: list[BaseMessage],
    current_character_agent: str,
    *,
    last_user_message: CharacterConversationMessage | None = None,
    source: str = "",
    template_reader: Callable[[str], str] | None = None,
    **kwargs: Any
    ) -> tuple[list[dict[str, Any]], str]:
    """将 ``list[BaseMessage]`` 直接转换为 Anthropic Messages API 格式。

    返回 ``(anthropic_messages, system_text)``。

    ``last_user_message`` 用于标记 ``is_last_user_message=True``，
    使请求视图附加 dynamic_message_suffix。

    Anthropic 要求：
      - system 提示只能作为顶层 ``system`` 参数，不能穿插在 messages 中。
      - 工具调用结果（tool_result）必须放在 user 消息的 content 列表里。
      - 助手消息的 tool_calls 需要转换为 ``tool_use`` content block。
      - reasoning 内容转换为 ``thinking`` content block。
    """
    system_parts: list[str] = []
    anthropic_messages: list[dict[str, Any]] = []
    pending_tool_results: list[dict[str, Any]] = []
    template_reader = request_template_reader(template_reader)

    def _flush_tool_results() -> None:
        nonlocal pending_tool_results
        if pending_tool_results:
            anthropic_messages.append({
                "role": "user",
                "content": pending_tool_results,
            })
            pending_tool_results = []

    for msg in messages:
        # system 消息提取到顶层
        if isinstance(msg, CharacterSystemMessage):
            content = render_message(msg, current_character_agent, **kwargs)
            if content is None:
                continue
            if isinstance(content, str):
                if content.strip():
                    system_parts.append(content)
            elif isinstance(content, list):
                for block in content:
                    if not isinstance(block, (TextBlock, StructuredDataBlock)):
                        raise UnsupportedModalityError("Anthropic system instructions require text")
                    system_parts.append(block.to_text())
            continue

        if msg.role == Role.SYSTEM:
            content = render_message(msg, current_character_agent, template_reader=template_reader, **kwargs)
            if content is None:
                continue
            if isinstance(content, str) and content.strip():
                system_parts.append(content)
            elif isinstance(content, list):
                for block in content:
                    if not isinstance(block, (TextBlock, StructuredDataBlock)):
                        raise UnsupportedModalityError("Anthropic system instructions require text")
                    system_parts.append(block.to_text())
            continue

        # tool result 消息缓冲到 pending_tool_results
        if isinstance(msg, ToolResultMessage):
            if not msg.is_visible_to(current_character_agent):
                continue
            content = render_message(msg, current_character_agent, **kwargs)
            anthropic_content = _content_to_anthropic_blocks(content)
            if not anthropic_content:
                anthropic_content = [{"type": "text", "text": ""}]
            pending_tool_results.append({
                "type": "tool_result",
                "tool_use_id": msg.tool_call_id,
                "content": anthropic_content,
                "is_error": msg.is_error,
            })
            continue

        _flush_tool_results()

        # 角色对话消息
        if isinstance(msg, CharacterConversationMessage):
            is_last_user = (
                last_user_message is not None
                and msg is last_user_message
            )
            content = render_message(
                msg, current_character_agent, is_last_user_message=is_last_user,
                template_reader=template_reader, **kwargs,
            )
            if content is None:
                continue

            is_self = msg.character_name == current_character_agent
            anthropic_content = _content_to_anthropic_blocks(content)

            if is_self:
                # 自己的消息：assistant 角色
                # 注入 thinking block（若有 reasoning）
                if isinstance(msg.content, AssistantContent) and msg.content.source == source:
                    native = encode_blocks(msg.content, {tc.id: _tool_call_to_anthropic_tool_use(tc) for tc in msg.tool_calls or ()})
                    if native:
                        anthropic_messages.append({"role": "assistant", "content": native})
                    continue
                # 注入 tool_use blocks（若有 tool_calls）
                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        anthropic_content.append(_tool_call_to_anthropic_tool_use(tc))

                if not anthropic_content:
                    continue
                anthropic_messages.append({
                    "role": "assistant",
                    "content": anthropic_content,
                })
            else:
                # 非自己的消息：user 角色
                if not anthropic_content:
                    continue
                anthropic_messages.append({
                    "role": "user",
                    "content": anthropic_content,
                })
            continue

        # 普通 BaseMessage
        content = render_message(msg, current_character_agent, **kwargs)
        if content is None:
            continue
        anthropic_content = _content_to_anthropic_blocks(content)
        if not anthropic_content:
            continue
        anthropic_messages.append({
            "role": msg.role.value,
            "content": anthropic_content,
        })

    _flush_tool_results()

    system = "\n\n".join(system_parts) if system_parts else ""
    return anthropic_messages, system
