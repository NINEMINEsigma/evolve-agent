"""Prepare and publish automatic prefix compression for any main session."""

from __future__ import annotations

import asyncio
import logging
from copy import deepcopy

from entity.constant import (
    ALL_AGENTS_CHARACTER_REF_NAME, ApplicationState, SYSTEM_CHARACTER_NAME,
    CONTEXT_COMPRESSION_RATIO, CONTEXT_COMPRESSION_STARTED_TEMPLATE,
    CONTEXT_COMPRESSION_DONE_TEMPLATE, CONTEXT_COMPRESSION_BLOCKED_TEMPLATE,
)
from entity.error import SessionMetadataError
from entity.history_type import History, UserMessage
from entity.puretype import HistoryUpdatedOutput, SystemMessageOutput, UsageUpdateOutput
from entry.agent_support.history_compression import select_sliding_window_cutoff
from entry.base_agent_loop import IMainSessionLoop
from interface.runtime_system import IRuntimeSystem
from interface.session_metadata_service import ISessionMetadataService
from system.templates import read_template
from util.message_content import text_content_blocks

logger = logging.getLogger(__name__)


async def _report_compression_blocked(
    main_loop: IMainSessionLoop, session_id: str, *, reason: str,
) -> None:
    loop = main_loop.loop
    loop.fail_active_goal(f"Context compression blocked: {reason}")
    status = read_template(CONTEXT_COMPRESSION_BLOCKED_TEMPLATE).replace("{{reason}}", reason)
    index = loop.append_system_status(status, session_id=session_id)
    await loop.publish_output(SystemMessageOutput(
        session_id=session_id, content=status, history_index=index, is_system_status=True,
    ))


async def compress_main_session_history(
    main_loop: IMainSessionLoop, *, session_id: str,
) -> bool:
    """Summarize a safe prefix, then save before publishing in the original History."""
    loop = main_loop.loop
    runtime = loop.app.get_system(IRuntimeSystem)

    def require_active() -> None:
        runtime.require_running()
        if loop.is_interrupted() or loop.session_id != session_id or not main_loop.is_current_session_loop():
            raise asyncio.CancelledError

    require_active()
    await loop.publish_output(SystemMessageOutput(
        session_id=session_id,
        content=read_template(CONTEXT_COMPRESSION_STARTED_TEMPLATE),
    ))
    require_active()
    original_history = loop.history
    guard = loop.get_session_export_guard()
    snapshot = list(original_history.iter_messages())
    cutoff = select_sliding_window_cutoff(snapshot, ratio=CONTEXT_COMPRESSION_RATIO)
    if cutoff is None:
        await _report_compression_blocked(
            main_loop, session_id,
            reason="No safe earlier conversation rounds can be compressed. Shorten the current round or compress history explicitly.",
        )
        return False

    def history_unchanged() -> bool:
        require_active()
        current = list(loop.history.iter_messages())
        return (
            loop.history is original_history
            and loop.get_session_export_guard() == guard
            and len(current) == len(snapshot)
            and all(message is previous for message, previous in zip(current, snapshot))
        )

    temp_history = History(messages=deepcopy(snapshot[:cutoff]))
    try:
        summary = await loop.app.get_system(ISessionMetadataService).generate_summary(session_id, temp_history)
    except SessionMetadataError:
        require_active()
        logger.warning("Context summary generation failed | session=%s", session_id, exc_info=True)
        await _report_compression_blocked(
            main_loop, session_id,
            reason="Summary generation failed. Check the metadata model configuration and retry.",
        )
        return False
    if not history_unchanged():
        await _report_compression_blocked(
            main_loop, session_id,
            reason="History changed while preparing the summary. Retry after pending changes finish.",
        )
        return False
    if not summary.strip():
        await _report_compression_blocked(
            main_loop, session_id,
            reason="The metadata model returned an empty summary. Check its configuration and retry.",
        )
        return False

    summary_message = UserMessage(
        character_name=SYSTEM_CHARACTER_NAME, content=text_content_blocks(summary),
        visible_characters=[ALL_AGENTS_CHARACTER_REF_NAME],
    )
    summary_message = loop.extend_summary_message_context(summary_message, session_id)
    candidate = History(
        messages=[summary_message, *snapshot[cutoff:]],
        mod_load=deepcopy(original_history.mod_load),
    )
    if not history_unchanged():
        await _report_compression_blocked(
            main_loop, session_id,
            reason="History changed before the summary could be committed. Retry after pending changes finish.",
        )
        return False

    history_notification_attempted = False
    try:
        await loop.commit_prefix_compression(session_id, candidate, cutoff=cutoff)
        history_notification_attempted = True
        await loop.publish_output(HistoryUpdatedOutput(session_id=session_id))
        await loop.publish_output(UsageUpdateOutput(
            session_id=session_id, usage=loop.get_usage_snapshot(),
        ))
        await loop.publish_output(SystemMessageOutput(
            session_id=session_id,
            content=read_template(CONTEXT_COMPRESSION_DONE_TEMPLATE),
        ))
    except BaseException as error:
        # 已提交历史不能回滚；必要后续步骤失败时，仍尽力让前端失效旧索引。
        if not history_notification_attempted and runtime.state is ApplicationState.RUNNING:
            try:
                await loop.publish_output(HistoryUpdatedOutput(session_id=session_id))
            except BaseException as notification_error:
                if notification_error is not error:
                    raise BaseExceptionGroup(
                        "Compression commit and History notification failed", [error, notification_error],
                    ) from None
        raise
    logger.info(
        "Context compression done | session=%s compressed=%d remaining=%d",
        session_id, cutoff, loop.history.count,
    )
    return True
