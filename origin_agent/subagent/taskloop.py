"""一次性任务 Agent 的 LLM 调用 + 工具执行循环。

继承 ``SubAgentLoop``，覆写终止行为：
- LLM 产出纯文本回复时立即终止（不等待 ``_wake_event``）
- Stop and report feedback at the global tool-loop limit
- 无系统提示词
- 无持久化、无历史保存
"""

from __future__ import annotations

from interface.cron_router import ICronRouter
from interface.runtime_system import IRuntimeSystem
from interface.tool_registry import IToolRegistry

import json
import logging
from typing import * # type: ignore

from entity.puretype import LLMResponse, ToolAvailability, ToolDangerLevel
from entity.constant import USER_CHARACTER_NAME
from entity.messages import (
    CharacterConversationMessage,
    FunctionCall,
    ToolResultMessage,
    ToolCall as HistoryToolCall,
)
from entity.puretype import Role
from entity.puretype import LLMProfile, SubRuntimeContext
from system.llm_clients import LLMClientScope
from entry.tool_post_dispatch import PreparedToolResult
from entry.base_agent_loop import ToolContext, UserMessage
from entry.agent_support.multimodal import prepare_tool_media_request
from subagent.loop import SubAgentLoop, format_user_message
from entry.tool_executor import _interrupted_result
from system.lifecycle import requires_lifecycle_propagation

logger = logging.getLogger(__name__)


