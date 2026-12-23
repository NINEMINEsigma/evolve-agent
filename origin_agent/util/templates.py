"""统一模板读取工具。"""

from __future__ import annotations

import logging
from pathlib import Path

from util.pathutils import get_templates_dir

logger = logging.getLogger(__name__)


def select_template_root() -> Path:
    """返回模板根目录。"""
    return get_templates_dir()


def read_template_path(name: str) -> Path:
    """返回模板文件路径。"""
    return get_templates_dir() / name


def read_template(name: str) -> str:
    """读取模板文本，缺失或读取失败时返回空字符串。"""
    path = read_template_path(name)
    if not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        logger.warning("Failed to read template %s: %s", path, exc)
        return ""


def render_multi_agent_prompt(
    template: str, character_name: str, *, routing_enabled: bool = True,
) -> str:
    """Render the main-session Agent prompt with the applicable routing contract.

    ``routing_enabled`` is false for a main session containing only its main
    Agent. In that one-to-one case, omitting routing tags has the same meaning
    as visible-to-all plus no next responder.

    Template placeholders:
    - ``{{CHARACTER_NAME}}``: current Agent role name
    - ``{{ROUTING_INSTRUCTIONS}}``: multi-Agent or one-to-one routing contract
    - the routing placeholders used by the multi-Agent contract
    """
    from entity.constant import (
        ALL_AGENTS_CHARACTER_REF_NAME,
        MULTI_AGENT_ROUTING_RESPONSE_NONE,
        MULTI_AGENT_ROUTING_TAG_RESPONSE,
        MULTI_AGENT_ROUTING_TAG_VISIBLE,
    )

    if routing_enabled:
        routing_instructions = (
            "Use routing tags only when you intentionally hand off the conversation to "
            "another participating Agent. For an ordinary direct conversation between "
            "you and the user, omit all routing tags. Omitting them is exactly "
            f"equivalent to `@{MULTI_AGENT_ROUTING_TAG_VISIBLE}({ALL_AGENTS_CHARACTER_REF_NAME})` "
            f"and `@{MULTI_AGENT_ROUTING_TAG_RESPONSE}({MULTI_AGENT_ROUTING_RESPONSE_NONE})`: "
            "make the reply visible to all participants and end the cascade.\n\n"
            "## Routing Tags (only when handing off to another Agent)\n"
            "```text\n"
            f"@{MULTI_AGENT_ROUTING_TAG_VISIBLE}(Noire, 杏)      -- who can see this message (default: all current participants)\n"
            f"@{MULTI_AGENT_ROUTING_TAG_VISIBLE}({ALL_AGENTS_CHARACTER_REF_NAME})     -- shorthand for visible to all current participants\n"
            f"@{MULTI_AGENT_ROUTING_TAG_RESPONSE}(Noire)         -- who should speak next\n"
            f"@{MULTI_AGENT_ROUTING_TAG_RESPONSE}({MULTI_AGENT_ROUTING_RESPONSE_NONE})          -- explicitly end the current cascade\n"
            "```"
        )
    else:
        routing_instructions = (
            "This is a one-to-one conversation: only you and the user are participating. "
            "Do not output routing tags. The default behavior is exactly equivalent to "
            f"`@{MULTI_AGENT_ROUTING_TAG_VISIBLE}({ALL_AGENTS_CHARACTER_REF_NAME})` and "
            f"`@{MULTI_AGENT_ROUTING_TAG_RESPONSE}({MULTI_AGENT_ROUTING_RESPONSE_NONE})`: "
            "make the reply visible to all participants and end the cascade."
        )

    return (
        template.replace("{{CHARACTER_NAME}}", character_name)
        .replace("{{ROUTING_INSTRUCTIONS}}", routing_instructions)
        .replace("{{TAG_VISIBLE}}", MULTI_AGENT_ROUTING_TAG_VISIBLE)
        .replace("{{TAG_RESPONSE}}", MULTI_AGENT_ROUTING_TAG_RESPONSE)
        .replace("{{ALL_AGENTS}}", ALL_AGENTS_CHARACTER_REF_NAME)
        .replace("{{RESPONSE_NONE}}", MULTI_AGENT_ROUTING_RESPONSE_NONE)
    )
