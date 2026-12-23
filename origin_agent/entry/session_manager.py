"""LoopSessionManager — 统一主会话 Loop 的 session 生命周期协作者。

封装 session 初始化、旋转/归档、摘要/标签生成
和 cron 任务迁移，与 gateway.SessionManager 协作。

注意：为避免与 ``gateway.session_manager.SessionManager`` 混淆，
类名使用 ``LoopSessionManager``，在 ``AgentLoop`` 中以
``self._lifecycle`` 持有。
"""

from __future__ import annotations

from interface.agentspace_service import IAgentspaceService
from interface.approval_system import IApprovalSystem
from interface.cron_router import ICronRouter
from interface.frontend_sink import IFrontendSink
from interface.history_persistence import IHistoryPersistenceSystem
from interface.session_metadata_service import ISessionMetadataService
from interface.shell_manager import IShellManager
from interface.runtime_system import IRuntimeSystem

import json
import logging
from pathlib import Path
from typing import Callable, TYPE_CHECKING

from entity.history_type import ExtensionMode, History, UserMessage
from entity.puretype import (
    Role,
    SessionRuntimeResourceTransferResult,
    SessionTerminationResult,
    TokenUsageRecord,
    SessionStatus,
)
from entity.constant import ALL_AGENTS_CHARACTER_REF_NAME, GatewayErrorCode
from entity.error import LifecycleFailure, SessionAccessError, SessionMetadataError
from system.lifecycle import requires_lifecycle_propagation
from system.persistence_io import contains_persistence_os_error, retry_persistence_read
from system.templates import read_template
from system.session_store import SessionStore
from util.message_content import text_content_blocks

if TYPE_CHECKING:
    from entry.agent_loop import AgentLoop
    from interface.session_manager import ISessionManager
    from entry.base_agent_loop import IMainSessionLoop

logger = logging.getLogger(__name__)


def assert_termination_target(
    loop: IMainSessionLoop, session_id: str, *, expected_guard: tuple[str, int] | None = None,
) -> None:
    """复核终结捕获对象、输入队列和跨等待的History／活动代际。"""
    loop.loop.app.get_system(IRuntimeSystem).require_running()
    manager = loop.loop.session_manager
    if manager is None:
        raise LifecycleFailure("Session termination requires a session manager")
    info = manager.get(session_id)
    if info is None or manager.is_session_deleting(session_id):
        raise SessionAccessError(GatewayErrorCode.SESSION_NOT_FOUND, session_id, "Session not found")
    if loop.loop.session_id != session_id or manager.get_loop(session_id) is not loop:
        raise SessionAccessError(GatewayErrorCode.SESSION_ROTATING, session_id, "Session Loop changed during termination")
    if info.status is SessionStatus.archived:
        raise SessionAccessError(GatewayErrorCode.SESSION_ARCHIVED, session_id, "Session was archived during termination")
    queue = loop.loop.message_queue
    if queue is None:
        raise LifecycleFailure("Main-session termination requires a message queue")
    changed = expected_guard is not None and loop.loop.get_session_export_guard() != expected_guard
    if changed or loop.has_active_round() or not queue.is_idle_for_background_input():
        raise SessionAccessError(
            GatewayErrorCode.SESSION_BUSY, session_id,
            "Session changed or has pending work during termination preparation; it has not been archived. "
            "A summary may already have been saved. Regenerate it explicitly before retrying if a current summary is required.",
        )


