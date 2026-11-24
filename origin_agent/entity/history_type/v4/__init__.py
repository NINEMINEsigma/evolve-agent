"""History v4 stored Responses output alongside the displayed message."""

from pydantic import BaseModel, Field

from entity.history_type import v2, v3
from entity.puretype import JSONObject


class ResponsesTurn(BaseModel):
    scope: str
    items: list[JSONObject]


class CharacterConversationMessage(v2.CharacterConversationMessage):
    responses_turn: ResponsesTurn | None = None


class History(BaseModel):
    messages: list[v2.BaseMessage | CharacterConversationMessage] = Field(default_factory=list)
    last_user_message: CharacterConversationMessage | None = None


READ_NAMES = v3.READ_NAMES | {
    "entity.messages, CharacterConversationMessage": CharacterConversationMessage,
    "v4::ResponsesTurn": ResponsesTurn,
}
