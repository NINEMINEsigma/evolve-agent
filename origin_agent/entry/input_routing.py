"""Shared routing tag parsing and queued dynamic-callback rules."""

from __future__ import annotations

import re

from entity.constant import (
    ALL_AGENTS_CHARACTER_REF_NAME,
    DYNAMIC_ENDPOINT_SOURCE,
    INTERAGENT_MESSAGE_SOURCE,
    SCRIPT_RESULT_SOURCE,
    MULTI_AGENT_ROUTING_RESPONSE_NONE,
    MULTI_AGENT_ROUTING_RESPONSE_NULL,
    MULTI_AGENT_ROUTING_TAG_RESPONSE,
    MULTI_AGENT_ROUTING_TAG_VISIBLE,
)
from entity.error import LifecycleFailure
from entity.puretype import AgentResponse, MessageContent, QueuedMessage


_ROUTING_TAG_PATTERN = re.compile(r"@(\w+)\((.*?)\)")


def parse_routing_tags(text: str) -> AgentResponse:
    """Parse @visible(...) / @response(...) tags as a side channel.

    The original text is always preserved in ``content``. Tags accumulate in
    order, ``none``/``null`` clear the accumulated list, and ``all`` expands to
    the all-agents reference marker which callers resolve against the loaded set.
    """
    if not text:
        return AgentResponse(content="")
    visible_characters: list[str] = []
    response_characters: list[str] = []
    visible_tagged = False
    response_tagged = False

    def split_names(payload: str) -> list[str]:
        return [name.strip() for name in payload.split(",") if name.strip()]

    def process_match(match: re.Match[str]) -> str:
        nonlocal visible_characters, response_characters, visible_tagged, response_tagged
        key = match.group(1).lower()
        payload = match.group(2).strip()
        lowered = payload.lower()
        if key == MULTI_AGENT_ROUTING_TAG_VISIBLE:
            visible_tagged = True
            if lowered in (MULTI_AGENT_ROUTING_RESPONSE_NONE, MULTI_AGENT_ROUTING_RESPONSE_NULL, ""):
                visible_characters = []
            elif lowered in (ALL_AGENTS_CHARACTER_REF_NAME, "all", "all-agents"):
                visible_characters = [ALL_AGENTS_CHARACTER_REF_NAME]
            else:
                if visible_characters == [ALL_AGENTS_CHARACTER_REF_NAME]:
                    visible_characters = []
                visible_characters.extend(
                    name for name in split_names(payload) if name not in visible_characters
                )
        elif key == MULTI_AGENT_ROUTING_TAG_RESPONSE:
            response_tagged = True
            if lowered in (
                MULTI_AGENT_ROUTING_RESPONSE_NONE,
                MULTI_AGENT_ROUTING_RESPONSE_NULL,
                "",
            ):
                response_characters = []
            elif lowered in (ALL_AGENTS_CHARACTER_REF_NAME, "all", "all-agents"):
                response_characters = [ALL_AGENTS_CHARACTER_REF_NAME]
            else:
                if response_characters == [ALL_AGENTS_CHARACTER_REF_NAME]:
                    response_characters = []
                response_characters.extend(
                    name for name in split_names(payload) if name not in response_characters
                )
        return match.group(0)

    _ROUTING_TAG_PATTERN.sub(process_match, text)
    return AgentResponse(
        content=text,
        visible_characters=visible_characters,
        response_characters=response_characters,
        visible_tagged=visible_tagged,
        response_tagged=response_tagged,
    )


def routing_text_from_content(content: MessageContent) -> str:
    """Extract only text blocks from a message payload for tag parsing."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(parts)
    return ""


def directed_input_target(item: QueuedMessage) -> str | None:
    if item.source not in (DYNAMIC_ENDPOINT_SOURCE, INTERAGENT_MESSAGE_SOURCE, SCRIPT_RESULT_SOURCE):
        return None
    visible = item.visible_characters
    response = item.response_characters
    if (
        visible is None or len(visible) != 1 or not visible[0]
        or response != visible
    ):
        raise LifecycleFailure("Directed inputs must declare one matching visible and response target")
    return visible[0]


def blocks_tool_input(item: QueuedMessage) -> bool:
    return item.require_tool_call or item.goal_ticket is not None
