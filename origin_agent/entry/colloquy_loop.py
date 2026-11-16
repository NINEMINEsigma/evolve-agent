"""ColloquyLoop — "随意聊聊"会话循环，继承 ParentAgentLoop。

与 ParentAgentLoop 的差异：
- 工具集仅限 buildin_tools/tools 和 buildin_tools/extools（排除 multiagenttools/automation/MCP）
- 会话永不旋转/过期，不可删除/终结
- 上下文超限时采用滑动窗口压缩最早 30% 消息，而非旋转会话
"""

from __future__ import annotations

from interface.session_metadata_service import ISessionMetadataService
from interface.runtime_system import IRuntimeSystem
from interface.tool_registry import IToolRegistry

import asyncio
import logging
from copy import deepcopy

from entity.puretype import LLMProfile, Loop, SessionTerminationResult
from entity.constant import (
    ApplicationState,
    COLLOQUY_COMPRESS_RATIO,
    COLLOQUY_COMPRESSION_STARTED_TEMPLATE,
    COLLOQUY_COMPRESSION_DONE_TEMPLATE,
    COLLOQUY_COMPRESSION_BLOCKED_TEMPLATE,
    COLLOQUY_SESSION_ID,
    COLLOQUY_TOOLSET_WHITELIST,
)
from entity.error import LifecycleFailure, SessionMetadataError
from entity.messages import History
from entry.agent_support.history_compression import (
    remap_prefix_message_metrics,
    select_sliding_window_cutoff,
)
from entry.parent_agent_loop import ParentAgentLoop
from system.templates import read_template

logger = logging.getLogger(__name__)


