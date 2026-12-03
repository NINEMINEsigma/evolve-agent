"""Stable names for the current A1V1 History format."""

from entity.constant import HISTORY_A1V1_KEY as HISTORY_KEY
from . import message_models

WRITE_NAMES = {
    cls: f"{HISTORY_KEY}::{cls.__name__}" for cls in (
        message_models.History, message_models.UserMessage, message_models.AssistantReplyMessage,
        message_models.ToolResultMessage, message_models.SystemPromptMessage, message_models.SystemStatusMessage,
        message_models.TextBlock, message_models.StructuredDataBlock, message_models.ImageBlock,
        message_models.AudioBlock, message_models.VideoBlock, message_models.ReplyBodyPart,
        message_models.ReasoningPart, message_models.ReplyToolCallPart, message_models.ContextExtensionBlock,
        message_models.ExtensionMode, message_models.EmbeddedUserMessage, message_models.ToolCallMeta,
    )
}
