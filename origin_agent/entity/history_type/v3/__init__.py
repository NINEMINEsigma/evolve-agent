"""History v3 introduced formal tool results and embedded user messages."""

from typing import Literal

from pydantic import BaseModel, InstanceOf, StrictBool

from entity.history_type.v2 import BaseMessage, CharacterConversationMessage, CharacterMessage, READ_NAMES as V2_NAMES
from entity.puretype import Role, ToolCallMeta
from .blocks import EmbeddedUserMessage, FormalBlock, StructuredDataBlock


class ToolResultMessage(CharacterMessage):
    role: Literal[Role.TOOL]
    content: list[FormalBlock]
    tool_call_id: str
    is_error: StrictBool
    call_meta: InstanceOf[ToolCallMeta] | None
    embedded_messages: list[InstanceOf[EmbeddedUserMessage]]


class History(BaseModel):
    messages: list[BaseMessage | CharacterConversationMessage]
    last_user_message: CharacterConversationMessage | None


READ_NAMES = V2_NAMES | {
    "v3::ToolResultMessage": ToolResultMessage,
    "v3::EmbeddedUserMessage": EmbeddedUserMessage,
    "v3::StructuredDataBlock": StructuredDataBlock,
    "v1::ToolCallMeta": ToolCallMeta,
}
