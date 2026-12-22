"""Pre-message request and result models for interagent MCP tools."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from entity.constant.interagent import (
    INTERAGENT_HISTORY_DEFAULT_LENGTH,
    INTERAGENT_HISTORY_MAX_LENGTH,
)
from .token_usage import TokenUsageRecord


class SessionReferenceRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    session_id: str = Field(min_length=1)


class SendSessionMessageRequest(SessionReferenceRequest):
    message: str = Field(min_length=1, pattern=r"\S", description="Non-blank text to send to the target session's main Agent.")


class SendSessionMessageResult(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    session_id: str
    agent_name: str
    queued: Literal[True]


class LocalCreateSessionResult(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    session_id: str = Field(min_length=1)
    llm_profile_name: str | None
    approval_mode: Literal["yolo"]
    parents: list[str]


class SessionEndpointsRequest(SessionReferenceRequest):
    agent_name: str | None = Field(default=None, min_length=1)


class CreateSessionRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    llm_profile_name: str | None = Field(default=None, min_length=1)
    sources: list[Annotated[str, Field(strict=True, min_length=1)]] = Field(default_factory=list)


class ListLLMProfilesRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class ListLLMProfilesResult(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    profile_names: list[str]


class SessionConversationRequest(SessionReferenceRequest):
    index: int = Field(default=0, ge=0, description="Zero-based position among non-blank conversation bodies.")
    length: int = Field(
        default=INTERAGENT_HISTORY_DEFAULT_LENGTH,
        ge=1,
        le=INTERAGENT_HISTORY_MAX_LENGTH,
    )


class AgentContextLimit(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    max_context_tokens: int | None = Field(ge=0)
    model: str | None


class CurrentAgentContext(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    prompt_tokens: int | None = Field(
        ge=0, description="Latest measured prompt usage; null means not yet measured.",
    )
    max_context_tokens: int | None = Field(
        ge=0,
        description="Query-time configured limit; zero declares no effective limit, null means no profile.",
    )
    model: str | None = Field(description="Query-time configured model, or null when no profile is selected.")


class SessionUsageResult(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    session_id: str
    usage: TokenUsageRecord = Field(description="Complete saved usage snapshot with request-time limits and models.")
    contexts: dict[str, CurrentAgentContext] = Field(description="Current participants with query-time limits and latest measured usage.")


class InteragentEndpoint(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    session_id: str
    agent_name: str
    name: str
    created_at: float = Field(ge=0, allow_inf_nan=False)
    url: str
    absolute_url: str


class SessionEndpointsResult(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    session_id: str
    endpoints: list[InteragentEndpoint]


class CreateSessionResult(LocalCreateSessionResult):
    endpoint: InteragentEndpoint


class EnsureEndpointResult(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    session_id: str
    endpoint: InteragentEndpoint
    created: bool


class SessionConversationItem(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    index: int = Field(ge=0, description="Zero-based position in the filtered conversation.")
    history_index: int = Field(ge=0, description="Original History message position, unaffected by filtering.")
    embedded_message_index: int | None = Field(ge=0, description="Original position in the containing tool result, or null.")
    role: Literal["user", "assistant", "system"] = Field(
        description="Dialogue role, or system for a saved status/error; model system prompts are excluded.",
    )
    character_name: str | None = Field(description="Actual dialogue character, or null for a saved system status.")
    content: str = Field(description="Non-blank body text, without context extensions; media uses placeholders.")


class SessionConversationPage(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    session_id: str
    index: int = Field(ge=0)
    length: int = Field(ge=1, le=INTERAGENT_HISTORY_MAX_LENGTH)
    total_conversation_messages: int = Field(
        ge=0, description="Total non-blank dialogue bodies, embedded inputs and saved system status messages after filtering.",
    )
    next_index: int | None = Field(ge=0, description="Next position in the filtered conversation, or null at the end.")
    messages: list[SessionConversationItem]
