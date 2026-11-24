"""The A1V1 History root and operations on its message graph."""

import logging
from collections.abc import Callable, Iterator
from threading import Lock

from pydantic import BaseModel, Field, PrivateAttr

from entity.puretype import Role, SessionMessageDeletionResult
from .messages import BaseMessage, CharacterConversationMessage, SystemStatusMessage, ToolResultMessage

logger = logging.getLogger(__name__)


class History(BaseModel):
    # ----------------------------------------
    # v1 字段区域
    # ----------------------------------------
    messages: list[BaseMessage] = Field(default_factory=list, description="The messages of the history")
    last_user_message: CharacterConversationMessage|None = Field(default=None, description="The last user message of the history")
    _io_locker: Lock = PrivateAttr(default_factory=Lock)

    # ----------------------------------------
    # v1 方法区域
    # ----------------------------------------
    def get_messages(self, *, current_character_agent: str) -> list[BaseMessage]:
        """Return the messages visible to the character in this request."""
        result: list[BaseMessage] = []
        for message in self.messages:
            if not message.is_visible_to(current_character_agent):
                continue
            result.append(message)
        return result

    def update_last_user_message(self) -> None:
        """重新计算并更新 last_user_message 缓存. """
        for message in reversed(self.messages):
            if isinstance(message, CharacterConversationMessage):
                if message.role == Role.USER:
                    self.last_user_message = message
                    return
        self.last_user_message = None

    def add_message(self, message: BaseMessage) -> int:
        with self._io_locker:
            if isinstance(message, CharacterConversationMessage):
                message.retain_call_positions()
            # ToolResultMessage 必须与对应 assistant 的 tool_calls 配对. 
            # 由于多个 tool result 会顺序追加, 不能只看 messages[-1], 
            # 需要从后向前找到最近一条包含该 tool_call_id 的 assistant 消息. 
            if isinstance(message, ToolResultMessage):
                if not self.messages:
                    logger.warning(
                        "ToolResultMessage id=%s added to empty history, skipping",
                        message.tool_call_id,
                    )
                    return -1
                matched = False
                for last in reversed(self.messages):
                    if isinstance(last, CharacterConversationMessage) and last.tool_calls:
                        if any(tc.id == message.tool_call_id for tc in last.tool_calls):
                            matched = True
                            break
                if not matched:
                    logger.warning(
                        "ToolResultMessage id=%s does not match any assistant tool_calls, skipping",
                        message.tool_call_id,
                    )
                    return -1
            self.messages.append(message)
            self.update_last_user_message()
            return len(self.messages) - 1

    def insert_message(
        self,
        message: BaseMessage,
        index: int
        ) -> bool:
        with self._io_locker:
            if index < 0 or index > len(self.messages):
                return False
            self.messages.insert(index, message)
            self.update_last_user_message()
            return True

    def remove_message(self, index: int) -> bool:
        with self._io_locker:
            if index < 0 or index >= len(self.messages):
                return False
            self.messages.pop(index)
            self.update_last_user_message()
            return True

    def remove_message_with_pairing(self, index: int) -> SessionMessageDeletionResult:
        """删除指定索引的消息，处理 tool_calls/tool_results 配对联动。

        - CharacterConversationMessage (assistant)：整条删除 + 从后向前删除其所有
          tool_calls 对应的 ToolResultMessage
        - ToolResultMessage：删除该消息 + 找到对应 assistant 消息，从中移除匹配
          tool_call_id 的 ToolCall 条目（全移除后置 None）
        - 不允许删除 user 消息和 SystemStatusMessage

        返回稳定的 ``SessionMessageDeletionResult``，包含 ``deleted``、
        ``removed_indices``、``remaining_count`` 以及可选的 ``error`` 字段。
        """
        removed_indices: list[int] = []
        with self._io_locker:
            if index < 0 or index >= len(self.messages):
                return SessionMessageDeletionResult(
                    deleted=False,
                    error="index out of range",
                )

            target = self.messages[index]

            # 类型校验：拒绝 user 和 SystemStatusMessage
            if target.role == Role.USER:
                return SessionMessageDeletionResult(
                    deleted=False,
                    error="cannot delete user message",
                )
            if isinstance(target, SystemStatusMessage):
                return SessionMessageDeletionResult(
                    deleted=False,
                    error="cannot delete system status message",
                )

            if isinstance(target, CharacterConversationMessage) and target.role == Role.ASSISTANT:
                # assistant 消息：整条删除 + 级联删除对应 tool results
                if target.tool_calls:
                    # 收集所有 tool_call_id
                    tool_call_ids: set[str] = {tc.id for tc in target.tool_calls}
                    # 从后向前找到并删除对应的 ToolResultMessage
                    for i in range(len(self.messages) - 1, index, -1):
                        msg = self.messages[i]
                        if isinstance(msg, ToolResultMessage) and msg.tool_call_id in tool_call_ids:
                            self.messages.pop(i)
                            removed_indices.append(i)
                # 删除 assistant 消息本身
                self.messages.pop(index)
                removed_indices.append(index)

            elif isinstance(target, ToolResultMessage):
                # tool result 消息：删除 + 从对应 assistant 移除匹配 tool_call
                target_tool_call_id = target.tool_call_id
                # 从后向前找到对应的 assistant 消息（含此 tool_call_id 的最近一条）
                for i in range(index - 1, -1, -1):
                    msg = self.messages[i]
                    if isinstance(msg, CharacterConversationMessage) and msg.tool_calls:
                        if any(tc.id == target_tool_call_id for tc in msg.tool_calls):
                            # 移除匹配的 tool_call 条目
                            kept = [tc for tc in msg.tool_calls if tc.id != target_tool_call_id]
                            msg.tool_calls = kept if kept else None
                            msg.retain_call_positions()
                            break
                # 删除 tool result 消息
                self.messages.pop(index)
                removed_indices.append(index)

            else:
                # 其他非 user/assistant/tool 类型消息：整条删除
                self.messages.pop(index)
                removed_indices.append(index)

        # 锁外执行配对清理和缓存更新（避免非重入锁死锁）
        self.remove_unpaired_tool_calls()
        self.update_last_user_message()

        return SessionMessageDeletionResult(
            deleted=True,
            removed_indices=sorted(removed_indices),
            remaining_count=len(self.messages),
        )

    def remove_unpaired_tool_calls(self) -> None:
        """移除所有没有对应 ToolResultMessage 的 tool_calls. 

        某 assistant 消息的 tool_calls 被全部剔除后置为 None, 
        避免向 LLM 发送空 tool_calls 数组. 
        """
        with self._io_locker:
            result_ids: set[str] = {
                msg.tool_call_id
                for msg in self.messages
                if isinstance(msg, ToolResultMessage)
            }
            for msg in self.messages:
                if isinstance(msg, CharacterConversationMessage) and msg.tool_calls:
                    kept = [
                        tc for tc in msg.tool_calls
                        if tc.id in result_ids
                    ]
                    if len(kept) != len(msg.tool_calls):
                        msg.tool_calls = kept if kept else None
                        msg.retain_call_positions()

    def at_message(self, message: BaseMessage) -> int:
        with self._io_locker:
            return self.messages.index(message)

    def get_message(self, index: int) -> BaseMessage:
        with self._io_locker:
            return self.messages[index]

    @property
    def count(self) -> int:
        with self._io_locker:
            return len(self.messages)

    def iter_messages(self) -> Iterator[BaseMessage]:
        """只读迭代消息列表（返回快照副本的迭代器）. """
        with self._io_locker:
            return iter(list(self.messages))

    def set_message(
        self,
        index: int,
        message: BaseMessage
        ) -> None:
        """替换指定索引的消息. """
        with self._io_locker:
            if index < 0 or index >= len(self.messages):
                return
            self.messages[index] = message
            self.update_last_user_message()

    def replace_range(
        self,
        start: int,
        end: int,
        replacements: list[BaseMessage]
        ) -> None:
        """用 replacements 整体替换半开区间 [start, end) 的消息.

        调用方负责保持 tool_calls/tool_result 配对完整；本方法不做配对校验.
        """
        with self._io_locker:
            if start < 0 or end > len(self.messages) or start > end:
                raise IndexError(
                    f"replace_range out of bounds: start={start} end={end} count={len(self.messages)}"
                )
            self.messages[start:end] = replacements
            self.update_last_user_message()

    def truncate_to(self, index: int) -> None:
        """截断消息列表到指定索引（保留 messages[:index]）. """
        with self._io_locker:
            self.messages = self.messages[:index]
            self.update_last_user_message()

    def truncate_from(self, index: int) -> None:
        """截断消息列表从指定索引开始（保留 messages[index:], 丢弃 messages[:index]）. """
        with self._io_locker:
            self.messages = self.messages[index:]
            self.update_last_user_message()

    def clear_messages(self) -> None:
        """清空全部消息. """
        with self._io_locker:
            self.messages.clear()
            self.update_last_user_message()

    def remove_last_message(self) -> BaseMessage | None:
        """弹出并返回最后一条消息；列表为空时返回 None. """
        with self._io_locker:
            if not self.messages:
                return None
            msg = self.messages.pop()
            self.update_last_user_message()
            return msg

    def find_last_user_message_index(self, count: int = 1) -> int | None:
        """返回从后往前第 count 条 Role.USER 消息的索引. 

        count=1 返回最后一条 user 消息的索引, 不存在时返回 None. 
        """
        with self._io_locker:
            user_indices = [i for i, m in enumerate(self.messages) if m.role == Role.USER]
            if not user_indices or count < 1 or count > len(user_indices):
                return None
            return user_indices[-count]

    def find_last_message(
        self,
        predicate: Callable[[BaseMessage], bool],
    ) -> tuple[int, BaseMessage] | tuple[int, None]:
        """从后向前查找第一条满足 predicate 的消息, 返回 (index, message). 

        未找到时返回 (-1, None). 
        """
        with self._io_locker:
            for i in range(len(self.messages) - 1, -1, -1):
                msg = self.messages[i]
                if predicate(msg):
                    return (i, msg)
            return (-1, None)
