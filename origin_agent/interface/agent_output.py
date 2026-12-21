from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from entity.puretype import AgentOutputEvent


class IAgentOutputSubscriber(ABC):
    """One ordered consumer of a Loop's formal output events."""

    @abstractmethod
    async def deliver_output_event(self, event: "AgentOutputEvent") -> None:
        """Consume one output event; delivery is awaited for backpressure."""
        ...


class IAgentOutputSubscription(ABC):
    """Handle for one registered output subscriber."""

    @abstractmethod
    def unsubscribe(self) -> None:
        """Remove the subscriber from its terminal; idempotent."""
        ...

    @property
    @abstractmethod
    def active(self) -> bool:
        """Whether this subscription is still delivering events."""
        ...


class IAgentOutputTerminal(ABC):
    """Per-Loop output terminal supporting ordered subscriptions."""

    @abstractmethod
    def subscribe(self, subscriber: IAgentOutputSubscriber) -> IAgentOutputSubscription:
        """Register one subscriber and return its cancellation handle."""
        ...

    @abstractmethod
    async def publish(self, event: "AgentOutputEvent") -> None:
        """Deliver one event to every active subscriber in subscription order."""
        ...

    @abstractmethod
    def close(self) -> None:
        """Close the terminal and release every subscriber registration."""
        ...
