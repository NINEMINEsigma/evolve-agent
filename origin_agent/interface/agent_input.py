from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, overload

if TYPE_CHECKING:
    from entity.puretype import MainSessionInterruptResult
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


class IAgentInputTerminal(ABC):
    """Public input boundary owned by one Loop.

    Message events enter the input delivery buffer with their original payload
    and sequence; control events are dispatched to the Loop's subscribed
    handler. Receipts and admission decisions remain with the input chain that
    accepted the request.
    """

    @abstractmethod
    def publish(self, event: "QueuedMessageInput | InboxMessageInput", *, ready: bool = True) -> int:
        """Register one message-class input event and return its sequence."""
        ...

    @abstractmethod
    def try_publish_if_idle(self, event: "AgentInputEvent") -> int | None:
        """Atomically register one message event only when the queue is idle."""
        ...

    @abstractmethod
    def mark_ready(self, sequence: int) -> None:
        """Mark one registered message event ready for consumption."""
        ...

    @overload
    async def dispatch(self, event: "InterruptInput") -> "MainSessionInterruptResult": ...
    @overload
    async def dispatch(self, event: "ResumeInput | RegenerateInput") -> str: ...
    @overload
    async def dispatch(self, event: "ContinuationInput | CancelInput | DisgustInput") -> None: ...
    @abstractmethod
    async def dispatch(
        self, event: "ControlInputEvent",
    ) -> "str | MainSessionInterruptResult | None":
        """Dispatch one control input event and return its typed result."""
        ...

    @abstractmethod
    def signal(self, event: "CancelInput | DisgustInput") -> None:
        """Deliver one synchronous control signal to the Loop."""
        ...
