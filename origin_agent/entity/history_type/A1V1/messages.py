"""History A1V1 and its formal message types."""

from __future__ import annotations
import json
from typing import * # type: ignore

from pydantic import BaseModel, ConfigDict, Field, InstanceOf, PrivateAttr, StrictBool

from entity.constant import ALL_AGENTS_CHARACTER_REF_NAME, TOOL_CALL_META_PREFIX
from entity.content_block import MessageBlock
from entity.context_extension import ContextExtensionBlock, render_context_extension_blocks
from entity.history_type.v1.blocks import AudioBlock, ImageBlock, MediaBlock, TextBlock, VideoBlock
from entity.history_type.v2.blocks import ModTextBlock
from entity.history_type.v3.blocks import EmbeddedUserMessage, FormalBlock, StructuredDataBlock
from entity.puretype import (
    AssistantContent, CallPosition, JSONObject, PresentedAssistantContent, ReasoningPart,
    Role, ToolCallMeta, ToolCallRequest,
)
from util.assistant_content import answer_text, reasoning_text
from util.tool_result_metadata import project_tool_result_time_metadata


class BaseMessage(BaseModel):
    content: list[FormalBlock] | PresentedAssistantContent | AssistantContent = Field(description="The content of the message")
    role: Role = Field(description="The role of the message")
    mod_fixators: list[ModTextBlock] = Field(default_factory=list)
    mod_keywords_processed: bool = False

    def get_content(self) -> str | dict[str, Any] | list[MessageBlock]:
        """Project the message body, shallow-copying stored formal block lists."""
        content = self.content
        if isinstance(content, PresentedAssistantContent):
            return content.presentation
        if isinstance(content, AssistantContent):
            return answer_text(content)
        if isinstance(content, list):
            return cast(list[MessageBlock], content)
        raise TypeError("Unsupported stored message content")

    def get_message_suffix(self, current_character_agent: str | None = None) -> str | None:
        if self.role != Role.USER:
            return None
        parts = [
            block.as_fixator_text() for block in self.mod_fixators
            if current_character_agent is None or block.is_visible_to(current_character_agent)
        ]
        return "\n".join(parts) or None

    def is_visible_to(self, current_character_agent: str) -> bool:
        """纯可见性判断, 无副作用. """
        return True


class SystemStatusMessage(BaseMessage):
    @override
    def is_visible_to(self, current_character_agent: str) -> bool:
        """系统状态消息对所有角色都不可见. """
        return False


class CharacterMessage(BaseMessage):
    character_name: str = Field(description="The character name of the message")

    def is_visible_to(self, current_character_agent: str) -> bool:
        # 角色作用域消息默认仅对自身可见
        return self.character_name == current_character_agent


class CharacterSystemMessage(CharacterMessage):
    """A system instruction scoped to one character."""


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: JSONObject | str

    @classmethod
    def from_request(cls, request: ToolCallRequest) -> "ToolCall":
        return cls(id=request.id, name=request.name, arguments=request.arguments)

    def arguments_text(self) -> str:
        return self.arguments if isinstance(self.arguments, str) else json.dumps(self.arguments, ensure_ascii=False, allow_nan=False)


class CharacterConversationMessage(CharacterMessage):
    # ----------------------------------------
    # v1字段区域
    # ----------------------------------------
    '''
    角色对话消息, 始终被消息的发起者和用户可见, 其余agent可见性由字段控制
    '''
    reasoning: str|None = None
    '''
    思考内容
    '''
    visible_characters: list[str]|None = None
    '''
    可见角色列表, 为空时仅用户和自己可见
    '''
    response_characters: list[str]|None = None
    '''
    需要响应的角色列表, 为空时表示所有角色都需要响应
    '''
    tool_calls: list[ToolCall]|None = None
    '''
    工具调用列表
    '''
    message_suffix: list[ContextExtensionBlock] = Field(default_factory=list, description="固着器上下文扩展")
    dynamic_message_suffix: list[ContextExtensionBlock] = Field(default_factory=list, description="动态上下文扩展")

    _display_stream_id: str | None = PrivateAttr(default=None)

    def get_reasoning(self) -> str | None:
        return self.reasoning if self.reasoning is not None or not isinstance(self.content, AssistantContent) else reasoning_text(self.content)

    def retain_call_positions(self) -> None:
        """Remove references to calls removed by admission or pairing cleanup."""
        content = self.content
        if not isinstance(content, AssistantContent):
            return
        kept = {call.id for call in self.tool_calls or ()}
        parts = [part for part in content.parts if not isinstance(part, CallPosition) or part.call_id in kept]
        if len(parts) != len(content.parts):
            while parts and isinstance(parts[-1], ReasoningPart):
                parts.pop()
            self.content = content.model_copy(update={"parts": parts})

    # ----------------------------------------
    # v1 方法区域
    # ----------------------------------------
    @property
    def display_stream_id(self) -> str | None:
        return self._display_stream_id

    def bind_display_stream_id(self, stream_id: str) -> None:
        """Bind the originating display stream for the lifetime of this message."""
        if self.role != Role.ASSISTANT or not stream_id:
            raise ValueError("A non-empty display stream ID requires an assistant message")
        if self._display_stream_id is not None and self._display_stream_id != stream_id:
            raise ValueError("Assistant message already belongs to a different display stream")
        self._display_stream_id = stream_id

    def get_message_suffix(self, current_character_agent: str | None = None) -> str | None:
        parts = (
            render_context_extension_blocks(self.message_suffix, fixed=True),
            super().get_message_suffix(current_character_agent),
        )
        return "\n".join(part for part in parts if part) or None

    def get_dynamic_message_suffix(self) -> str | None:
        return render_context_extension_blocks(self.dynamic_message_suffix, fixed=False)

    def is_visible_to(self, current_character_agent: str) -> bool:
        # 自己始终可见
        if self.character_name == current_character_agent:
            return True
        # visible_characters 为空/None 时仅自己可见 — 非自身角色不可见
        if not self.visible_characters:
            return False
        # 显式列表检查（含 all-agents 通配）
        return (current_character_agent in self.visible_characters or
                ALL_AGENTS_CHARACTER_REF_NAME in self.visible_characters)


class ToolResultMessage(CharacterMessage):
    """A formal tool body, independent call metadata and embedded user inputs."""

    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    role:               Literal[Role.TOOL] = Role.TOOL # type: ignore
    content:            list[FormalBlock] # type: ignore
    tool_call_id:       str = Field(min_length=1, description="The id of the tool call")
    is_error:           StrictBool
    call_meta:          InstanceOf[ToolCallMeta] | None
    embedded_messages:  list[InstanceOf[EmbeddedUserMessage]]

    def get_content(self) -> list[MessageBlock]:
        blocks: list[MessageBlock] = list(self.content)
        if self.call_meta is not None:
            # 只投影正式元信息副本，不解释业务正文中的同名字段。
            projected = project_tool_result_time_metadata({
                "_meta": self.call_meta.model_dump(mode="json"),
            })
            blocks.append(TextBlock(text=TOOL_CALL_META_PREFIX + json.dumps(
                projected["_meta"], ensure_ascii=False, allow_nan=False,
            )))
        for message in self.embedded_messages:
            blocks.extend(message.as_content_blocks())
        return blocks

