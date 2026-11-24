import re

from pydantic import Field, StrictBool

from entity.constant import AUDIO_FORMAT_MIME_SUBTYPE, SESSION_MEDIA_ID_PATTERN
from entity.content_block import MessageBlock


class TextBlock(MessageBlock):
    text: str = Field(description="The text of the block")

    def to_text(self) -> str:
        return self.text

    def as_object(self) -> dict[str, str]:
        return {"type": "text", "text": self.to_text()}


class MediaBlock(MessageBlock):
    """持久媒体实例；wire format 只由具体媒体的 as_object 生成。"""

    media_id: str = Field(default="", pattern=rf"^(?:{SESSION_MEDIA_ID_PATTERN})?$")
    send_multimodal: StrictBool = True
    source_path: str | None = None
    source_tool_call_id: str | None = None
    forward_result_verified: StrictBool = False


class ImageBlock(MediaBlock):
    image_url: str = Field(pattern=r"\S", description="The url of the image")
    def as_object(self) -> dict:
        return {
            "type": "image_url",
            "image_url": {
                "url": self.image_url
            }
        }


class VideoBlock(MediaBlock):
    video_url: str = Field(pattern=r"\S", description="The url of the video")
    def as_object(self) -> dict:
        return {
            "type": "video_url",
            "video_url": {
                "url": self.video_url
            }
        }


class AudioBlock(MediaBlock):
    data: str = Field(pattern=re.compile(r"^(?!data:)\s*\S"), description="Base64-encoded audio data (no data URL prefix)")
    format: str = Field(pattern=r"\S", description="Audio format suffix: wav, mp3")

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
