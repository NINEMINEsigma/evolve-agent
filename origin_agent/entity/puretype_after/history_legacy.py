"""Frozen History storage shapes, decoded only for in-memory migration."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from entity.messages import BaseMessage, CharacterConversationMessage, MessageBlock, ModTextBlock, TextBlock
from entity.puretype import Role


class LegacyToolResultV1(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    content: str | dict[str, Any] | list[MessageBlock]
    role: Role
    character_name: str
    tool_call_id: str


class LegacyToolResultV2(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    content: str | dict[str, Any] | list[MessageBlock]
    role: Role
    character_name: str
    tool_call_id: str
    mod_fixators: list[ModTextBlock] = Field(default_factory=list)
    mod_keywords_processed: bool = False
    result_text_blocks: list[TextBlock] = Field(default_factory=list)


class LegacyHistoryV1(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    messages: list[BaseMessage | LegacyToolResultV1] = Field(default_factory=list)
    last_user_message: CharacterConversationMessage | None = None


class LegacyHistoryV2(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    messages: list[BaseMessage | LegacyToolResultV2] = Field(default_factory=list)
    last_user_message: CharacterConversationMessage | None = None
