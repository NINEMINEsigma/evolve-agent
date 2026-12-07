"""Projection of formal child-session messages for the chat view."""

from entity.constant import USER_CHARACTER_NAME
from entity.history_type import UserMessage
from entity.puretype import SubAgentFeedback
from entry.agent_support.multimodal import project_message_display_content
from llm_clients.message_view import message_suffixes


def project_subagent_user_feedback(message: UserMessage, *, history_index: int) -> SubAgentFeedback:
    fixed, dynamic = message_suffixes(message)
    return SubAgentFeedback(
        role="user",
        content=project_message_display_content(message),
        character_name=message.character_name or USER_CHARACTER_NAME,
        history_index=history_index,
        context_ready=message.mod_keywords_processed,
        message_suffix=fixed or None,
        dynamic_message_suffix=dynamic or None,
    )
