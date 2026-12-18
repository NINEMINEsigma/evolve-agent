"""Execution-scoped LLM clients with independently owned real cleanup."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncGenerator, Callable
from typing import Any, cast

from abstract.llm.client import BaseLLMClient
from llm_clients.factory import create_llm_client
from entity.error import LifecycleFailure
from abstract.llm.history_context import HistoryContext
from entity.history_type import History
from entity.puretype import LLMProfile
from entity.puretype_after import LLMResponse, PreparedMultimodalRequest, StreamChunk
from interface.runtime_system import IRuntimeSystem
from system.lifecycle import requires_lifecycle_propagation
from system.resource_cleanup import CleanupReservation, ResourceCleanupHandle
from util.llm_profile_graph import clone_profile_graph, same_profile_graph

logger = logging.getLogger(__name__)


class ManagedLLMStream:
    """Own one entire stream, including suspended yields and delayed closure."""

    def __init__(
        self,
        runtime: IRuntimeSystem,
        stream: AsyncGenerator[StreamChunk, None],
        reservation: CleanupReservation,
        *,
        owner: str,
        on_released: Callable[[], None],
        on_failed: Callable[[], None],
    ) -> None:
        self._runtime = runtime
        self._stream = stream
        self._reservation = reservation
        self._owner = owner
        self._resource_id = uuid.uuid4().hex
        self._on_released = on_released
        self._on_failed = on_failed
        self._reading: asyncio.Task[StreamChunk] | None = None
        self._closing = False
        self._released = False
        self._started = False
        self._handle: ResourceCleanupHandle | None = None
        self._registration_error: LifecycleFailure | None = None

    @property
    def started(self) -> bool:
        return self._started

    def __aiter__(self) -> ManagedLLMStream:
        return self

    async def __anext__(self) -> StreamChunk:
        if asyncio.get_running_loop() is not self._runtime.loop:
            raise LifecycleFailure("LLM stream used from a foreign event loop")
        if self._closing:
            raise StopAsyncIteration
        if self._reading is not None:
            raise RuntimeError("Concurrent LLM stream reads are not allowed")
        self._started = True

        async def read() -> StreamChunk:
            return await self._stream.__anext__()

        coroutine = read()
        try:
            task = asyncio.create_task(coroutine, name="llm-stream-read")
        except BaseException as primary:
            coroutine.close()
            try:
                self.begin_close()
            except BaseException as cleanup:
                if cleanup is primary:
                    raise
                raise BaseExceptionGroup("LLM read creation and cleanup failed", [primary, cleanup]) from None
            raise
        self._reading = task
        try:
            chunk = await asyncio.shield(task)
        except BaseException as primary:
            try:
                self.begin_close()
            except BaseException as cleanup:
                if cleanup is primary:
                    raise
                raise BaseExceptionGroup("LLM stream read and cleanup failed", [primary, cleanup]) from None
            raise
        else:
            if self._closing:
                raise StopAsyncIteration
            self._reading = None
            return chunk

    def begin_close(self) -> ResourceCleanupHandle:
        if asyncio.get_running_loop() is not self._runtime.loop:
            raise LifecycleFailure("LLM stream cleanup requires its owning loop")
        self._closing = True
        if self._registration_error is not None:
            raise self._registration_error
        if self._handle is not None:
            return self._handle
        try:
            self._handle = self._runtime.cleanup.begin(
                self._reservation,
                resource_id=self._resource_id,
                phase="llm-stream-close",
                factory=self._close,
                is_released=lambda: self._released,
            )
            self._handle.retain(self)
        except BaseException as error:
            self._registration_error = LifecycleFailure("Could not register LLM stream cleanup")
            self._runtime.record_failure(self._registration_error)
            raise self._registration_error from error
        return self._handle

    async def _close(self) -> None:
        task = self._reading
        if task is not None:
            if not task.done():
                task.cancel()
            await asyncio.wait({task})
            if not task.cancelled():
                error = task.exception()
                if error is not None and requires_lifecycle_propagation(error):
                    self._runtime.record_failure(error)
                elif error is not None and not isinstance(error, StopAsyncIteration):
                    logger.debug("Settled LLM stream read: %s", type(error).__name__)
            self._reading = None
        try:
            await self._stream.aclose()
        except BaseException as error:
            failure = LifecycleFailure("LLM stream cleanup failed")
            failure.__cause__ = error
            try:
                self._on_failed()
            except BaseException as retirement:
                if retirement is failure:
                    raise
                raise BaseExceptionGroup("LLM stream cleanup and retirement failed", [failure, retirement]) from None
            raise failure from error
        self._released = True
        self._on_released()

    async def aclose(self) -> None:
        handle = self.begin_close()
        await asyncio.shield(asyncio.wrap_future(handle.task_terminal))
        await handle.wait(timeout=0)


class ManagedLLMClient(BaseLLMClient):
    """One client generation; retirement never closes active operations early."""

    def __init__(
        self,
        runtime: IRuntimeSystem,
        client: BaseLLMClient,
        profile: LLMProfile,
        reservation: CleanupReservation,
        *,
        owner: str,
    ) -> None:
        self._runtime = runtime
        self._client = client
        self._profile = profile
        self._reservation = reservation
        self._owner = owner
        self._resource_id = uuid.uuid4().hex
        self._tasks: set[asyncio.Task[LLMResponse]] = set()
        self._abandoned: set[asyncio.Task[LLMResponse]] = set()
        self._streams: set[ManagedLLMStream] = set()
        self._idle = asyncio.Event()
        self._idle.set()
        self._retired = False
        self._released = False
        self._handle: ResourceCleanupHandle | None = None
        self._registration_error: LifecycleFailure | None = None

    def matches_profile(self, profile: LLMProfile) -> bool:
        return not self._retired and same_profile_graph(self._profile, profile)

    async def prepare_context(
        self, history: History, character: str, context: HistoryContext | None,
    ) -> PreparedMultimodalRequest:
        self._require_open()
        return await self._client.prepare_context(history, character, context)

    async def prepare_stream_request(
        self, history: History, character: str, context: HistoryContext, *, tools: list[dict[str, Any]] | None,
        response_format: dict[str, str] | None = None, require_tool_call: bool = False,
    ) -> None:
        self._require_open()
        await self._client.prepare_stream_request(
            history, character, context, tools=tools, response_format=response_format,
            require_tool_call=require_tool_call,
        )

    def _require_open(self) -> None:
        if asyncio.get_running_loop() is not self._runtime.loop:
            raise LifecycleFailure("LLM client used from a foreign event loop")
        self._runtime.require_running()
        if self._retired:
            raise LifecycleFailure("LLM client has been retired")

    def _refresh_idle(self) -> None:
        if not self._tasks and not self._streams:
            self._idle.set()

    def _chat_done(self, task: asyncio.Task[LLMResponse]) -> None:
        self._tasks.remove(task)
        abandoned = task in self._abandoned
        self._abandoned.discard(task)
        if not task.cancelled():
            error = task.exception()
            if error is not None and requires_lifecycle_propagation(error):
                self._runtime.record_failure(error)
            elif error is not None and abandoned:
                logger.debug("Cancelled LLM call settled with %s", type(error).__name__)
        self._refresh_idle()

    async def chat(
        self,
        history: History,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, str] | None = None,
        character: str = "",
        *,
        context: HistoryContext | None = None,
        require_tool_call: bool = False,
    ) -> LLMResponse:
        self._require_open()
        coroutine = self._client.chat(
            history, tools=tools, response_format=response_format, character=character,
            context=context, require_tool_call=require_tool_call,
        )
        try:
            task = asyncio.create_task(coroutine, name="llm-chat")
        except BaseException:
            coroutine.close()
            raise
        self._tasks.add(task)
        self._idle.clear()
        task.add_done_callback(self._chat_done)
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            if not task.done():
                self._abandoned.add(task)
                task.cancel()
            raise

    def chat_stream(
        self,
        history: History,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, str] | None = None,
        character: str = "",
        *,
        context: HistoryContext | None = None,
        require_tool_call: bool = False,
    ) -> ManagedLLMStream:
        self._require_open()
        reservation = self._runtime.llm_cleanup_producer.reserve()
        try:
            raw = cast(AsyncGenerator[StreamChunk, None], self._client.chat_stream(
                history, tools=tools, response_format=response_format, character=character,
                context=context, require_tool_call=require_tool_call,
            ))
            stream = ManagedLLMStream(
                self._runtime, raw, reservation, owner=self._owner,
                on_released=lambda: self._stream_released(stream),
                on_failed=self.retire,
            )
        except BaseException:
            reservation.release()
            raise
        self._streams.add(stream)
        self._idle.clear()
        return stream

    def _stream_released(self, stream: ManagedLLMStream) -> None:
        self._streams.remove(stream)
        self._refresh_idle()

    def retire(self) -> None:
        if asyncio.get_running_loop() is not self._runtime.loop:
            raise LifecycleFailure("LLM retirement requires its owning loop")
        self._retired = True
        if self._registration_error is not None:
            raise self._registration_error
        failures: list[BaseException] = []
        if self._handle is None:
            try:
                self._handle = self._runtime.cleanup.begin(
                    self._reservation,
                    resource_id=self._resource_id,
                    phase="llm-client-close",
                    factory=self._close,
                    is_released=lambda: self._released,
                )
                self._handle.retain(self)
            except BaseException as error:
                failure = LifecycleFailure("Could not register LLM client cleanup")
                failure.__cause__ = error
                self._registration_error = failure
                self._runtime.record_failure(failure)
                failures.append(failure)
        for stream in tuple(self._streams):
            if not stream.started:
                try:
                    stream.begin_close()
                except BaseException as error:
                    if all(error is not existing for existing in failures):
                        failures.append(error)
        if len(failures) == 1:
            raise failures[0]
        if failures:
            raise BaseExceptionGroup("LLM retirement failed", failures)

    async def _close(self) -> None:
        await self._idle.wait()
        try:
            await self._client.aclose()
        except BaseException as error:
            raise LifecycleFailure("LLM client cleanup failed") from error
        self._released = True

    async def aclose(self) -> None:
        self.retire()
        handle = self._handle
        if handle is None:
            raise LifecycleFailure("LLM retirement has no cleanup handle")
        await asyncio.shield(asyncio.wrap_future(handle.task_terminal))
        await handle.wait(timeout=0)


class LLMClientScope:
    """Reuse one complete configuration within a bounded execution lifetime."""

    def __init__(self, runtime: IRuntimeSystem, *, owner: str) -> None:
        self._runtime = runtime
        self._owner = owner
        self._current: ManagedLLMClient | None = None
        self._closed = False

    def get_client(self, profile: LLMProfile) -> ManagedLLMClient:
        if asyncio.get_running_loop() is not self._runtime.loop:
            raise LifecycleFailure("LLM scope used from a foreign event loop")
        self._runtime.require_running()
        if self._closed:
            raise LifecycleFailure("LLM client scope is closed")
        if self._current is not None and self._current.matches_profile(profile):
            return self._current
        self.invalidate()
        snapshot = clone_profile_graph([profile])[0]
        reservation = self._runtime.llm_cleanup_producer.reserve()
        try:
            client = create_llm_client(snapshot)
        except BaseException:
            reservation.release()
            raise
        self._current = ManagedLLMClient(
            self._runtime, client, snapshot, reservation, owner=self._owner,
        )
        return self._current

    def invalidate(self) -> None:
        if asyncio.get_running_loop() is not self._runtime.loop:
            raise LifecycleFailure("LLM invalidation requires its owning loop")
        if self._current is not None:
            self._current.retire()
            self._current = None

    def close(self) -> None:
        self._closed = True
        self.invalidate()