class LoopSessionManager:
    """管理单个主会话 ``AgentLoop`` 实例的 session 生命周期。

    Loop 本身是统一执行单元；本类只负责 session 旋转/归档/摘要/标签等
    高层级生命周期逻辑，旋转提交流程共用模块级
    ``terminate_and_rotate_session``。

    session 持久化的入口（立即刷盘、候选保存与注销）位于 ``AgentLoop`` 与
    持久化计时器系统，本类通过公开接口协作，不直接访问 Loop 的受保护字段。
    """

    def __init__(
        self,
        loop: AgentLoop,
        history_store_dir: Path | None = None
        ) -> None:
        self._loop = loop
        self._history_store_dir: Path | None = history_store_dir

        # session 旋转通知（由 gateway 层读取并转发前端）
        self._session_rotated_notify: dict[str, str] = {}

    # ------------------------------------------------------------------
    # 初始化
    # ------------------------------------------------------------------

    def initialize(self) -> None:
        """从磁盘加载已有历史并设置到 loop history"""
        store = self._loop.session_store
        if store is not None:
            try:
                disk_history = retry_persistence_read(
                    lambda: store.read_history(self._loop.session_id),
                    description=f"history read for session {self._loop.session_id}",
                )
                if disk_history:
                    self._loop.load_history(disk_history)
            except Exception as exc:
                logger.warning(
                    "Session %s history incompatible or corrupt: %s",
                    self._loop.session_id, exc,
                )
                if contains_persistence_os_error(exc):
                    raise
                from entity.error import IncompatibleHistoryError
                raise IncompatibleHistoryError(self._loop.session_id) from exc

    # ------------------------------------------------------------------
    # Session 旋转
    # ------------------------------------------------------------------

    def _transfer_session_runtime_resources(
        self,
        old_sid: str,
        new_sid: str
        ) -> SessionRuntimeResourceTransferResult:
        """将旧会话的运行态资源迁移到继承会话。

        用量不在这里改，也不在这里记录旋转通知。用量封存和页面路由都在
        延续会话可查询之后单独完成。
        """
        tool_resources_error: str | None = None
        if self._loop.session_store is not None:
            try:
                resources = self._loop.session_store.read_tool_resources(old_sid)
                self._loop.session_store.write_tool_resources(new_sid, resources)
            except Exception as exc:
                tool_resources_error = str(exc)
                logger.exception(
                    "Failed to transfer tool resources from %s to %s: %s",
                    old_sid, new_sid, exc,
                )
        # 加载工具集状态随会话记录迁移，由 session_manager.copy_loaded_toolsets 处理。
        return SessionRuntimeResourceTransferResult(
            old_sid=old_sid,
            new_sid=new_sid,
            tool_resources_error=tool_resources_error,
        )

    def pop_session_rotated(self) -> str | None:
        """取出并移除旋转通知（old_sid → new_sid）。"""
        if not self._session_rotated_notify:
            return None
        old_sid = next(iter(self._session_rotated_notify))
        return self._session_rotated_notify.pop(old_sid)

    # ------------------------------------------------------------------
    # Session 归档 / 终结
    # ------------------------------------------------------------------

    async def terminate_session(self) -> SessionTerminationResult:
        manager = self._loop.session_manager
        if manager is None:
            return await self._terminate_session_impl()
        with manager.goals.termination_scope(self._loop.session_id):
            await self._loop.interrupt_for_termination()
            return await self._terminate_session_impl()

    async def _terminate_session_impl(self) -> SessionTerminationResult:
        """终结当前会话；元数据失败只作为警告，不阻止归档。"""
        session_id = self._loop.session_id
        sm = self._loop.session_manager
        if sm is None:
            return SessionTerminationResult(
                terminated=False,
                session_id=session_id,
                error="session manager not available",
            )

        assert_termination_target(self._loop, session_id)
        await self._loop.flush_history_now()
        assert_termination_target(self._loop, session_id)
        guard = self._loop.get_session_export_guard()
        warnings: list[str] = []
        metadata_service = self._loop.app.get_system(ISessionMetadataService)
        try:
            await metadata_service.ensure_summary(session_id)
        except SessionMetadataError as exc:
            logger.warning(
                "Session summary unavailable during termination | session=%s error=%s",
                session_id,
                exc,
            )
            warnings.append(f"摘要生成失败：{exc}")
        assert_termination_target(self._loop, session_id, expected_guard=guard)

        tags: list[str] | None = None
        try:
            tags = await metadata_service.generate_tags(
                session_id,
                sm.get_all_tags(),
            )
        except SessionMetadataError as exc:
            logger.warning(
                "Session tags unavailable during termination | session=%s error=%s",
                session_id,
                exc,
            )
            warnings.append(f"标签生成失败：{exc}")
        assert_termination_target(self._loop, session_id, expected_guard=guard)
        if tags is not None:
            sm.set_session_tags(session_id, tags)

        assert_termination_target(self._loop, session_id, expected_guard=guard)
        sm.archive(session_id)
        try:
            await sm.scripts.stop_session(session_id)
        except Exception as exc:
            if requires_lifecycle_propagation(exc):
                raise
            logger.exception(
                "Failed to stop Shell sessions during termination | session=%s",
                session_id,
            )
            warnings.append(f"Shell会话停止失败：{exc}")

        logger.info(
            "Session terminated | session=%s metadata_warnings=%d",
            session_id,
            len(warnings),
        )
        return SessionTerminationResult(
            terminated=True,
            session_id=session_id,
            metadata_warnings=warnings,
        )

    async def rotate_session_for_continuation(
        self,
        session_id: str,
        move_last_user_message: bool = False
        ) -> str:
        """Transfer pending script notifications only after the successor loop is ready."""
        try:
            return await self._rotate_with_scripts(session_id, move_last_user_message)
        except BaseException:
            manager = self._loop.session_manager
            if manager is not None:
                manager.scripts.fail_transfer(session_id)
            raise

    async def _rotate_with_scripts(self, session_id: str, move_last_user_message: bool) -> str:
        """确保摘要后旋转会话；失败时完整恢复临时分离的用户消息。"""
        sm = self._loop.session_manager
        if sm is None:
            raise RuntimeError("session manager not available")
        info = sm.get(session_id)
        if self._loop.fixed_builtin or (info is not None and info.fixed_builtin):
            raise SessionAccessError(
                GatewayErrorCode.COLLOQUY_OPERATION_FORBIDDEN, session_id,
                "Fixed built-in sessions cannot rotate",
            )

        moved_message: UserMessage | None = None
        try:
            if move_last_user_message and self._loop.history.count > 0:
                history = self._loop.history
                last_message = history.get_message(history.count - 1)
                if isinstance(last_message, UserMessage):
                    removed = history.remove_last_message()
                    if removed is not last_message:
                        raise LifecycleFailure("History changed while moving the last user message")
                    moved_message = last_message
                    self._loop.mark_history_dirty()
            await self._loop.flush_history_now()
            new_sid = await terminate_and_rotate_session(
                session_id=session_id,
                session_store=self._loop.session_store,
                session_manager=sm,
                metadata_service=self._loop.app.get_system(ISessionMetadataService),
                summary_context_extender=self._loop.extend_summary_message_context,
            )
        except BaseException as failure:
            if moved_message is not None:
                present = any(
                    message is moved_message
                    for message in self._loop.history.iter_messages()
                )
                if not present:
                    self._loop.history.add_message(moved_message)
                    self._loop.mark_history_dirty()
                    try:
                        await self._loop.flush_history_now()
                    except BaseException as rollback_error:
                        raise BaseExceptionGroup(
                            "Rotation rollback persistence failed", [failure, rollback_error],
                        ) from failure
            raise

        self._loop.append_system_status(
            context_limit_rotation_finished_status(new_sid),
            session_id=session_id,
        )
        await self._loop.flush_history_now()
        # 先封存来源用量，再换入延续会话的 History。新 History 以目标会话 ID 登记，
        # 避免把延续内容写回来源会话。
        self._loop.handoff_token_usage(session_id, new_sid)
        new_history = (
            self._loop.session_store.read_history(new_sid)
            if self._loop.session_store is not None
            else None
        ) or History()
        if moved_message is not None:
            # 新会话重新加载命中的功能指导，不沿用来源会话的扩展。
            new_history.add_message(moved_message.model_copy(update={
                "mod_keywords_processed": False,
                "context_extensions": [
                    extension for extension in moved_message.context_extensions
                    if extension.mode is not ExtensionMode.Mod
                ],
            }))
        self._loop.load_history(new_history, session_id=new_sid)
        if moved_message is not None:
            self._loop.mark_history_dirty()
            await self._loop.flush_history_now()
        # 通知前端之前，Loop 必须已经挂到延续会话，历史接口才能读到它。
        sm.rotate_session(session_id, new_sid)
        await announce_context_limit_rotation(
            session_id,
            new_sid,
            history_count=self._loop.history.count,
            usage=self._loop.get_usage_snapshot(),
            processing=self._loop.is_processing(),
            agents=list(self._loop.get_agents().keys()),
        )

        transfer_result = self._transfer_session_runtime_resources(
            session_id,
            new_sid,
        )
        if transfer_result.tool_resources_error:
            logger.warning(
                "Session runtime resource transfer had issues | old=%s new=%s result=%s",
                session_id,
                new_sid,
                transfer_result,
            )

        try:
            tags = await self._loop.app.get_system(ISessionMetadataService).generate_tags(
                session_id,
                sm.get_all_tags(),
            )
            sm.set_session_tags(session_id, tags)
        except Exception:
            logger.warning(
                "Failed to generate tags after successful rotation | session=%s",
                session_id,
                exc_info=True,
            )

        logger.info(
            "Session context exceeded limit and continued | old=%s new=%s",
            session_id,
            new_sid,
        )
        return new_sid


