"""History v1, including the original nested function-call format."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from entity.content_block import MessageBlock
from entity.puretype import Role
from .blocks import AudioBlock, ImageBlock, MediaBlock, TextBlock, VideoBlock


class FunctionCall(BaseModel):
    name: str
    arguments: str


class ToolCall(BaseModel):
    id: str
    type: str
    function: FunctionCall


class BaseMessage(BaseModel):
    role: Role
    content: str | dict[str, Any] | list[MessageBlock]


class SystemStatusMessage(BaseMessage):
    pass


class CharacterMessage(BaseMessage):
    character_name: str


class CharacterSystemMessage(CharacterMessage):
    pass


class CharacterConversationMessage(CharacterMessage):
    reasoning: str | None = None
    visible_characters: list[str] | None = None
    response_characters: list[str] | None = None
    tool_calls: list[ToolCall] | None = None
    message_suffix: str | None = None
    dynamic_message_suffix: str | None = None


class ToolResultMessage(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    content: str | dict[str, Any] | list[MessageBlock]
    role: Role
    character_name: str
    tool_call_id: str


class History(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    messages: list[BaseMessage | ToolResultMessage] = Field(default_factory=list)
    last_user_message: CharacterConversationMessage | None = None


READ_NAMES = {
    f"entity.messages, {cls.__name__}": cls for cls in (
        History, BaseMessage, SystemStatusMessage, CharacterMessage, CharacterSystemMessage,
        CharacterConversationMessage, ToolResultMessage, FunctionCall, ToolCall,
        AudioBlock, ImageBlock, MediaBlock, TextBlock, VideoBlock,
    )
}
