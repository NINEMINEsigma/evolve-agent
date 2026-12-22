"""Per-Loop output terminal: ordered, awaited delivery to subscribers."""

from __future__ import annotations

import asyncio
import logging

from entity.error import LifecycleFailure
from entity.puretype import AgentOutputEvent
from interface.agent_output import (
    IAgentOutputSubscriber,
    IAgentOutputSubscription,
    IAgentOutputTerminal,
)

logger = logging.getLogger(__name__)


class _SubscriberEntry:
    def __init__(self, subscriber: IAgentOutputSubscriber) -> None:
        self.subscriber = subscriber
        self.active = True


class AgentOutputSubscription(IAgentOutputSubscription):
    """Cancellation handle for one terminal subscriber."""

    def __init__(self, terminal: "AgentOutputTerminal", entry: _SubscriberEntry) -> None:
        self._terminal = terminal
        self._entry = entry

    @property
    def active(self) -> bool:
        return self._entry.active

    def unsubscribe(self) -> None:
        self._terminal._remove(self._entry)


class AgentOutputTerminal(IAgentOutputTerminal):
    """Deliver each output event to subscribers in registration order.

    Publishing awaits every delivery for backpressure; a failing subscriber is
    isolated from other subscribers, then its failure is re-raised so existing
    lifecycle/presentation error propagation is preserved.
    """

    def __init__(self) -> None:
        self._entries: list[_SubscriberEntry] = []
        self._closed: bool = False
        self._publish_lock: asyncio.Lock = asyncio.Lock()

    @property
    def closed(self) -> bool:
        return self._closed

    def subscribe(self, subscriber: IAgentOutputSubscriber) -> IAgentOutputSubscription:
        if self._closed:
            raise LifecycleFailure("Cannot subscribe to a closed output terminal")
        for entry in self._entries:
            if entry.active and entry.subscriber is subscriber:
                raise LifecycleFailure("Output subscriber is already registered")
        entry = _SubscriberEntry(subscriber)
        self._entries.append(entry)
        return AgentOutputSubscription(self, entry)

    def _remove(self, entry: _SubscriberEntry) -> None:
        if not entry.active:
            return
        entry.active = False
        if entry in self._entries:
            self._entries.remove(entry)

    async def publish(self, event: AgentOutputEvent) -> None:
        if not isinstance(event, AgentOutputEvent):
            raise TypeError("Output terminal accepts formal AgentOutputEvent instances")
        async with self._publish_lock:
            if self._closed:
                logger.debug(
                    "Dropped output event after terminal close | kind=%s session=%s",
                    event.kind.value, event.session_id,
                )
                return
            entries = tuple(entry for entry in self._entries if entry.active)
            failures: list[Exception] = []
            for entry in entries:
                if not entry.active:
                    continue
                try:
                    await entry.subscriber.deliver_output_event(event)
                except Exception as error:
                    logger.warning(
                        "Output subscriber delivery failed | kind=%s session=%s subscriber=%s",
                        event.kind.value, event.session_id, type(entry.subscriber).__name__,
                        exc_info=error,
                    )
                    failures.append(error)
            if failures:
                if len(failures) == 1:
                    raise failures[0]
                raise ExceptionGroup("Output event delivery failed", failures)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for entry in self._entries:
            entry.active = False
        self._entries.clear()