# ---------------------------------------------------------------------------
# 公共旋转函数
# ---------------------------------------------------------------------------


def context_limit_rotation_finished_status(new_sid: str) -> str:
    """原会话归档说明。只追加到原会话 History，不改用量。"""
    from entity.constant import CONTEXT_LIMIT_ROTATION_FINISHED_STATUS

    return f"{CONTEXT_LIMIT_ROTATION_FINISHED_STATUS} 延续会话：{new_sid}"


async def _notify_context_limit_rotation_started(loop: IMainSessionLoop) -> None:
    """旋转开始时立刻通知当前页面。这条状态不写入 History。"""
    from entity.constant import CONTEXT_LIMIT_ROTATION_STARTED_STATUS
    from entity.puretype import SystemMessageOutput

    await loop.loop.publish_output(SystemMessageOutput(
        session_id=loop.loop.session_id,
        content=CONTEXT_LIMIT_ROTATION_STARTED_STATUS,
        is_system_status=True,
    ))


async def announce_context_limit_rotation(
    old_sid: str,
    new_sid: str,
    *,
    history_count: int,
    usage: TokenUsageRecord,
    processing: bool,
    agents: list[str] | None = None,
) -> None:
    """延续会话可查询后，把当前连接改挂过去并让页面路由。

    连接改挂和路由通知失败不回滚已经提交的延续会话。
    """
    from entity.puretype.ws import Message, MessageType
    from system.application import Application

    sink = Application.current().get_system(IFrontendSink)
    if not sink.rebind_ws(old_sid, new_sid):
        logger.warning(
            "Context-limit rotation has no frontend connection to move | old=%s new=%s",
            old_sid,
            new_sid,
        )
        return
    ws = sink.get_ws(new_sid)
    if ws is None:
        return
    messages = (
        Message(
            type=MessageType.SYSTEM,
            session_id=new_sid,
            content=json.dumps({
                "action": "session_rotated",
                "new_sid": new_sid,
                "old_sid": old_sid,
            }),
        ),
        Message(
            type=MessageType.HISTORY_SYNC,
            session_id=new_sid,
            history_count=history_count,
            processing=processing,
            usage=usage,
            agents=agents,
        ),
    )
    try:
        for message in messages:
            await ws.send_text(message.model_dump_json(exclude_none=True))
    except Exception:
        logger.warning(
            "Failed to announce context-limit rotation | old=%s new=%s",
            old_sid,
            new_sid,
            exc_info=True,
        )


