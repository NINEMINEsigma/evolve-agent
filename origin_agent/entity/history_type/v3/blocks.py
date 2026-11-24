import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, InstanceOf, field_validator

from entity.constant import EMBEDDED_USER_MESSAGE_END, EMBEDDED_USER_MESSAGE_START
from entity.content_block import MessageBlock
from entity.history_type.v1.blocks import AudioBlock, ImageBlock, TextBlock, VideoBlock
from entity.history_type.v2.blocks import ModTextBlock
from entity.puretype import JSONObject, Role
from util.json_value import validate_json_value


class StructuredDataBlock(MessageBlock):
    """Keep JSON data typed until the model or transport boundary."""

    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    data: JSONObject

    @field_validator("data", mode="before")
    @classmethod
    def _validate_data(cls, value: object) -> object:
        if not isinstance(value, dict):
            raise TypeError("Structured data must be a JSON object")
        validate_json_value(value)
        return value

    def to_text(self) -> str:
        return json.dumps(self.data, ensure_ascii=False, allow_nan=False)

    def as_object(self) -> dict[str, str]:
        return {"type": "text", "text": self.to_text()}


FormalBlock = (
    InstanceOf[ModTextBlock] | InstanceOf[TextBlock] | InstanceOf[StructuredDataBlock] | InstanceOf[ImageBlock]
    | InstanceOf[AudioBlock] | InstanceOf[VideoBlock]
)


class EmbeddedUserMessage(BaseModel):
    """A user input carried by a tool result, without a new top-level turn."""

    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    role: Literal[Role.USER] = Role.USER
    character_name: str
    source: str
    timestamp: str
    content: list[FormalBlock]
    visible_characters: list[str] | None = None
    response_characters: list[str] | None = None

    def as_content_blocks(self) -> list[MessageBlock]:
        header = EMBEDDED_USER_MESSAGE_START.format(
            character_name=self.character_name, source=self.source, timestamp=self.timestamp,
            visible_characters=json.dumps(self.visible_characters, ensure_ascii=False),
            response_characters=json.dumps(self.response_characters, ensure_ascii=False),
        )
        return [TextBlock(text=header), *self.content, TextBlock(text=EMBEDDED_USER_MESSAGE_END)]
