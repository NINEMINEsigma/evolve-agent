"""History v2 added mod processing and tool result text blocks."""

from pydantic import BaseModel, ConfigDict, Field

from entity.history_type import v1
from entity.history_type.v1.blocks import TextBlock
from .blocks import ModTextBlock


class BaseMessage(v1.BaseMessage):
    mod_fixators: list[ModTextBlock] = Field(default_factory=list)
    mod_keywords_processed: bool = False


class SystemStatusMessage(BaseMessage):
    pass


class CharacterMessage(BaseMessage):
    character_name: str


class CharacterSystemMessage(CharacterMessage):
    pass


class CharacterConversationMessage(v1.CharacterConversationMessage):
    mod_fixators: list[ModTextBlock] = Field(default_factory=list)
    mod_keywords_processed: bool = False


class ToolResultMessage(v1.ToolResultMessage):
    mod_fixators: list[ModTextBlock] = Field(default_factory=list)
    mod_keywords_processed: bool = False
    result_text_blocks: list[TextBlock] = Field(default_factory=list)


class History(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    messages: list[BaseMessage | CharacterConversationMessage | ToolResultMessage] = Field(default_factory=list)
    last_user_message: CharacterConversationMessage | None = None


READ_NAMES = v1.READ_NAMES | {"v1::ModTextBlock": ModTextBlock} | {
    f"entity.messages, {cls.__name__}": cls for cls in (
        History, BaseMessage, SystemStatusMessage, CharacterMessage, CharacterSystemMessage,
        CharacterConversationMessage, ToolResultMessage,
    )
}
