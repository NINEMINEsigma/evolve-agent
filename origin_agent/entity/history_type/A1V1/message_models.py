"""Current History message schema and operations."""

import re
from collections.abc import Callable, Collection, Iterator
from enum import StrEnum
from threading import Lock
from typing import Annotated, ClassVar, Literal, TypeGuard

from pydantic import BaseModel, ConfigDict, Field, JsonValue, PrivateAttr, field_validator

from entity.constant import ALL_AGENTS_CHARACTER_REF_NAME, CONTEXT_EXTENSION_TAG_PATTERN
from entity.puretype import MediaPolicy, Role, SessionMessageDeletionResult


class IHistoryData(BaseModel):
    # 只共用数据校验配置，不在基类中定义消息正文或角色。
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


# Role 是协议层角色；kind 区分实际数据类型。同为 system 的提示词和状态不能互换。


class ExtensionMode(StrEnum):
    Fixator = "fixator"
    '''固着器, 总是修饰'''
    Lastest = "lastest"
    '''最后, 只有处于最后一条被使用时才修饰'''
    Mod = "mod"
    '''这是一个mod'''

type JSONObject = dict[str, JsonValue]


# 正文块：普通消息和助手回复共用，不在回复中另存一份正文文字。


class BaseTextBlock(IHistoryData):
    '''文本块'''
    text: str
    '''
    该块的实际内容, 类型是纯文本
    '''


class IMediaBlock(IHistoryData):
    '''多模态块'''
    # 单次进入历史的媒体实例标识；空字符串表示尚未分配标识。
    media_id: str = ""
    # 发送策略只影响模型请求，不影响历史保留载荷。
    media_policy: MediaPolicy = "auto"
    source_path: str | None = None  # 原始文件的逻辑路径（如果已知）。
    source_tool_call_id: str | None = None  # 产生该媒体的工具调用 ID（如果有）。
    forward_result_content: str | None = None  # 已保存的媒体文字描述。
    forward_result_verified: bool = False  # 是否已确认该描述可用。


class TextBlock(BaseTextBlock):
    kind: Literal["text"] = "text"
    # 标记模型返回的拒绝文本，与工具审批结果无关。
    refused: bool = False


class StructuredDataBlock(IHistoryData):
    kind: Literal["structured_data"] = "structured_data"
    # 保存结构化对象，不在历史里提前转成 JSON 字符串。
    data: JSONObject


class ImageBlock(IMediaBlock):
    kind: Literal["image"] = "image"
    image_url: str  # 可承载图片 URL 或 data URL。


class AudioBlock(IMediaBlock):
    kind: Literal["audio"] = "audio"
    data: str  # Base64 音频载荷，不含 data URL 前缀。
    format: str  # 音频格式后缀，例如 wav 或 mp3。


class VideoBlock(IMediaBlock):
    kind: Literal["video"] = "video"
    video_url: str  # 可承载视频 URL 或 data URL。


type FormalBlock = Annotated[
    TextBlock | StructuredDataBlock | ImageBlock | AudioBlock | VideoBlock,
    Field(discriminator="kind"),
]


# 助手回复部件：按生成顺序保存正文、思考和工具调用。


class ReplyBodyPart(IHistoryData):
    kind: Literal["body"] = "body"
    blocks: list[FormalBlock]  # 这一段回答的正文，保留原有块顺序。
    reference: str | None = None  # 模型接口给这段回答的输出项 ID。
    phase: str | None = None  # 模型接口提供的阶段标记，不由历史推断。
    separator: str = ""  # 拼接展示正文时加在这一段之前的分隔符。


class ReasoningPart(IHistoryData):
    kind: Literal["reasoning"] = "reasoning"
    text: list[TextBlock] = Field(default_factory=list)  # 可读思考正文。
    summary: list[TextBlock] = Field(default_factory=list)  # 模型接口返回的思考摘要。
    encrypted: str | None = None  # 用于原协议回传的不透明推理数据，不作为文字展示。
    signature: str | None = None  # 模型接口返回的推理签名。
    reference: str | None = None  # 模型接口给思考项的原始 ID。
    index: int | None = None  # Chat Completions 的 reasoning_details 项索引；未提供时保持为空。


class ReplyToolCallPart(IHistoryData):
    # 调用本身就是一个部件；不再拆成位置记录和独立的调用列表。
    kind: Literal["tool_call"] = "tool_call"
    id: str = Field(min_length=1)  # 用于和工具结果配对的调用 ID。
    name: str = Field(min_length=1)
    arguments: JSONObject | str  # 参数对象，或需保留的旧格式参数字符串。
    reference: str | None = None  # 模型接口的输出项 ID，可能与调用 ID 不同。


