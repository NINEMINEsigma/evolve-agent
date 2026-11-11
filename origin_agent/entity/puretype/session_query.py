"""Pre-message request and response data for main-session queries."""

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from entity.constant.session_search import SESSION_QUERY_DEFAULT_LIMIT, SESSION_QUERY_MAX_LIMIT
from .session import Loop, MainSessionActivityPhase, SessionStatus


class SessionQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: SessionStatus | None = None
    loaded_only: StrictBool = False
    offset: int = Field(default=0, strict=True, ge=0)
    limit: int = Field(
        default=SESSION_QUERY_DEFAULT_LIMIT, strict=True, ge=1, le=SESSION_QUERY_MAX_LIMIT,
    )


class SessionQueryItem(BaseModel):
    id: str
    title: str
    parents: list[str] = Field(default_factory=list)
    continuations: list[str] = Field(default_factory=list)
    last_activity_at: float
    status: SessionStatus
    loop_type: Loop
    loaded: bool
    processing: bool
    phase: MainSessionActivityPhase | None


class SessionQueryPage(BaseModel):
    sessions: list[SessionQueryItem]
    total: int
    offset: int
    limit: int
    next_offset: int | None
