import json
import math
import re
from typing import * # type: ignore
import logging
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, StrictBool, field_validator, model_validator
from entity.puretype import (
    Role,
    JSONObject,
    MessageContent,
    SessionMessageDeletionResult,
    ToolCallMeta,
)
from entity.constant import (
    USER_CHARACTER_NAME, ALL_AGENTS_CHARACTER_REF_NAME, AUDIO_FORMAT_MIME_SUBTYPE,
    MOD_FIXATOR_START, MOD_FIXATOR_END,
    MOD_NAME_PATTERN, SESSION_MEDIA_ID_PATTERN,
    EMBEDDED_USER_MESSAGE_START, EMBEDDED_USER_MESSAGE_END, TOOL_CALL_META_PREFIX,
)
from util.templates import read_template
from util.tool_result_metadata import project_tool_result_time_metadata
from threading import Lock

logger = logging.getLogger(__name__)


def _validate_json_value(value: object, active_containers: set[int]) -> None:
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("JSON numbers must be finite")
        return
    if not isinstance(value, (list, dict)):
        raise TypeError("Structured data must contain only JSON values")
    identity = id(value)
    if identity in active_containers:
        raise ValueError("Structured data must not contain cycles")
    active_containers.add(identity)
    try:
        if isinstance(value, dict):
            for key, item in value.items():
                if not isinstance(key, str):
                    raise TypeError("JSON object keys must be strings")
                _validate_json_value(item, active_containers)
        else:
            for item in value:
                _validate_json_value(item, active_containers)
    finally:
        active_containers.remove(identity)


class MessageBlock(BaseModel):
    # NOTE: v1.5 field
    forward_result_content: str|None = Field(default=None, description="forward result content")

    def as_object(self) -> dict:
        raise NotImplementedError("Subclass must implement this method")


class TextBlock(MessageBlock):
    text: str = Field(description="The text of the block")

    def to_text(self) -> str:
        return self.text

    def as_object(self) -> dict[str, str]:
        return {"type": "text", "text": self.to_text()}


class StructuredDataBlock(MessageBlock):
    """Keep JSON data typed until the model or transport boundary."""

    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    data: JSONObject

    @field_validator("data", mode="before")
    @classmethod
    def _validate_data(cls, value: object) -> object:
        if not isinstance(value, dict):
            raise TypeError("Structured data must be a JSON object")
        _validate_json_value(value, set())
        return value

    def to_text(self) -> str:
        self._validate_data(self.data)
        return json.dumps(self.data, ensure_ascii=False, allow_nan=False)

    def as_object(self) -> dict[str, str]:
        return {"type": "text", "text": self.to_text()}


class ModTextBlock(TextBlock):
    """Complete guidance and its provenance share the same persistent object."""

    mod_name: str
    resource_session_id: str
    visible_characters: tuple[str, ...]

    def to_text(self) -> str:
        audience = ", ".join(self.visible_characters)
        return (
            f"Mod: {self.mod_name}\nResource main session: {self.resource_session_id}\n"
            f"Audience: {audience}\n\n{self.text}"
        )

    def is_visible_to(self, character_name: str) -> bool:
        return character_name in self.visible_characters

    def as_fixator_text(self) -> str:
        return f"{MOD_FIXATOR_START}\n{self.to_text()}\n{MOD_FIXATOR_END}"


class MediaBlock(MessageBlock):
    """持久媒体实例；wire format 只由具体媒体的 as_object 生成。"""

    media_id: str = ""
    send_multimodal: bool = True
    source_path: str | None = None
    source_tool_call_id: str | None = None
    forward_result_verified: bool = False


class ImageBlock(MediaBlock):
    image_url: str = Field(description="The url of the image")
    def as_object(self) -> dict:
        return {
            "type": "image_url",
            "image_url": {
                "url": self.image_url
            }
        }


class VideoBlock(MediaBlock):
    video_url: str = Field(description="The url of the video")
    def as_object(self) -> dict:
        return {
            "type": "video_url",
            "video_url": {
                "url": self.video_url
            }
        }


class AudioBlock(MediaBlock):
    data: str = Field(description="Base64-encoded audio data (no data URL prefix)")
    format: str = Field(description="Audio format suffix: wav, mp3")

    def as_object(self) -> dict:
        # NOTE: dashscope/qwen-omni 与小米 mimo 兼容接口要求 data 为完整 data URL；
        # MIME 子类型必须用标准类型（audio/mpeg），非标准的 audio/mp3 会被部分 provider 静默拒绝
        subtype = AUDIO_FORMAT_MIME_SUBTYPE.get(self.format, self.format)
        return {
            "type": "input_audio",
            "input_audio": {
                "data": f"data:audio/{subtype};base64,{self.data}",
                "format": self.format,
            }
        }


