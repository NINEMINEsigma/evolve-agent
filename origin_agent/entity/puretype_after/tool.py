"""Invocation-local tool output and input material, with no business methods."""

from pydantic import BaseModel, ConfigDict

from entity.messages import EmbeddedUserMessage, FormalBlock


class ToolOutput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    blocks: tuple[FormalBlock, ...] = ()
    is_error: bool = False
    user_blocks: tuple[FormalBlock, ...] = ()


class ReservedToolInputs(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    messages: tuple[EmbeddedUserMessage, ...]
    consumed_client_message_ids: tuple[str, ...]


class MessageBlockLocation(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    block_index: int
    embedded_message_index: int | None = None