type ReplyPart = Annotated[
    ReplyBodyPart | ReasoningPart | ReplyToolCallPart,
    Field(discriminator="kind"),
]


# 用户输入和工具结果携带的附加数据，不单独占用历史消息的位置。


class ContextExtensionBlock(BaseTextBlock):
    tag: str
    mode: ExtensionMode

    @field_validator("tag")
    @classmethod
    def _validate_tag(cls, value: str) -> str:
        if not re.fullmatch(CONTEXT_EXTENSION_TAG_PATTERN, value):
            raise ValueError("Invalid context extension tag")
        return value

    @field_validator("text")
    @classmethod
    def _validate_text(cls, value: str) -> str:
        if not value:
            raise ValueError("Context extension text must not be empty")
        return value


class EmbeddedUserMessage(IHistoryData):
    # 工具执行期间收到的补充输入，由工具结果携带，不形成顶层用户轮次。
    role: ClassVar[Role] = Role.USER

    content: list[FormalBlock]
    character_name: str  # 补充输入的发送者。
    source: str  # 补充输入的来源。
    timestamp: str  # 输入记录的时间文本。
    visible_characters: list[str] | None = None  # 原始输入的可见角色。
    response_characters: list[str] | None = None  # 原始输入指定的响应角色。


class ToolCallMeta(IHistoryData):
    application_time: str  # 带 UTC 偏移的可读调用申请时间。
    application_time_ms: int  # 调用申请时间的 Unix 时间戳，单位为毫秒。
    approval_duration_ms: int  # 审批耗时，单位为毫秒。
    invocation_start_offset_ms: int  # 从申请到执行开始的偏移，单位为毫秒。
    invocation_duration_ms: int  # 工具主体的执行耗时，单位为毫秒。
    end_time_offset_ms: int  # 从申请到调用结束的偏移，单位为毫秒。


# 顶层消息并列定义；会话历史与发给模型的消息列表使用不同的类型范围。


def _visible_conversation(
    viewer: str, sender: str | None, audience: list[str] | None,
) -> bool:
    if viewer == sender:
        return True
    if audience is None:
        return sender is None
    return viewer in audience or ALL_AGENTS_CHARACTER_REF_NAME in audience


class CharacterContentMessage(IHistoryData):
    character_name: str | None = None


class CharacterConversationMessage(CharacterContentMessage):
    # 发送者始终可见；响应名单只用于选择响应者，不扩大受众。
    visible_characters: list[str] | None = None
    response_characters: list[str] | None = None

    def is_visible_to(self, character: str) -> bool:
        return _visible_conversation(character, self.character_name, self.visible_characters)


class UserMessage(CharacterConversationMessage):
    kind: Literal["user"] = "user"
    role: ClassVar[Role] = Role.USER

    content: list[FormalBlock]  # 用户的原始正文，不含上下文扩展。
    mod_keywords_processed: bool = False  # 是否已检查过功能指导关键词。
    # 包含钩子扩展及自动附加的功能指导；功能指导使用 ExtensionMode.Mod。
    context_extensions: list[ContextExtensionBlock] = Field(default_factory=list)


class AssistantReplyMessage(CharacterConversationMessage):
    kind: Literal["assistant_reply"] = "assistant_reply"
    role: ClassVar[Role] = Role.ASSISTANT

    character_name: str = Field(pattern=r"\S")
    source: str | None = None  # 原协议来源标识，供编码时判断能否按原协议回传。
    parts: list[ReplyPart]  # 正文、思考和工具调用按生成顺序排列。
    # 可选的展示正文，与原始部件不同才单独保存；不替代原始部件。
    presentation: str | JSONObject | list[FormalBlock] | None = None
    _display_stream_id: str | None = PrivateAttr(default=None)

    @property
    def display_stream_id(self) -> str | None:
        return self._display_stream_id

    def bind_display_stream_id(self, stream_id: str) -> None:
        if not stream_id:
            raise ValueError("An assistant display stream ID must not be empty")
        if self._display_stream_id is not None and self._display_stream_id != stream_id:
            raise ValueError("Assistant reply already belongs to a different display stream")
        self._display_stream_id = stream_id

    def get_tool_calls(self) -> list[ReplyToolCallPart]:
        # 从原始顺序提取调用，不另外维护调用列表。
        return [part for part in self.parts if isinstance(part, ReplyToolCallPart)]

    def retain_tool_calls(self, call_ids: Collection[str]) -> None:
        self.parts = retain_tool_call_parts(self.parts, call_ids)


