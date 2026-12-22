from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import TYPE_CHECKING

from entity.history_type import History

from .runtime_system import IDPRuntimeSystem

if TYPE_CHECKING:
    from system.session_store import SessionStore


class IHistoryPersistenceSystem(IDPRuntimeSystem, ABC):
    """Declare the single lazy History persistence timer and global pause gate."""

    @property
    @abstractmethod
    def paused(self) -> bool:
        """Return whether all Loops are paused for persistence I/O recovery."""
        ...

    @abstractmethod
    def register_history(
        self,
        *,
        owner: object,
        history: History,
        session_id: str,
        store: SessionStore,
        write: Callable[[str, History], None] | None = None,
    ) -> None:
        """Bind a persistent History and its owning Loop to the dirty registry."""
        ...

    @abstractmethod
    def rebind_history(
        self,
        *,
        owner: object,
        history: History,
        session_id: str,
        store: SessionStore,
        write: Callable[[str, History], None] | None = None,
    ) -> None:
        """Update a Loop's History binding after a session_id switch."""
        ...

    @abstractmethod
    def unregister_history(self, *, owner: object, history: History) -> None:
        """Remove one owner; the final owner must leave no unsaved dirty changes."""
        ...

    @abstractmethod
    def mark_history_dirty(self, history: History) -> None:
        """Record an in-memory History mutation for the next periodic flush."""
        ...

    @abstractmethod
    async def flush_history(self, history: History) -> None:
        """Immediately persist one registered History when it has pending changes."""
        ...

    @abstractmethod
    async def flush_history_snapshot(self, history: History, snapshot: History) -> None:
        """Persist a validated candidate snapshot before publishing it in memory."""
        ...

    @abstractmethod
    async def persist_explicit(self, write: Callable[[], None]) -> None:
        """Persist an explicit History file write with the shared I/O recovery flow."""
        ...

    @abstractmethod
    async def wait_if_paused(self) -> None:
        """Await until persistence recovery releases the global pause gate."""
        ...

    @abstractmethod
    async def flush_all_for_shutdown(self) -> None:
        """Stop the periodic timer and attempt every dirty History once, aggregating failures."""
        ...
