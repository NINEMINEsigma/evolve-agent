"""LoopSessionManager — 主 Agent 的 session 生命周期管理。

封装 session 初始化、token 超限检查、旋转/归档、摘要/标签生成
和 cron 任务迁移，与 gateway.SessionManager 协作。

注意：为避免与 ``gateway.session_manager.SessionManager`` 混淆，
类名使用 ``LoopSessionManager``，在 ``ParentAgentLoop`` 中以
``self._lifecycle`` 持有。
"""

from __future__ import annotations

from interface.agentspace_service import IAgentspaceService
from interface.approval_system import IApprovalSystem
from interface.cron_router import ICronRouter
from interface.frontend_sink import IFrontendSink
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
    LLMProfile,
    SessionRuntimeResourceTransferResult,
    SessionTerminationResult,
    TokenUsageRecord,
    SessionStatus,
    Loop,
)
from entity.constant import COLLOQUY_SESSION_ID, GatewayErrorCode
from entity.error import LifecycleFailure, SessionAccessError, SessionMetadataError
from system.lifecycle import requires_lifecycle_propagation
from system.templates import read_template
from system.session_store import SessionStore
from util.message_content import text_content_blocks

if TYPE_CHECKING:
    from entry.parent_agent_loop import ParentAgentLoop
    from interface.session_manager import ISessionManager
    from entity.puretype import LoopMeta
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
    """管理单个 ParentAgentLoop 实例的 session 生命周期。

    当前实例只由 ParentAgentLoop 持有；MultiAgentLoop 不持有本类，但复用模块级
    ``terminate_and_rotate_session`` 完成相同的摘要保障与旋转提交顺序。

    session 持久化的通用方法（save_history 等）
    已下沉到 BaseAgentLoop，本类只负责 session 旋转/归档/摘要/标签等
    高层级生命周期逻辑。
    """

    def __init__(
        self,
        loop: ParentAgentLoop,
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
        if self._loop.session_store is not None:
            try:
                disk_history = self._loop.session_store.read_history(self._loop.session_id)
                if disk_history:
                    self._loop.load_history(disk_history)
            except Exception as exc:
                logger.warning(
                    "Session %s history incompatible or corrupt: %s",
                    self._loop.session_id, exc,
                )
                from entity.error import IncompatibleHistoryError
                raise IncompatibleHistoryError(self._loop.session_id) from exc

    # ------------------------------------------------------------------
    # 上下文超限
    # ------------------------------------------------------------------

    def is_context_over_limit(self, profile: LLMProfile | None, safety_margin: int = 5000) -> bool:
        """判断当前 token 数加上 safety_margin 是否超过配置上限。

        优先使用活跃 LLM profile 的 token 限制（网页端切换时），
        未切换时回退到 RuntimeContext 启动配置。
        """
        current_tokens: int = self._loop.get_context_tokens(self._loop.primary_agent_name)
        if current_tokens == 0:
            return False
        limits = profile if profile is not None else LLMProfile()
        max_context = limits.max_context_tokens or LLMProfile().max_context_tokens
        max_output = min((limits.max_output_tokens or LLMProfile().max_output_tokens)*0.1, 200000)
        return (
            current_tokens + max_output + safety_margin
        ) > max_context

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
        # 迁移加载工具集状态
        if self._loop.session_store is not None:
            try:
                self._loop.session_store.copy_loaded_toolsets(old_sid, new_sid)
            except Exception as exc:
                logger.warning(
                    "Failed to transfer loaded_toolsets from %s to %s: %s",
                    old_sid, new_sid, exc,
                )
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
            await self._loop.app.get_system(IShellManager).stop_session(session_id)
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
        """确保摘要后旋转会话；失败时完整恢复临时分离的用户消息。"""
        sm = self._loop.session_manager
        if sm is None:
            raise RuntimeError("session manager not available")
        info = sm.get(session_id)
        if (session_id == COLLOQUY_SESSION_ID or self._loop.loop_type == Loop.colloquy
                or (info is not None and info.loop_type == Loop.colloquy)):
            raise SessionAccessError(
                GatewayErrorCode.COLLOQUY_OPERATION_FORBIDDEN, session_id,
                "Colloquy sessions cannot rotate",
            )

        moved_message: UserMessage | None = None
        if move_last_user_message and self._loop.history.count > 0:
            history = self._loop.history
            last_message = history.get_message(history.count - 1)
            if isinstance(last_message, UserMessage):
                removed = history.remove_last_message()
                if removed is not last_message:
                    raise LifecycleFailure("History changed while moving the last user message")
                moved_message = last_message
                self._loop.save_history(session_id)

        loop_meta = None
        if info is not None:
            from entity.puretype import LoopMeta as _LoopMeta

            loop_meta = _LoopMeta(
                loopType=info.loop_type,
                agents=info.agents,
            )

        try:
            new_sid = await terminate_and_rotate_session(
                session_id=session_id,
                session_store=self._loop.session_store,
                session_manager=sm,
                metadata_service=self._loop.app.get_system(ISessionMetadataService),
                summary_context_extender=self._loop.extend_summary_message_context,
                loop_meta=loop_meta,
                current_character_agent=self._loop.current_character_agent,
            )
        except Exception:
            if moved_message is not None:
                self._loop.history.add_message(moved_message)
                self._loop.save_history(session_id)
            raise

        self._loop.append_system_status(
            context_limit_rotation_finished_status(new_sid),
            session_id=session_id,
        )
        # 先封存来源用量，再换入延续会话的 History。此时 session_id 仍是来源，
        # 写盘必须显式带会话 ID，避免把延续内容写回来源会话。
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
        self._loop.load_history(new_history)
        self._loop.save_history(new_sid)
        # 通知前端之前，Loop 必须已经挂到延续会话，历史接口才能读到它。
        sm.rotate_session(session_id, new_sid)
        await announce_context_limit_rotation(
            session_id,
            new_sid,
            history_count=self._loop.history.count,
            usage=self._loop.get_usage_snapshot(),
            processing=self._loop.is_processing(),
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

    def _build_inherited_context(
        self,
        old_sid: str,
        summary: str
        ) -> str:
        """为继承会话构建初始上下文消息。"""
        return (
            read_template("session_inherit.txt")
            .replace("{{old_sid}}", old_sid)
            .replace("{{summary}}", summary)
        )


# ---------------------------------------------------------------------------
# 公共旋转函数 — 供 ParentAgentLoop 和 MultiAgentLoop 共用
# ---------------------------------------------------------------------------


def context_limit_rotation_finished_status(new_sid: str) -> str:
    """原会话归档说明。只追加到原会话 History，不改用量。"""
    from entity.constant import CONTEXT_LIMIT_ROTATION_FINISHED_STATUS

    return f"{CONTEXT_LIMIT_ROTATION_FINISHED_STATUS} 延续会话：{new_sid}"


async def _notify_context_limit_rotation_started(session_id: str) -> None:
    """旋转开始时立刻通知当前页面。这条状态不写入 History。"""
    from entity.constant import CONTEXT_LIMIT_ROTATION_STARTED_STATUS
    from system.application import Application

    await Application.current().get_system(IFrontendSink).emit_system_message(
        session_id,
        CONTEXT_LIMIT_ROTATION_STARTED_STATUS,
        is_system_status=True,
    )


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
    loop_meta: LoopMeta | None = None,
    current_character_agent: str = ""
    ) -> str:
    """确保摘要并完整初始化延续会话后，才归档旧会话。"""
    from entity.constant import INHERIT_LAST_ROUNDS, USER_CHARACTER_NAME
    from entry.agent_support.history_summary import extract_last_rounds, messages_to_text
    from entity.error import MetadataGenerationError

    info = session_manager.get(session_id)
    current_loop = session_manager.get_loop(session_id)
    if (session_id == COLLOQUY_SESSION_ID
            or (info is not None and info.loop_type == Loop.colloquy)
            or (loop_meta is not None and loop_meta.loopType == Loop.colloquy)
            or (current_loop is not None and current_loop.loop_type == Loop.colloquy)):
        raise SessionAccessError(
            GatewayErrorCode.COLLOQUY_OPERATION_FORBIDDEN, session_id,
            "Colloquy sessions cannot rotate",
        )
    if session_store is None:
        raise MetadataGenerationError("session store not available")

    old_sid = session_id
    await _notify_context_limit_rotation_started(old_sid)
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
            loop_meta=loop_meta,
            strict=track_goal_state,
        )
        if track_goal_state:
            approval_mode_store.set_mode_strict(new_sid, approval_mode_store.get_mode(old_sid))
        else:
            approval_mode_store.inherit_session(old_sid, new_sid)
        with variable_service.install_inheritance(inheritance, new_sid):
            session_store.copy_active_profile_name(old_sid, new_sid)
            session_store.copy_loaded_toolsets(old_sid, new_sid)
            summary_history = History()
            summary_message = UserMessage(
                character_name=USER_CHARACTER_NAME,
                content=text_content_blocks(context),
                visible_characters=(
                    [current_character_agent] if current_character_agent else None
                ),
            )
            summary_history.add_message(summary_context_extender(summary_message, new_sid))
            session_store.write_history(new_sid, summary_history)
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
        try:
            Application.current().get_system(IShellManager).migrate_session(old_sid, new_sid)
        except Exception:
            if transfer is not None:
                raise
            logger.exception("Failed to migrate Shell sessions from %s to %s", old_sid, new_sid)
    except BaseException as failure:
        if transfer is not None:
            try:
                goals.fail_continuation_handoff(old_sid, new_sid, reason="Continuation resource handoff failed.")
            except BaseException as closure:
                raise BaseExceptionGroup("Continuation handoff and goal closure failed", [failure, closure]) from None
        raise
    return new_sid