def retain_tool_call_parts(parts: list[ReplyPart], call_ids: Collection[str]) -> list[ReplyPart]:
    retained = [part for part in parts if not isinstance(part, ReplyToolCallPart) or part.id in call_ids]
    if len(retained) != len(parts):
        while retained and isinstance(retained[-1], ReasoningPart):
            retained.pop()
    return retained


class ToolResultMessage(CharacterContentMessage):
    kind: Literal["tool_result"] = "tool_result"
    role: ClassVar[Role] = Role.TOOL

    character_name: str = Field(min_length=1)
    content: list[FormalBlock]  # 功能指导工具将正文作为 StructuredDataBlock 中的 JSON 数据返回。
    tool_call_id: str = Field(min_length=1)  # 对应 ReplyToolCallPart.id。
    is_error: bool  # 明确标记执行是否失败，不从正文猜测。
    call_meta: ToolCallMeta | None = None  # 可选的调用计时信息。
    embedded_messages: list[EmbeddedUserMessage] = Field(default_factory=list)

    def is_visible_to(self, character: str) -> bool:
        return self.character_name == character


class SystemPromptMessage(CharacterContentMessage):
    # 给模型的系统指令；未指定角色时对所有角色可见。
    kind: Literal["system_prompt"] = "system_prompt"
    role: ClassVar[Role] = Role.SYSTEM

    content: list[FormalBlock]

    def is_visible_to(self, character: str) -> bool:
        return self.character_name is None or self.character_name == character


class SystemStatusMessage(CharacterContentMessage):
    # 供历史和界面展示的系统状态，例如失败或中断，不进入模型请求。
    kind: Literal["system_status"] = "system_status"
    role: ClassVar[Role] = Role.SYSTEM

    content: list[FormalBlock]


# 直接保存正文块的消息，共用 content: list[FormalBlock]。
type ContentMessage = UserMessage | ToolResultMessage | SystemPromptMessage | SystemStatusMessage

# 会话历史按原顺序混排两类消息；每条消息仍以 kind 区分具体类型。
type HistoryMessage = Annotated[
    ContentMessage | AssistantReplyMessage,
    Field(discriminator="kind"),
]

# ModelMessage 只描述可能发给模型的类型；实际发送前仍需按角色筛选。
type ModelMessage = UserMessage | AssistantReplyMessage | ToolResultMessage | SystemPromptMessage


def is_visible_to_model(message: HistoryMessage, character: str) -> TypeGuard[ModelMessage]:
    return not isinstance(message, SystemStatusMessage) and message.is_visible_to(character)