def validate_formal_blocks(blocks: object) -> None:
    """Validate existing instances without coercing or rebuilding their graph."""
    if not isinstance(blocks, (list, tuple)):
        raise TypeError("Formal content must be a block sequence")
    for block in blocks:
        if type(block) not in (
            TextBlock, ModTextBlock, StructuredDataBlock, ImageBlock, AudioBlock, VideoBlock,
        ):
            raise TypeError("Unsupported formal content block")
        if block.forward_result_content is not None and not isinstance(block.forward_result_content, str):
            raise TypeError("Invalid media description text")
        if isinstance(block, StructuredDataBlock):
            StructuredDataBlock._validate_data(block.data)
        if isinstance(block, TextBlock) and not isinstance(block.text, str):
            raise TypeError("Invalid formal text content")
        if isinstance(block, ModTextBlock):
            if not isinstance(block.mod_name, str) or re.fullmatch(MOD_NAME_PATTERN, block.mod_name) is None:
                raise ValueError("Invalid mod name")
            if not isinstance(block.resource_session_id, str) or not block.resource_session_id.strip():
                raise ValueError("Invalid mod resource owner")
            audience = block.visible_characters
            if (
                not isinstance(audience, tuple) or not audience
                or any(not isinstance(name, str) or not name.strip() for name in audience)
                or ALL_AGENTS_CHARACTER_REF_NAME in audience or len(set(audience)) != len(audience)
                or not block.text.strip()
            ):
                raise ValueError("Invalid mod content or audience")
        if isinstance(block, MediaBlock):
            if type(block.send_multimodal) is not bool or type(block.forward_result_verified) is not bool:
                raise TypeError("Media controls must be booleans")
            if not isinstance(block.media_id, str):
                raise TypeError("Media identity must be a string")
            if block.media_id and re.fullmatch(SESSION_MEDIA_ID_PATTERN, block.media_id) is None:
                raise ValueError("Invalid media identity")
            if block.source_path is not None and not isinstance(block.source_path, str):
                raise TypeError("Invalid media source path")
            if block.source_tool_call_id is not None and not isinstance(block.source_tool_call_id, str):
                raise TypeError("Invalid media tool call identity")
        if isinstance(block, ImageBlock) and (not isinstance(block.image_url, str) or not block.image_url.strip()):
            raise ValueError("Image content must not be empty")
        if isinstance(block, VideoBlock) and (not isinstance(block.video_url, str) or not block.video_url.strip()):
            raise ValueError("Video content must not be empty")
        if isinstance(block, AudioBlock):
            if not isinstance(block.data, str) or not block.data.strip() or block.data.startswith("data:"):
                raise ValueError("Audio content must be nonempty bare Base64")
            if not isinstance(block.format, str) or not block.format.strip():
                raise ValueError("Audio format must not be empty")


class EmbeddedUserMessage(BaseModel):
    """A user input carried by a tool result, without a new top-level turn."""

    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    role: Literal[Role.USER] = Role.USER
    character_name: str
    source: str
    timestamp: str
    content: list[MessageBlock]
    visible_characters: list[str] | None = None
    response_characters: list[str] | None = None

    @field_validator("content", mode="before")
    @classmethod
    def _validate_content(cls, value: object) -> object:
        if not isinstance(value, list):
            raise TypeError("Embedded user content must be a formal block list")
        validate_formal_blocks(value)
        return value

    def as_content_blocks(self) -> list[MessageBlock]:
        validate_formal_blocks(self.content)
        header = EMBEDDED_USER_MESSAGE_START.format(
            character_name=self.character_name, source=self.source, timestamp=self.timestamp,
            visible_characters=json.dumps(self.visible_characters, ensure_ascii=False),
            response_characters=json.dumps(self.response_characters, ensure_ascii=False),
        )
        return [TextBlock(text=header), *self.content, TextBlock(text=EMBEDDED_USER_MESSAGE_END)]


