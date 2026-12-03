"""Invocation-local tool output and input material, with no business methods."""

from typing import Any

from pydantic import BaseModel, ConfigDict

from entity.history_type import EmbeddedUserMessage, FormalBlock, ToolCallMeta
from entity.puretype import MessageContent


class ToolOutput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    blocks: tuple[FormalBlock, ...] = ()
    is_error: bool = False
    user_blocks: tuple[FormalBlock, ...] = ()
    loaded_mod_names: tuple[str, ...] = ()


class ToolResultNotification(BaseModel):
    tool_name: str
    session_id: str
    tool_call_id: str
    character_name: str
    display_content: MessageContent
    is_error: bool
    tool_call_meta: ToolCallMeta
    embedded_messages: list[dict[str, Any]] | None = None
    consumed_client_message_ids: list[str] | None = None


class ReservedToolInputs(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    messages: tuple[EmbeddedUserMessage, ...]
    consumed_client_message_ids: tuple[str, ...]


class MessageBlockLocation(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    block_index: int
    embedded_message_index: int | None = None
    reply_part_index: int | None = None
    presentation: bool = False