class History(IHistoryData):
    messages: list[HistoryMessage] = Field(default_factory=list)
    # 按角色记录已交付的功能指导名称，仅用于跳过已加载的关联项。
    mod_load: dict[str, list[str]] = Field(default_factory=dict)
    _io_locker: Lock = PrivateAttr(default_factory=Lock)

    @property
    def count(self) -> int:
        with self._io_locker:
            return len(self.messages)

    def iter_messages(self) -> Iterator[HistoryMessage]:
        with self._io_locker:
            return iter(list(self.messages))

    def at_message(self, message: HistoryMessage) -> int:
        with self._io_locker:
            return self.messages.index(message)

    def get_message(self, index: int) -> HistoryMessage:
        with self._io_locker:
            return self.messages[index]

    def find_last_message(
        self, predicate: Callable[[HistoryMessage], bool],
    ) -> tuple[int, HistoryMessage] | tuple[int, None]:
        with self._io_locker:
            for index in range(len(self.messages) - 1, -1, -1):
                message = self.messages[index]
                if predicate(message):
                    return index, message
        return -1, None

    def find_last_user_message(self) -> UserMessage | None:
        with self._io_locker:
            return next((message for message in reversed(self.messages) if isinstance(message, UserMessage)), None)

    def find_last_user_message_index(self, count: int = 1) -> int | None:
        if count < 1:
            return None
        with self._io_locker:
            for index in range(len(self.messages) - 1, -1, -1):
                if isinstance(self.messages[index], UserMessage):
                    count -= 1
                    if count == 0:
                        return index
        return None

    def insert_message(self, message: HistoryMessage, index: int) -> bool:
        with self._io_locker:
            if index < 0 or index > len(self.messages):
                return False
            self.messages.insert(index, message)
            return True

    def set_message(self, index: int, message: HistoryMessage) -> None:
        with self._io_locker:
            if 0 <= index < len(self.messages):
                self.messages[index] = message

    def remove_message(self, index: int) -> bool:
        with self._io_locker:
            if not 0 <= index < len(self.messages):
                return False
            self.messages.pop(index)
            return True

    def remove_last_message(self) -> HistoryMessage | None:
        with self._io_locker:
            return self.messages.pop() if self.messages else None

    def replace_range(self, start: int, end: int, replacements: list[HistoryMessage]) -> None:
        with self._io_locker:
            if not 0 <= start <= end <= len(self.messages):
                raise IndexError(
                    f"replace_range out of bounds: start={start} end={end} count={len(self.messages)}"
                )
            self.messages[start:end] = replacements

    def truncate_to(self, index: int) -> None:
        with self._io_locker:
            self.messages = self.messages[:index]

    def truncate_from(self, index: int) -> None:
        with self._io_locker:
            self.messages = self.messages[index:]

    def clear_messages(self) -> None:
        with self._io_locker:
            self.messages.clear()
            self.mod_load.clear()

    def add_message(self, message: HistoryMessage) -> int:
        from .history_tool_pairing import index_tool_pairs

        with self._io_locker:
            index = len(self.messages)
            if isinstance(message, (AssistantReplyMessage, ToolResultMessage)):
                pairs = index_tool_pairs([*self.messages, message])
                if isinstance(message, ToolResultMessage):
                    pair = pairs.get(message.tool_call_id)
                    if pair is None or pair[1] != index:
                        return -1
            self.messages.append(message)
            return index

    def remove_message_with_pairing(self, index: int) -> SessionMessageDeletionResult:
        from .history_tool_pairing import index_tool_pairs

        with self._io_locker:
            if not 0 <= index < len(self.messages):
                return SessionMessageDeletionResult(deleted=False, error="index out of range")
            message = self.messages[index]
            if isinstance(message, UserMessage):
                return SessionMessageDeletionResult(deleted=False, error="cannot delete user message")
            if isinstance(message, SystemStatusMessage):
                return SessionMessageDeletionResult(deleted=False, error="cannot delete system status message")

            pairs = index_tool_pairs(self.messages)
            removed = {index}
            if isinstance(message, AssistantReplyMessage):
                removed.update(result for reply, result in pairs.values() if reply == index and result is not None)
            elif isinstance(message, ToolResultMessage):
                pair = pairs.get(message.tool_call_id)
                if pair is not None and pair[1] == index:
                    reply = self.messages[pair[0]]
                    if not isinstance(reply, AssistantReplyMessage):
                        raise TypeError("Tool result must be paired with an assistant reply")
                    reply.retain_tool_calls({call.id for call in reply.get_tool_calls() if call.id != message.tool_call_id})
            for removed_index in sorted(removed, reverse=True):
                self.messages.pop(removed_index)
            self._remove_unpaired_tool_calls()
            return SessionMessageDeletionResult(
                deleted=True, removed_indices=sorted(removed), remaining_count=len(self.messages),
            )

    def _remove_unpaired_tool_calls(self) -> None:
        from .history_tool_pairing import index_tool_pairs

        paired_by_reply: dict[int, set[str]] = {}
        for call_id, (reply_index, result_index) in index_tool_pairs(self.messages).items():
            if result_index is not None:
                paired_by_reply.setdefault(reply_index, set()).add(call_id)
        for index, message in enumerate(self.messages):
            if isinstance(message, AssistantReplyMessage):
                message.retain_tool_calls(paired_by_reply.get(index, set()))

    def remove_unpaired_tool_calls(self) -> None:
        with self._io_locker:
            self._remove_unpaired_tool_calls()

    def should_load_mod_dependency(self, character_name: str, mod_name: str) -> bool:
        # 显式请求的功能指导允许重复读取，不经此判断。
        loaded = self.mod_load.get(character_name)
        return loaded is None or mod_name not in loaded

    def record_mod_load(self, character_name: str, mod_name: str) -> None:
        # 功能指导成功交付后才登记；重复读取不重复记名。
        loaded = self.mod_load.setdefault(character_name, [])
        if mod_name not in loaded:
            loaded.append(mod_name)

    def get_model_messages(self, character: str) -> list[ModelMessage]:
        # 保持原顺序，只取对该角色可见且允许进入模型请求的消息。
        return [message for message in self.messages if is_visible_to_model(message, character)]
