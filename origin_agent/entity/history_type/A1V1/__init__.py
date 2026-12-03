"""Current A1V1 message graph and History migration entry points."""

from .history_tool_pairing import index_tool_pairs
from .message_models import (
    AssistantReplyMessage, AudioBlock, BaseTextBlock, CharacterContentMessage, CharacterConversationMessage,
    ContentMessage, ContextExtensionBlock, EmbeddedUserMessage, ExtensionMode, FormalBlock, History,
    HistoryMessage, ImageBlock, IMediaBlock, ModelMessage, ReasoningPart, ReplyBodyPart, ReplyPart,
    ReplyToolCallPart, StructuredDataBlock, SystemPromptMessage, SystemStatusMessage, TextBlock, ToolCallMeta,
    ToolResultMessage, UserMessage, VideoBlock, is_visible_to_model,
)
from .migration import check_history_links, normalize_history
from .tokens import HISTORY_KEY, WRITE_NAMES

__all__ = [
    "AssistantReplyMessage", "AudioBlock", "BaseTextBlock", "CharacterContentMessage", "CharacterConversationMessage",
    "ContentMessage", "ContextExtensionBlock", "EmbeddedUserMessage", "ExtensionMode", "FormalBlock", "History",
    "HistoryMessage", "ImageBlock", "IMediaBlock", "ModelMessage", "ReasoningPart", "ReplyBodyPart", "ReplyPart",
    "ReplyToolCallPart", "StructuredDataBlock", "SystemPromptMessage", "SystemStatusMessage", "TextBlock", "ToolCallMeta",
    "ToolResultMessage", "UserMessage", "VideoBlock", "is_visible_to_model", "index_tool_pairs", "check_history_links",
    "normalize_history", "HISTORY_KEY", "WRITE_NAMES",
]