class BaseMessage(BaseModel):
    content: str|dict[str, Any]|list[MessageBlock] = Field(description="The content of the message")
    role: Role = Field(description="The role of the message")
    mod_fixators: list[ModTextBlock] = Field(default_factory=list)
    mod_keywords_processed: bool = False

    def get_content(self) -> str | dict[str, Any] | list[MessageBlock]:
        return self.content

    def get_message_suffix(self, current_character_agent: str | None = None) -> str | None:
        if self.role != Role.USER:
            return None
        parts = [
            block.as_fixator_text() for block in self.mod_fixators
            if current_character_agent is None or block.is_visible_to(current_character_agent)
        ]
        return "\n".join(parts) or None

    def as_content(self, current_character_agent: str, **kwargs) -> MessageContent | None:
        content = self._render_content(current_character_agent, **kwargs)
        suffix = self.get_message_suffix(current_character_agent)
        if suffix and content is not None:
            if isinstance(content, list):
                return [*content, {"type": "text", "text": suffix}]
            return f"{content}\n{suffix}"
        return content

    def _render_content(
        self,
        # 当前作为运行中的agent的角色
        current_character_agent: str,
        **kwargs
        ) -> MessageContent|None:
        '''
        将message转换为字符串或列表, 并合成必要的前缀后缀以及格式化

        Args:
            current_character_agent: 当前作为运行中的agent的角色
            kwargs: 格式化参数

        Returns:
            str|list: 转换后的字符串或列表
        '''
        content: str|dict[str, Any]|list[MessageBlock] = self.get_content()
        result: MessageContent|None = None
        # 当消息为纯文本时
        if isinstance(content, str):
            result = str(content)
            for key, value in kwargs.items():
                result = result.replace("{{" + key + "}}", str(value))
        # 当消息为字典时
        elif isinstance(content, dict):
            temp_dict = content.copy()
            temp_dict.update(kwargs)
            result = json.dumps(temp_dict, ensure_ascii=False)
        # 当消息含有多模态块时
        else:
            e = len(content)
            result = [None] * e # type: ignore
            for i in range(e):
                cur = content[i]
                if isinstance(cur, TextBlock):
                    temp = cur.as_object()
                    if not isinstance(cur, ModTextBlock):
                        for key, value in kwargs.items():
                            temp["text"] = temp["text"].replace("{{" + key + "}}", str(value))
                    result[i] = temp # type: ignore
                else:
                    result[i] = cur.as_object() # type: ignore
        return result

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
    def as_content(
        self,
        # 当前作为运行中的agent的角色
        current_character_agent: str,
        **kwargs
        ) -> str|list[dict[str, Any]]|None:
        '''
        如果不是当前角色的提示词, 被略过, 返回None
        '''
        if current_character_agent != self.character_name:
            return None
        return super().as_content(current_character_agent, **kwargs)


# TODO: 需要优化存储位置
_Role_Prefix_Template: str|None = None
_Identity_Prefix_Template: str|None = None


class FunctionCall(BaseModel):
    name: str = Field(description="The name of the function call")
    arguments: str = Field(description="The arguments of the function call")

    def as_object(self) -> dict:
        return {
            "name": self.name,
            "arguments": self.arguments
        }


