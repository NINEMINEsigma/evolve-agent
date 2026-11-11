from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from entity.constant.interagent import INTERAGENT_MIN_SERVICE_PORT, INTERAGENT_MAX_SERVICE_PORT
from ._base import MessageContent, TypedMessageContent

# ---------------------------------------------------------------------------
# Cron Types
# ---------------------------------------------------------------------------

class CronTaskInfo(BaseModel):
    """定时任务信息（供 Handler 层与 API 层共用）。"""
    task_id: str
    name: str
    schedule_type: str
    schedule_value: str
    command: list[str]
    should_schedule: bool
    next_run: str | None = None  # ISO 格式时间戳，未调度时为 None
    run_count: int = 0
    last_run: str | None = None  # ISO 格式时间戳，从未执行时为 None
    log_path: str = ""
    is_wait: bool = False  # 是否为等待提醒任务（WaitCron），不按 name/command 猜测
    wait_message: str = ""  # 等待提醒的提示内容，普通 Cron 为空串


class DynamicEndpointRequest(BaseModel):
    """动态端点 HTTP 回调请求。"""

    model_config = ConfigDict(extra="forbid")

    message: str = ""
    content: TypedMessageContent | None = None
    sender_character_name: str | None = Field(default=None, min_length=1, pattern=r"\S")
    sender_session_id: str | None = Field(default=None, min_length=1, pattern=r"\S")
    sender_port: int | None = Field(
        default=None, strict=True, ge=INTERAGENT_MIN_SERVICE_PORT, le=INTERAGENT_MAX_SERVICE_PORT,
    )


class DynamicEndpointInput(BaseModel):
    """Prepared queue wire content, distinct from HTTP typed content blocks."""

    character_name: str
    content: MessageContent
    used: Literal["message", "content"]


class DynamicEndpointInfo(BaseModel):
    """One immutable registration, identified by session, Agent, and name."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    session_id: str = Field(min_length=1)
    agent_name: str = Field(min_length=1)
    name: str = Field(min_length=1)  # 同一会话的当前Agent内唯一，不是全局名称。
    created_at: float = Field(ge=0, allow_inf_nan=False)  # Unix时间戳，单位秒。


class DynamicEndpointAddress(BaseModel):
    """Encoded callback paths and the scope of the absolute address."""

    url: str
    absolute_url: str
    absolute_url_note: str


class DynamicEndpointStoreV2(BaseModel):
    """Versioned JSON storage for all complete endpoint identities."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[2]
    endpoints: list[DynamicEndpointInfo]
