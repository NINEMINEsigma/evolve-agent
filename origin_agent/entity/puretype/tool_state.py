"""Concrete invocation states, never persisted or stored on shared tools."""

from pydantic import BaseModel, ConfigDict

from .soul import MainAgentIdentity
from .session_goals import (
    GoalCloseRequest,
    GoalLogRequest,
    GoalStartRequest,
    GoalUpdateRequest,
    TodoMutationRequest,
)


class RefreshIdentityState(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    preview_identity: MainAgentIdentity


class HistoryCompressionState(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    summary: str
    keep_start_idx: int


class GoalMutationToolState(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    request: TodoMutationRequest | GoalStartRequest | GoalUpdateRequest | GoalLogRequest | GoalCloseRequest
