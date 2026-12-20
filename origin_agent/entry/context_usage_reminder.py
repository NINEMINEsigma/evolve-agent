"""工具结果的上下文占用监听与内嵌提醒生成。

监听器只保存进程内阈值触发状态，不写独立存储。每个角色越过阈值一次后，
只在测量失效、继续会话切换或明确复位时重新允许触发。
"""

from __future__ import annotations

import logging
from datetime import datetime

from entity.constant import (
    CONTEXT_USAGE_REMINDER_SOURCE,
    CONTEXT_USAGE_REMINDER_TEMPLATE,
    CONTEXT_USAGE_REMINDER_THRESHOLDS,
    SYSTEM_CHARACTER_NAME,
)
from entity.error import LifecycleFailure
from entity.history_type import EmbeddedUserMessage, TextBlock
from entity.puretype import LLMProfile
from entry.context_budget import effective_context_limit
from system.templates import read_template

logger = logging.getLogger(__name__)


class ContextUsageReminderListener:
    """监听工具结果时的最近上下文测量，按阈值生成一次嵌入用户消息。"""

    def __init__(self) -> None:
        # (session_id, character_name) → 当前周期内已触发的最高百分比阈值。
        self._notified_percent: dict[tuple[str, str], int] = {}

    def clear(self) -> None:
        """清空全部触发状态，用于测量失效、会话切换与用量交接。"""
        self._notified_percent.clear()

    def observe_tool_result(
        self,
        *,
        session_id: str,
        character_name: str,
        prompt_tokens: int,
        llm_profile: LLMProfile | None,
        tool_name: str,
        tool_call_id: str,
    ) -> list[EmbeddedUserMessage]:
        """返回本次新越过阈值对应的内嵌提醒；无新越过时返回空列表。"""
        key = (session_id, character_name)
        if llm_profile is None:
            return []
        if prompt_tokens <= 0:
            # 压缩、编辑或旋转后测量被清空/替换时，重新允许后续再次触发。
            self._notified_percent.pop(key, None)
            return []
        max_context_tokens = effective_context_limit(llm_profile)
        crossed = [
            threshold for threshold in CONTEXT_USAGE_REMINDER_THRESHOLDS
            if prompt_tokens * 100 >= threshold * max_context_tokens
        ]
        if not crossed:
            self._notified_percent.pop(key, None)
            return []
        previous = self._notified_percent.get(key, 0)
        newly_crossed = [threshold for threshold in crossed if threshold > previous]
        # 用量回落到较低阈值时同步下降状态，之后再次越过仍会重新提醒。
        self._notified_percent[key] = crossed[-1]
        if not newly_crossed:
            return []

        template = read_template(CONTEXT_USAGE_REMINDER_TEMPLATE)
        if not template:
            raise LifecycleFailure("Context usage reminder template is unavailable")
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        used_percent = prompt_tokens * 100 // max_context_tokens
        remaining_tokens = max_context_tokens - prompt_tokens
        reminders: list[EmbeddedUserMessage] = []
        for threshold in newly_crossed:
            text = (
                template
                .replace("{{prompt_tokens}}", str(prompt_tokens))
                .replace("{{max_context_tokens}}", str(max_context_tokens))
                .replace("{{used_percent}}", str(used_percent))
                .replace("{{threshold_percent}}", str(threshold))
                .replace("{{remaining_tokens}}", str(remaining_tokens))
            )
            reminders.append(EmbeddedUserMessage(
                character_name=SYSTEM_CHARACTER_NAME,
                source=CONTEXT_USAGE_REMINDER_SOURCE,
                timestamp=timestamp,
                content=[TextBlock(text=text)],
                visible_characters=[character_name],
            ))
            logger.info(
                "Context usage reminder attached | session=%s character=%s tool=%s tool_call_id=%s "
                "threshold=%d%% prompt_tokens=%d max_context_tokens=%d",
                session_id, character_name, tool_name, tool_call_id, threshold,
                prompt_tokens, max_context_tokens,
            )
        return reminders