async def terminate_and_rotate_session(
    *,
    session_id: str,
    session_store: SessionStore | None,
    session_manager: ISessionManager,
    metadata_service: ISessionMetadataService,
    summary_context_extender: Callable[[UserMessage, str], UserMessage],
    ) -> str:
    """确保摘要并完整初始化延续会话后，才归档旧会话。"""
    from entity.constant import INHERIT_LAST_ROUNDS, USER_CHARACTER_NAME
    from entry.agent_support.history_summary import extract_last_rounds, messages_to_text
    from entity.error import MetadataGenerationError

    info = session_manager.get(session_id)
    current_loop = session_manager.get_loop(session_id)
    if (
        (info is not None and info.fixed_builtin)
        or (current_loop is not None and current_loop.loop.fixed_builtin)
    ):
        raise SessionAccessError(
            GatewayErrorCode.COLLOQUY_OPERATION_FORBIDDEN, session_id,
            "Fixed built-in sessions cannot rotate",
        )
    if session_store is None:
        raise MetadataGenerationError("session store not available")

    old_sid = session_id
    loaded_loop = session_manager.get_loop(old_sid)
    if loaded_loop is not None:
        await loaded_loop.loop.flush_history_now()
        await _notify_context_limit_rotation_started(loaded_loop)
    summary = await metadata_service.ensure_summary(old_sid)
    context = (
        read_template("session_inherit.txt")
        .replace("{{old_sid}}", old_sid)
        .replace("{{summary}}", summary)
    )

    try:
        old_history = session_store.read_history(old_sid)
        if old_history is not None and old_history.count > 0:
            tail_messages = extract_last_rounds(
                old_history,
                rounds=INHERIT_LAST_ROUNDS,
                include_tool_messages=False,
            )
            if tail_messages:
                context += (
                    "\n\n## Recent conversation rounds\n"
                    + messages_to_text(tail_messages)
                )
    except Exception:
        logger.exception(
            "Failed to extract tail rounds for session old=%s", old_sid
        )

    from system.application import Application
    from entity.error import (
        SessionVariableError, SessionVariableConflictError, SessionVariableCleanupFailure,
        SessionArchiveEffectsError,
    )

    variable_service = Application.current().get_system(IAgentspaceService).session_variables
    approval_mode_store = Application.current().get_system(IApprovalSystem).mode_store
    if not session_manager.exists(old_sid) or session_manager.is_session_deleting(old_sid):
        raise MetadataGenerationError("Source session no longer exists")
    try:
        inheritance = variable_service.capture_inheritance([old_sid])
    except SessionVariableError as exc:
        raise MetadataGenerationError(
            f"Variable inheritance rejected ({exc.code}) at {exc.logical_path or variable_service.source_path(old_sid)}: "
            f"{exc}. Repair or move the affected files, finish pending writes, and retry."
        ) from exc

    from entity.puretype import GoalContinuationTransfer
    from entity.constant.session_goals import GOAL_DELETION_REASON
    new_sid: str | None = None
    transfer: GoalContinuationTransfer | None = None
    goals = session_manager.goals
    track_goal_state = goals.summary(old_sid).revision > 0
    try:
        new_sid = session_manager.create_with_context(
            context,
            parent_sid=old_sid,
            role=Role.USER,
            strict=track_goal_state,
        )
        if track_goal_state:
            approval_mode_store.set_mode_strict(new_sid, approval_mode_store.get_mode(old_sid))
        else:
            approval_mode_store.inherit_session(old_sid, new_sid)
        with variable_service.install_inheritance(inheritance, new_sid):
            session_store.copy_active_profile_name(old_sid, new_sid)
            session_manager.copy_loaded_toolsets(old_sid, new_sid)
            summary_history = History()
            summary_message = UserMessage(
                character_name=USER_CHARACTER_NAME,
                content=text_content_blocks(context),
                visible_characters=[ALL_AGENTS_CHARACTER_REF_NAME],
            )
            summary_history.add_message(summary_context_extender(summary_message, new_sid))
            history_persistence = Application.current().get_system(IHistoryPersistenceSystem)
            await history_persistence.persist_explicit(
                lambda: session_store.write_history(new_sid, summary_history),
            )
            for sid in (old_sid, new_sid):
                if not session_manager.exists(sid) or session_manager.is_session_deleting(sid):
                    raise SessionVariableConflictError("Session changed during initialization",
                                                       logical_path=variable_service.source_path(sid))
        if track_goal_state:
            transfer = goals.prepare_continuation(old_sid, new_sid)
            goals.commit_continuation(transfer)
            try:
                session_manager.archive(old_sid, strict=True, successor_session_id=new_sid)
            except SessionArchiveEffectsError:
                # 索引已提交，先发布交接所有者，外层才能关闭目标而不回滚。
                transfer.index_committed = True
                goals.publish_committed_continuation(transfer)
                raise
            transfer.index_committed = True
            goals.publish_committed_continuation(transfer)
    except BaseException as failure:
        if transfer is not None:
            if transfer.index_committed:
                try:
                    goals.fail_continuation_handoff(old_sid, transfer.target_id, reason="Continuation failed after index commit.")
                except BaseException as closure:
                    raise BaseExceptionGroup("Continuation and goal closure failed", [failure, closure]) from None
                raise
            try:
                goals.rollback_continuation(transfer)
            except BaseException as rollback:
                raise BaseExceptionGroup("Continuation and rollback failed", [failure, rollback]) from None
        if new_sid is not None:
            try:
                session_manager.remove(new_sid, strict=track_goal_state)
            except BaseException as cleanup:
                cleanup_failure = SessionVariableCleanupFailure("Failed to remove incomplete continuation session")
                cleanup_failure.__cause__ = cleanup
                raise BaseExceptionGroup("Continuation initialization and cleanup failed",
                                         [failure, cleanup_failure]) from None
        if isinstance(failure, SessionVariableError):
            raise MetadataGenerationError(
                f"Variable inheritance rejected ({failure.code}) at {failure.logical_path}: {failure}. "
                "Repair the affected files and retry; the source session was not archived."
            ) from failure
        # 取消、必要写盘/清理失败及意外错误保持原异常，不伪装为业务拒绝。
        raise

    if new_sid is None:
        raise RuntimeError("Continuation did not produce a target session")
    if transfer is None:
        session_manager.archive(old_sid, successor_session_id=new_sid)
    try:
        if transfer is not None:
            goals.finish_continuation_record(transfer)
        Application.current().get_system(ICronRouter).migrate_session_cron_jobs(old_sid, new_sid)
        Application.current().get_system(IShellManager).migrate_session(old_sid, new_sid)
    except BaseException as failure:
        if transfer is not None:
            try:
                goals.fail_continuation_handoff(old_sid, new_sid, reason="Continuation resource handoff failed.")
            except BaseException as closure:
                raise BaseExceptionGroup("Continuation handoff and goal closure failed", [failure, closure]) from None
        raise
    return new_sid
