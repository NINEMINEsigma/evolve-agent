"""Current History types and the public hook result contract."""

from entity.context_extension import ContextExtensionBlock
from entity.history_type import (
    AssistantReplyMessage, AudioBlock, BaseTextBlock, CharacterContentMessage, CharacterConversationMessage,
    ContentMessage, EmbeddedUserMessage, ExtensionMode, FormalBlock, History, HistoryMessage, ImageBlock,
    IMediaBlock as MediaBlock, ModelMessage, ReasoningPart, ReplyBodyPart, ReplyPart, ReplyToolCallPart,
    StructuredDataBlock, SystemPromptMessage, SystemStatusMessage, TextBlock, ToolCallMeta, ToolResultMessage,
    UserMessage, VideoBlock,
)
