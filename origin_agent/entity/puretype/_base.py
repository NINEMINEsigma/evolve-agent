from enum import Enum
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Type Aliases
# ---------------------------------------------------------------------------

# 序列化后的消息内容——纯文本或多模态 blocks 列表
# TODO: 存在一些误用
MessageContent = str | list[dict[str, Any]]


# HTTP 入站边界使用的稳定多模态内容类型。内部消息链仍使用上面的
# MessageContent，避免把传输 DTO 与历史/LLM wire format 混为一体。
class TextContentBlock(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: Literal["text"] = "text"
    text: str


class ImageURLContent(BaseModel):
    model_config = ConfigDict(extra="allow")

    url: str


class ImageContentBlock(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: Literal["image_url"] = "image_url"
    image_url: ImageURLContent


class AudioInputContent(BaseModel):
    model_config = ConfigDict(extra="allow")

    data: str
    format: str = "wav"


class AudioContentBlock(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: Literal["input_audio"] = "input_audio"
    input_audio: AudioInputContent


class VideoURLContent(BaseModel):
    model_config = ConfigDict(extra="allow")

    url: str


class VideoContentBlock(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: Literal["video_url"] = "video_url"
    video_url: VideoURLContent


ContentBlock = Annotated[
    Union[
        TextContentBlock,
        ImageContentBlock,
        AudioContentBlock,
        VideoContentBlock,
    ],
    Field(discriminator="type"),
]
TypedMessageContent = str | list[ContentBlock]

# ---------------------------------------------------------------------------
# Flags and Enums
# ---------------------------------------------------------------------------

class Role(str, Enum):
    """OpenAI 消息格式中的会话角色。"""

    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    TOOL = "tool"


class ToolDangerLevel(str, Enum):
    """工具的危险等级。

    safe    : 永远安全且可逆
    write       : 可能产生被用于不可逆影响的产物
    dangerous   : 可能导致不可逆的危险影响, 必须经审批后执行
    critical    : 操作本身可能安全，但用户必须亲自许可，不可由模型代审批
    """

    safe = "safe"
    write = "write"
    dangerous = "dangerous"
    critical = "critical"


# 危险等级由低到高；临时子会话等显式上限比较使用该顺序。
TOOL_DANGER_LEVEL_ORDER: tuple[ToolDangerLevel, ...] = (
    ToolDangerLevel.safe,
    ToolDangerLevel.write,
    ToolDangerLevel.dangerous,
    ToolDangerLevel.critical,
)