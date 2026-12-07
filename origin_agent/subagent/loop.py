"""子 Agent 的 LLM 调用 + 工具执行循环。

参考 ``AgentLoop._process_message_locked`` 的结构，但适配子 Agent 的特化需求：
- 工具调用分类处理（safe 立即执行，其他工具阻塞等审批）
- 独立 LLM 客户端（SubRuntimeContext）
- 收件箱/发件箱机制
"""

from __future__ import annotations

from interface.cron_router import ICronRouter
from interface.filesystem import IFileSystem
from interface.runtime_system import IRuntimeSystem
from interface.sandbox import ISandbox
from interface.tool_registry import IToolRegistry

import asyncio
import logging
import time as _time_module
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Callable, Iterator

from abstract.tools.tool import ToolExecution
from entity.constant import DEFAULT_MAIN_AGENT_CHARACTER_NAME, USER_CHARACTER_NAME
from entity.error import HistoryMediaNotFoundError, SubAgentPresentationError
from entity.history_type import (
    HISTORY_KEY,
    AssistantReplyMessage,
    FormalBlock,
    History,
    ReplyPart,
    StructuredDataBlock,
    ToolResultMessage,
    UserMessage,
    index_tool_pairs,
)
from entity.puretype import (
    ApprovalResult,
    JSONObject,
    MessageContent,
    ShutdownInputReport,
    SubAgentApprovalDecisionResult,
    SubAgentFeedback,
    SubAgentFeedbackDelivery,
    SubAgentReplyWait,
    SubAgentPendingApproval,
    SubRuntimeContext,
    ToolAvailability,
    ToolCallRequest,
)
from entity.puretype_after import LLMResponse
from entry.agent_sink import ParentAgentSink
from entry.agent_support.multimodal import project_message_display_content
from entry.base_agent_loop import BasePrivateChatAgentLoop, ToolContext, UserMessage as InboxUserMessage
from entry.history_media import ensure_history_media_identity, find_history_media
from entry.tool_executor import cancel_tool_wait
from entry.tool_pairing import interrupted_tool_result
from entry.tool_post_dispatch import PreparedToolResult, ToolPostprocessor, prepare_tool_result
from interface.agent_sink import IAgentSink
from llm_clients.context import AgentHistoryContext
from subagent.feedback_projection import project_subagent_user_feedback
from system.lifecycle import requires_lifecycle_propagation
from system.llm_clients import LLMClientScope
from util.assistant_content import build_reply_parts, reply_display_parts, reply_reasoning_text
from util.message_content import message_to_plain_text, parse_content_blocks, single_text_block_text, text_content_blocks
from util.time_format import format_unix_milliseconds
from util.tool_results import error_output, make_tool_result_message, output_from_data

logger = logging.getLogger(__name__)


# 类型标注为 Any 以避免循环导入；实际类型为 subagent.loop.SubAgentLoop。
current_subagent_loop: ContextVar[Any] = ContextVar("current_subagent_loop")

# 分隔符 — 用于合并多条消息
SUB_MESSAGE_SEPARATOR = "[Sub Session Message]"


def _user_message_template(
    user_name: str,
    message_type: str,
    co_recipients: list[str] | None,
) -> str:
    from system.templates import read_template

    template_map = {
        "direct": "subagent/user_message_direct.txt",
        "overheard": "subagent/user_message_overheard.txt",
        "user_direct": "subagent/user_message_user_direct.txt",
    }
    template_name = template_map.get(message_type)
    if template_name is None:
        raise ValueError(f"Unknown message_type: {message_type}")

    template = read_template(template_name)
    co_str = (
        f"\n\n(This message is also shared with: {', '.join(co_recipients)}.)"
        if co_recipients else ""
    )
    return template.replace("{{user_name}}", user_name).replace("{{co_recipients_suffix}}", co_str)


def format_user_message(
    user_name: str,
    message_type: str,
    content: str,
    co_recipients: list[str] | None = None,
) -> str:
    """Render sender context for a plain-text message."""
    return _user_message_template(user_name, message_type, co_recipients).replace("{{content}}", content)


def format_user_message_blocks(
    user_name: str,
    message_type: str,
    content: list[FormalBlock],
    co_recipients: list[str] | None = None,
) -> list[FormalBlock]:
    """Wrap formal content without flattening it or sharing blocks across recipients."""
    text = single_text_block_text(content)
    if text is not None or not content:
        return text_content_blocks(format_user_message(user_name, message_type, text or "", co_recipients))
    template = _user_message_template(user_name, message_type, co_recipients)
    prefix, marker, suffix = template.partition("{{content}}")
    if not marker or marker in suffix:
        raise ValueError("Sub-agent message template requires exactly one content placeholder")
    return [
        *text_content_blocks(prefix),
        *(block.model_copy(deep=True) for block in content),
        *text_content_blocks(suffix),
    ]


class PendingToolCall:
    """挂起的工具调用条目。"""

    def __init__(self, tool_call: ToolCallRequest) -> None:
        self.tool_call_id: str = tool_call.id
        self.name: str = tool_call.name
        self.arguments: dict[str, Any] = dict(tool_call.arguments) if tool_call.arguments else {}
        self.result: asyncio.Future = asyncio.get_running_loop().create_future()