class ToolCall(BaseModel):
    id: str = Field(description="The id of the tool call")
    type: str = Field("function", description="The type of the tool call")
    function: FunctionCall = Field(description="The function of the tool call")

    def as_object(self) -> dict:
        return {
            "id": self.id,
            "type": self.type,
            "function": self.function.as_object()
        }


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
    message_suffix: str|None = None
    '''
    消息后缀
    '''
    dynamic_message_suffix: str|None = None
    '''
    动态消息后缀
    '''

    # ----------------------------------------
    # v1 方法区域
    # ----------------------------------------
    def get_message_suffix(self, current_character_agent: str | None = None) -> str | None:
        parts = [self.message_suffix, super().get_message_suffix(current_character_agent)]
        return "\n".join(part for part in parts if part) or None

    def with_suffix(
        self, 
        message_suffix: str | None) -> "CharacterConversationMessage":
        """返回带新 message_suffix, dynamic_positive_suffix, dynamic_negative_suffix 的副本（不影响原对象）. """
        return self.model_copy(update={
            "message_suffix": message_suffix, 
            })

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

    def as_content(
        self,
        # 当前作为运行中的agent的角色
        current_character_agent: str,
        is_last_user_message: bool = False,
        *,
        template_reader: Callable[[str], str] | None = None,
        **kwargs
        ) -> MessageContent|None:
        '''
        获取角色对话消息的字符串内容, 如果不可见将被略过, 可见时将会对所有非消息接收者第一人称的消息都施加前缀修饰
        '''
        # 可见性前置检查 — 避免不可见消息的格式化开销
        if not self.is_visible_to(current_character_agent):
            return None

        is_self_current = self.character_name == current_character_agent

        # 非持久化注入的suffix
        non_persistent_injection_suffix = self.dynamic_message_suffix or "" if is_last_user_message else ""
        fixed_suffix = self.get_message_suffix(current_character_agent) or ""

        global _Role_Prefix_Template
        raw_message = self._render_content(current_character_agent, **kwargs)
        # 自身消息保留原前缀规则；正式user仍接收mod固着器。
        if is_self_current:
            mod_suffix = BaseMessage.get_message_suffix(self, current_character_agent)
            if mod_suffix and raw_message is not None:
                if isinstance(raw_message, list):
                    return [*raw_message, {"type": "text", "text": mod_suffix}]
                return f"{raw_message}\n{mod_suffix}"
            return raw_message
        # 如果前缀模板未加载, 则加载
        reader = read_template if template_reader is None else template_reader
        if _Role_Prefix_Template is None:
            _Role_Prefix_Template = reader("messages/role_prefix.txt")
        # 加载身份前缀模板（仅在最后一条消息前使用）
        if is_last_user_message:
            global _Identity_Prefix_Template
            if _Identity_Prefix_Template is None:
                _Identity_Prefix_Template = reader("messages/identity_prefix.txt")
        # 替换前缀模板中的占位符
        prefix = _Role_Prefix_Template
        response_characters = self.response_characters
        if response_characters:
            response_str = ", ".join(response_characters)
        else:
            response_str = "the current agent"
        prefix = prefix.replace("{{RESPONSE_CHARACTERS}}", response_str)
        prefix = prefix.replace("{{MESSAGE_SENDER}}", self.character_name)
        if self.visible_characters:
            prefix = prefix.replace("{{VISIBLE_CHARACTERS}}", f"{', '.join(self.visible_characters)} and the {USER_CHARACTER_NAME}")
        else:
            prefix = prefix.replace("{{VISIBLE_CHARACTERS}}", f"Just {USER_CHARACTER_NAME}")
        # 如果是最后一条用户消息, 在最前面加入身份声明
        if is_last_user_message:
            identity_line = _Identity_Prefix_Template.replace("{{CURRENT_CHARACTER}}", current_character_agent)
            prefix = identity_line + prefix
        # 当消息含有多模态块时
        if isinstance(raw_message, list):
            result: list[dict[str, Any]] = [{"type": "text", "text": f"{prefix}\n---\n"}]
            result.extend(raw_message)
            suffix = f"\n---\n{fixed_suffix}{non_persistent_injection_suffix}"
            if suffix.strip():
                result.append({"type": "text", "text": suffix})
            return result
        # 当消息为纯文本时
        else:
            return f"{prefix}\n---\n{raw_message}\n---\n{fixed_suffix}{non_persistent_injection_suffix}"


class ToolResultMessage(CharacterMessage):
    """A formal tool body, independent call metadata and embedded user inputs."""

    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    tool_call_id: str = Field(description="The id of the tool call")
    is_error: StrictBool
    call_meta: ToolCallMeta | None
    embedded_messages: list[EmbeddedUserMessage]

    @field_validator("content", mode="before")
    @classmethod
    def _validate_tool_content(cls, value: object) -> object:
        if not isinstance(value, list):
            raise TypeError("Tool content must be a formal block list")
        validate_formal_blocks(value)
        return value

    @field_validator("call_meta", mode="before")
    @classmethod
    def _validate_call_meta(cls, value: object) -> object:
        if value is not None and not isinstance(value, ToolCallMeta):
            raise TypeError("Tool metadata must be an existing ToolCallMeta")
        return value

    @field_validator("embedded_messages", mode="before")
    @classmethod
    def _validate_embedded_messages(cls, value: object) -> object:
        if not isinstance(value, list) or any(not isinstance(item, EmbeddedUserMessage) for item in value):
            raise TypeError("Embedded inputs must be existing EmbeddedUserMessage instances")
        return value

    @model_validator(mode="after")
    def _validate_tool_role(self) -> Self:
        if self.role != Role.TOOL:
            raise ValueError("Tool results must have the tool role")
        return self

    def get_content(self) -> list[MessageBlock]:
        if not isinstance(self.content, list):
            raise TypeError("Tool content must be a formal block list")
        validate_formal_blocks(self.content)
        blocks = list(self.content)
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

    def _render_content(self, current_character_agent: str, **kwargs) -> MessageContent | None:
        return [block.as_object() for block in self.get_content()]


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
        """返回过滤后对当前 agent 可见的原始 BaseMessage 对象列表. 

        由 ``BaseLLMClient.chat()`` 接收, 客户端在发送前自行转换格式. 
        """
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
                    msg.tool_calls = kept if kept else None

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
