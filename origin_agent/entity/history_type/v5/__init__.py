"""History v5 recorded which display fields derive from Responses output."""

from pydantic import BaseModel, Field

from entity.history_type import v2, v4


class StoredResponsesTurn(v4.ResponsesTurn):
    derive_content: bool
    derive_reasoning: bool


class CharacterConversationMessage(v4.CharacterConversationMessage):
    responses_turn: StoredResponsesTurn | None = None


class History(BaseModel):
    messages: list[v2.BaseMessage | CharacterConversationMessage] = Field(default_factory=list)
    last_user_message: CharacterConversationMessage | None = None


READ_NAMES = v4.READ_NAMES | {
    "entity.messages, CharacterConversationMessage": CharacterConversationMessage,
    "v5::StoredResponsesTurn": StoredResponsesTurn,
}
