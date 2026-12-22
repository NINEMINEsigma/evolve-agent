"""Agentspace 文件变化监听器。"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from entity.constant import (
    AGENTSPACE_ATOMIC_TMP_SUFFIX,
    AGENTSPACE_INTERNAL_DIR_NAME,
    AGENTSPACE_TRASH_DIR_NAME,
    SYSTEM_QUIESCE_TIMEOUT_SECONDS,
)
from entity.puretype import (
    AgentspaceEvent,
    AgentspaceEventKind,
    AgentspaceEventSource,
)
from entity.error import LifecycleFailure
from entity.constant.timeouts import RESOURCE_CLEANUP_POLL_SECONDS
from interface.filesystem import IFileSystem
from .event_hub import AgentspaceEventHub

logger = logging.getLogger(__name__)


class AgentspaceWatcher:
    def __init__(
        self,
        root: Path,
        event_hub: AgentspaceEventHub,
        debounce_ms: int,
        ignored_relative_roots: set[str]
        ) -> None:
        self._root = self._filesystem.resolve(root)
        self._event_hub = event_hub
        self._debounce_seconds = debounce_ms / 1000.0
        self._ignored_roots = ignored_relative_roots
        self._observer: Any | None = None
        self._timers: dict[str, threading.Timer] = {}
        self._live_timers: set[threading.Timer] = set()
        self._timer_lock = threading.Lock()
        self._stopping = False
        self._publish_lock = threading.RLock()

    @property
    def _filesystem(self) -> IFileSystem:
        from system.application import Application
        return Application.current().get_system(IFileSystem)

    def request_stop(self) -> None:
        """Close publication before native observer and timer threads exit."""
        with self._publish_lock:
            self._stopping = True

    def is_stopped(self) -> bool:
        observer = self._observer
        observer_stopped = observer is None or not observer.is_alive()
        with self._timer_lock:
            timers_stopped = not any(timer.is_alive() for timer in self._live_timers)
        return self._stopping and observer_stopped and timers_stopped

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        del loop  # EventHub 已绑定；参数保留为明确生命周期合同。
        if self._observer is not None:
            return
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer

        watcher = self

        class Handler(FileSystemEventHandler):
            def on_created(self, event: Any) -> None:
                watcher._handle(AgentspaceEventKind.CREATED, event.src_path, event.is_directory)

            def on_modified(self, event: Any) -> None:
                watcher._handle(AgentspaceEventKind.MODIFIED, event.src_path, event.is_directory)

            def on_deleted(self, event: Any) -> None:
                watcher._cancel_pending(event.src_path)
                watcher._handle(AgentspaceEventKind.DELETED, event.src_path, event.is_directory)

            def on_moved(self, event: Any) -> None:
                watcher._cancel_pending(event.src_path)
                watcher._handle_move(event.src_path, event.dest_path, event.is_directory)

        observer = Observer()
        self._observer = observer
        observer.schedule(Handler(), str(self._root), recursive=True)
        observer.start()

    async def stop(self) -> None:
        self.request_stop()
        with self._timer_lock:
            timers = tuple(self._live_timers)
            self._timers.clear()
        for timer in timers:
            timer.cancel()
        observer = self._observer
        if observer is not None:
            observer.stop()
        await asyncio.to_thread(self._join_native, observer, timers)

    async def wait_stopped(self) -> None:
        """最终注销等待真实线程结束，期限由Runtime硬截止控制。"""
        while not self.is_stopped():
            await asyncio.sleep(RESOURCE_CLEANUP_POLL_SECONDS)

    def _join_native(self, observer: Any, timers: tuple[threading.Timer, ...]) -> None:
        if observer is not None and observer.ident is not None:
            observer.join(timeout=SYSTEM_QUIESCE_TIMEOUT_SECONDS)
        for timer in timers:
            timer.join(timeout=SYSTEM_QUIESCE_TIMEOUT_SECONDS)

    def _relative(self, raw_path: str) -> str | None:
        try:
            return self._filesystem.resolve(raw_path, strict=False).relative_to(self._root).as_posix()
        except (ValueError, OSError):
            return None

    @staticmethod
    def _version(raw_path: str, is_directory: bool) -> str | None:
        if is_directory:
            return None
        from system.application import Application
        filesystem = Application.current().get_system(IFileSystem)
        try:
            raw = filesystem.read_bytes_shared_delete(raw_path)
            try:
                content = raw.decode("utf-8", errors="strict")
                content = content.replace("\r\n", "\n").replace("\r", "\n")
                raw = content.encode("utf-8")
            except UnicodeDecodeError:
                pass
            return hashlib.sha256(raw).hexdigest()
        except OSError:
            return None
        except BaseExceptionGroup as failures:
            _, remaining = failures.split(OSError)
            if remaining is not None:
                raise
            logger.error(
                "Watcher version read failed with multiple I/O errors | path=%s",
                raw_path,
                exc_info=True,
            )
            return None

    def _classification(self, relative: str) -> str:
        first = relative.split("/", 1)[0]
        if first == AGENTSPACE_TRASH_DIR_NAME:
            return "trash"
        if first == AGENTSPACE_INTERNAL_DIR_NAME:
            return "ignored"
        if first in self._ignored_roots:
            return "ignored"
        if AGENTSPACE_ATOMIC_TMP_SUFFIX in Path(relative).name:
            return "ignored"
        return "normal"

    def _publish_trash_changed(self) -> None:
        self._event_hub.publish_threadsafe(
            AgentspaceEvent(
                kind=AgentspaceEventKind.TRASH_CHANGED,
                source=AgentspaceEventSource.WATCHER,
                path=AGENTSPACE_TRASH_DIR_NAME,
                is_directory=True,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
        )

    def _cancel_pending(self, raw_path: str) -> None:
        relative = self._relative(raw_path)
        if relative is None:
            return
        with self._timer_lock:
            timer = self._timers.pop(relative, None)
        if timer is not None:
            timer.cancel()

    def _handle(
        self,
        kind: AgentspaceEventKind,
        raw_path: str,
        is_directory: bool
        ) -> None:
        relative = self._relative(raw_path)
        if relative is None or not relative:
            return
        classification = self._classification(relative)
        if classification == "ignored":
            return
        if classification == "trash":
            self._publish_trash_changed()
            return
        if kind == AgentspaceEventKind.MODIFIED:
            self._debounce_modified(relative, raw_path, is_directory)
            return
        self._publish(kind, relative, raw_path, is_directory)

    def _debounce_modified(
        self,
        relative: str,
        raw_path: str,
        is_directory: bool
        ) -> None:
        def emit() -> None:
            try:
                with self._timer_lock:
                    if self._stopping:
                        return
                    if self._timers.get(relative) is timer:
                        self._timers.pop(relative)
                self._publish(
                    AgentspaceEventKind.MODIFIED,
                    relative,
                    raw_path,
                    is_directory,
                )
            finally:
                with self._timer_lock:
                    self._live_timers.discard(timer)

        with self._timer_lock:
            if self._stopping:
                return
            previous = self._timers.pop(relative, None)
            if previous is not None:
                previous.cancel()
            self._live_timers = {item for item in self._live_timers if item.is_alive()}
            timer = threading.Timer(self._debounce_seconds, emit)
            timer.daemon = True
            self._timers[relative] = timer
            self._live_timers.add(timer)
            timer.start()

    def _publish(
        self,
        kind: AgentspaceEventKind,
        relative: str,
        raw_path: str,
        is_directory: bool
        ) -> None:
        self._event_hub.publish_threadsafe(
            AgentspaceEvent(
                kind=kind,
                source=AgentspaceEventSource.WATCHER,
                path=relative,
                is_directory=is_directory,
                version=(
                    self._version(raw_path, is_directory)
                    if kind in (AgentspaceEventKind.CREATED, AgentspaceEventKind.MODIFIED)
                    else None
                ),
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
        )

    def _handle_move(
        self,
        raw_source: str,
        raw_destination: str,
        is_directory: bool
        ) -> None:
        source = self._relative(raw_source)
        destination = self._relative(raw_destination)
        if source is None and destination is None:
            return
        source_class = self._classification(source) if source else "ignored"
        destination_class = self._classification(destination) if destination else "ignored"
        if source_class == "trash" or destination_class == "trash":
            self._publish_trash_changed()
        if source_class == "normal" and destination_class == "normal":
            self._event_hub.publish_threadsafe(
                AgentspaceEvent(
                    kind=AgentspaceEventKind.MOVED,
                    source=AgentspaceEventSource.WATCHER,
                    path=source,
                    new_path=destination,
                    is_directory=is_directory,
                    version=self._version(raw_destination, is_directory),
                    timestamp=datetime.now(timezone.utc).isoformat(),
                )
            )
        elif source_class == "normal" and source:
            self._publish(AgentspaceEventKind.DELETED, source, raw_source, is_directory)
        elif destination_class == "normal" and destination:
            self._publish(AgentspaceEventKind.CREATED, destination, raw_destination, is_directory)
