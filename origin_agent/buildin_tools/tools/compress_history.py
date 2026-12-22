"""历史压缩工具 — agent 主动调用，用 agent 撰写的摘要替换旧消息。

工具对象协议：模块导出顶层 ``TOOLSET``（``BaseToolSet``），其中持有
``CompressHistoryTool`` 实例。``handle`` 只做参数边界校验并登记调用态材料，
不含任何历史变更；真正的替换发生在结果写入并保存后的 ``after_handle``——
那时本次调用已经拥有配对结果，重新扫描历史才能正确压缩保留区内的完整工具链。

danger_level 为 critical：操作本身可能安全，但用户必须亲自许可，不可由模型代审批。
"""

from __future__ import annotations

from interface.session_metadata_service import ISessionMetadataService

import asyncio
import logging

from abstract.tools.tool import (
    TypedTool,
    BaseToolSet,
    TypedToolExecution,
    ToolHandlerResult,
    ToolPostprocessEffect,
    tool_result,
)
from buildin_tools.tools._history_compression import (
    collect_tool_call_ids,
    prepare_tool_chain_replacements,
)
from entity.constant import (
    COMPRESS_HISTORY_DEFAULT_KEEP_ROUNDS,
    COMPRESS_HISTORY_MAX_KEEP_ROUNDS,
    COMPRESS_HISTORY_MIN_KEEP_ROUNDS,
    COMPRESS_HISTORY_MIN_MESSAGES,
)
from entity.puretype import HistoryCompressionState, SystemMessageOutput, ToolDangerLevel
from util.tool_results import error_output, output_from_data

logger = logging.getLogger(__name__)


# ── schema 常量 ─────────────────────────────────────────────

_COMPRESS_HISTORY_SCHEMA = {
    # 用 agent 撰写的摘要替换旧消息，保留最近 N 轮对话。
    # 前置条件：会话历史至少 COMPRESS_HISTORY_MIN_MESSAGES 条消息。
    # 调用效果：截断旧消息并插入摘要，不可逆。
    # 返回格式：{ success, compressed, remaining, tool_chains_compressed }
    # 典型场景：用户要求压缩历史；agent 感知上下文丢失或响应质量下降时主动压缩。
    # critical 在手动/脱手模式由用户审批，YOLO 模式免审批。
    "description": f"""Compress the current conversation: replace older conversation rounds with a summary you write and keep the most recent rounds in the same session.

## Tool Selection
- Use CompressHistory when the user asks to compress the conversation, session, or conversation history without specifying tool chains.
- Use CompressToolChains when the user asks to compress tool chains, including tool chains in the current session. That request does not authorize replacing conversation rounds.
- These are separate operations. Do not substitute CompressHistory for CompressToolChains or call both to satisfy a request for only one.

## Prerequisites
- The session must have at least {COMPRESS_HISTORY_MIN_MESSAGES} messages in history.
- You must write a summary of the conversation that captures key context, decisions, and current state.

## Parameters
- `summary` (required): A structured summary you write covering the conversation being compressed. Include key topics, decisions, user preferences, and current task state.
- `keep_recent_rounds` (optional, default {COMPRESS_HISTORY_DEFAULT_KEEP_ROUNDS}): Number of recent user/assistant conversation rounds to preserve. Must be between {COMPRESS_HISTORY_MIN_KEEP_ROUNDS} and {COMPRESS_HISTORY_MAX_KEEP_ROUNDS}.

## Effect
1. Rounds older than the kept rounds are replaced by your summary.
2. The current round (the last user message and the subsequent response and tool calls) is preserved.
3. As an internal step, eligible complete tool chains in other kept rounds are summarized. For a request to compress tool chains, use the separate CompressToolChains tool.
4. Compression is irreversible. All required chain summaries are prepared before modifying history; a summary failure applies no compression changes.

## Returns
```json
{{ "success": true, "compressed": <int>, "remaining": <int>, "tool_chains_compressed": <int> }}
```

## When to Use
- When the user asks to compress the conversation or session history.
- When older conversation rounds need to be replaced by a summary to reduce context.
- A request to write or display a summary alone does not request history compression.

## Timing and Confirmation
- Before proactive compression, call `GetSessionMeta` and compare `context_usage.remaining_tokens` with the expected size of your next work (planned reads, tool output, and long replies), not a fixed used percentage. A small window is not urgent merely because usage crossed a low fixed percentage; a large window can still be exhausted by one large read or tool chain, so do not wait until the last moment. Re-check before large planned reads, long tool chains, or long replies when headroom may be insufficient, and keep enough headroom for the rest of the task.
- `prompt_tokens` is the latest completed-request measurement, not live: material added after that request is not counted, and null means unmeasured. Automatic over-limit handling (`context_limit_mode`) is only a fallback: `rotate` creates a new session with a new ID; `compress` compresses in place with a generic cutoff. Proactive compression lets you keep this session and write a targeted summary, but it is irreversible.
- This is a critical operation: YOLO mode bypasses approval; manual and handsfree modes require user approval through the connected frontend. Before calling proactively outside YOLO, check `GetSessionMeta`: do so only when `frontend_connected` is true; otherwise ask the user to confirm at the frontend first. If the frontend is disconnected, approval is denied rather than left pending.
- This tool has no execution timeout: generating one summary per compressed tool chain may take a while.
- Do NOT compress the current round (the last user message and your response).

## Summary Quality Requirements
- The summary is your only record of the compressed conversation — you cannot access the original messages after compression.
- Must include: key decisions, file changes, user preferences, current task state, open issues, errors and lessons learned.
- Be information-dense: every sentence should preserve context that would otherwise be lost.""",
    "parameters": {
        "type": "object",
        "properties": {
            "summary": {
                "type": "string",
                # agent 撰写的历史摘要文本，应包含关键上下文、决策和当前状态。
                "description": "A structured summary of the conversation being compressed. Cover key topics, decisions, user preferences, and current task state.",
            },
            "keep_recent_rounds": {
                "type": "integer",
                "default": COMPRESS_HISTORY_DEFAULT_KEEP_ROUNDS,
                # 保留最近多少轮原始对话（一轮 = 一条 user 消息及其后的 assistant/tool 消息）。
                "description": f"Number of recent conversation rounds to preserve. Must be between {COMPRESS_HISTORY_MIN_KEEP_ROUNDS} and {COMPRESS_HISTORY_MAX_KEEP_ROUNDS}. Default is {COMPRESS_HISTORY_DEFAULT_KEEP_ROUNDS}.",
            },
        },
        "required": ["summary"],
    },
}


