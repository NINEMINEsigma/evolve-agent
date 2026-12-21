"""Formal output events published by AgentLoop instances to output subscribers."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ._base import MessageContent
from .approval import ApprovalMode
from .llm import MessageMetrics, ReplyDisplayPart, ToolCallDelta, ToolCallRequest
from .soul import MainAgentIdentity
from .subagent import SubAgentReplyWait
from .token_usage import TokenUsageRecord


class AgentOutputKind(str, Enum):
    """Discriminator for one formal Loop output event."""

    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    TOOL_CALLS_DISCARDED = "tool_calls_discarded"
    HISTORY_UPDATED = "history_updated"
    USER_MESSAGE = "user_message"
    ASSISTANT_MESSAGE = "assistant_message"
    STREAM_DELTA = "stream_delta"
    STREAM_DONE = "stream_done"
    USAGE_UPDATE = "usage_update"
    PROGRESS = "progress"
    SUBAGENT_UPDATE = "subagent_update"
    SYSTEM_MESSAGE = "system_message"
    MAIN_AGENT_IDENTITY = "main_agent_identity"
    APPROVAL_MODE = "approval_mode"
    APPROVAL_PENDING = "approval_pending"
    APPROVAL_DECISION = "approval_decision"
    SUBAGENT_STATE = "subagent_state"


class AgentOutputEvent(BaseModel):
    """Base output event; every event carries its session association."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: AgentOutputKind
    session_id: str = Field(min_length=1)


class ToolCallOutput(AgentOutputEvent):
    """One tool call shown to output subscribers."""

    kind: Literal[AgentOutputKind.TOOL_CALL] = AgentOutputKind.TOOL_CALL
    tool_name: str
    tool_call_id: str
    args: dict[str, Any] = Field(default_factory=dict)
    character_name: str | None = None


class ToolResultOutput(AgentOutputEvent):
    """One committed tool result with its display-only metadata."""

    kind: Literal[AgentOutputKind.TOOL_RESULT] = AgentOutputKind.TOOL_RESULT
    tool_name: str
    tool_call_id: str
    content: MessageContent
    character_name: str | None = None
    tool_call_meta: dict[str, Any] | None = None
    embedded_messages: list[dict[str, Any]] | None = None
    consumed_client_message_ids: list[str] | None = None
    is_error: bool


class ToolCallsDiscardedOutput(AgentOutputEvent):
    """Discard streamed tool calls before execution."""

    kind: Literal[AgentOutputKind.TOOL_CALLS_DISCARDED] = AgentOutputKind.TOOL_CALLS_DISCARDED
    stream_id: str
    tool_call_ids: list[str]


class HistoryUpdatedOutput(AgentOutputEvent):
    """Invalidate a committed History view without reloading a page."""

    kind: Literal[AgentOutputKind.HISTORY_UPDATED] = AgentOutputKind.HISTORY_UPDATED


class UserMessageOutput(AgentOutputEvent):
    """One committed user message or child-session user feedback row."""

    kind: Literal[AgentOutputKind.USER_MESSAGE] = AgentOutputKind.USER_MESSAGE
    content: MessageContent
    character_name: str
    message_index: int
    visible_characters: list[str] | None = None
    response_characters: list[str] | None = None
    client_message_id: str | None = None
    message_suffix: str | None = None
    dynamic_message_suffix: str | None = None
    context_ready: bool | None = None


class AssistantMessageOutput(AgentOutputEvent):
    """One complete assistant message or child-session assistant feedback row."""

    kind: Literal[AgentOutputKind.ASSISTANT_MESSAGE] = AgentOutputKind.ASSISTANT_MESSAGE
    content: MessageContent
    character_name: str
    visible_characters: list[str] | None = None
    response_characters: list[str] | None = None
    reasoning: str | None = None
    reply_parts: list[ReplyDisplayPart] | None = None


class StreamDeltaOutput(AgentOutputEvent):
    """One structured streaming delta."""

    kind: Literal[AgentOutputKind.STREAM_DELTA] = AgentOutputKind.STREAM_DELTA
    stream_id: str = Field(min_length=1)
    delta: str = ""
    reasoning_delta: str = ""
    tool_call: ToolCallRequest | None = None
    tool_call_delta: ToolCallDelta | None = None
    character_name: str | None = None
    reply_part: ReplyDisplayPart | None = None
    reply_parts: list[ReplyDisplayPart] | None = None


class StreamDoneOutput(AgentOutputEvent):
    """Terminal stream event with optional metrics and content."""

    kind: Literal[AgentOutputKind.STREAM_DONE] = AgentOutputKind.STREAM_DONE
    stream_id: str = Field(min_length=1)
    finish_reason: str = "stop"
    content: str = ""
    metrics: MessageMetrics | None = None
    discard: bool = False


class UsageUpdateOutput(AgentOutputEvent):
    """Authoritative token-usage snapshot for one session."""

    kind: Literal[AgentOutputKind.USAGE_UPDATE] = AgentOutputKind.USAGE_UPDATE
    usage: TokenUsageRecord


class ProgressOutput(AgentOutputEvent):
    """Task-progress payload for one tool."""

    kind: Literal[AgentOutputKind.PROGRESS] = AgentOutputKind.PROGRESS
    tool_name: str
    payload: str


class SubagentUpdateOutput(AgentOutputEvent):
    """Existing subagent-update payload forwarded to a parent session."""

    kind: Literal[AgentOutputKind.SUBAGENT_UPDATE] = AgentOutputKind.SUBAGENT_UPDATE
    payload: dict[str, Any]


class SystemMessageOutput(AgentOutputEvent):
    """System text with optional persisted History metadata."""

    kind: Literal[AgentOutputKind.SYSTEM_MESSAGE] = AgentOutputKind.SYSTEM_MESSAGE
    content: str
    history_index: int | None = None
    is_system_status: bool = False


class MainAgentIdentityOutput(AgentOutputEvent):
    """Main Agent identity snapshot and optional runtime agent projection."""

    kind: Literal[AgentOutputKind.MAIN_AGENT_IDENTITY] = AgentOutputKind.MAIN_AGENT_IDENTITY
    identity: MainAgentIdentity
    agents: list[str] | None = None


class ApprovalModeOutput(AgentOutputEvent):
    """Authoritative session approval mode."""

    kind: Literal[AgentOutputKind.APPROVAL_MODE] = AgentOutputKind.APPROVAL_MODE
    mode: ApprovalMode


class ApprovalPendingOutput(AgentOutputEvent):
    """Child-session approval request shown to the parent-side subscriber."""

    kind: Literal[AgentOutputKind.APPROVAL_PENDING] = AgentOutputKind.APPROVAL_PENDING
    tool_call_id: str
    tool_name: str
    tool_args: dict[str, Any] = Field(default_factory=dict)


class ApprovalDecisionOutput(AgentOutputEvent):
    """Child-session approval outcome shown to the parent-side subscriber."""

    kind: Literal[AgentOutputKind.APPROVAL_DECISION] = AgentOutputKind.APPROVAL_DECISION
    tool_call_id: str
    tool_name: str
    content: str


class SubAgentStateOutput(AgentOutputEvent):
    """Non-feedback child lifecycle/reply-wait state change."""

    kind: Literal[AgentOutputKind.SUBAGENT_STATE] = AgentOutputKind.SUBAGENT_STATE
    reply_wait: SubAgentReplyWait
    completed: bool
    terminated: bool
