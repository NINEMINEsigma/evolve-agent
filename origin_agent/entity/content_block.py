"""Common base of formal message blocks, independent of conversation messages."""

from pydantic import BaseModel, Field


class MessageBlock(BaseModel):
    forward_result_content: str | None = Field(default=None, description="forward result content")

    def as_object(self) -> dict:
        raise NotImplementedError("Subclass must implement this method")
