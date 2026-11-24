"""SessionManager — 管理 session 生命周期与 ParentAgentLoop 映射。

从 gateway/server.py 的全局变量和 HTTP 端点逻辑中抽出。
通过 Application.current() 访问单例，替代模块级 sessions 全局变量。
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any, TYPE_CHECKING

from interface.approval_system import IApprovalSystem
from interface.agentspace_service import IAgentspaceService
from interface.cron_router import ICronRouter
from interface.frontend_sink import IFrontendSink
from interface.filesystem import IFileSystem
from interface.llm_profile_store import ILLMProfileStore
from interface.modality_capability_system import IModalityCapabilitySystem
from interface.sandbox import ISandbox
from interface.session_manager import ISessionManager
from interface.session_metadata_service import ISessionMetadataService
from interface.shell_manager import IShellManager
from interface.tool_registry import IToolRegistry
from entity.puretype import (
    Loop, LoopMeta, Role, SessionInfo, SessionView, ClientInfo, ShutdownInputReport,
    QueuedMessage, SubAgentFeedbackDelivery, LLMProfile, ApprovalMode, GoalStatus, GoalTransferState,
    SessionQueryRequest, SessionQueryItem, SessionQueryPage,
    LoopContinuationState, MainSessionActivitySource, SessionStatus,
    ContextLimitMode, SessionContextLimitData, SessionContextLimitState,
)
from entity.error import (
    ApplicationStoppingError, LifecycleFailure, SessionAccessError, SessionArchiveEffectsError,
    SessionContextLimitStorageError,
)
from system.lifecycle import close_resources
from system.session_goals.service import SessionGoalService
from system.session_goals.store import SessionGoalStore
from system.session_store import SessionStore
from gateway.chat import SessionManager as ChatSessionManager
from entity.constant import (
    SESSIONS_DIR_NAME, SYSTEM_QUIESCE_TIMEOUT_SECONDS, SYSTEM_CHARACTER_NAME,
    ApplicationState, GatewayErrorCode,
    COLLOQUY_SESSION_ID,
    MAX_CONTEXT_LIMIT_REVISION,
)

if TYPE_CHECKING:
    from entry.base_agent_loop import BaseAgentLoop, IMainSessionLoop
    from entry.multi_agent_loop import MultiAgentLoop

logger = logging.getLogger(__name__)


class SessionManager(ISessionManager):
    """Session 生命周期管理 + ParentAgentLoop 映射。

    持有：
    - _chat_sm: 底层的 chat.SessionManager（持久化、TTL、标签）
    - _loops: session_id → ParentAgentLoop 映射

    方法：
    - ensure_session_loop(session_id, writable=False) → IMainSessionLoop
    - get_loop(session_id) → ParentAgentLoop | None
    - terminate_session(session_id)
    - archive_session(session_id)
    - rotate_session(old_sid, new_sid)
    """

    def __init__(self) -> None:
        super().__init__(dependencies=(
            ILLMProfileStore, ISessionMetadataService, IApprovalSystem,
            IFrontendSink, IToolRegistry, ICronRouter, IAgentspaceService,
            IShellManager, IModalityCapabilitySystem, IFileSystem,
        ))
        self._chat_sm: ChatSessionManager
        self._goals: SessionGoalService | None = None
        self._loops: dict[str, IMainSessionLoop] = {}
        self._store_path: str | None = None
        self._client_infos: dict[str, ClientInfo] = {}
        self._deleting_sessions: set[str] = set()
        self._deleting_sessions_lock = threading.Lock()
        self._inputs_frozen = False
        self._retiring_loops: set[IMainSessionLoop] = set()
        self._retirement_tasks: set[asyncio.Task[None]] = set()
        self._stop_task: asyncio.Task[None] | None = None
        self._discarded_loops: set[IMainSessionLoop] = set()
        self._endpoint_archiver: Callable[[str, str | None], None] | None = None

    async def virtual_awake(self) -> None:
        from system.application import Application
        self._app = Application.current()
        self._store_path = str(self.runtime.context.workspace / SESSIONS_DIR_NAME)
        store = SessionGoalStore(Path(self._store_path))
        transfers = store.list_transfers()
        strict_startup = any(item.state is GoalTransferState.prepared for item in transfers)
        self._chat_sm = ChatSessionManager(self._store_path, strict_startup=strict_startup)
        if not strict_startup:
            self.ensure_colloquy_session()
        self._goals = SessionGoalService(
            self, self.runtime, self.get_system(ICronRouter), self.get_system(IApprovalSystem), store,
        )
        from entity.constant import COLLOQUY_SESSION_ID
        session_ids = [info.id for info in self._chat_sm.get_all()]
        if self._chat_sm.exists(COLLOQUY_SESSION_ID):
            session_ids.append(COLLOQUY_SESSION_ID)
        self._goals.initialize(session_ids, recovery_index=self._chat_sm.get_goal_recovery_index())
        if strict_startup:
            self.ensure_colloquy_session()
        self.get_system(ICronRouter).bind_main_session_loader(
            self._load_main_session_for_cron, is_main_session=self._is_indexed_main_session,
        )

    @property
    def goals(self) -> SessionGoalService:
        if self._goals is None:
            raise LifecycleFailure("Session goal service is not initialized")
        return self._goals

    def close_active_goals_for_shutdown(self) -> None:
        self.goals.close_for_shutdown()

    async def virtual_prepare_shutdown(self) -> None:
        await self.stop_rounds()
        if any(loop.loop.message_queue is not None and loop.loop.message_queue.pending_deliveries()
               for loop in self._owned_loops() if loop not in self._discarded_loops):
            raise LifecycleFailure("Session inputs were not committed before system removal")
        self.get_system(ICronRouter).unbind_main_session_loader()
        self._loops.clear()
        self._retiring_loops.clear()
        self._discarded_loops.clear()
        self._client_infos.clear()

    def _owned_loops(self) -> tuple[IMainSessionLoop, ...]:
        return tuple(dict.fromkeys((*self._loops.values(), *self._retiring_loops)))

    # -- 委托给底层 ChatSessionManager 的方法 --

    @property
    def chat_manager(self) -> ChatSessionManager:
        return self._chat_sm

    def get(self, session_id: str) -> SessionInfo | None:
        """返回 session 元数据。"""
        return self._chat_sm.get(session_id)

    def exists(self, session_id: str) -> bool:
        """返回 session 是否存在。"""
        return self._chat_sm.exists(session_id)

    def begin_session_delete(self, session_id: str) -> bool:
        """原子标记会话正在永久删除；已标记时返回 False。"""
        with self._deleting_sessions_lock:
            if session_id in self._deleting_sessions:
                return False
            self._deleting_sessions.add(session_id)
            return True

    def is_session_deleting(self, session_id: str) -> bool:
        """返回会话是否处于永久删除流程。"""
        with self._deleting_sessions_lock:
            return session_id in self._deleting_sessions

    def end_session_delete(self, session_id: str) -> None:
        """清除永久删除标记；重复调用保持幂等。"""
        with self._deleting_sessions_lock:
            self._deleting_sessions.discard(session_id)

    def get_all(self) -> list[SessionInfo]:
        return self._chat_sm.get_all()

    def get_session_views(self, *, include_colloquy: bool = False) -> list[SessionView]:
        return self._chat_sm.get_session_views(include_colloquy=include_colloquy)

    def query_sessions(self, request: SessionQueryRequest) -> SessionQueryPage:
        """Capture indexed main-session metadata and existing Loop state without yielding."""
        runtime = self.runtime
        runtime.require_running()
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError as error:
            raise LifecycleFailure("Session queries require the runtime loop") from error
        if current_loop is not runtime.loop:
            raise LifecycleFailure("Session queries cannot run on a foreign loop")

        metadata = self.get_session_views(include_colloquy=True)
        loops = self.get_all_loops()
        with self._deleting_sessions_lock:
            deleting = frozenset(self._deleting_sessions)
        candidates = [
            info for info in metadata
            if info.id not in deleting
            and (request.status is None or info.status == request.status)
            and (not request.loaded_only or info.id in loops)
        ]
        candidates.sort(key=lambda info: (-info.last_activity_at, info.id))
        total = len(candidates)
        items: list[SessionQueryItem] = []
        for info in candidates[request.offset:request.offset + request.limit]:
            managed_loop = loops.get(info.id)
            activity = managed_loop.get_main_session_activity() if managed_loop is not None else None
            items.append(SessionQueryItem(
                id=info.id,
                title=info.title,
                parents=list(info.parents),
                continuations=list(info.continuations),
                last_activity_at=info.last_activity_at,
                status=info.status,
                loop_type=managed_loop.loop_type if managed_loop is not None else info.loop_type,
                loaded=managed_loop is not None,
                processing=managed_loop.is_active() if managed_loop is not None else False,
                phase=activity.phase if activity is not None else None,
            ))
        page_end = request.offset + len(items)
        return SessionQueryPage(
            sessions=items,
            total=total,
            offset=request.offset,
            limit=request.limit,
            next_offset=page_end if page_end < total else None,
        )

    def _require_context_limit_session(self, session_id: str) -> SessionInfo:
        runtime = self.runtime
        runtime.require_running()
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError as error:
            raise LifecycleFailure("Context-limit settings require the runtime loop") from error
        if current_loop is not runtime.loop:
            raise LifecycleFailure("Context-limit settings cannot run on a foreign loop")
        info = self.get(session_id)
        if info is None or self.is_session_deleting(session_id):
            raise SessionAccessError(GatewayErrorCode.SESSION_NOT_FOUND, session_id, "Session not found")
        return info

    def _is_fixed_context_limit_session(self, session_id: str, info: SessionInfo) -> bool:
        current = self.get_loop(session_id)
        return (
            session_id == COLLOQUY_SESSION_ID
            or info.loop_type == Loop.colloquy
            or (current is not None and current.loop_type == Loop.colloquy)
        )

    def get_context_limit_state(self, session_id: str) -> SessionContextLimitState:
        """Read a persisted setting without creating a Loop or default file."""
        info = self._require_context_limit_session(session_id)
        if self._is_fixed_context_limit_session(session_id, info):
            return SessionContextLimitState(
                session_id=session_id, mode=ContextLimitMode.COMPRESS, revision=0, editable=False,
            )
        store = SessionStore(self.runtime.context.workspace / SESSIONS_DIR_NAME)
        data = store.read_context_limit(session_id)
        return SessionContextLimitState(
            session_id=session_id, mode=data.mode, revision=data.revision,
            editable=info.status != SessionStatus.archived,
        )

    def set_context_limit_mode(
        self,
        session_id: str,
        mode: ContextLimitMode,
        *,
        expected_revision: int,
    ) -> SessionContextLimitState:
        """Synchronously compare, persist, and publish the requested main-session mode."""
        info = self._require_context_limit_session(session_id)
        if self._is_fixed_context_limit_session(session_id, info):
            raise SessionAccessError(
                GatewayErrorCode.COLLOQUY_OPERATION_FORBIDDEN, session_id,
                "Colloquy context-limit mode is fixed",
            )
        if info.status == SessionStatus.archived:
            raise SessionAccessError(
                GatewayErrorCode.SESSION_ARCHIVED, session_id,
                "Archived session cannot be changed",
            )
        if not isinstance(mode, ContextLimitMode):
            raise TypeError("Context-limit mode must be a ContextLimitMode")
        if type(expected_revision) is not int or not 0 <= expected_revision <= MAX_CONTEXT_LIMIT_REVISION:
            raise ValueError("Expected context-limit revision must be a nonnegative safe integer")
        store = SessionStore(self.runtime.context.workspace / SESSIONS_DIR_NAME)
        current = store.read_context_limit(session_id)
        if current.revision != expected_revision:
            raise SessionAccessError(
                GatewayErrorCode.CONTEXT_LIMIT_REVISION_CONFLICT, session_id,
                "Context-limit settings changed; read the current setting before retrying",
            )
        if current.revision == MAX_CONTEXT_LIMIT_REVISION:
            cause = OverflowError("Context-limit settings revision cannot be incremented")
            raise SessionContextLimitStorageError(session_id, "write", cause) from cause
        candidate = SessionContextLimitData(mode=mode, revision=current.revision + 1)
        store.write_context_limit(session_id, candidate)
        return SessionContextLimitState(
            session_id=session_id, mode=candidate.mode, revision=candidate.revision, editable=True,
        )

    def create_with_context(
        self,
        context: str,
        parent_sid: str | None = None,
        parents: list[str] | None = None,
        role: Role = Role.USER,
        loop_meta: LoopMeta | None = None,
        *, strict: bool = False, approval_mode: ApprovalMode = ApprovalMode.MANUAL,
        ) -> str:
        if not isinstance(approval_mode, ApprovalMode):
            raise TypeError("Initial approval mode must be an ApprovalMode")
        session_id = self._chat_sm.create_with_context(
            context, parent_sid=parent_sid, parents=parents,
            role=role, loop_meta=loop_meta, strict=strict,
        )
        self._initialize_session_approval(session_id, strict=strict, approval_mode=approval_mode)
        return session_id

    def _initialize_session_approval(
        self, session_id: str, *, strict: bool, approval_mode: ApprovalMode,
    ) -> None:
        modes = self._app.get_system(IApprovalSystem).mode_store
        if not strict:
            modes.set_mode(session_id, approval_mode)
            return
        try:
            modes.set_mode_strict(session_id, approval_mode)
        except BaseException as primary:
            try:
                self.remove(session_id, strict=True)
            except BaseException as cleanup:
                raise BaseExceptionGroup("Session approval initialization and cleanup failed", [primary, cleanup]) from None
            raise

    def bind_endpoint_archiver(self, callback: Callable[[str, str | None], None]) -> None:
        if asyncio.get_running_loop() is not self.runtime.loop:
            raise LifecycleFailure("Endpoint archive binding requires the runtime loop")
        if self._endpoint_archiver is not None:
            raise LifecycleFailure("Endpoint archiver is already bound")
        self._endpoint_archiver = callback

    def unbind_endpoint_archiver(self) -> None:
        if asyncio.get_running_loop() is not self.runtime.loop:
            raise LifecycleFailure("Endpoint archive removal requires the runtime loop")
        self._endpoint_archiver = None

    def archive(
        self, session_id: str, *, strict: bool = False,
        successor_session_id: str | None = None,
    ) -> None:
        """Strictly commit the archive before deleting or transferring endpoints."""
        runtime = self.runtime
        if asyncio.get_running_loop() is not runtime.loop:
            raise LifecycleFailure("Session archival requires the runtime loop")
        runtime.require_running()
        if self._inputs_frozen:
            raise ApplicationStoppingError("SessionManager no longer accepts archival")
        info = self.get(session_id)
        if info is None or self.is_session_deleting(session_id):
            raise SessionAccessError(GatewayErrorCode.SESSION_NOT_FOUND, session_id, "Session not found")
        current_loop = self.get_loop(session_id)
        if (session_id == COLLOQUY_SESSION_ID or info.loop_type == Loop.colloquy
                or (current_loop is not None and current_loop.loop_type == Loop.colloquy)):
            raise SessionAccessError(
                GatewayErrorCode.COLLOQUY_OPERATION_FORBIDDEN, session_id,
                "Colloquy sessions cannot be archived",
            )
        if successor_session_id is not None:
            successor = self.get(successor_session_id)
            if successor is None or self.is_session_deleting(successor_session_id):
                raise SessionAccessError(
                    GatewayErrorCode.SESSION_NOT_FOUND, successor_session_id, "Successor session not found",
                )
            if successor.status == SessionStatus.archived:
                raise SessionAccessError(
                    GatewayErrorCode.SESSION_ARCHIVED, successor_session_id,
                    "Archived session cannot receive endpoint ownership",
                )
            if successor_session_id == session_id:
                raise LifecycleFailure("Archive successor must differ from its source")
        archiver = self._endpoint_archiver
        if archiver is None:
            raise LifecycleFailure("Endpoint archiver is not bound")
        if not strict:
            self.goals.end_active(session_id, status=GoalStatus.cancelled, reason="Session archived.")
        logger.info("Archive session | session=%s", session_id)
        self._chat_sm.archive(session_id, strict=True)
        try:
            archiver(session_id, successor_session_id)
        except BaseException as error:
            failure = SessionArchiveEffectsError(session_id, successor_session_id, error)
            runtime.record_failure(failure)
            raise failure from error

    def set_session_tags(
        self,
        session_id: str,
        tags: list[str]
        ) -> None:
        logger.info("Set session tags | session=%s tags=%s", session_id, tags)
        self._chat_sm.set_session_tags(session_id, tags)

    def set_store_dir(self, path: str) -> None:
        self._chat_sm.set_store_dir(path)

    def get_client_info(self, session_id: str) -> ClientInfo | None:
        """返回指定 session 的客户端信息，不存在时返回 None。"""
        return self._client_infos.get(session_id)

    def set_client_info(
        self,
        session_id: str,
        info: ClientInfo
        ) -> None:
        """更新指定 session 的客户端信息。"""
        self._client_infos[session_id] = info
        logger.info("Client info updated | session=%s ip=%s device=%s",
                     session_id, info.client_ip, info.device_type)

    def get_all_tags(self) -> list[str]:
        return self._chat_sm.get_all_tags()

    def create(
        self,
        parent_sid: str | None = None,
        parents: list[str] | None = None,
        session_id: str | None = None,
        *, strict: bool = False, approval_mode: ApprovalMode = ApprovalMode.MANUAL,
        ) -> str:
        """创建新 session，直接保存指定审批模式，缺省为手动模式。"""
        if not isinstance(approval_mode, ApprovalMode):
            raise TypeError("Initial approval mode must be an ApprovalMode")
        new_session_id = self._chat_sm.create(
            parent_sid=parent_sid,
            parents=parents,
            session_id=session_id,
            strict=strict,
        )
        self._initialize_session_approval(new_session_id, strict=strict, approval_mode=approval_mode)
        return new_session_id

    def remove(self, session_id: str, *, strict: bool = False) -> None:
        """Release caches only when the index actually removed the session."""
        try:
            self._chat_sm.remove(session_id, strict=strict)
        finally:
            if not self._chat_sm.exists(session_id):
                self._app.get_system(IApprovalSystem).mode_store.forget_session(session_id)
                if self._goals is not None:
                    self._goals.forget_session(session_id)

    def remove_from_index(self, session_id: str) -> None:
        """仅从索引移除 session，不删除磁盘目录。"""
        self._chat_sm.remove_from_index(session_id)

    def update_title(
        self,
        session_id: str,
        title: str
        ) -> None:
        """更新内存和磁盘中 session 的标题。"""
        self._chat_sm.update_title(session_id, title)

    def update_last_activity(self, session_id: str) -> None:
        """更新 session 的最后活动时间。"""
        self._chat_sm.update_last_activity(session_id)

    def toggle_pin(self, session_id: str) -> bool:
        """切换 session 的置顶状态，返回新的 pinned 值。"""
        return self._chat_sm.toggle_pin(session_id)

    def validate_merge_sources(self, source_ids: list[str]) -> str | None:
        """校验源会话是否已归档，返回错误信息或 None。"""
        return self._chat_sm.validate_merge_sources(source_ids)

    def load_from_disk(self) -> None:
        """从磁盘加载持久化的 session 到内存。"""
        self._chat_sm.load_from_disk()

    @property
    def count(self) -> int:
        """返回当前 session 总数。"""
        return self._chat_sm.count

    def get_all_loops(self) -> dict[str, IMainSessionLoop]:
        """返回所有活跃 loop 的 (session_id → IMainSessionLoop) 快照。"""
        return dict(self._loops)

    def freeze_inputs(self) -> None:
        if self._goals is not None:
            self._goals.freeze()
        self._inputs_frozen = True
        for managed_loop in self._owned_loops():
            managed_loop.loop.freeze_inputs()

    def track_retiring_loop(self, loop: IMainSessionLoop) -> None:
        self._retiring_loops.add(loop)

    async def _stop_rounds(self) -> None:
        loops = self._owned_loops()
        for managed in loops:
            managed.loop.interrupt()

        async def stop_one(managed: IMainSessionLoop) -> None:
            actions = [managed.stop_reply_tasks]
            queue = managed.loop.message_queue
            if queue is not None:
                actions.append(queue.stop_processing)
            await close_resources(tuple(actions))

        async def wait_retirements() -> None:
            tasks = tuple(self._retirement_tasks)
            if tasks:
                done, pending = await asyncio.wait(tasks, timeout=SYSTEM_QUIESCE_TIMEOUT_SECONDS)
                failures = []
                for task in done:
                    if task.cancelled():
                        failures.append(LifecycleFailure("Loop retirement task cancelled"))
                    else:
                        error = task.exception()
                        if error is not None:
                            failures.append(error)
                if pending:
                    failures.append(LifecycleFailure("Loop retirement tasks did not finish"))
                if failures:
                    raise BaseExceptionGroup("Loop retirement failed", failures)

        await close_resources(tuple(lambda managed=managed: stop_one(managed) for managed in loops)
                              + (wait_retirements,))

    async def stop_rounds(self) -> None:
        self.freeze_inputs()
        if self._stop_task is None:
            self._stop_task = asyncio.create_task(self._stop_rounds(), name="main-session-stop")
            self._stop_task.add_done_callback(partial(
                self._observe_stop, on_failure=self.runtime.record_failure,
            ))
        await asyncio.shield(self._stop_task)

    def _observe_stop(
        self, task: asyncio.Task[None], *, on_failure: Callable[[BaseException], None],
    ) -> None:
        if task.cancelled():
            on_failure(LifecycleFailure("Session shutdown coordination cancelled"))
        else:
            error = task.exception()
            if error is not None:
                on_failure(error)

    def accept_shutdown_feedback(
        self,
        parent_session_id: str,
        items: list[SubAgentFeedbackDelivery]
        ) -> None:
        if not self._inputs_frozen or asyncio.get_running_loop() is not self.runtime.loop:
            raise LifecycleFailure("Shutdown feedback requires the frozen owning loop")
        managed = self._loops.get(parent_session_id)
        if managed is None or self.is_session_deleting(parent_session_id) or not self.exists(parent_session_id):
            return
        queue = managed.loop.message_queue
        if queue is None:
            raise LifecycleFailure("Shutdown feedback requires a main input queue")
        for item in items:
            if item.delivered:
                continue
            queue.accept_shutdown_transfer(item.sequence, QueuedMessage(
                content=item.text, character_name=SYSTEM_CHARACTER_NAME, source="subagent",
            ))
            item.delivered = True

    async def flush_inputs(self) -> ShutdownInputReport:
        # 串行刷新，禁止gather并发保存共享History的两个Loop。
        await self.stop_rounds()
        report = ShutdownInputReport()
        loops = [managed for managed in self._owned_loops() if managed not in self._discarded_loops]
        pending = []
        for managed in loops:
            queue = managed.loop.message_queue
            if queue is not None:
                pending.extend((item, managed) for item in queue.reserve_shutdown())
        try:
            for item, managed in sorted(pending, key=lambda pair: pair[0].sequence):
                await managed.loop.flush_shutdown_inputs([item])
        finally:
            for item, managed in pending:
                queue = managed.loop.message_queue
                if queue is not None:
                    queue.release_shutdown([item])
        for managed in loops:
            queue = managed.loop.message_queue
            if queue is not None:
                current = queue.shutdown_report()
                report.accepted += current.accepted
                report.appended += current.appended
                report.persisted += current.persisted
                report.ephemeral += current.ephemeral
        return report

    def replace_loops_using_profile(
        self,
        source_profile: LLMProfile,
        replacement_profile: LLMProfile | None
        ) -> tuple[list[str], list[str]]:
        """Replace all committed selections; running requests keep their snapshots."""
        switched: list[str] = []
        busy: list[str] = []
        with self._app.get_system(ILLMProfileStore).locked():
            for session_id, managed_loop in self._loops.items():
                loop = managed_loop.loop
                if loop.active_llm_profile is not source_profile:
                    continue
                processing = loop.is_processing()
                managed_loop.set_profile(replacement_profile)
                if processing:
                    busy.append(session_id)
                else:
                    switched.append(session_id)
        return switched, busy

    # -- ParentAgentLoop 管理 --

    def _is_indexed_main_session(self, session_id: str) -> bool:
        return self.get(session_id) is not None

    def _load_main_session_for_cron(self, session_id: str) -> BaseAgentLoop | None:
        try:
            return self.ensure_session_loop(session_id, writable=True).loop
        except SessionAccessError:
            return None

    def ensure_session_loop(
        self, session_id: str, *, writable: bool = False,
    ) -> IMainSessionLoop:
        """Restore an indexed main session synchronously on its owning runtime loop."""
        runtime = self.runtime
        try:
            owner_loop = asyncio.get_running_loop()
        except RuntimeError as error:
            raise LifecycleFailure("Session restoration requires the runtime loop") from error
        if owner_loop is not runtime.loop:
            raise LifecycleFailure("Session restoration cannot run on a foreign loop")
        runtime.require_running()
        if self._inputs_frozen:
            raise ApplicationStoppingError("SessionManager no longer accepts Loop restoration")
        info = self.get(session_id)
        if info is None or self.is_session_deleting(session_id):
            raise SessionAccessError(
                GatewayErrorCode.SESSION_NOT_FOUND, session_id, "Session not found",
            )
        read_only = info.status == SessionStatus.archived
        if writable and read_only:
            raise SessionAccessError(
                GatewayErrorCode.SESSION_ARCHIVED, session_id, "Archived session cannot be changed",
            )
        existing = self._loops.get(session_id)
        if existing is not None:
            if existing.loop.session_id != session_id:
                raise SessionAccessError(
                    GatewayErrorCode.SESSION_ROTATING, session_id,
                    "Session is rotating; refresh the current session",
                )
            return existing

        candidate = self._restore_session_loop(session_id, read_only=read_only)
        cron = self.get_system(ICronRouter)
        try:
            if not read_only:
                from entry.multi_agent_loop import MultiAgentLoop

                if isinstance(candidate, MultiAgentLoop):
                    self._chat_sm.update_loop_type(
                        session_id, Loop.multi, list(candidate.get_agents()), strict=True,
                    )
            self._loops[session_id] = candidate
            if not read_only:
                cron.register(session_id, candidate.loop)
                self.goals.bind_loop(session_id, candidate)
        except BaseException as primary:
            failures = [primary]
            for cleanup in (
                lambda: self.goals.unbind_loop(session_id, expected_loop=candidate),
                lambda: cron.unregister(session_id),
            ):
                try:
                    cleanup()
                except BaseException as cleanup_error:
                    failures.append(cleanup_error)
            if self._loops.get(session_id) is candidate:
                self._loops.pop(session_id)
            self.track_retiring_loop(candidate)
            try:
                candidate.loop.stop_message_queue()
            except BaseException as cleanup_error:
                failures.append(cleanup_error)
            if len(failures) > 1:
                failure = BaseExceptionGroup("Session Loop registration and cleanup failed", failures)
                runtime.record_failure(failure)
                raise failure from None
            runtime.record_failure(primary)
            raise
        return candidate

    def _restore_session_loop(
        self, session_id: str, *, read_only: bool,
    ) -> IMainSessionLoop:
        """Construct an unpublished candidate using canonical services and storage."""
        info = self._chat_sm.get(session_id)
        if info is None:
            raise LifecycleFailure("Session disappeared before Loop construction")
        frontend_sink = self.get_system(IFrontendSink)
        history_store_dir = self.runtime.context.workspace / SESSIONS_DIR_NAME
        if info.loop_type == Loop.multi:
            loop = self._create_multi_loop(session_id, frontend_sink, history_store_dir)
        elif info.loop_type == Loop.colloquy:
            loop = self._create_colloquy_loop(session_id, frontend_sink, history_store_dir)
        else:
            from entry.parent_agent_loop import ParentAgentLoop

            loop = ParentAgentLoop(
                app=self._app,
                session_id=session_id,
                frontend_sink=frontend_sink,
                history_store_dir=history_store_dir,
            )
        loop.set_session_manager(self)
        if read_only:
            loop.loop.freeze_inputs()
        return loop

    def _create_multi_loop(
        self,
        session_id: str,
        frontend_sink: IFrontendSink,
        history_store_dir: Path | None = None
        ) -> IMainSessionLoop:
        """根据索引中的 LoopMeta 重建 MultiAgentLoop。"""
        from entry.multi_agent_loop import MultiAgentLoop
        from subagent.profile import CharacterProfileResolver
        from system.paths import get_templates_dir
        from system.session_store import SessionStore
        from buildin_tools.multiagenttools.profile_builder import build_agent_profiles

        info = self._chat_sm.get(session_id)
        agents_names: list[str] = (info.agents or []) if info else []

        sandbox = self._app.get_system(ISandbox)
        profile_store = self._app.get_system(ILLMProfileStore)
        resolver = CharacterProfileResolver(sandbox, profile_store)
        profiles: dict[str, Any] = {}
        for character_profile in resolver.discover():
            if character_profile.error is not None or character_profile.name in profiles:
                logger.warning(
                    "Skipping unavailable or duplicate character profile '%s' during session restore: %s",
                    character_profile.name,
                    character_profile.error or "duplicate name",
                )
                continue
            profiles[character_profile.name] = character_profile

        # 从会话级/全局名称指针恢复主 Agent 的根 Profile 实例。
        from system.session_profile_selection import resolve_saved_session_profile

        main_profile = None
        if history_store_dir is not None:
            main_profile = resolve_saved_session_profile(
                SessionStore(history_store_dir), session_id, profile_store,
            )

        from system.soul import read_main_agent_identity
        from entity.error import MainAgentIdentityConflictError

        source_identity = read_main_agent_identity(
            self.runtime.context.agentspace, main_profile, owner_id=session_id, revision=0,
        )
        main_agent_name = source_identity.character_name
        if main_agent_name in agents_names and main_agent_name in profiles:
            raise MainAgentIdentityConflictError("The restored main participant also has an independent role profile")
        if main_agent_name not in agents_names:
            agents_names = [main_agent_name, *agents_names]

        # 加载多 Agent 系统提示词模板
        template_path = get_templates_dir() / "multiagent" / "multi_agent_system_prompt.txt"
        with self.get_system(IFileSystem).open_text(template_path, "r", encoding="utf-8") as f:
            system_prompt_template = f.read()

        agent_profiles = build_agent_profiles(
            agents=agents_names,
            main_agent_name=main_agent_name,
            system_prompt_template=system_prompt_template,
            profiles=profiles,
            profile_store=profile_store,
            session_id=session_id,
            skip_missing_subagent=True,
        )

        if not agent_profiles:
            logger.error(
                "No valid agent profiles found for multi session=%s; falling back to ParentAgentLoop",
                session_id,
            )
            from entry.parent_agent_loop import ParentAgentLoop
            loop = ParentAgentLoop(
                app=self._app,
                session_id=session_id,
                frontend_sink=frontend_sink,
                history_store_dir=history_store_dir,
            )
            return loop

        # 读取 history.es
        ss = SessionStore(history_store_dir) if history_store_dir else None
        history = None
        if ss is not None:
            history = ss.read_history(session_id)

        from entity.history_type import History
        if history is None:
            history = History()

        multi_loop: MultiAgentLoop = MultiAgentLoop(
            app=self._app,
            session_id=session_id,
            history=history,
            agents=agent_profiles,
            sink=frontend_sink,
            main_agent_name=main_agent_name,
            main_profile=main_profile,
            history_store_dir=history_store_dir,
            main_identity=source_identity,
        )
        return multi_loop

    def _create_colloquy_loop(
        self,
        session_id: str,
        frontend_sink: IFrontendSink,
        history_store_dir: Path | None = None
        ) -> IMainSessionLoop:
        """创建 ColloquyLoop 实例。"""
        from entry.colloquy_loop import ColloquyLoop

        loop = ColloquyLoop(
            app=self._app,
            session_id=session_id,
            frontend_sink=frontend_sink,
            history_store_dir=history_store_dir,
        )
        return loop

    def get_loop(self, session_id: str) -> IMainSessionLoop | None:
        """返回指定 session 的 IMainSessionLoop。"""
        return self._loops.get(session_id)

    def update_multi_agent_participants(
        self, session_id: str, *, expected_loop: IMainSessionLoop, agents: list[str],
    ) -> None:
        if self.get_loop(session_id) is not expected_loop:
            raise LifecycleFailure("Session Loop changed before participant commit")
        self._chat_sm.update_loop_type(session_id, Loop.multi, agents, strict=True)

    def terminate_session(self, session_id: str) -> None:
        """终止 session：中断 loop 并清理。"""
        loop = self._loops.pop(session_id, None)
        self._client_infos.pop(session_id, None)
        if loop is not None:
            self.track_retiring_loop(loop)
            self._discarded_loops.add(loop)
            loop.loop.interrupt()
            loop.loop.stop_message_queue()
            self._app.get_system(ICronRouter).unregister(session_id)
            logger.info("Session terminated: %s", session_id)

    async def delete_session_runtime(self, session_id: str) -> None:
        """回收永久删除会话的运行时 Loop、队列、客户端信息与 Cron 注册。"""
        loop = self._loops.pop(session_id, None)
        self._client_infos.pop(session_id, None)
        try:
            if loop is not None:
                self.track_retiring_loop(loop)
                self._discarded_loops.add(loop)
                queue = loop.loop.message_queue
                if queue is not None:
                    await queue.stop_processing()
                try:
                    result = await loop.request_interrupt(reason="delete")
                    logger.info(
                        "Session delete interrupt result | session=%s status=%s",
                        session_id,
                        result.status,
                    )
                except Exception:
                    logger.warning(
                        "Session delete interrupt failed | session=%s",
                        session_id,
                        exc_info=True,
                    )
        finally:
            if loop is not None:
                loop.loop.stop_message_queue()
            self._app.get_system(ICronRouter).unregister(session_id)
        logger.info("Session runtime deleted | session=%s", session_id)

    async def replace_loop(
        self,
        session_id: str,
        new_loop: IMainSessionLoop,
        *,
        continue_reply: bool = False,
        ) -> None:
        """将 session 的当前 loop 替换为 new_loop。

        旧loop停止接收新输入并完整收尾；新loop继承session_id
        并重新注册到 CronRouter（如有需要）。同时更新索引中的 LoopMeta。

        若 session_id 不在当前映射中，则直接注册新 loop。
        colloquy session 不允许替换 loop 类型。
        """
        # colloquy session 保护：不允许替换 loop
        info = self._chat_sm.get(session_id)
        if info and info.loop_type == Loop.colloquy:
            if continue_reply:
                raise LifecycleFailure("Colloquy sessions cannot replace their Loop")
            logger.warning("Loop replace rejected for colloquy session | id=%s", session_id)
            return

        self.runtime.require_running()
        if self._inputs_frozen:
            raise ApplicationStoppingError("Loop replacement has been closed")
        old_loop = self._loops.get(session_id)
        if continue_reply and (
            old_loop is None or info is None or info.status is SessionStatus.archived
            or self.is_session_deleting(session_id)
        ):
            raise LifecycleFailure("Continuation requires an active existing session")
        if old_loop is not None:
            old_queue = old_loop.loop.message_queue
            new_queue = new_loop.loop.message_queue
            if old_queue is None or new_queue is None:
                raise LifecycleFailure("Main loop replacement requires both input queues")
            if old_loop.loop.history is not new_loop.loop.history:
                raise LifecycleFailure("Replacement loops must share the same History")
            source_round = old_loop.active_round_task() if continue_reply else None
            if continue_reply and (
                source_round is None or source_round.done()
                or new_loop.loop.session_id != session_id
                or new_loop.get_main_session_activity() is not None
                or new_queue.has_loop_continuation()
            ):
                raise LifecycleFailure("Continuation requires a source reply and an inactive target")
            with self._app.get_system(ILLMProfileStore).locked():
                new_loop.set_profile(old_loop.loop.active_llm_profile)
                if old_loop.identity_refresh_pending:
                    new_loop.request_identity_refresh()
            new_queue.hold_for_handoff()
            new_loop.set_on_round_done(old_loop.get_on_round_done())
            state: LoopContinuationState | None = None
            if continue_reply:
                state = LoopContinuationState(
                    activity_id=new_loop.ensure_main_session_activity(
                        MainSessionActivitySource.resume,
                        character_name=new_loop.primary_agent_name,
                    ),
                )
                new_queue.set_incoming_continuation(state)
                old_queue.set_outgoing_continuation(state)
            self.track_retiring_loop(old_loop)
            async def complete_handoff() -> None:
                primary_error: BaseException | None = None
                notify_settlement = False
                try:
                    await old_loop.wait_reply_tasks()
                    await old_queue.transfer_after_round(new_queue)
                    if source_round is not None:
                        if not source_round.done():
                            await asyncio.wait((source_round,))
                        if source_round.cancelled():
                            if state is not None:
                                state.phase = "cancelled"
                        else:
                            error = source_round.exception()
                            if error is not None:
                                raise error
                    if state is not None and state.phase == "failed":
                        raise LifecycleFailure("Source reply failed before continuation handoff")
                    new_loop.loop.adopt_token_usage(
                        old_loop.get_usage_snapshot(),
                    )
                    if (self._inputs_frozen or self.runtime.state is not ApplicationState.RUNNING
                            or self.get_loop(session_id) is not new_loop):
                        notify_settlement = new_queue.abort_handoff(state, failed=False)
                    else:
                        try:
                            new_queue.release_handoff()
                        except ApplicationStoppingError:
                            notify_settlement = new_queue.abort_handoff(state, failed=False)
                except BaseException as error:
                    primary_error = error
                    notify_settlement = new_queue.abort_handoff(
                        state, failed=not isinstance(error, asyncio.CancelledError),
                    )
                    raise
                finally:
                    if state is not None:
                        old_queue.clear_outgoing_continuation(state)
                    if (notify_settlement and self.runtime.state is ApplicationState.RUNNING
                            and self.get_loop(session_id) is new_loop):
                        try:
                            await new_loop.notify_round_done()
                        except BaseException as notification_error:
                            if primary_error is not None:
                                raise BaseExceptionGroup(
                                    "Loop handoff and final notification failed",
                                    [primary_error, notification_error],
                                ) from None
                            raise

            handoff = asyncio.create_task(complete_handoff(), name=f"loop-handoff-{session_id}")
            self._retirement_tasks.add(handoff)
            handoff.add_done_callback(partial(
                self._retirement_done, on_failure=self.runtime.record_failure,
            ))
            # 标记旧队列停止但不取消 consumer task——让当前 run_pending_round
            # 自然完成工具结果、媒体和资源收尾后再退出；接续由新队列执行。
            old_loop.loop.mark_queue_stopped()
            self._app.get_system(ICronRouter).unregister(session_id)
            logger.info(
                "Loop replaced for session=%s: %s → %s",
                session_id,
                type(old_loop).__name__,
                type(new_loop).__name__,
            )
        else:
            logger.info(
                "Registering new loop for session=%s: %s",
                session_id,
                type(new_loop).__name__,
            )

        new_loop.loop.set_session_id(session_id)
        self._loops[session_id] = new_loop

        self._app.get_system(ICronRouter).register(session_id, new_loop.loop)
        self.goals.bind_loop(session_id, new_loop)

        await new_loop.publish_main_agent_identity()

        # 更新索引中的 LoopMeta
        from entry.multi_agent_loop import MultiAgentLoop
        if isinstance(new_loop, MultiAgentLoop):
            agents = list(new_loop.get_agents().keys())
            self._chat_sm.update_loop_type(session_id, Loop.multi, agents)
            # 通知前端 agents 列表已变更
            try:
                sink = self._app.get_system(IFrontendSink)
                import json as _json
                ws = sink.get_ws(session_id)
                if ws is not None:
                    await ws.send_text(_json.dumps({
                        "type": "system",
                        "session_id": session_id,
                        "content": _json.dumps({"agents": agents}),
                    }, ensure_ascii=False))
            except Exception:
                logger.warning("Failed to push agents for session=%s", session_id, exc_info=True)
        else:
            self._chat_sm.update_loop_type(session_id, Loop.parent)
            # 通知前端 agents 列表已清空（退出多 Agent 模式）
            try:
                sink = self._app.get_system(IFrontendSink)
                import json as _json
                ws = sink.get_ws(session_id)
                if ws is not None:
                    await ws.send_text(_json.dumps({
                        "type": "system",
                        "session_id": session_id,
                        "content": _json.dumps({"agents": []}),
                    }, ensure_ascii=False))
            except Exception:
                logger.warning("Failed to push agents clear for session=%s", session_id, exc_info=True)

    def _retirement_done(
        self, task: asyncio.Task[None], *, on_failure: Callable[[BaseException], None],
    ) -> None:
        self._retirement_tasks.discard(task)
        if task.cancelled():
            on_failure(LifecycleFailure("Loop handoff was cancelled"))
        else:
            error = task.exception()
            if error is not None:
                on_failure(error)

    def rotate_session(
        self,
        old_sid: str,
        new_sid: str
        ) -> None:
        """旋转 session：将 loop 从旧 ID 迁移到新 ID。"""
        for session_id in (old_sid, new_sid):
            info = self.get(session_id)
            current_loop = self.get_loop(session_id)
            if (session_id == COLLOQUY_SESSION_ID
                    or (info is not None and info.loop_type == Loop.colloquy)
                    or (current_loop is not None and current_loop.loop_type == Loop.colloquy)):
                raise SessionAccessError(
                    GatewayErrorCode.COLLOQUY_OPERATION_FORBIDDEN, session_id,
                    "Colloquy sessions cannot participate in rotation",
                )
        loop = self._loops.pop(old_sid, None)
        if loop is not None:
            self._app.get_system(ICronRouter).unregister(old_sid)
            loop.loop.set_session_id(new_sid)
            self._loops[new_sid] = loop
            self._app.get_system(ICronRouter).register(new_sid, loop.loop)
            if loop.loop.message_queue is not None:
                loop.loop.message_queue.last_known_sid = new_sid
            if self.goals.summary(old_sid).continuation_session_id == new_sid:
                self.goals.complete_continuation_handoff(old_sid, new_sid, loop)
            else:
                self.goals.bind_loop(new_sid, loop)
            ci = self._client_infos.pop(old_sid, None)
            if ci is not None:
                self._client_infos[new_sid] = ci
            logger.info("Session rotated: %s → %s", old_sid, new_sid)

    def ensure_colloquy_session(self) -> None:
        """确保 colloquy session 存在，不存在则创建。

        使用固定 ID 创建，设置 loop_type=colloquy、pinned=True、title="随意聊聊"。
        """
        from entity.constant import COLLOQUY_SESSION_ID

        if self._chat_sm.exists(COLLOQUY_SESSION_ID):
            logger.debug("Colloquy session already exists | id=%s", COLLOQUY_SESSION_ID)
            return

        # 使用固定 ID 创建 session，并经统一入口初始化手动审批模式。
        self.create(session_id=COLLOQUY_SESSION_ID)

        # 设置元数据
        info = self._chat_sm.get(COLLOQUY_SESSION_ID)
        if info is not None:
            info.loop_type = Loop.colloquy
            info.pinned = True
            info.title = "随意聊聊"
            # 持久化到磁盘索引
            if self._chat_sm._store_dir:
                with self._chat_sm._index_lock:
                    entries = self._chat_sm._read_index()
                    for e in entries:
                        if e.get("id") == COLLOQUY_SESSION_ID:
                            e["loop_type"] = Loop.colloquy.value
                            e["pinned"] = True
                            e["title"] = "随意聊聊"
                            break
                    self._chat_sm._write_index(entries)

        logger.info("Colloquy session created | id=%s", COLLOQUY_SESSION_ID)