class ColloquyLoop(ParentAgentLoop):
    """随意聊聊会话循环 — 不旋转、不归档，超限时滑动窗口压缩。

    继承 ParentAgentLoop 的全部工具循环、流式 LLM 和 hooks 能力，
    仅覆写工具过滤、超限处理和 session 保护逻辑。
    """

    @property
    def loop_type(self) -> Loop:
        """Return the actual built-in Colloquy main-session Loop type."""
        return Loop.colloquy

    # ========================================================================
    # 工具过滤
    # ========================================================================

    def _get_tool_definitions(self) -> list[dict]:
        """返回白名单范围内且已加载的工具 schema。

        在 `_get_effective_tool_definitions()`（已加载工具集 × MAIN scope）基础上，
        叠加 ColloquyLoop 工具集白名单过滤。
        """
        definitions: list[dict] = self._get_effective_tool_definitions()
        from system.application import Application
        tool_registry = Application.current().get_system(IToolRegistry)
        filtered: list[dict] = []
        for d in definitions:
            func = d.get("function") or {}
            name = func.get("name", "")
            entry = tool_registry.get_tool(name)
            if entry and entry.toolset in COLLOQUY_TOOLSET_WHITELIST:
                filtered.append(d)
        return filtered

    # ========================================================================
    # 超限处理 — 滑动窗口压缩
    # ========================================================================

    async def _report_compression_blocked(self, sid: str, *, reason: str) -> None:
        """Persist an actionable failure without exposing model request details."""
        self.fail_active_goal(f"Context compression blocked: {reason}")
        status = read_template(COLLOQUY_COMPRESSION_BLOCKED_TEMPLATE).replace("{{reason}}", reason)
        index = self.append_system_status(status, session_id=sid)
        await self._frontend_sink.emit_system_message(
            sid, status, history_index=index, is_system_status=True,
        )

    async def _handle_context_limit(self, sid: str, *, profile: LLMProfile | None) -> str | None:
        """Keep the fixed session, or stop this reply after a reported failure."""
        if not self._lifecycle.is_context_over_limit(profile):
            return sid
        return sid if await self._compress_sliding_window(sid) else None

    async def _check_over_limit_before_process(
        self,
        sid: str,
        move_last_user_message: bool
        ) -> str | None:
        """The sliding window never moves the current user message to another session."""
        return await self._handle_context_limit(sid, profile=self.capture_active_llm_profile())

    async def _check_over_limit_in_tool_loop(self, sid: str, *, profile: LLMProfile) -> str | None:
        return await self._handle_context_limit(sid, profile=profile)

    async def _check_over_limit_after_response(self, sid: str, *, profile: LLMProfile) -> None:
        await self._handle_context_limit(sid, profile=profile)

    async def _on_context_over_limit(self) -> None:
        await self._handle_context_limit(self.session_id, profile=self.capture_active_llm_profile())

    async def _compress_sliding_window(self, sid: str) -> bool:
        """Prepare a safe prefix summary, then publish its strictly saved candidate."""
        runtime = self.app.get_system(IRuntimeSystem)

        def require_active() -> None:
            runtime.require_running()
            if self.is_interrupted():
                raise asyncio.CancelledError
            if (self.session_id != sid or not self.is_current_session_loop()):
                raise asyncio.CancelledError
            if sid != COLLOQUY_SESSION_ID:
                raise LifecycleFailure("Colloquy compression requires the fixed session identity")

        require_active()
        await self._frontend_sink.emit_system_message(sid, read_template(COLLOQUY_COMPRESSION_STARTED_TEMPLATE))
        require_active()
        original_history = self._history
        guard = self.get_session_export_guard()
        snapshot = list(original_history.iter_messages())
        cutoff = select_sliding_window_cutoff(snapshot, ratio=COLLOQUY_COMPRESS_RATIO)
        if cutoff is None:
            await self._report_compression_blocked(
                sid, reason="No safe earlier conversation rounds can be compressed. Shorten the current round or compress history explicitly.",
            )
            return False

        def history_unchanged() -> bool:
            require_active()
            current = list(self._history.iter_messages())
            return (
                self._history is original_history
                and self.get_session_export_guard() == guard
                and len(current) == len(snapshot)
                and all(message is previous for message, previous in zip(current, snapshot))
            )

        temp_history = History(messages=deepcopy(snapshot[:cutoff]))
        try:
            summary = await self.app.get_system(ISessionMetadataService).generate_summary(
                sid, temp_history,
            )
        except SessionMetadataError:
            require_active()
            logger.warning("Colloquy summary generation failed | session=%s", sid, exc_info=True)
            await self._report_compression_blocked(
                sid, reason="Summary generation failed. Check the metadata model configuration and retry.",
            )
            return False
        if not history_unchanged():
            await self._report_compression_blocked(
                sid, reason="History changed while preparing the summary. Retry after pending changes finish.",
            )
            return False
        if not summary.strip():
            await self._report_compression_blocked(
                sid, reason="The metadata model returned an empty summary. Check its configuration and retry.",
            )
            return False

        summary_message = self.build_compression_summary_message(summary, session_id=sid)
        candidate = History(messages=[summary_message, *snapshot[cutoff:]])
        candidate.update_last_user_message()
        if not history_unchanged():
            await self._report_compression_blocked(
                sid, reason="History changed before the summary could be committed. Retry after pending changes finish.",
            )
            return False
        store = self.session_store
        remapped_metrics = remap_prefix_message_metrics(
            store.read_message_metrics(sid) if store is not None else {},
            cutoff=cutoff, message_count=len(snapshot),
        )
        self._persist_history_value(sid, candidate)
        original_history.replace_range(0, len(snapshot), list(candidate.iter_messages()))
        history_notification_attempted = False
        try:
            if store is not None:
                try:
                    store.write_message_metrics(sid, remapped_metrics)
                except Exception as error:
                    raise LifecycleFailure("Failed to remap compressed History message metrics") from error
            self.reset_context_tokens()
            history_notification_attempted = True
            await self._frontend_sink.emit_history_updated(sid)
            await self._push_usage_update(sid)
            await self._frontend_sink.emit_system_message(sid, read_template(COLLOQUY_COMPRESSION_DONE_TEMPLATE))
        except BaseException as error:
            # 已提交的历史不回滚；后续必要保存失败时仍尝试让前端失效旧索引。
            if not history_notification_attempted and runtime.state is ApplicationState.RUNNING:
                try:
                    await self._frontend_sink.emit_history_updated(sid)
                except BaseException as notification_error:
                    if notification_error is not error:
                        raise BaseExceptionGroup(
                            "Compression commit and History notification failed", [error, notification_error],
                        ) from None
            raise
        logger.info(
            "Colloquy compress done | session=%s compressed=%d remaining=%d",
            sid, cutoff, self._history.count,
        )
        return True

    # ========================================================================
    # Session 保护
    # ========================================================================

    async def terminate_session(self) -> SessionTerminationResult:
        """colloquy session 不可终结。"""
        logger.warning("Colloquy session terminate rejected | session=%s", self.session_id)
        return SessionTerminationResult(
            terminated=False,
            session_id=self.session_id,
            error="colloquy session cannot be terminated",
        )

    def pop_session_rotated(self) -> str | None:
        """colloquy session 永不旋转。"""
        return None
