"""主会话 History 媒体实例的轻量清单与策略协议。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ._base import Role
from .modality import ModalityType


MediaPolicy = Literal["auto", "no_forward", "fixed_forward"]


class SessionMediaItem(BaseModel):
    media_id: str
    history_index: int
    block_index: int
    media_type: ModalityType
    role: Role
    character_name: str | None
    source_path: str | None
    tool_call_id: str | None
    media_policy: MediaPolicy
    has_forward_description: bool
    mime_type: str | None
    inline_payload_chars: int | None
    preview_available: bool


class SessionMediaPolicyTotals(BaseModel):
    count: int = 0
    inline_payload_chars: int = 0
    unknown_payload_count: int = 0


class SessionMediaListResponse(BaseModel):
    session_id: str
    history_count: int
    total_count: int
    offset: int
    limit: int
    editable: bool
    items: list[SessionMediaItem] = Field(default_factory=list)
    policy_totals: dict[MediaPolicy, SessionMediaPolicyTotals]


class SessionMediaUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    media_policy: MediaPolicy
    expected_media_policy: MediaPolicy


class SessionMediaUpdateResponse(BaseModel):
    session_id: str
    item: SessionMediaItem
