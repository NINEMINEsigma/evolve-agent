"""Ordered, durable facts about an assistant reply."""

from pydantic import BaseModel, ConfigDict, Field
from .json_value import JSONObject
from entity.content_block import MessageBlock


class _AssistantData(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="always", allow_inf_nan=False)


class TextFragment(_AssistantData):
    text: str
    annotations: list[JSONObject] = Field(default_factory=list)
    refused: bool = False
    attributes: JSONObject = Field(default_factory=dict)


class AnswerPart(_AssistantData):
    fragments: list[TextFragment]
    reference: str | None = None
    phase: str | None = None
    separator: str = ""
    attributes: JSONObject = Field(default_factory=dict)


class ReasoningPart(_AssistantData):
    text: list[TextFragment] = Field(default_factory=list)
    summary: list[TextFragment] = Field(default_factory=list)
    encrypted: str | None = None
    signature: str | None = None
    reference: str | None = None
    attributes: JSONObject = Field(default_factory=dict)


class CallPosition(_AssistantData):
    call_id: str
    reference: str | None = None
    attributes: JSONObject = Field(default_factory=dict)


class AssistantContent(_AssistantData):
    source: str
    parts: list[AnswerPart | ReasoningPart | CallPosition]


class PresentedAssistantContent(AssistantContent):
    """An explicitly different display body alongside the original reply."""

    presentation: str | JSONObject | list[MessageBlock]
