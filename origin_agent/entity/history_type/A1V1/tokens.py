"""Stable write names and read-only aliases for the formal History formats."""

from entity.constant import HISTORY_A1V1_KEY, HISTORY_A1V2_KEY as HISTORY_KEY
from . import message_models

_HISTORY_CLASSES = (
    message_models.History, message_models.UserMessage, message_models.AssistantReplyMessage,
    message_models.ToolResultMessage, message_models.SystemPromptMessage, message_models.SystemStatusMessage,
    message_models.TextBlock, message_models.StructuredDataBlock, message_models.ImageBlock,
    message_models.AudioBlock, message_models.VideoBlock, message_models.ReplyBodyPart,
    message_models.ReasoningPart, message_models.ReplyToolCallPart, message_models.ContextExtensionBlock,
    message_models.ExtensionMode, message_models.EmbeddedUserMessage, message_models.ToolCallMeta,
)

WRITE_NAMES = {cls: f"{HISTORY_KEY}::{cls.__name__}" for cls in _HISTORY_CLASSES}
READ_A1V1_NAMES = {f"{HISTORY_A1V1_KEY}::{cls.__name__}": cls for cls in _HISTORY_CLASSES}
