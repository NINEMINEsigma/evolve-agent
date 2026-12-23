"""Session-owned script execution on the runtime event loop."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
from time import monotonic

from entity.constant import (
    SCRIPT_OUTPUT_LIMIT, SCRIPT_SESSION_LIMIT, SHELL_OUTPUT_POLL_INTERVAL_SECONDS,
    SYSTEM_QUIESCE_TIMEOUT_SECONDS, ScriptErrorCode,
)
from entity.error import (
    ApplicationStoppingError, LifecycleFailure, SandboxError, ScriptBindingChangedError,
    ShellAccessError, ShellError,
)
from entity.puretype import PreparedScript, ScriptOwner, ScriptResult, ShellReservation
from interface.sandbox import ISandbox
from interface.shell_manager import IShellManager
from system.lifecycle import TaskOwner
from system.script_runtime import PythonAdapter, default_python_environment
from system.shell_protocol import encode_command

logger = logging.getLogger(__name__)


class _Execution:
    def __init__(self, owner: ScriptOwner, prepared: PreparedScript, lease: ShellReservation | None) -> None:
        self.owner = owner
        self.prepared = prepared
        self.lease = lease
        self.task: asyncio.Task[ScriptResult] | None = None
        self.finished = asyncio.Event()
        self.saved = False
        self.background = False
        self.started = monotonic()
        self.shell_submitted = False

    def result(self, status: str, error: ScriptErrorCode | None = None, **output: object) -> ScriptResult:
        request = self.prepared.request
        return ScriptResult(
            execution_id=self.prepared.execution_id, tool_call_id=self.owner.tool_call_id,
            script_path=self.prepared.script_path, language=request.language,
            shell_id=request.shell_id, cwd=request.cwd, saved=self.saved, status=status,
            duration_ms=int((monotonic() - self.started) * 1000), error_code=error, **output,
        )


class ScriptExecutionService:
    def __init__(
        self, sandbox: ISandbox, shells: IShellManager,
        publish: Callable[[ScriptOwner, ScriptResult], bool],
        on_failure: Callable[[BaseException], None],
    ) -> None:
        self._loop = asyncio.get_running_loop()
        self._sandbox = sandbox
        self._shells = shells
        self._publish = publish
        self._on_failure = on_failure
        self._tasks = TaskOwner("script-execution", on_failure)
        self._active: dict[str, _Execution] = {}
        self._closed: set[str] = set()
        self._frozen = False
        self._transfers: dict[str, str] = {}
        self._pending: dict[str, dict[str, tuple[ScriptOwner, ScriptResult]]] = {}
        self._stops: dict[str, asyncio.Task[None]] = {}
        self._stopped: set[str] = set()
        self._shutdown_complete = False

    def _admit(self, sid: str) -> None:
        if asyncio.get_running_loop() is not self._loop:
            raise LifecycleFailure("Script service used outside its runtime loop")
        if self._frozen:
            raise ApplicationStoppingError("Script service is stopping")
        if sid in self._closed or sid in self._transfers or sid in self._transfers.values():
            raise SandboxError("Session is closed or transferring scripts")

    def reserve(self, owner: ScriptOwner, prepared: PreparedScript) -> ShellReservation | None:
        self._admit(owner.session_id)
        if prepared.execution_id in self._active:
            raise LifecycleFailure("Duplicate script execution ID")
        if sum(item.owner.session_id == owner.session_id for item in self._active.values()) >= SCRIPT_SESSION_LIMIT:
            raise SandboxError("Session script capacity reached")
        if any(item.prepared.expected_script == prepared.expected_script for item in self._active.values()):
            raise SandboxError("Script path already in use")
        lease = None
        if prepared.request.shell_id is not None:
            lease = self._shells.reserve_command(owner.session_id, owner.character_name, prepared.request.shell_id)
            try:
                encode_command(lease.command_id, PythonAdapter.build_shell_line(prepared), script=True)
            except BaseException:
                self._shells.release_command(lease)
                raise
        self._active[prepared.execution_id] = _Execution(owner, prepared, lease)
        return lease

    def abandon(self, execution_id: str) -> None:
        item = self._active.get(execution_id)
        if item is not None and item.task is None:
            self._release(item)

    def _release(self, item: _Execution) -> None:
        self._active.pop(item.prepared.execution_id, None)
        if item.lease is not None:
            self._shells.release_command(item.lease)

    async def _execute(self, item: _Execution) -> ScriptResult:
        prepared = item.prepared
        request = prepared.request
        try:
            if item.lease is not None:
                try:
                    target = self._sandbox.resolve_write(prepared.script_path)
                    source = self._sandbox.bind_read(prepared.script_path)
                    valid = target.real == source.real == prepared.expected_script and source.is_file()
                except (SandboxError, FileNotFoundError, NotADirectoryError) as exc:
                    raise ScriptBindingChangedError("Script no longer accessible") from exc
                if not valid:
                    raise ScriptBindingChangedError("Approved script path changed")
                line = PythonAdapter.build_shell_line(prepared)
                item.shell_submitted = True
                output = await self._shells.execute_reserved(item.lease, line)
                code = output.command_exit_code
                if code is not None:
                    error = None if code == 0 else ScriptErrorCode.NONZERO_EXIT
                else:
                    error = {
                        "PARSE": ScriptErrorCode.PARSE_FAILED,
                        "LAUNCH": ScriptErrorCode.LAUNCH_FAILED,
                        "ERROR": ScriptErrorCode.COMMAND_FAILED,
                    }.get(output.wait_reason, ScriptErrorCode.PROTOCOL_LOST)
                status = "unknown" if error == ScriptErrorCode.PROTOCOL_LOST else "failed" if error else "completed"
                return item.result(status, error, exit_code=code, output=output.content, truncated=output.truncated)
            if request.cwd is None or prepared.expected_cwd is None or request.timeout_ms is None:
                raise LifecycleFailure("Incomplete independent script request")
            result = await self._sandbox.run_bounded(
                PythonAdapter.build_argv(prepared), cwd_ns=request.cwd, expected_cwd=prepared.expected_cwd,
                script_ns=prepared.script_path, expected_script=prepared.expected_script,
                timeout=request.timeout_ms / 1000, extra_env=default_python_environment(),
                session_id=f"script:{prepared.execution_id}", limit=SCRIPT_OUTPUT_LIMIT,
            )
            if result.timed_out:
                status, error = "timed_out", ScriptErrorCode.TIMEOUT
            elif result.exit_code == 0:
                status, error = "completed", None
            else:
                status, error = "failed", ScriptErrorCode.NONZERO_EXIT
            return item.result(status, error, exit_code=result.exit_code, truncated=result.truncated,
                               stdout=result.stdout.decode(errors="replace"), stderr=result.stderr.decode(errors="replace"))
        except ScriptBindingChangedError:
            return item.result("failed", ScriptErrorCode.BINDING_CHANGED)
        except (SandboxError, ShellError, ShellAccessError, OSError) as exc:
            if item.shell_submitted:
                return item.result("unknown", ScriptErrorCode.PROTOCOL_LOST, output=str(exc))
            return item.result("failed", ScriptErrorCode.LAUNCH_FAILED, stderr=str(exc))

    async def submit(self, owner: ScriptOwner, prepared: PreparedScript, saved: bool) -> ScriptResult:
        self._admit(owner.session_id)
        item = self._active.get(prepared.execution_id)
        if item is None or item.owner != owner or item.prepared is not prepared or item.task is not None:
            raise SandboxError("Missing or invalid script reservation")
        item.saved = saved
        item.started = monotonic()
        task = self._tasks.create(self._execute(item), name=f"script-{prepared.execution_id}")
        item.task = task
        task.add_done_callback(lambda done: self._complete(item, done))
        budget = prepared.request.wait_ms
        try:
            if budget is None:
                await item.finished.wait()
            elif budget:
                async with asyncio.timeout_at(self._loop.time() + budget / 1000):
                    await item.finished.wait()
        except TimeoutError:
            pass
        except asyncio.CancelledError:
            if not task.done():
                if item.shell_submitted:
                    self._tasks.create(self._interrupt(item), name=f"interrupt-{prepared.execution_id}")
                else:
                    self._tasks.cancel(task)
                    await item.finished.wait()
            raise
        # 完成通知和等待方在同一循环内竞争，决策段不能挂起。
        if task.done():
            return self._terminal(item, task)
        item.background = True
        return item.result("submitted")

    async def _interrupt(self, item: _Execution) -> None:
        lease = item.lease
        if lease is None:
            return
        while not item.finished.is_set() and not self._frozen:
            info = next((s for s in self._shells.list_shells(item.owner.session_id)
                         if s.shell_id == lease.shell_id and s.command_id == lease.command_id), None)
            if info is None or info.command_state != "submitted":
                break
            await asyncio.sleep(SHELL_OUTPUT_POLL_INTERVAL_SECONDS)
        else:
            return
        if info is not None and info.command_state == "running" and info.command_success is None:
            try:
                await self._shells.interrupt_shell(item.owner.session_id, item.owner.character_name, lease.shell_id)
            except (ShellError, ShellAccessError):
                logger.info("Shell command unavailable during interruption: %s", item.prepared.execution_id)

    @staticmethod
    def _terminal(item: _Execution, task: asyncio.Task[ScriptResult]) -> ScriptResult:
        if task.cancelled():
            return item.result("cancelled", ScriptErrorCode.CANCELLED)
        return task.result()

    def _complete(self, item: _Execution, task: asyncio.Task[ScriptResult]) -> None:
        try:
            self._release(item)
            if not item.background or (not task.cancelled() and task.exception() is not None):
                return
            result = self._terminal(item, task)
            sid = item.owner.session_id
            if sid in self._transfers and not self._frozen:
                self._pending[sid][result.execution_id] = (item.owner, result)
            else:
                self._deliver(item.owner, result)
        except BaseException as error:
            self._on_failure(error)
        finally:
            item.finished.set()

    def _deliver(self, owner: ScriptOwner, result: ScriptResult) -> None:
        if self._frozen or owner.session_id in self._closed or not self._publish(owner, result):
            logger.warning("Script result not delivered: session=%s execution=%s", owner.session_id, result.execution_id)

    def begin_transfer(self, old_sid: str, new_sid: str) -> None:
        self._admit(old_sid)
        self._admit(new_sid)
        self._transfers[old_sid] = new_sid
        self._pending[old_sid] = {}

    def migrate(self, old_sid: str, new_sid: str) -> None:
        if self._frozen:
            return
        if self._transfers.get(old_sid) != new_sid:
            raise LifecycleFailure("Script transfer does not match the session successor")
        self._closed.add(old_sid)
        for item in self._active.values():
            if item.owner.session_id == old_sid:
                item.owner = item.owner.model_copy(update={"session_id": new_sid})
        pending = self._pending[old_sid]
        for key in tuple(pending):
            owner, result = pending.pop(key)
            self._deliver(owner.model_copy(update={"session_id": new_sid}), result)
        del self._pending[old_sid], self._transfers[old_sid]

    def abort_transfer(self, old_sid: str) -> None:
        self._transfers.pop(old_sid, None)
        for owner, result in self._pending.pop(old_sid, {}).values():
            self._deliver(owner, result)

    def fail_transfer(self, old_sid: str) -> None:
        new_sid = self._transfers.get(old_sid)
        if new_sid is None:
            return
        self.close_session(old_sid)
        self.close_session(new_sid)
        self.abort_transfer(old_sid)
        self._on_failure(LifecycleFailure(f"Script handoff failed: {old_sid} to {new_sid}"))

    def close_session(self, session_id: str) -> None:
        if session_id in self._closed:
            return
        self._closed.add(session_id)
        for item in tuple(self._active.values()):
            if item.owner.session_id != session_id:
                continue
            if item.task is None:
                self.abandon(item.prepared.execution_id)
            elif not item.task.done() and not item.shell_submitted:
                self._tasks.cancel(item.task)
            elif item.shell_submitted and not item.task.done() and not self._frozen:
                self._tasks.create(self._interrupt(item), name=f"close-script-{item.prepared.execution_id}")

    async def _drain(self, session_id: str) -> None:
        # 先启动 Shell 停止操作，不能先等依赖其 EOF 的脚本等待者。
        active = [item for item in self._active.values() if item.owner.session_id == session_id]
        async with asyncio.TaskGroup() as group:
            group.create_task(self._shells.stop_session(session_id))
            for item in active:
                group.create_task(item.finished.wait())
        self._stopped.add(session_id)

    async def stop_session(self, session_id: str) -> None:
        if session_id in self._stopped or self._shutdown_complete:
            return
        self.close_session(session_id)
        stop = self._stops.get(session_id)
        if stop is None:
            stop = self._tasks.create(self._drain(session_id), name=f"script-stop-{session_id}")
            self._stops[session_id] = stop
            stop.add_done_callback(lambda _: self._stops.pop(session_id, None))
        await asyncio.shield(stop)

    def freeze_inputs(self) -> None:
        self._frozen = True
        for old_sid in tuple(self._transfers):
            self.abort_transfer(old_sid)

    async def shutdown(self) -> None:
        if self._shutdown_complete:
            return
        self.freeze_inputs()
        sessions = {item.owner.session_id for item in self._active.values()} | set(self._stops)
        try:
            async with asyncio.timeout(SYSTEM_QUIESCE_TIMEOUT_SECONDS):
                async with asyncio.TaskGroup() as group:
                    for sid in sessions:
                        group.create_task(self.stop_session(sid))
        except TimeoutError as exc:
            raise LifecycleFailure("Script cleanup did not finish before shutdown deadline") from exc
        finally:
            await self._tasks.cancel_and_wait(timeout=SYSTEM_QUIESCE_TIMEOUT_SECONDS)
        self._shutdown_complete = True
