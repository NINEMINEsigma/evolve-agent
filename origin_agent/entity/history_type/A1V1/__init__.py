"""Message graph for the A1V1 storage format."""

from .history import History
from .messages import (
    AudioBlock, BaseMessage, CharacterConversationMessage, CharacterMessage,
    CharacterSystemMessage, ContextExtensionBlock, EmbeddedUserMessage, FormalBlock, ImageBlock,
    MediaBlock, MessageBlock, ModTextBlock, StructuredDataBlock, SystemStatusMessage,
    TextBlock, ToolCall, ToolResultMessage, VideoBlock,
)
from .migration import check_history_links, normalize_history
from .tokens import HISTORY_KEY, WRITE_NAMES

__all__ = [
    "AudioBlock", "BaseMessage", "CharacterConversationMessage", "CharacterMessage",
    "CharacterSystemMessage", "ContextExtensionBlock", "EmbeddedUserMessage", "FormalBlock", "History", "ImageBlock",
    "MediaBlock", "MessageBlock", "ModTextBlock", "StructuredDataBlock", "SystemStatusMessage",
    "TextBlock", "ToolCall", "ToolResultMessage", "VideoBlock",
    "check_history_links", "normalize_history",
    "HISTORY_KEY", "WRITE_NAMES",
]
