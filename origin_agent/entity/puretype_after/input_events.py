"""Formal Loop input events consumed through an input terminal.

Message-class inputs carry the original payload for the input delivery buffer;
control inputs are request/response or signal events dispatched to the owning
Loop. Approval and question answers never enter this model; they belong to the
independent interaction interface.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from entity.constant import MAIN_SESSION_INTERRUPT_TIMEOUT, SYSTEM_CHARACTER_NAME
from entity.history_type import FormalBlock
from entity.puretype import LoopContinuationState, MessageContent, QueuedMessage


class AgentInputKind(str, Enum):
    """Discriminator for one formal Loop input event."""

    QUEUED_MESSAGE = "queued_message"
    INBOX_MESSAGE = "inbox_message"
    RESUME = "resume"
    REGENERATE = "regenerate"
    CONTINUATION = "continuation"
    INTERRUPT = "interrupt"
    CANCEL = "cancel"
    DISGUST = "disgust"


class AgentInputEvent(BaseModel):
    """Base input event dispatched through an input terminal."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: AgentInputKind


class QueuedMessageInput(AgentInputEvent):
    """One main-session queued message payload with its original fields."""

    kind: Literal[AgentInputKind.QUEUED_MESSAGE] = AgentInputKind.QUEUED_MESSAGE
    message: QueuedMessage


class InboxMessageInput(AgentInputEvent):
    """One child-session Inbox message carrying ordered formal blocks."""

    kind: Literal[AgentInputKind.INBOX_MESSAGE] = AgentInputKind.INBOX_MESSAGE
    content: list[FormalBlock] = Field(default_factory=list)
    character_name: str = SYSTEM_CHARACTER_NAME
    from_parent: StrictBool | None = None


class ResumeInput(AgentInputEvent):
    """Resume tool execution from the current committed History."""

    kind: Literal[AgentInputKind.RESUME] = AgentInputKind.RESUME


class RegenerateInput(AgentInputEvent):
    """Re-run the selected user message after history regeneration trimming."""

    kind: Literal[AgentInputKind.REGENERATE] = AgentInputKind.REGENERATE
    content: MessageContent
    activity_id: str
    visible_characters: list[str] | None = None
    response_characters: list[str] | None = None
    require_tool_call: StrictBool = False


class ContinuationInput(AgentInputEvent):
    """Continue committed History once under replacement-queue ownership."""

    kind: Literal[AgentInputKind.CONTINUATION] = AgentInputKind.CONTINUATION
    state: LoopContinuationState


class InterruptInput(AgentInputEvent):
    """Request authoritative interruption of the active round."""

    kind: Literal[AgentInputKind.INTERRUPT] = AgentInputKind.INTERRUPT
    reason: str = "user"
    timeout: float = MAIN_SESSION_INTERRUPT_TIMEOUT
    match_expected_round: bool = False
    expected_round_task: Any | None = Field(default=None, exclude=True, repr=False)


class CancelInput(AgentInputEvent):
    """Signal cooperative cancellation without waiting for a round result."""

    kind: Literal[AgentInputKind.CANCEL] = AgentInputKind.CANCEL
    reason: str = "user"


class DisgustInput(AgentInputEvent):
    """Record the user's strong dissatisfaction signal."""

    kind: Literal[AgentInputKind.DISGUST] = AgentInputKind.DISGUST


ControlInputEvent = (
    ResumeInput | RegenerateInput | ContinuationInput | InterruptInput | CancelInput | DisgustInput
)