class SubAgentLoop(BasePrivateChatAgentLoop):
    """单个子 Agent 会话的 LLM 循环。

    继承 BasePrivateChatAgentLoop，实现子 Agent 特化的 LLM 客户端、收件箱和工具审批。
    每个子 Agent 在独立的 asyncio.Task 中运行 ``run()``。
    """

    def __init__(
        self,
        ctx: SubRuntimeContext,
        session_id: str,
        tools: list[dict[str, Any]],
        on_message: Callable[[SubAgentFeedback | dict[str, Any] | None], None],
        parent_session_id: str = "",
        parent_character_agent: str = "",
        name: str = ""
        ) -> None:
        from system.application import Application
        app = Application.current()
        super().__init__(app, session_id)
        self._runtime = app.get_system(IRuntimeSystem)
        self._tool_postprocessor = ToolPostprocessor(self)
        self._cancel_cleanup_tasks: set[asyncio.Future[Any]] = set()

        self._name: str = name                              # 子 Agent 注册名，用于历史保存路径
        self._ctx: SubRuntimeContext = ctx                   # 子 Agent 的独立运行时上下文（LLM 配置、system prompt）
        self._parent_session_id: str = parent_session_id     # 父 Agent 的 session ID，用于审批回源
        self._parent_character_agent: str = parent_character_agent  # 父 Agent 当前角色名，即子会话的"用户"
        self._tools: list[dict[str, Any]] = tools            # OpenAI function-calling 格式的工具 schema 列表

        # 当前子 Agent 被授权的工具名集合 — 用于运行时强制隔离
        self._allowed_tool_names: set[str] = {
            (t.get("function") or {}).get("name") or t.get("name", "")
            for t in tools
        }
        self._allowed_tool_names.discard("")

        self._on_message = on_message
        self._reply_wait = SubAgentReplyWait(waiting=False, revision=0)

        # 恢复会话级已加载工具集（子会话无 SessionStore 时默认 core）
        self._restore_loaded_toolsets()

        # 内部状态（_inbox / _cancel_event 由 BaseAgentLoop 提供；_history 由 BasePrivateChatAgentLoop 提供）
        # 反馈由 SubAgentLoop 自身登记，编排器只负责一次性交接。
        self._feedback_records: list[SubAgentFeedbackDelivery] = []
        self._pending_approvals: list[PendingToolCall] = []   # 等待父 Agent 审批的工具调用队列
        self._outbox_event: asyncio.Event = asyncio.Event()

        self._last_message_from_parent: bool = True          # 上一条消息是否来自父 Agent（用于决定是否入 outbox）

        # 控制事件
        self._paused_event: asyncio.Event = asyncio.Event()  # 暂停信号：设置后 run() 等待恢复
        self._paused_event.set()
        self._wake_event: asyncio.Event = asyncio.Event()    # 唤醒信号：新消息到达时触发
        self._wake_event.set()

        # 生命周期标记
        self._completed: bool = False                        # run() 正常结束（非中断/异常）
        self._terminated: bool = False                       # 被外部请求终止
        self._round_active: bool = True                      # 当前是否正在执行 LLM 推理或工具链

    # ── 基类抽象方法实现 ─────────────────────────────────────────────

    @property
    def current_character_agent(self) -> str:
        return self._name

    @property
    def user_character_name(self) -> str:
        return self._parent_character_agent

    def _get_context(self) -> SubRuntimeContext:
        return self._ctx

    def get_sink(self) -> IAgentSink:
        return ParentAgentSink(self)

    def get_tool_availability_scope(self) -> ToolAvailability:
        return ToolAvailability.SUBAGENT

    def _get_tool_definitions(self) -> list[dict[str, Any]]:
        return self._get_effective_tool_definitions()

    async def _on_context_over_limit(self) -> None:
        """子 Agent 上下文超限时通知父 Agent，不自动旋转。"""
        logger.warning("SubAgent context limit reached | session=%s", self.session_id)
        self.append_feedback("[system] Context limit reached. Sub-agent may lose context.")

    async def append_user_message(
        self,
        content: Any,
        *,
        display_content: Any | None = None,
        **kwargs: Any
        ) -> int:
        """把用户消息加入子 Agent 历史并返回索引。"""
        index = self._append_user_blocks(parse_content_blocks(content), USER_CHARACTER_NAME)
        self._emit_user_feedback(index)
        return index

    def _append_user_blocks(self, content: list[FormalBlock], character_name: str) -> int:
        return self._history.add_message(UserMessage(
            character_name=character_name,
            content=content,
            visible_characters=[self.current_character_agent],
        ))

    async def process_message(
        self,
        user_message: MessageContent,
        *,
        skip_append: bool = False,
        character_name: str = USER_CHARACTER_NAME,
        **kwargs
        ) -> str:
        """子 Agent 不通过此路径接收消息；使用 inject_parent_message() + run() 替代。"""
        raise NotImplementedError(
            "SubAgentLoop does not support process_message(). "
            "Use inject_parent_message() + run() instead."
        )

    # ── 公共接口 ─────────────────────────────────────────────────────

    def get_resource_session_id(self) -> str:
        return self._parent_session_id

    @property
    def parent_session_id(self) -> str:
        """返回父 Agent 的 session ID。"""
        return self._parent_session_id

    def get_pending_feedback(self) -> list[SubAgentFeedbackDelivery]:
        """返回尚未交接的反馈记录，不改变其交接状态。"""
        return [item for item in self._feedback_records if not item.delivered]

    def mark_feedback_delivered(self, sequences: list[int]) -> None:
        """仅确认本实例已经登记且已成功交接的反馈。"""
        expected = set(sequences)
        if len(expected) != len(sequences):
            raise RuntimeError("Duplicate sub-agent feedback delivery confirmation")
        records = {item.sequence: item for item in self._feedback_records}
        for sequence in sequences:
            item = records[sequence]
            if item.delivered:
                raise RuntimeError("Sub-agent feedback was delivered twice")
        for sequence in sequences:
            records[sequence].delivered = True

    def append_feedback(self, text: str) -> None:
        """登记一条父Agent反馈；记录使用Runtime全局sequence。"""
        with self._runtime.admission():
            sequence = self._runtime.next_input_sequence()
            self._feedback_records.append(
                SubAgentFeedbackDelivery(sequence=sequence, text=text)
            )
        self._outbox_event.set()

    def get_outbox(self) -> list[str]:
        """兼容只读查询；反馈记录不会在查询时被清空。"""
        return [item.text for item in self.get_pending_feedback()]

    def set_paused(self) -> None:
        """暂停子 Agent 循环，等待外部审批决策。"""
        self._paused_event.clear()

    def clear_paused(self) -> None:
        """恢复子 Agent 循环。"""
        self._paused_event.set()

    def add_pending_approval(self, pending: PendingToolCall) -> None:
        """将挂起的工具调用加入审批队列并暂停循环。"""
        self._pending_approvals.append(pending)
        self._outbox_event.set()
        self.set_paused()

    def emit_event(
        self,
        role: str,
        **fields: Any
        ) -> None:
        """向前端推送一条结构化事件（公共接口）。"""
        self._emit(role, **fields)

    def _emit(
        self,
        role: str,
        **fields: Any
        ) -> None:
        """向前端推送一条结构化事件。

        ``role`` 取值：``user`` / ``assistant`` / ``reasoning`` / ``tool_call`` /
        ``tool_result`` / ``status`` / ``approval_pending`` / ``approval_decision``。
        其余字段（``content``/``tool_name``/``tool_call_id``/``tool_args``/``reasoning``）
        按需透传。
        """
        self._on_message({"role": role, **{key: value for key, value in fields.items() if value is not None}})

    def _emit_user_feedback(self, history_index: int) -> None:
        try:
            message = self.history.get_message(history_index)
            if not isinstance(message, UserMessage):
                raise ValueError("Child user feedback requires a formal user message")
            feedback = project_subagent_user_feedback(message, history_index=history_index)
        except Exception as error:
            raise SubAgentPresentationError("Child user feedback projection failed") from error
        self._on_message(feedback)

    async def _prepare_subagent_mod_context(self) -> None:
        for index in await self.prepare_mod_context():
            self._emit_user_feedback(index)

    def _append_follow_up_user(self, message: UserMessage) -> None:
        self._emit_user_feedback(self.history.add_message(message))

    @property
    def reply_wait(self) -> SubAgentReplyWait:
        return self._reply_wait

    def _set_reply_waiting(self, waiting: bool) -> None:
        if self._reply_wait.waiting != waiting:
            try:
                self._reply_wait = SubAgentReplyWait(waiting=waiting, revision=self._reply_wait.revision + 1)
            except Exception as error:
                raise SubAgentPresentationError("Child reply wait update failed") from error
            self._on_message(None)

    @contextmanager
    def _reply_wait_scope(self) -> Iterator[None]:
        try:
            self._set_reply_waiting(True)
            yield
        except BaseException as original:
            try:
                self._set_reply_waiting(False)
            except SubAgentPresentationError as publication_error:
                errors = BaseExceptionGroup("Child request and wait publication failed", [original, publication_error])
                if not requires_lifecycle_propagation(original) and isinstance(original, Exception):
                    raise SubAgentPresentationError("Child wait publication failed during a request error") from errors
                raise errors from None
            raise
        else:
            self._set_reply_waiting(False)

    def _finish_subagent_run(self, failures: list[BaseException]) -> None:
        self._terminated = True
        self._outbox_event.set()
        try:
            self._on_message(None)
        except SubAgentPresentationError as error:
            failures.append(error)

    @staticmethod
    def _raise_run_cleanup_failures(
        failures: list[BaseException], primary_error: BaseException | None, *, primary_propagates: bool,
    ) -> None:
        if not failures:
            return
        if primary_error is not None and all(primary_error is not item for item in failures):
            if not primary_propagates and all(isinstance(item, SubAgentPresentationError) for item in failures):
                combined = BaseExceptionGroup("Child run and presentation cleanup failed", [primary_error, *failures])
                raise SubAgentPresentationError("Child terminal publication failed") from combined
            failures.insert(0, primary_error)
        if len(failures) == 1:
            raise failures[0]
        raise BaseExceptionGroup("Child run and cleanup failed", failures) from None

    def _is_auto_executable(self, name: str) -> bool:
        """判断工具是否可直接执行（无需审批）。

        基于 SUB_SESSION_POLICY：子会话的工具审批由主 agent 审批，
        因此采用更严格的阈值——safe 直接执行，write/dangerous 需审批。
        """
        from system.approval.handsfree import get_approval_mode, ApprovalMode
        if get_approval_mode(self._parent_session_id) == ApprovalMode.YOLO:
            return True
        from system.application import Application
        tool_registry = Application.current().get_system(IToolRegistry)
        entry = tool_registry.get_tool(name)
        if entry is None:
            return False
        from system.approval.policy import needs_approval as _policy_needs_approval, SUB_SESSION_POLICY
        approval_mode = get_approval_mode(self._parent_session_id)
        return not _policy_needs_approval(SUB_SESSION_POLICY, entry.danger_level, approval_mode)

    def _is_auto_approved_tool(
        self,
        name: str,
        args: dict
        ) -> bool:
        """检查工具调用是否在 allowlist 中（始终自动批准）。"""
        try:
            from system.approval.allowlist import is_allowed
            return is_allowed(name, args)
        except Exception:
            logger.warning("Failed to check approval allowlist for subagent tool=%s", name, exc_info=True)
            return False

    def _commit_model_reply(
        self, response: LLMResponse,
    ) -> tuple[AssistantReplyMessage, list[ToolCallRequest]]:
        """Commit the ordered reply and return the accepted execution requests."""
        parts: list[ReplyPart] = response.reply_parts if response.reply_parts is not None else build_reply_parts(
            response.content, response.reasoning_content, response.tool_calls,
        )
        message = AssistantReplyMessage(
            character_name=self.current_character_agent,
            parts=parts,
            source=response.source if response.reply_parts is not None else None,
        )
        if [(part.id, part.name) for part in message.get_tool_calls()] != [
            (call.id, call.name) for call in response.tool_calls
        ]:
            raise ValueError("Model reply tool parts do not match the execution requests")
        accepted_calls = response.tool_calls
        if accepted_calls:
            # Validate the full batch before discarding calls or publishing feedback.
            index_tool_pairs([*self._history.iter_messages(), message])
            batch = self.app.get_system(IToolRegistry).plan_tool_batch(accepted_calls)
            accepted_calls = batch.accepted
            message.retain_tool_calls({call.id for call in accepted_calls})
        self._history.add_message(message)
        return message, accepted_calls

    def _emit_assistant_reply(self, message: AssistantReplyMessage) -> None:
        content = project_message_display_content(message)
        reasoning = reply_reasoning_text(message.parts)
        if content or reasoning or not message.get_tool_calls():
            self._emit(
                "assistant", content=content, reasoning=reasoning,
                reply_parts=reply_display_parts(message.parts) if message.presentation is None else None,
                character_name=message.character_name,
            )

    async def run(
        self,
        initial_prompt: str,
        user_name: str,
        message_type: str
        ) -> None:
        """子 Agent 主循环。"""
        # 注册到 CronRouter，使 cron 结果能投递到 inbox
        from system.application import Application
        _cron = Application.current().get_system(ICronRouter)
        _cron.register(self.session_id, self)
        active_round_id: str | None = None
        postprocessing = False
        scope = LLMClientScope(self._runtime, owner=f"subagent:{self.session_id}")
        primary_error: BaseException | None = None
        primary_propagates = False
        try:
            client = scope.get_client(self._ctx.llm_profile)
            # 初始 prompt 也必须先登记为 Inbox 输入，避免启动 task 前丢失。
            initial_character_name = USER_CHARACTER_NAME if message_type == "user_direct" else (self._parent_character_agent or DEFAULT_MAIN_AGENT_CHARACTER_NAME)
            self._inbox.put(InboxUserMessage(
                content=text_content_blocks(format_user_message(user_name, message_type, initial_prompt)),
                character_name=initial_character_name,
            ))
            self._maybe_inject_inbox()

            turn: int = 0
            while True:
                max_tool_turns = self.max_tool_turns
                if turn >= max_tool_turns:
                    break
                if self._cancel_event.is_set():
                    return
                if active_round_id is None:
                    active_round_id = self.begin_agentspace_round(
                        self.current_character_agent
                    )
                turn += 1
                self._round_active = True  # 新一轮响应开始

                with self._reply_wait_scope():
                    await self._prepare_subagent_mod_context()
                    request = AgentHistoryContext.for_agent(
                        ToolContext(
                            loop=self, session_id=self.session_id, round_id=active_round_id,
                            character_name=self.current_character_agent, llm_profile=self._ctx.llm_profile,
                        ),
                        role_prompts=tuple(self._ctx.system_prompts), mode="child",
                    )
                    resp: LLMResponse = await client.chat(
                        self._history, self._get_tool_definitions(), character=self.current_character_agent,
                        context=request,
                    )
                    if self._cancel_event.is_set():
                        return
                    assistant_msg, accepted_calls = self._commit_model_reply(resp)

                if not resp.tool_calls:
                    # 文本回复 — 推入发件箱并发给前端
                    if self._last_message_from_parent:
                        self.append_feedback(message_to_plain_text(assistant_msg))
                    self._emit_assistant_reply(assistant_msg)
                    # LLM 给出纯文本即视作本轮对话结束，释放文件锁后等待新消息。
                    self._round_active = False
                    self.end_agentspace_round(
                        self.current_character_agent,
                        active_round_id,
                    )
                    active_round_id = None
                    self._wake_event.clear()
                    await self._wake_event.wait()
                    self._maybe_inject_inbox()
                    continue

                self._emit_assistant_reply(assistant_msg)

                # 处理工具调用 — safe 直接执行；其它工具入审批队列阻塞等待
                committed_tool_ids: set[str] = set()
                try:
                    _executed_tool_results: list[PreparedToolResult] = []
                    for tc in accepted_calls:
                        if self._cancel_event.is_set():
                            self.complete_unexecuted_tool_calls(
                                accepted_calls, committed_tool_ids,
                                self.current_character_agent, "pending",
                            )
                            return

                        # 推送 tool_call 事件
                        self._emit(
                            "tool_call",
                            tool_call_id=tc.id,
                            tool_name=tc.name,
                            tool_args=dict(tc.arguments) if tc.arguments else {},
                        )

                        if tc.dispatch_error is not None:
                            prepared = self._make_tool_msg(tc.id, {"error": tc.dispatch_error})
                        elif self._is_auto_executable(tc.name) or self._is_auto_approved_tool(tc.name, dict(tc.arguments) if tc.arguments else {}):
                            prepared = await self._execute_approved_tool(tc)
                        else:
                            prepared = await self._queue_for_approval(tc)

                        self.store_tool_result(prepared)
                        committed_tool_ids.add(tc.id)
                        postprocessing = True
                        effect = await self._tool_postprocessor.after_committed(prepared, self.get_sink())
                        postprocessing = False
                        tool_msg = prepared.message
                        if effect.stop_current_round or effect.loop_replaced:
                            self.complete_unexecuted_tool_calls(
                                accepted_calls, committed_tool_ids,
                                self.current_character_agent, "postprocess",
                            )
                            if effect.completion_message:
                                self._history.add_message(AssistantReplyMessage(
                                    character_name=self.current_character_agent,
                                    parts=build_reply_parts(effect.completion_message, None),
                                ))
                                self.append_feedback(effect.completion_message)
                            return

                        # 检测工具失败并放入 outbox，让父 Agent 知道（防止默认成功假设）
                        self._maybe_record_tool_failure(tc.name, tool_msg)

                        _executed_tool_results.append(prepared)

                    # 延迟注入 follow_up 消息
                    for tool_result in _executed_tool_results:
                        for fu_msg in tool_result.follow_up_messages:
                            self._append_follow_up_user(fu_msg)
                        tool_result.follow_up_messages.clear()
                except BaseException as exc:
                    must_propagate = postprocessing or requires_lifecycle_propagation(exc) or not isinstance(exc, Exception)
                    if isinstance(exc, asyncio.CancelledError):
                        # 纯取消仍需补齐配对，但不能吞生命周期失败
                        logger.warning(
                            "SubAgent tool loop cancelled | session=%s", self.session_id,
                        )
                    else:
                        logger.exception(
                            "SubAgent tool loop failed | session=%s", self.session_id,
                        )
                    self.complete_unexecuted_tool_calls(
                        accepted_calls, committed_tool_ids,
                        self.current_character_agent, "unexpected",
                    )
                    if must_propagate:
                        raise
                    return

                # 工具结果已收集，本轮响应结束；注入收件箱（若有）后立刻进入下一轮 LLM 推理
                self._round_active = False
                self._maybe_inject_inbox()

        except BaseException as exc:
            primary_error = exc
            primary_propagates = postprocessing or requires_lifecycle_propagation(exc) or not isinstance(exc, Exception)
            if primary_propagates:
                raise
            logger.exception("SubAgentLoop error for session=%s: %s", self.session_id, exc)
        finally:
            failures: list[BaseException] = []
            try:
                scope.close()
            except BaseException as error:
                failures.append(error)
            try:
                if active_round_id is not None:
                    self.end_agentspace_round(self.current_character_agent, active_round_id)
            except BaseException as error:
                if all(error is not item for item in failures):
                    failures.append(error)
            try:
                _cron.unregister(self.session_id)
            except BaseException as error:
                if all(error is not item for item in failures):
                    failures.append(error)
            self._finish_subagent_run(failures)
            self._raise_run_cleanup_failures(failures, primary_error, primary_propagates=primary_propagates)

    def enqueue_inbox_message(
        self,
        message: InboxUserMessage,
        *,
        from_parent: bool
        ) -> int:
        self._last_message_from_parent = from_parent
        seq = self._inbox.put(message)
        # 唤醒 run() 空闲等待点（纯文本轮结束后 await _wake_event）：
        # Inbox.put 只 set Inbox 侧事件，不会唤醒 loop 侧事件
        self._wake_event.set()
        return seq

    def inject_parent_message(
        self,
        text: str,
        user_name: str,
        message_type: str,
        co_recipients: list[str] | None = None,
        *,
        character_name: str | None = None
        ) -> int:
        """父 Agent 或用户直接发送来的消息，投递到已记录的收件箱。"""
        self._last_message_from_parent = (message_type != "user_direct")
        content = format_user_message(user_name, message_type, text, co_recipients)
        if character_name is None:
            character_name = USER_CHARACTER_NAME if message_type == "user_direct" else (self._parent_character_agent or DEFAULT_MAIN_AGENT_CHARACTER_NAME)
        return self.enqueue_inbox_message(
            InboxUserMessage(content=text_content_blocks(content), character_name=character_name),
            from_parent=message_type != "user_direct",
        )

    def approve_tools(self, decisions: list[dict[str, Any]]) -> list[SubAgentApprovalDecisionResult]:
        """父 Agent 审批结果，触发工具执行并解除阻塞。

        Returns:
            审批处理结果列表，每项包含 tool_call_id, approved, error（如有）。
        """
        results: list[SubAgentApprovalDecisionResult] = []
        decision_map: dict[str, dict[str, Any]] = {
            d["tool_call_id"]: d for d in decisions
        }

        for pending in self._pending_approvals:
            decision = decision_map.get(pending.tool_call_id)
            if decision is None:
                # 未匹配 — 跳过（可能已被其他决策处理）
                continue

            if decision["approved"]:
                # 同意：设置 Future 结果
                if not pending.result.done():
                    pending.result.set_result({"approved": True})
                results.append(SubAgentApprovalDecisionResult(
                    tool_call_id=pending.tool_call_id,
                    approved=True,
                ))
            else:
                # 拒绝：设置 Future 异常
                reason = decision.get("reason", "Rejected by parent agent.")
                if not pending.result.done():
                    pending.result.set_exception(RuntimeError(reason))
                results.append(SubAgentApprovalDecisionResult(
                    tool_call_id=pending.tool_call_id,
                    approved=False,
                    reason=reason,
                ))

        # 清空待审批队列
        self._pending_approvals.clear()
        self._outbox_event.set()

        # 解除阻塞
        self._paused_event.set()

        return results

    def freeze_inputs(self) -> None:
        self._inbox.freeze()

    def stop(self) -> None:
        """请求终止；先唤醒所有等待点，由所属任务完成 finally。"""
        self._cancel_event.set()
        self._paused_event.set()
        self._wake_event.set()
        self._inbox.wake()

    def store_tool_result(self, prepared: PreparedToolResult) -> int:
        """把工具结果提交到内存History；普通子Agent最终停止时统一保存。"""
        index = self._history.add_message(prepared.message)
        if index < 0:
            prepared.abort()
            raise ValueError("Tool result has no matching call in the current History batch")
        prepared.mark_appended(index)
        for name in prepared.loaded_mod_names:
            self._history.record_mod_load(prepared.message.character_name, name)
        prepared.mark_persisted()
        if prepared.execution is not None:
            prepared.execution.history_index = index
            prepared.execution.result_message = prepared.message
        return index

    def load_history(self, history: History) -> None:
        """加载外部历史到子 Agent 循环中。"""
        self._history = history

    def ensure_media_identity(self) -> None:
        """Normalize child media only in memory; the original save timing owns I/O."""
        ensure_history_media_identity(self.history)

    def commit_media_description(
        self, expected_session_id: str, expected_history: History,
        media_id: str, description: str,
    ) -> bool:
        """Commit a verified description only to the still-current child instance."""
        if not description.strip():
            raise ValueError("A verified media description must not be empty")
        if self.session_id != expected_session_id or self.history is not expected_history:
            return False
        self.ensure_media_identity()
        try:
            block = find_history_media(self.history, media_id).block
        except HistoryMediaNotFoundError:
            return False
        if block.forward_result_verified and block.forward_result_content and block.forward_result_content.strip():
            return False
        block.forward_result_content = description
        block.forward_result_verified = True
        return True

    def save_history(self, session_id: str | Path) -> None:
        """将 History 实例以 easysave 多态序列化写入磁盘。"""
        from entity.typeref import make_config
        from util.history_storage import encode_history_for_storage
        path = Path(session_id)
        filesystem = self.app.get_system(IFileSystem)
        filesystem.mkdir(path.parent, parents=True, exist_ok=True)
        try:
            filesystem.save(HISTORY_KEY, make_config(path), encode_history_for_storage(self._history))
        except Exception as exc:
            logger.exception("Failed to save subagent history to %s: %s", path, exc)
            raise

    @property
    def completed(self) -> bool:
        return self._completed

    @property
    def terminated(self) -> bool:
        return self._terminated

    @property
    def round_active(self) -> bool:
        return self._round_active

    @property
    def feedback_event(self) -> asyncio.Event:
        return self._outbox_event

    @property
    def outbox(self) -> list[str]:
        """只读兼容视图；编排器应使用反馈记录接口。"""
        return self.get_outbox()

    @property
    def pending_approvals_info(self) -> list[SubAgentPendingApproval]:
        return [
            SubAgentPendingApproval(
                tool_call_id=p.tool_call_id,
                tool_name=p.name,
                arguments=p.arguments,
            )
            for p in self._pending_approvals
        ]

    # ── 内部方法 ─────────────────────────────────────────────────────

    def _maybe_inject_inbox(self) -> bool:
        """将已登记的 Inbox 消息追加到 History 并确认 APPENDED。"""
        reservation_id = f"subagent-inbox-{uuid.uuid4().hex}"
        deliveries = self._inbox.reserve_pending(reservation_id=reservation_id)
        if not deliveries:
            return False
        try:
            indexes: list[int] = []
            for delivery in deliveries:
                pending_message = delivery.payload
                index = self._append_user_blocks(pending_message.content, pending_message.character_name)
                self._inbox.mark_appended(delivery.sequence, index)
                indexes.append(index)
        except BaseException:
            self._inbox.release_reservation(reservation_id)
            raise
        for index in indexes:
            self._emit_user_feedback(index)
        return True

    async def flush_inbox(
        self, *, history_path: str | Path | None = None,
    ) -> ShutdownInputReport:
        """冻结后提交尚未进入 History 的 Inbox；history_path 为 None 时仅做内存结算（TaskAgent 场景）。"""
        self._inbox.freeze()
        reservation_id = f"subagent-shutdown-{uuid.uuid4().hex}"
        deliveries = self._inbox.reserve_shutdown(reservation_id=reservation_id)
        sequences: list[int] = []
        try:
            for delivery in deliveries:
                if delivery.history_index is None:
                    pending_message = delivery.payload
                    index = self._append_user_blocks(pending_message.content, pending_message.character_name)
                    self._inbox.mark_appended(delivery.sequence, index)
                sequences.append(delivery.sequence)
            if history_path is None:
                self._inbox.mark_ephemeral(sequences)
            else:
                self.save_history(history_path)
                self._inbox.mark_persisted(sequences)
        except BaseException:
            self._inbox.release_reservation(reservation_id)
            raise
        return self._inbox.buffer.shutdown_report()


    async def _cancel_tool_wait(self, task: asyncio.Future[Any]) -> None:
        await cancel_tool_wait(task, self._cancel_cleanup_tasks, self._runtime.record_failure)

    async def _queue_for_approval(self, tc: ToolCallRequest) -> PreparedToolResult:
        """将工具调用加入待审批队列并阻塞等待结果。

        子 Agent 进入暂停状态，直到父 Agent 通过 approve_tools() 审批。
        """
        from system.approval import (
            build_denied_tool_result,
            is_handsfree_mode,
            request_user_confirm,
        )

        if is_handsfree_mode(self._parent_session_id):
            # 脱手模式审批同样可中断：中断时取消审批任务并返回强制中断失败结果
            confirm_task = asyncio.ensure_future(request_user_confirm(
                session_id=self._parent_session_id,
                tool_name=tc.name,
                args=dict(tc.arguments) if tc.arguments else {},
                reason="Sub-agent initiated tool call",
                content=f"Sub-agent {tc.name} tool call",
            ))
            cancel_wait = asyncio.ensure_future(self._cancel_event.wait())
            try:
                done, _ = await asyncio.wait(
                    {confirm_task, cancel_wait}, return_when=asyncio.FIRST_COMPLETED,
                )
            except BaseException:
                await self._cancel_tool_wait(confirm_task)
                raise
            finally:
                cancel_wait.cancel()
            if confirm_task not in done:
                await self._cancel_tool_wait(confirm_task)
                return PreparedToolResult(
                    message=interrupted_tool_result(tc, self.current_character_agent, "approval")
                )
            result = confirm_task.result()
            if result.action in ("allow_once", "allow_always"):
                self._emit(
                    "approval_decision",
                    tool_call_id=tc.id,
                    tool_name=tc.name,
                    content="approved",
                )
                return await self._execute_approved_tool(tc)
            self._emit(
                "approval_decision",
                tool_call_id=tc.id,
                tool_name=tc.name,
                content=f"rejected: {result.deny_reason}",
            )
            return self._make_tool_msg(
                tc.id,
                build_denied_tool_result(result),
            )

        pending = PendingToolCall(tc)
        self._pending_approvals.append(pending)
        self._outbox_event.set()

        # 暂停
        self._paused_event.clear()

        # 推送 pending 事件到前端
        self._emit(
            "approval_pending",
            tool_call_id=tc.id,
            tool_name=tc.name,
            tool_args=dict(tc.arguments) if tc.arguments else {},
        )

        try:
            # 可中断等待：中断时取消审批 future，返回强制中断失败结果
            result_task = asyncio.ensure_future(pending.result)
            cancel_wait = asyncio.ensure_future(self._cancel_event.wait())
            try:
                done, _ = await asyncio.wait(
                    {result_task, cancel_wait}, return_when=asyncio.FIRST_COMPLETED,
                )
            except BaseException:
                await self._cancel_tool_wait(result_task)
                raise
            finally:
                cancel_wait.cancel()
            if result_task not in done:
                await self._cancel_tool_wait(result_task)
                return PreparedToolResult(
                    message=interrupted_tool_result(tc, self.current_character_agent, "approval")
                )
            result = result_task.result()
            # TODO: 修改过一次, 仍怀疑此处存在问题
            # approve_tools 对拒绝使用 set_exception，此处 result["approved"] 恒为 True
            self._emit(
                "approval_decision",
                tool_call_id=tc.id,
                tool_name=tc.name,
                content="approved",
            )
            return await self._execute_approved_tool(tc)
        except BaseException as exc:
            if requires_lifecycle_propagation(exc):
                raise
            if not isinstance(exc, Exception):
                raise
            # 仅捕获常规异常（含 approve_tools 的 RuntimeError 拒绝）；CancelledError/SystemExit 放行
            self._emit(
                "approval_decision",
                tool_call_id=tc.id,
                tool_name=tc.name,
                content=f"rejected: {exc}",
            )
            approval = ApprovalResult(
                action="deny",
                deny_reason=str(exc),
                denied_by="parent_agent",
            )
            return self._make_tool_msg(
                tc.id,
                build_denied_tool_result(approval),
            )

    async def _execute_approved_tool(self, tc: ToolCallRequest) -> PreparedToolResult:
        """Execute an approved typed tool and prepare its independent metadata."""
        # 沙箱隔离：拒绝授权清单之外的工具
        if tc.name not in self._allowed_tool_names:
            return self._make_tool_msg(
                tc.id,
                {
                    "success": False,
                    "error": (
                        f"Tool '{tc.name}' is not authorized for this sub-agent. "
                        f"Allowed tools: {sorted(self._allowed_tool_names)}"
                    ),
                },
            )

        # 记录申请时间（审批已在 _queue_for_approval 中完成，此处不计量审批耗时）
        start_mono: float = _time_module.monotonic()
        application_time_ms: int = int(_time_module.time() * 1000)
        application_time: str = format_unix_milliseconds(application_time_ms)

        timeout: int = self._ctx.tool_timeout
        invocation_start: float = start_mono
        invocation_start_offset_ms: int = 0
        execution: ToolExecution | None = None
        try:
            from system.application import Application
            tool_registry = Application.current().get_system(IToolRegistry)
            entry = tool_registry.get_tool(tc.name)
            if entry is None:
                return self._make_tool_msg(tc.id, {"error": f"Tool '{tc.name}' not found in registry"})

            # 工具集加载检查：未加载工具在执行前拦截（与执行期口径一致），
            # 文案与 Registry 的对象执行期检查保持一致；Registry 拦截仍作兜底。
            if not self.is_toolset_loaded(entry.toolset):
                return self._make_tool_msg(
                    tc.id,
                    {
                        "success": False,
                        "error": f"Tool '{tc.name}' belongs to toolset '{entry.toolset}' which is not loaded. Call LoadToolset with the toolset name first.",
                        "_toolset_not_loaded": True,
                        "_toolset": entry.toolset,
                    },
                )

            args: dict[str, Any] = dict(tc.arguments) if tc.arguments else {}
            args["_session_id"] = self.session_id

            current_subagent_loop.set(self)
            if entry.no_timeout:
                timeout = 0

            # 通过 registry.async_dispatch 执行，正确传递 ToolContext
            tool_ctx = ToolContext(
                loop=self,
                session_id=self.session_id,
                round_id=self.current_agentspace_round(self.current_character_agent),
                character_name=self._name,
                llm_profile=self._ctx.llm_profile,
            )
            tool = tool_registry.get_tool(tc.name)
            if tool is None:
                raise RuntimeError(f"Tool {tc.name!r} disappeared before dispatch")
            normalized_args = tool.ensure_arguments(args)
            execution = tool.create_execution(
                arguments=normalized_args, context=tool_ctx, tool_call_id=tc.id,
            )
            coro = tool_registry.async_dispatch(execution)

            invocation_start = _time_module.monotonic()
            invocation_start_offset_ms = int((invocation_start - start_mono) * 1000)

            # 可中断等待：同时响应中断、超时与正常完成
            dispatch_task = asyncio.ensure_future(coro)
            cancel_wait = asyncio.ensure_future(self._cancel_event.wait())
            timeout_task = asyncio.ensure_future(asyncio.sleep(timeout)) if timeout else None
            _done: set[asyncio.Task[Any]] | None = None
            try:
                if timeout_task is not None:
                    _done, _ = await asyncio.wait(
                        {dispatch_task, cancel_wait, timeout_task},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                else:
                    _done, _ = await asyncio.wait(
                        {dispatch_task, cancel_wait},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
            except BaseException:
                await self._cancel_tool_wait(dispatch_task)
                raise
            finally:
                cancel_wait.cancel()
                if timeout_task is not None:
                    timeout_task.cancel()
            done = _done
            if dispatch_task in done and not dispatch_task.cancelled():
                dispatched = dispatch_task.result()
                if not isinstance(dispatched, ToolExecution) or dispatched.result is None:
                    raise RuntimeError("Object tool dispatch did not return an execution result")
                execution = dispatched
                result = execution.result
            elif timeout_task is not None and timeout_task in done:
                # 超时：取消 dispatch，走既有 TimeoutError 分支
                await self._cancel_tool_wait(dispatch_task)
                raise asyncio.TimeoutError()
            else:
                # 中断：取消 dispatch，尽力 kill 子进程（run_command / run_python 登记的 Popen），
                # 返回强制中断失败结果
                await self._cancel_tool_wait(dispatch_task)
                from system.application import Application
                Application.current().get_system(ISandbox).kill_active(self.session_id)
                return PreparedToolResult(
                    message=interrupted_tool_result(tc, self.current_character_agent, "dispatch")
                )

            invocation_duration_ms: int = int((_time_module.monotonic() - invocation_start) * 1000)
            end_time_offset_ms: int = int((_time_module.monotonic() - start_mono) * 1000)

            return prepare_tool_result(
                result,
                tool_name=tc.name,
                application_time=application_time,
                application_time_ms=application_time_ms,
                approval_duration_ms=0,
                invocation_start_offset_ms=invocation_start_offset_ms,
                invocation_duration_ms=invocation_duration_ms,
                end_time_offset_ms=end_time_offset_ms,
                session_id=self.session_id,
                tool_call_id=tc.id,
                character_name=self.current_character_agent,
                input_injector=None,
                execution=execution,
            )
        except asyncio.TimeoutError:
            invocation_duration_ms = int((_time_module.monotonic() - invocation_start) * 1000)
            end_time_offset_ms = int((_time_module.monotonic() - start_mono) * 1000)
            return prepare_tool_result(
                error_output(f"Tool execution timed out ({timeout}s)", success=False),
                tool_name=tc.name,
                application_time=application_time,
                application_time_ms=application_time_ms,
                approval_duration_ms=0,
                invocation_start_offset_ms=invocation_start_offset_ms,
                invocation_duration_ms=invocation_duration_ms,
                end_time_offset_ms=end_time_offset_ms,
                session_id=self.session_id,
                tool_call_id=tc.id,
                character_name=self.current_character_agent,
                input_injector=None,
            )
        except BaseException as exc:
            if requires_lifecycle_propagation(exc):
                raise
            if not isinstance(exc, Exception):
                raise
            if execution is not None:
                execution.clear_body_result()
            invocation_duration_ms = int((_time_module.monotonic() - invocation_start) * 1000)
            end_time_offset_ms = int((_time_module.monotonic() - start_mono) * 1000)
            return prepare_tool_result(
                error_output(f"Tool execution failed: {exc}", success=False),
                tool_name=tc.name,
                application_time=application_time,
                application_time_ms=application_time_ms,
                approval_duration_ms=0,
                invocation_start_offset_ms=invocation_start_offset_ms,
                invocation_duration_ms=invocation_duration_ms,
                end_time_offset_ms=end_time_offset_ms,
                session_id=self.session_id,
                tool_call_id=tc.id,
                character_name=self.current_character_agent,
                input_injector=None,
            )
        finally:
            current_subagent_loop.set(None)

    @property
    def allowed_tool_names(self) -> set[str]:
        return set(self._allowed_tool_names)

    def get_effective_visible_tool_names(self) -> set[str]:
        """按当前口径（loaded ∩ scope ∩ check_fn）返回可见工具名集合。

        供 ShowTool 等外部查询复用；TaskAgentLoop 子类经虚分派自动叠加
        其 safe 过滤覆写，与其动态 LLM 调用点口径一致。
        """
        return {
            (d.get("function") or {}).get("name", "")
            for d in self._get_effective_tool_definitions()
        } - {""}

    def _maybe_record_tool_failure(
        self,
        tool_name: str,
        message: ToolResultMessage
        ) -> None:
        """Report explicit errors and the existing structured success=false contract."""
        is_failure = message.is_error
        summary: str | None = None
        for block in message.content:
            if not isinstance(block, StructuredDataBlock):
                continue
            if block.data.get("success") is False:
                is_failure = True
            candidate = block.data.get("error") or block.data.get("message")
            if summary is None and isinstance(candidate, str) and candidate.strip():
                summary = candidate
        if not is_failure:
            return
        summary = summary or message_to_plain_text(message).strip() or "Tool returned an error"
        max_len = 30000
        if len(summary) > max_len:
            summary = summary[:max_len] + "...(truncated)"
        self.append_feedback(f"[tool-failure] {tool_name}: {summary}")

    def _make_tool_msg(
        self,
        tool_call_id: str,
        content: JSONObject
        ) -> PreparedToolResult:
        return PreparedToolResult(message=make_tool_result_message(
            output_from_data(content),
            tool_call_id=tool_call_id,
            character_name=self.current_character_agent,
            call_meta=None,
        ))

