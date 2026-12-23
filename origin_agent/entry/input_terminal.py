"""Per-Loop input terminal facade over the main queue or child Inbox."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, overload

from entity.constant import DYNAMIC_ENDPOINT_SOURCE, INTERAGENT_MESSAGE_SOURCE, SCRIPT_RESULT_SOURCE
from entity.error import LifecycleFailure
from entity.history_type import FormalBlock
from entity.puretype import GoalExecutionTicket, MainSessionInterruptResult, MessageContent, QueuedMessage
from entity.puretype_after import (
    AgentInputEvent,
    CancelInput,
    ControlInputEvent,
    ContinuationInput,
    DisgustInput,
    InboxMessageInput,
    InterruptInput,
    QueuedMessageInput,
    RegenerateInput,
    ResumeInput,
)
from util.message_content import text_content_blocks
from interface.agent_input import IAgentInputTerminal

if TYPE_CHECKING:
    from entry.agent_loop import AgentLoop
    from entry.base_agent_loop import Inbox, IMainSessionLoop
    from entry.session_message_queue import SessionMessageQueue


def build_queued_input(
    content: MessageContent,
    *,
    character_name: str = "",
    source: str = "",
    timestamp: str | None = None,
    visible_characters: list[str] | None = None,
    response_characters: list[str] | None = None,
    llm_profile_name: str | None = None,
    require_tool_call: bool = False,
    goal_ticket: GoalExecutionTicket | None = None,
    client_message_id: str | None = None,
) -> QueuedMessageInput:
    """Build one formal queued-message input event with standard timestamp."""
    created_at = (
        timestamp if timestamp is not None
        else datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    )
    return QueuedMessageInput(message=QueuedMessage(
        content=content,
        character_name=character_name,
        source=source,
        timestamp=created_at,
        visible_characters=visible_characters,
        response_characters=response_characters,
        llm_profile_name=llm_profile_name,
        require_tool_call=require_tool_call,
        goal_ticket=goal_ticket,
        client_message_id=client_message_id,
    ))


def publish_directed_input(
    loop: IMainSessionLoop,
    content: MessageContent,
    *,
    character_name: str,
    source: str,
    target: str,
) -> int | None:
    """Publish one targeted input, or return None if its target is unavailable."""
    if source not in (DYNAMIC_ENDPOINT_SOURCE, INTERAGENT_MESSAGE_SOURCE, SCRIPT_RESULT_SOURCE):
        raise LifecycleFailure("Directed input requires a directed message source")
    if not loop.can_respond_as(target):
        return None
    if loop.loop.message_queue is None:
        raise LifecycleFailure("Directed input requires a main-session input queue")
    return loop.input_terminal.publish(build_queued_input(
        content, character_name=character_name, source=source,
        visible_characters=[target], response_characters=[target],
    ))


def build_inbox_input(
    content: str | list[FormalBlock],
    *,
    character_name: str,
    from_parent: bool | None = None,
) -> InboxMessageInput:
    """Build one formal child-session Inbox input event."""
    blocks = text_content_blocks(content) if isinstance(content, str) else list(content)
    return InboxMessageInput(
        content=blocks, character_name=character_name, from_parent=from_parent,
    )


class AgentInputTerminal(IAgentInputTerminal):
    """Route formal input events to the owning Loop's queue and handler.

    Message events preserve their original payload inside ``InputDelivery``
    records; control events are dispatched to the Loop's subscribed input
    handler. Receipts remain with whichever Gateway/input chain accepted the
    request.
    """

    def __init__(
        self,
        loop: "AgentLoop",
        *,
        queue: "SessionMessageQueue | None" = None,
        inbox: "Inbox | None" = None,
    ) -> None:
        if (queue is None) == (inbox is None):
            raise LifecycleFailure("Input terminal requires exactly one message queue or Inbox")
        self._loop = loop
        self._queue = queue
        self._inbox = inbox

    def publish(self, event: QueuedMessageInput | InboxMessageInput, *, ready: bool = True) -> int:
        if isinstance(event, QueuedMessageInput):
            if self._queue is None:
                raise LifecycleFailure("This Loop accepts child-session Inbox inputs only")
            return self._queue.publish(event, ready=ready)
        if self._inbox is None:
            raise LifecycleFailure("This Loop accepts main-session queued inputs only")
        return self._inbox.publish(event, ready=ready)

    def try_publish_if_idle(self, event: AgentInputEvent) -> int | None:
        if isinstance(event, QueuedMessageInput):
            if self._queue is None:
                raise LifecycleFailure("This Loop accepts child-session Inbox inputs only")
            return self._queue.publish_if_idle(event)
        if isinstance(event, InboxMessageInput):
            if self._inbox is None:
                raise LifecycleFailure("This Loop accepts main-session queued inputs only")
            return self._inbox.publish_if_idle(event)
        raise LifecycleFailure("Idle publishing requires a message-class input event")

    def mark_ready(self, sequence: int) -> None:
        if self._queue is not None:
            self._queue.mark_ready(sequence)
            return
        if self._inbox is not None:
            self._inbox.mark_ready(sequence)
            return
        raise LifecycleFailure("Input terminal has no message queue")

    @overload
    async def dispatch(self, event: InterruptInput) -> MainSessionInterruptResult: ...
    @overload
    async def dispatch(self, event: ResumeInput | RegenerateInput) -> str: ...
    @overload
    async def dispatch(self, event: ContinuationInput | CancelInput | DisgustInput) -> None: ...
    async def dispatch(self, event: ControlInputEvent) -> str | MainSessionInterruptResult | None:
        if isinstance(event, (QueuedMessageInput, InboxMessageInput)):
            raise LifecycleFailure("Message input events require publish, not dispatch")
        return await self._loop.consume_control_input(event)

    def signal(self, event: CancelInput | DisgustInput) -> None:
        self._loop.consume_signal_input(event)
