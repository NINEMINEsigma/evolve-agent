"""Pre-message data for main-session context-limit settings and actions."""

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from entity.constant import MAX_CONTEXT_LIMIT_REVISION


class ContextLimitMode(str, Enum):
    ROTATE = "rotate"
    COMPRESS = "compress"


class ContextLimitAction(str, Enum):
    CONTINUE = "continue"
    ROTATE = "rotate"
    STOP = "stop"


class SessionContextLimitData(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    mode: ContextLimitMode
    revision: int = Field(ge=0, le=MAX_CONTEXT_LIMIT_REVISION)


class SessionContextLimitState(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    session_id: str
    mode: ContextLimitMode
    revision: int = Field(ge=0, le=MAX_CONTEXT_LIMIT_REVISION)
    editable: bool


class SessionContextLimitUpdateRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: ContextLimitMode
    expected_revision: StrictInt = Field(ge=0, le=MAX_CONTEXT_LIMIT_REVISION)
