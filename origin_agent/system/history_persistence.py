"""Global lazy History persistence timer, dirty registry and I/O recovery gate."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING

from entity.constant import (
    APPLICATION_SHUTDOWN_TIMEOUT_SECONDS,
    ApplicationState,
    HISTORY_PERSISTENCE_INTERVAL_SECONDS,
    HISTORY_PERSISTENCE_MAX_ATTEMPTS,
    HISTORY_PERSISTENCE_RETRY_DELAY_SECONDS,
)
from entity.error import ApplicationStoppingError, LifecycleFailure
from entity.history_type import History
from interface.history_persistence import IHistoryPersistenceSystem
from system.persistence_io import contains_persistence_os_error

if TYPE_CHECKING:
    from system.session_store import SessionStore

logger = logging.getLogger(__name__)


class _HistoryEntry:
    """One registered History binding shared by one or more owning Loops."""

    __slots__ = (
        "history", "owners", "session_id", "store", "write",
        "dirty_version", "clean_version", "pending_snapshot", "pending_version",
    )

    def __init__(
        self,
        *,
        owner: object,
        history: History,
        session_id: str,
        store: "SessionStore",
        write: Callable[[str, History], None] | None,
    ) -> None:
        self.history = history
        self.owners: list[object] = [owner]
        self.session_id = session_id
        self.store = store
        self.write = write
        self.dirty_version = 0
        self.clean_version = 0
        self.pending_snapshot: History | None = None
        self.pending_version = 0


class _SaveTarget:
    """One synchronous persistence attempt with a completion callback."""

    __slots__ = ("write", "on_success", "done")

    def __init__(
        self,
        write: Callable[[], None],
        on_success: Callable[[], None] | None = None,
    ) -> None:
        self.write = write
        self.on_success = on_success
        self.done = False


class HistoryPersistenceSystem(IHistoryPersistenceSystem):
    """Single global 30-second dirty-History flusher with bounded I/O retries."""

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.RLock()
        self._entries: dict[int, _HistoryEntry] = {}
        self._pending_explicit: list[_SaveTarget] = []
        self._flush_lock = asyncio.Lock()
        self._resumed = asyncio.Event()
        self._resumed.set()
        self._paused = False
        self._fatal_error: BaseException | None = None
        self._shutting_down = False
        self._timer_task: asyncio.Task[None] | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def virtual_awake(self) -> None:
        if asyncio.get_running_loop() is not self.runtime.loop:
            raise LifecycleFailure("History persistence timer requires the runtime loop")
        self._timer_task = asyncio.create_task(
            self._periodic_loop(), name="history-persistence-timer",
        )
        self._timer_task.add_done_callback(self._observe_timer)

    async def virtual_prepare_shutdown(self) -> None:
        self._shutting_down = True
        await self._stop_timer()
        self._end_pause()

    async def virtual_prepare_failed_startup(self) -> None:
        self._shutting_down = True
        await self._stop_timer()

    def _observe_timer(self, task: asyncio.Task[None]) -> None:
        if self._timer_task is task:
            self._timer_task = None
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            self.runtime.record_failure(error)

    async def _stop_timer(self) -> None:
        task = self._timer_task
        self._timer_task = None
        if task is None or task.done():
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            return
        except BaseException as error:
            logger.warning(
                "History persistence timer stopped with failure | error=%s", error,
            )

    @property
    def paused(self) -> bool:
        return self._paused

    # ------------------------------------------------------------------
    # Registration and dirty marking
    # ------------------------------------------------------------------

    def register_history(
        self,
        *,
        owner: object,
        history: History,
        session_id: str,
        store: "SessionStore",
        write: Callable[[str, History], None] | None = None,
    ) -> None:
        with self._lock:
            key = id(history)
            entry = self._entries.get(key)
            if entry is None:
                self._entries[key] = _HistoryEntry(
                    owner=owner, history=history, session_id=session_id,
                    store=store, write=write,
                )
                return
            if entry.history is not history:
                raise LifecycleFailure("History persistence registry identity collision")
            if not any(existing is owner for existing in entry.owners):
                entry.owners.append(owner)
            entry.session_id = session_id
            entry.store = store
            entry.write = write

    def rebind_history(
        self,
        *,
        owner: object,
        history: History,
        session_id: str,
        store: "SessionStore",
        write: Callable[[str, History], None] | None = None,
    ) -> None:
        self.register_history(
            owner=owner, history=history, session_id=session_id,
            store=store, write=write,
        )

    def unregister_history(self, *, owner: object, history: History) -> None:
        with self._lock:
            key = id(history)
            entry = self._entries.get(key)
            if entry is None or entry.history is not history:
                return
            entry.owners = [existing for existing in entry.owners if existing is not owner]
            if entry.owners:
                return
            if entry.pending_snapshot is not None or entry.dirty_version > entry.clean_version:
                raise LifecycleFailure(
                    f"Persistent History for session {entry.session_id!r} has unsaved changes "
                    "at Loop retirement"
                )
            del self._entries[key]

    def mark_history_dirty(self, history: History) -> None:
        with self._lock:
            entry = self._entries.get(id(history))
            if entry is None or entry.history is not history:
                raise LifecycleFailure(
                    "History must be registered with persistence before it can be marked dirty"
                )
            entry.dirty_version += 1

    # ------------------------------------------------------------------
    # Target construction
    # ------------------------------------------------------------------

    def _entry_target(self, entry: _HistoryEntry) -> _SaveTarget | None:
        with self._lock:
            if entry.pending_snapshot is not None:
                if entry.pending_version <= entry.clean_version:
                    return None
                history = entry.pending_snapshot
                version = entry.pending_version
                is_snapshot = True
            else:
                if entry.dirty_version <= entry.clean_version:
                    return None
                history = entry.history
                version = entry.dirty_version
                is_snapshot = False
            session_id = entry.session_id
            entry_write = entry.write
            store = entry.store

        def write_target() -> None:
            if entry_write is not None:
                entry_write(session_id, history)
            else:
                store.write_history(session_id, history)

        def on_success() -> None:
            with self._lock:
                if is_snapshot and entry.pending_snapshot is history and entry.pending_version == version:
                    entry.dirty_version = max(entry.dirty_version, version)
                    entry.clean_version = max(entry.clean_version, version)
                elif not is_snapshot:
                    entry.clean_version = max(entry.clean_version, version)

        return _SaveTarget(write_target, on_success)

    def _build_retry_targets_locked(self) -> list[_SaveTarget]:
        targets: list[_SaveTarget] = []
        with self._lock:
            entries = list(self._entries.values())
        for entry in entries:
            target = self._entry_target(entry)
            if target is not None:
                targets.append(target)
        for target in self._pending_explicit:
            if not target.done:
                targets.append(target)
        return targets

    def _build_dirty_targets(self, *, include_explicit: bool) -> list[_SaveTarget]:
        targets: list[_SaveTarget] = []
        with self._lock:
            entries = list(self._entries.values())
        for entry in entries:
            target = self._entry_target(entry)
            if target is not None:
                targets.append(target)
        if include_explicit:
            with self._lock:
                for target in self._pending_explicit:
                    if not target.done:
                        targets.append(target)
        return targets

    # ------------------------------------------------------------------
    # Save attempts and bounded I/O recovery
    # ------------------------------------------------------------------

    def _require_usable(self) -> None:
        if self._fatal_error is not None:
            raise self._fatal_error
        if self._shutting_down:
            raise ApplicationStoppingError("History persistence is shutting down")

    def _begin_pause(self) -> None:
        if not self._paused:
            self._paused = True
            self._resumed.clear()
            logger.warning("History persistence I/O recovery started; pausing all Loops")

    def _end_pause(self) -> None:
        if self._paused:
            self._paused = False
            self._resumed.set()
            logger.info("History persistence I/O recovery finished; Loops may resume")

    @staticmethod
    def _attempt_targets(targets: list[_SaveTarget]) -> list[BaseException]:
        errors: list[BaseException] = []
        for target in targets:
            try:
                target.write()
            except Exception as error:
                errors.append(error)
            else:
                target.done = True
                if target.on_success is not None:
                    target.on_success()
        return errors

    @staticmethod
    def _combine_errors(errors: list[BaseException]) -> BaseException:
        unique: list[BaseException] = []
        for error in errors:
            if not any(existing is error for existing in unique):
                unique.append(error)
        if not unique:
            return LifecycleFailure("History persistence failed without a recorded error")
        if len(unique) == 1:
            return unique[0]
        return BaseExceptionGroup("History persistence retry exhausted", unique)

    async def _wait_retry_delay(self) -> bool:
        if self.runtime.shutdown_event.is_set():
            return False
        sleep_task = asyncio.create_task(asyncio.sleep(HISTORY_PERSISTENCE_RETRY_DELAY_SECONDS))
        stop_task = asyncio.create_task(self.runtime.shutdown_event.wait())
        try:
            done, _ = await asyncio.wait(
                {sleep_task, stop_task}, return_when=asyncio.FIRST_COMPLETED,
            )
        finally:
            for task in (sleep_task, stop_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(sleep_task, stop_task, return_exceptions=True)
        return sleep_task in done and not stop_task.done()

    async def _run_flush_locked(
        self,
        initial_targets: list[_SaveTarget],
        explicit_targets: list[_SaveTarget],
    ) -> None:
        self._require_usable()
        with self._lock:
            self._pending_explicit.extend(explicit_targets)
        paused_here = False
        try:
            errors = self._attempt_targets([*initial_targets, *explicit_targets])
            if not errors:
                return
            non_io = next(
                (error for error in errors if not contains_persistence_os_error(error)), None,
            )
            if non_io is not None:
                with self._lock:
                    self._fatal_error = non_io
                self.runtime.record_failure(non_io)
                raise non_io
            self._begin_pause()
            paused_here = True
            last_errors = errors
            for _attempt in range(2, HISTORY_PERSISTENCE_MAX_ATTEMPTS + 1):
                if not await self._wait_retry_delay():
                    break
                retry_targets = self._build_retry_targets_locked()
                if not retry_targets:
                    self._end_pause()
                    paused_here = False
                    return
                errors = self._attempt_targets(retry_targets)
                if not errors:
                    self._end_pause()
                    paused_here = False
                    return
                non_io = next(
                    (error for error in errors if not contains_persistence_os_error(error)), None,
                )
                if non_io is not None:
                    with self._lock:
                        self._fatal_error = non_io
                    self._end_pause()
                    paused_here = False
                    self.runtime.record_failure(non_io)
                    raise non_io
                last_errors = errors
            failure = self._combine_errors(last_errors)
            with self._lock:
                self._fatal_error = failure
            self._end_pause()
            paused_here = False
            self.runtime.record_failure(failure)
            raise failure
        except asyncio.CancelledError:
            if paused_here:
                self._end_pause()
            raise
        finally:
            with self._lock:
                for target in explicit_targets:
                    if any(existing is target for existing in self._pending_explicit):
                        self._pending_explicit = [
                            existing for existing in self._pending_explicit
                            if existing is not target
                        ]

    async def _flush_dirty_periodic(self) -> None:
        async with self._flush_lock:
            if self._fatal_error is not None or self._shutting_down:
                return
            targets = self._build_dirty_targets(include_explicit=True)
            if not targets:
                return
            await self._run_flush_locked(targets, [])

    async def _periodic_loop(self) -> None:
        while not self._shutting_down:
            await asyncio.sleep(HISTORY_PERSISTENCE_INTERVAL_SECONDS)
            if self._shutting_down:
                return
            try:
                await self._flush_dirty_periodic()
            except asyncio.CancelledError:
                raise
            except BaseException as error:
                self.runtime.record_failure(error)
                return

    # ------------------------------------------------------------------
    # Public immediate operations and gates
    # ------------------------------------------------------------------

    async def flush_history(self, history: History) -> None:
        async with self._flush_lock:
            self._require_usable()
            with self._lock:
                entry = self._entries.get(id(history))
                if entry is None or entry.history is not history:
                    raise LifecycleFailure(
                        "Cannot flush a History that is not registered with persistence"
                    )
            target = self._entry_target(entry)
            if target is None:
                return
            await self._run_flush_locked([target], [])

    async def flush_history_snapshot(self, history: History, snapshot: History) -> None:
        async with self._flush_lock:
            self._require_usable()
            with self._lock:
                entry = self._entries.get(id(history))
                if entry is None or entry.history is not history:
                    raise LifecycleFailure(
                        "Cannot persist a History snapshot without a persistence registration"
                    )
                if entry.pending_snapshot is not None:
                    raise LifecycleFailure("History already has an uncommitted persistence snapshot")
                version = max(
                    entry.dirty_version, entry.clean_version, entry.pending_version,
                ) + 1
                entry.pending_snapshot = snapshot
                entry.pending_version = version
            try:
                target = self._entry_target(entry)
                if target is None:
                    raise LifecycleFailure("History snapshot persistence target was not created")
                await self._run_flush_locked([target], [])
            finally:
                with self._lock:
                    if entry.pending_snapshot is snapshot:
                        entry.pending_snapshot = None

    async def persist_explicit(self, write: Callable[[], None]) -> None:
        async with self._flush_lock:
            self._require_usable()
            target = _SaveTarget(write)
            await self._run_flush_locked([], [target])

    async def wait_if_paused(self) -> None:
        if not self._paused:
            return
        while self._paused:
            if self.runtime.state is not ApplicationState.RUNNING:
                raise ApplicationStoppingError(
                    "Application stopped while History persistence I/O recovery was paused"
                )
            resume_task = asyncio.create_task(self._resumed.wait())
            stop_task = asyncio.create_task(self.runtime.shutdown_event.wait())
            try:
                await asyncio.wait(
                    {resume_task, stop_task}, return_when=asyncio.FIRST_COMPLETED,
                )
            finally:
                for task in (resume_task, stop_task):
                    if not task.done():
                        task.cancel()
                await asyncio.gather(resume_task, stop_task, return_exceptions=True)
        if self.runtime.state is not ApplicationState.RUNNING:
            raise ApplicationStoppingError(
                "Application stopped after History persistence I/O recovery"
            )

    async def flush_all_for_shutdown(self) -> None:
        self._shutting_down = True
        await self._stop_timer()
        async with self._flush_lock:
            targets = self._build_dirty_targets(include_explicit=True)
            failures: list[BaseException] = []
            for target in targets:
                try:
                    target.write()
                except BaseException as error:
                    failures.append(error)
                else:
                    target.done = True
                    if target.on_success is not None:
                        target.on_success()
            with self._lock:
                self._pending_explicit.clear()
            self._end_pause()
            if len(failures) == 1:
                raise failures[0]
            if failures:
                raise BaseExceptionGroup("History shutdown flush failed", failures)