class TaskAgentLoop(SubAgentLoop):
    """一次性任务 Agent — 完成即终止，不等待唤醒。

    与 ``SubAgentLoop`` 的核心差异：
    - 无系统提示词（``_build_system_prompt`` 返回空列表）
    - LLM 产出纯文本时设 ``_completed=True`` 并 return（不 await ``_wake_event``）
    - Set ``_completed=True`` and report feedback at the global tool-loop limit
    """

    def _build_system_prompt(self, *, profile: LLMProfile | None) -> list[str]:
        """taskagent 无系统提示词。"""
        return []

    def get_tool_availability_scope(self) -> ToolAvailability:
        return ToolAvailability.TASKAGENT

    def _is_task_tool_authorized(self, name: str) -> bool:
        """检查工具是否满足临时Agent的完整授权交集。"""
        if name not in self._allowed_tool_names:
            return False
        from system.application import Application
        tool_registry = Application.current().get_system(IToolRegistry)
        entry = tool_registry.get_tool(name)
        if entry is None:
            return False
        if entry.toolset not in self._loaded_toolsets:
            return False
        if (entry.availability & ToolAvailability.TASKAGENT) == 0:
            return False
        return entry.danger_level == ToolDangerLevel.safe

    def _get_effective_tool_definitions(self) -> list[dict[str, Any]]:
        """返回已加载工具集内同时满足 TASKAGENT 与 safe 的定义。"""
        definitions = super()._get_effective_tool_definitions()
        return [
            definition
            for definition in definitions
            if self._is_task_tool_authorized(
                (definition.get("function") or {}).get("name", "")
            )
        ]

    async def run(
        self,
        initial_prompt: str,
        user_name: str,
        message_type: str
        ) -> None:
        """taskagent 主循环 — 纯文本回复即终止。"""
        from system.application import Application
        _cron = Application.current().get_system(ICronRouter)
        _cron.register(self.session_id, self)
        active_round_id = self.begin_agentspace_round(self.current_character_agent)
        postprocessing = False
        scope = LLMClientScope(self._runtime, owner=f"taskagent:{self.session_id}")
        primary_error: BaseException | None = None
        try:
            client = scope.get_client(self._ctx.llm_profile)
            # 初始 prompt 也先进入可追踪 Inbox；临时Agent关闭时只做内存交接。
            _main_name = Application.current().get_system(IRuntimeSystem).main_agent_character_name
            initial_character_name = (
                USER_CHARACTER_NAME if message_type == "user_direct"
                else (self._parent_character_agent or _main_name)
            )
            self._inbox.put(UserMessage(
                content=format_user_message(user_name, message_type, initial_prompt),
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
                turn += 1
                self._round_active = True

                await self.prepare_mod_context()
                messages = self._build_history_messages(profile=self._ctx.llm_profile)
                prepared_request = await prepare_tool_media_request(
                    messages,
                    ToolContext(
                        loop=self, session_id=self.session_id, round_id=active_round_id,
                        character_name=self.current_character_agent, llm_profile=self._ctx.llm_profile,
                    ),
                    last_user_message=self._history.last_user_message,
                )
                tools = self._get_effective_tool_definitions()
                resp: LLMResponse = await client.chat(
                    prepared_request.messages, tools, character=self.current_character_agent,
                    last_user_message=prepared_request.last_user_message,
                )

                if self._cancel_event.is_set():
                    return

                reasoning_text = resp.reasoning_content

                if not resp.tool_calls:
                    # 纯文本回复 — taskagent 终止
                    text = resp.content or ""
                    assistant_msg = CharacterConversationMessage(
                        role=Role.ASSISTANT,
                        character_name=self.current_character_agent,
                        content=text,
                        reasoning=reasoning_text,
                    )
                    self._history.add_message(assistant_msg)
                    self.append_feedback(text)
                    self._emit("assistant", content=text, reasoning=reasoning_text,
                               character_name=self.current_character_agent)
                    self._completed = True
                    self._round_active = False
                    return

                # 推送 assistant 文本（若与 tool_calls 同帧）
                if resp.content:
                    self._emit("assistant", content=resp.content, reasoning=reasoning_text,
                               character_name=self.current_character_agent)

                batch = self.app.get_system(IToolRegistry).plan_tool_batch(resp.tool_calls)
                resp = resp.model_copy(update={"tool_calls": batch.accepted})

                # 存储带 tool_calls 的 assistant 消息
                tool_calls_data: list[HistoryToolCall] = [
                    HistoryToolCall(
                        id=tc.id,
                        type="function",
                        function=FunctionCall(
                            name=tc.name,
                            arguments=json.dumps(tc.arguments, ensure_ascii=False),
                        ),
                    )
                    for tc in resp.tool_calls
                ]
                assistant_msg = CharacterConversationMessage(
                    role=Role.ASSISTANT,
                    character_name=self.current_character_agent,
                    content=resp.content or "",
                    tool_calls=tool_calls_data,
                    reasoning=reasoning_text,
                )
                self._history.add_message(assistant_msg)

                # 处理工具调用：完整授权交集内直接执行，其余直接拒绝且不进入审批。
                committed_tool_ids: set[str] = set()
                try:
                    _executed_tool_msgs: list[PreparedToolResult] = []
                    for i, tc in enumerate(resp.tool_calls):
                        if self._cancel_event.is_set():
                            for remaining in resp.tool_calls[i:]:
                                self._history.add_message(_interrupted_result(
                                    remaining, self.current_character_agent, "pending",
                                ))
                            return

                        self._emit(
                            "tool_call",
                            tool_call_id=tc.id,
                            tool_name=tc.name,
                            tool_args=dict(tc.arguments) if tc.arguments else {},
                        )

                        if self._is_task_tool_authorized(tc.name):
                            prepared = await self._execute_approved_tool(tc)
                        else:
                            prepared = self._make_tool_msg(
                                tc.id,
                                {
                                    "success": False,
                                    "error": (
                                        f"Tool '{tc.name}' is not authorized for this "
                                        "task agent. Allowed tools must belong to a loaded "
                                        "toolset, include TASKAGENT availability, and have "
                                        "safe danger level."
                                    ),
                                },
                            )

                        self.store_tool_result(prepared)
                        committed_tool_ids.add(tc.id)
                        postprocessing = True
                        effect = await self._tool_postprocessor.after_committed(prepared, self.get_sink())
                        postprocessing = False
                        tool_msg = prepared.message
                        if effect.stop_current_round or effect.loop_replaced:
                            self.complete_unexecuted_tool_calls(
                                resp.tool_calls, committed_tool_ids,
                                self.current_character_agent, "postprocess",
                            )
                            if effect.completion_message:
                                self._history.add_message(CharacterConversationMessage(
                                    role=Role.ASSISTANT, character_name=self.current_character_agent,
                                    content=effect.completion_message,
                                ))
                                self.append_feedback(effect.completion_message)
                            self._completed = True
                            self._round_active = False
                            return
                        self._maybe_record_tool_failure(tc.name, tool_msg)

                        messages.append(tool_msg)
                        _executed_tool_msgs.append(prepared)

                    # 延迟注入 follow_up 消息
                    for tm in _executed_tool_msgs:
                        for fu_msg in tm.follow_up_messages:
                            self._history.add_message(fu_msg)
                        tm.follow_up_messages.clear()
                except BaseException as exc:
                    must_propagate = postprocessing or requires_lifecycle_propagation(exc) or not isinstance(exc, Exception)
                    logger.exception(
                        "TaskAgent tool loop failed | session=%s", self.session_id,
                    )
                    _assistant_ids = {t.id for t in resp.tool_calls}
                    _executed_ids = committed_tool_ids | {
                        m.tool_call_id
                        for m in self._history.iter_messages()
                        if isinstance(m, ToolResultMessage) and m.tool_call_id in _assistant_ids
                    }
                    for tc in resp.tool_calls:
                        if tc.id in _executed_ids:
                            continue
                        self._history.add_message(_interrupted_result(
                            tc, self.current_character_agent, "unexpected",
                        ))
                    if must_propagate:
                        raise
                    return

                self._round_active = False
                self._maybe_inject_inbox()

            # 达到本次检查的全局工具循环上限
            self.append_feedback("[taskagent] Max tool turns reached.")
            self._completed = True
            self._round_active = False
            logger.warning(
                "TaskAgent reached max tool turns | session=%s turns=%d",
                self.session_id, max_tool_turns,
            )

        except BaseException as exc:
            primary_error = exc
            if postprocessing or requires_lifecycle_propagation(exc) or not isinstance(exc, Exception):
                raise
            logger.exception("TaskAgentLoop error for session=%s: %s", self.session_id, exc)
        finally:
            failures: list[BaseException] = []
            try:
                scope.close()
            except BaseException as error:
                failures.append(error)
            try:
                self.end_agentspace_round(self.current_character_agent, active_round_id)
            except BaseException as error:
                if all(error is not item for item in failures):
                    failures.append(error)
            try:
                _cron.unregister(self.session_id)
            except BaseException as error:
                if all(error is not item for item in failures):
                    failures.append(error)
            self._terminated = True
            self._outbox_event.set()
            if failures:
                if primary_error is not None and all(primary_error is not item for item in failures):
                    failures.insert(0, primary_error)
                if len(failures) == 1:
                    raise failures[0]
                raise BaseExceptionGroup("Task-Agent run and cleanup failed", failures) from None