class CompressHistoryTool(TypedTool[HistoryCompressionState]):
    def __init__(self) -> None:
        super().__init__(
            state_type=HistoryCompressionState,
            name="CompressHistory",
            toolset="core",
            schema=_COMPRESS_HISTORY_SCHEMA,
            is_async=True,
            danger_level=ToolDangerLevel.critical,
            no_timeout=True,
            accepts_following_calls=False,
        )

    def handle(self, execution: TypedToolExecution[HistoryCompressionState]) -> ToolHandlerResult[HistoryCompressionState]:
        args = execution.arguments
        summary = str(args.get("summary", "")).strip()
        keep_recent_rounds = int(
            args.get("keep_recent_rounds", COMPRESS_HISTORY_DEFAULT_KEEP_ROUNDS)
        )
        history = execution.context.loop.history

        # 边界保护（summary 为空、rounds 越界、历史过短）
        if not summary:
            return ToolHandlerResult[HistoryCompressionState](output=error_output("'summary' must not be empty"))
        if not COMPRESS_HISTORY_MIN_KEEP_ROUNDS <= keep_recent_rounds <= COMPRESS_HISTORY_MAX_KEEP_ROUNDS:
            return ToolHandlerResult[HistoryCompressionState](output=error_output(
                f"'keep_recent_rounds' must be between {COMPRESS_HISTORY_MIN_KEEP_ROUNDS} and {COMPRESS_HISTORY_MAX_KEEP_ROUNDS}, got {keep_recent_rounds}"
            ))
        if history.count < COMPRESS_HISTORY_MIN_MESSAGES:
            return ToolHandlerResult[HistoryCompressionState](output=error_output(
                f"History is too short to compress (need at least {COMPRESS_HISTORY_MIN_MESSAGES} messages)"
            ))

        # 定位截断位置（保护本轮对话不被压缩）。
        if history.find_last_user_message_index(count=1) is None:
            return ToolHandlerResult[HistoryCompressionState](output=error_output("No user message found in history"))
        keep_start_idx = history.find_last_user_message_index(count=keep_recent_rounds)
        if keep_start_idx is None:
            # 不足 keep_recent_rounds 轮时全部保留。
            keep_start_idx = 0

        # keep_start_idx == 0 表示保留区从历史最开头开始，前面没有任何消息可压缩。
        # 注意：不能用 keep_start_idx >= last_user_idx 判断——
        # 当 keep_recent_rounds=1 时 keep_start_idx 恰好等于 last_user_idx，
        # 但此时 last_user_idx 之前仍有更早的消息可以压缩，属于合法场景。
        if keep_start_idx == 0:
            return ToolHandlerResult[HistoryCompressionState](output=error_output(
                "Cannot compress: keep_recent_rounds covers the entire history. "
                "Try reducing keep_recent_rounds."
            ))

        # 只登记调用态材料；本次调用的配对结果写入并保存后才执行替换。
        return ToolHandlerResult[HistoryCompressionState](
            output=output_from_data(tool_result(success=True, _compression_pending=True)),
            state=HistoryCompressionState(summary=summary, keep_start_idx=keep_start_idx),
        )

    async def after_handle(self, execution: TypedToolExecution[HistoryCompressionState]) -> ToolPostprocessEffect:
        state = execution.state
        # handle 返回业务错误时没有调用态材料：空 after，不扫描、不调用模型、不保存。
        if state is None:
            return ToolPostprocessEffect()

        context = execution.context
        loop = context.loop
        session_id = context.session_id
        history = loop.history

        # 摘要模型调用前先通知前端；完成通知在替换与保存成功后发送。
        await context.output_terminal.publish(SystemMessageOutput(
            session_id=session_id, content="正在压缩历史...",
        ))

        # 重新取得提交后的完整历史快照：本次调用此时已有配对结果。
        # 排除集合包含当前 tool_call_id，使当前调用所在整条链不参与压缩。
        snapshot = list(history.iter_messages())

        metadata_service = context.app.get_system(ISessionMetadataService)
        replacements = await prepare_tool_chain_replacements(
            snapshot,
            session_id=session_id,
            metadata_service=metadata_service,
            start_index=state.keep_start_idx,
            excluded_tool_call_ids={execution.tool_call_id},
        )

        # 生成期间收到的协作式中断也必须在提交前生效；取消不转换为成功。
        if context.is_interrupted:
            raise asyncio.CancelledError

        # 被替换链与被截断轮次里的真实调用都要从前端移除。
        # 本次调用位于保留轮次且其链被排除，因此不在该集合中，不会 suppress。
        discarded_ids = collect_tool_call_ids(
            snapshot,
            [(replacement.start, replacement.end) for replacement in replacements]
            + [(0, state.keep_start_idx)],
        )

        # 变更历史前构造摘要并收集一次扩展，避免构造失败发生在截断之后。
        summary_message = loop.build_compression_summary_message(
            state.summary, session_id=session_id,
        )

        # 应用链重打包（从后往前，避免索引位移）；链完全位于保留区内。
        for replacement in reversed(replacements):
            history.replace_range(replacement.start, replacement.end, replacement.messages)

        # 截断边界是 user 消息索引，按轮次整体丢弃，不切断 tool_calls/结果配对，
        # 因此不需要额外的未配对清理。
        history.truncate_from(state.keep_start_idx)

        # 插入已经完成上下文扩展收集的摘要消息到头部。
        history.insert_message(summary_message, 0)

        # 压缩提交属于立即持久化边界，落盘成功后才标记历史更新并重置用量。
        loop.mark_history_dirty()
        await loop.flush_history_now()
        execution.mark_history_updated()
        loop.reset_context_tokens()

        logger.info(
            "History compressed | session=%s compressed=%d remaining=%d tool_chains=%d",
            session_id, state.keep_start_idx, history.count, len(replacements),
        )

        return ToolPostprocessEffect(
            replacement_result=output_from_data(tool_result(
                success=True,
                compressed=state.keep_start_idx,
                remaining=history.count,
                tool_chains_compressed=len(replacements),
            )),
            discarded_tool_call_ids=discarded_ids,
            system_message="压缩完成",
        )


TOOLSET = BaseToolSet(
    name="core",
    tools=(CompressHistoryTool(),),
)
