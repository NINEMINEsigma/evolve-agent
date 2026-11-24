"""Wire names for A1V1, independent of the Python module layout."""

from entity.constant import HISTORY_A1V1_KEY as HISTORY_KEY
from entity.context_extension import ContextExtensionBlock
from entity.puretype import (
    AnswerPart, AssistantContent, CallPosition, PresentedAssistantContent,
    ReasoningPart, TextFragment, ToolCallMeta,
)
from .history import History
from .messages import (
    AudioBlock, BaseMessage, CharacterConversationMessage, CharacterMessage, CharacterSystemMessage,
    EmbeddedUserMessage, ImageBlock, MediaBlock, ModTextBlock, StructuredDataBlock, SystemStatusMessage,
    TextBlock, ToolCall, ToolResultMessage, VideoBlock,
)

VERSIONED_TYPES = (
    History, ToolCall, ContextExtensionBlock, AnswerPart, AssistantContent, CallPosition,
    PresentedAssistantContent, ReasoningPart, TextFragment,
)

WRITE_NAMES = {
    **{cls: f"{HISTORY_KEY}::{cls.__name__}" for cls in VERSIONED_TYPES},
    **{cls: f"entity.messages, {cls.__name__}" for cls in (
        AudioBlock, BaseMessage, CharacterConversationMessage, CharacterMessage,
        CharacterSystemMessage, ImageBlock, MediaBlock, SystemStatusMessage, TextBlock, VideoBlock,
    )},
    ModTextBlock: "v1::ModTextBlock",
    StructuredDataBlock: "v3::StructuredDataBlock",
    EmbeddedUserMessage: "v3::EmbeddedUserMessage",
    ToolResultMessage: "v3::ToolResultMessage",
    ToolCallMeta: "v1::ToolCallMeta",
}
