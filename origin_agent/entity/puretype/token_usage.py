"""Pre-message models for per-character recent-request usage."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from entity.constant.token_usage import TOKEN_USAGE_MAX_COUNTER


class AgentContextUsage(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="always")

    prompt_tokens: int = Field(ge=0, le=TOKEN_USAGE_MAX_COUNTER)
    max_context_tokens: int = Field(ge=0, le=TOKEN_USAGE_MAX_COUNTER)
    model: str = Field(min_length=1)


class TokenUsageRecord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="always")

    version: Literal[2] = 2
    revision: int = Field(default=0, ge=0, le=TOKEN_USAGE_MAX_COUNTER)
    token_usage: int = Field(default=0, ge=0, le=TOKEN_USAGE_MAX_COUNTER)
    agents: dict[Annotated[str, StringConstraints(min_length=1)], AgentContextUsage | None] = Field(default_factory=dict)


class LegacyTokenUsageRecord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, revalidate_instances="always")

    token_usage: int = Field(ge=0, le=TOKEN_USAGE_MAX_COUNTER)
    prompt_tokens: int = Field(ge=0, le=TOKEN_USAGE_MAX_COUNTER)
