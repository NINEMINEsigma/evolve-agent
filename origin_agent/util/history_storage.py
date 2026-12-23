"""Select and load a stored History using the same decoder as the offline reader."""

import json
from collections.abc import Collection
from pathlib import Path

from easysave import raw_load, ref_token, type_token, value_token
from pydantic import JsonValue

from entity.constant import (
    HISTORY_A1V1_KEY, HISTORY_READ_KEYS, HISTORY_TEXT_STORAGE_PREFIX, LEGACY_HISTORY_VERSION,
)
from entity.history_type import History, check_history_links, normalize_history
from entity.history_type.A1V1 import message_models as models
from entity.history_type.registry import history_root
from entity.typeref import make_config, make_history_read_config

__all__ = ["check_history_links", "decode_history_bytes", "encode_history_for_storage", "load_history_file", "select_history_key"]


def select_history_key(available_keys: Collection[str]) -> str:
    for key in HISTORY_READ_KEYS:
        if key in available_keys:
            return key
    raise ValueError("History file has no supported version key")


def load_history_file(path: Path, *, resource_session_id: str | None = None) -> History:
    from interface.filesystem import IFileSystem
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    if not filesystem.exists(path):
        raise FileNotFoundError(f"History file not found: {path}")
    config = make_config(path)
    selected = next((key for key in HISTORY_READ_KEYS if filesystem.contains(key, config)), None)
    if selected is None:
        raise ValueError("History file has no supported version key")
    history, actual_key = decode_history_snapshot(filesystem.read_bytes(path), path, resource_session_id=resource_session_id)
    if actual_key != selected:
        raise ValueError("History storage key changed during read")
    return history


_A1V1_MEDIA_TYPES = frozenset({
    f"{HISTORY_A1V1_KEY}::{models.ImageBlock.__name__}",
    f"{HISTORY_A1V1_KEY}::{models.AudioBlock.__name__}",
    f"{HISTORY_A1V1_KEY}::{models.VideoBlock.__name__}",
})


def _migrate_a1v1_media_fields(node: object) -> None:
    if isinstance(node, list):
        for child in node:
            _migrate_a1v1_media_fields(child)
        return
    if not isinstance(node, dict):
        return
    if node.get(type_token) in _A1V1_MEDIA_TYPES:
        value = node.get(value_token)
        if isinstance(value, dict) and "send_multimodal" in value:
            send_multimodal = value.pop("send_multimodal")
            if type(send_multimodal) is not bool:
                raise TypeError("Legacy History media switch must be boolean")
            value["media_policy"] = "auto" if send_multimodal else "fixed_forward"
    for child in node.values():
        _migrate_a1v1_media_fields(child)


def decode_history_bytes(
    raw: bytes, path: Path, *, key: str | None = None, resource_session_id: str | None = None,
) -> History:
    return decode_history_snapshot(raw, path, key=key, resource_session_id=resource_session_id)[0]


def decode_history_snapshot(
    raw: bytes, path: Path, *, key: str | None = None, resource_session_id: str | None = None,
) -> tuple[History, str]:
    document = json.loads(raw)
    if not isinstance(document, dict):
        raise TypeError("Expected an easysave key mapping")
    selected = select_history_key(document.keys()) if key is None else key
    if selected not in document:
        raise ValueError(f"History key not found: {selected}")
    graph = document[selected]
    if not isinstance(graph, dict):
        raise TypeError("Expected an easysave History object graph")
    config = make_history_read_config(path, selected)
    expected = history_root(selected)
    if selected == HISTORY_A1V1_KEY:
        _migrate_a1v1_media_fields(graph)
    loaded = raw_load(graph, config=config, ignore_missing_fields=selected == LEGACY_HISTORY_VERSION)
    if type(loaded) is not expected:
        raise TypeError("Restored History root does not match its storage key")
    if isinstance(loaded, History):
        return decode_history_strings(loaded), selected
    return normalize_history(loaded, resource_session_id=resource_session_id), selected


class _HistoryStrings:
    def __init__(self, *, encode: bool) -> None:
        self.encode = encode
        self.memo: dict[int, object] = {}

    def text(self, value: str) -> str:
        prefix = HISTORY_TEXT_STORAGE_PREFIX
        if self.encode:
            return prefix + value if value.startswith((ref_token, prefix)) else value
        if value.startswith(prefix):
            decoded = value[len(prefix):]
            if not decoded.startswith((ref_token, prefix)):
                raise ValueError("Invalid escaped History string")
            return decoded
        return value

    def optional(self, value: str | None) -> str | None:
        return self.text(value) if value is not None else None

    def names(self, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        return [self.text(value) for value in values]

    def data(self, value: JsonValue) -> JsonValue:
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            old = self.memo.get(id(value))
            if isinstance(old, dict):
                return old
            mapped = {key: self.data(item) for key, item in value.items()}
        elif isinstance(value, list):
            old = self.memo.get(id(value))
            if isinstance(old, list):
                return old
            mapped = [self.data(item) for item in value]
        else:
            return value
        self.memo[id(value)] = mapped
        return mapped

    def block(self, block: models.FormalBlock) -> models.FormalBlock:
        cached = self.memo.get(id(block))
        if isinstance(cached, (models.TextBlock, models.StructuredDataBlock, models.ImageBlock, models.VideoBlock, models.AudioBlock)):
            return cached
        if isinstance(block, models.TextBlock):
            result = block.model_copy(update={"text": self.text(block.text)})
        elif isinstance(block, models.StructuredDataBlock):
            result = block.model_copy(update={"data": self.data(block.data)})
        else:
            fields = {
                "media_id": self.text(block.media_id), "source_path": self.optional(block.source_path),
                "source_tool_call_id": self.optional(block.source_tool_call_id),
                "forward_result_content": self.optional(block.forward_result_content),
            }
            if isinstance(block, models.ImageBlock):
                fields["image_url"] = self.text(block.image_url)
            elif isinstance(block, models.VideoBlock):
                fields["video_url"] = self.text(block.video_url)
            elif isinstance(block, models.AudioBlock):
                fields["data"] = self.text(block.data)
                fields["format"] = self.text(block.format)
            else:
                raise TypeError("Invalid History media block")
            result = block.model_copy(update=fields)
        self.memo[id(block)] = result
        return result

    def part(self, part: models.ReplyPart) -> models.ReplyPart:
        cached = self.memo.get(id(part))
        if isinstance(cached, (models.ReplyBodyPart, models.ReasoningPart, models.ReplyToolCallPart)):
            return cached
        reference = self.optional(part.reference)
        if isinstance(part, models.ReplyBodyPart):
            result = part.model_copy(update={
                "blocks": [self.block(block) for block in part.blocks], "phase": self.optional(part.phase),
                "separator": self.text(part.separator), "reference": reference,
            })
        elif isinstance(part, models.ReasoningPart):
            result = part.model_copy(update={
                "text": [self.block(block) for block in part.text],
                "summary": [self.block(block) for block in part.summary],
                "encrypted": self.optional(part.encrypted), "signature": self.optional(part.signature),
                "reference": reference,
            })
        else:
            result = part.model_copy(update={
                "id": self.text(part.id), "name": self.text(part.name),
                "arguments": self.data(part.arguments), "reference": reference,
            })
        self.memo[id(part)] = result
        return result

    def extension(self, block: models.ContextExtensionBlock) -> models.ContextExtensionBlock:
        cached = self.memo.get(id(block))
        if isinstance(cached, models.ContextExtensionBlock):
            return cached
        result = block.model_copy(update={"tag": self.text(block.tag), "text": self.text(block.text)})
        self.memo[id(block)] = result
        return result

    def embedded(self, message: models.EmbeddedUserMessage) -> models.EmbeddedUserMessage:
        cached = self.memo.get(id(message))
        if isinstance(cached, models.EmbeddedUserMessage):
            return cached
        result = message.model_copy(update={
            "content": [self.block(block) for block in message.content], "character_name": self.text(message.character_name),
            "source": self.text(message.source), "timestamp": self.text(message.timestamp),
            "visible_characters": self.names(message.visible_characters), "response_characters": self.names(message.response_characters),
        })
        self.memo[id(message)] = result
        return result

    def message(self, message: models.HistoryMessage) -> models.HistoryMessage:
        cached = self.memo.get(id(message))
        if isinstance(cached, (models.UserMessage, models.AssistantReplyMessage, models.ToolResultMessage,
                               models.SystemPromptMessage, models.SystemStatusMessage)):
            return cached
        fields: dict[str, object] = {"character_name": self.optional(message.character_name)}
        if isinstance(message, (models.UserMessage, models.AssistantReplyMessage)):
            fields.update(visible_characters=self.names(message.visible_characters),
                          response_characters=self.names(message.response_characters))
        if isinstance(message, models.AssistantReplyMessage):
            presentation = message.presentation
            fields.update(
                parts=[self.part(part) for part in message.parts], source=self.optional(message.source),
                presentation=([self.block(block) for block in presentation]
                              if isinstance(presentation, list) else self.data(presentation)),
            )
        else:
            fields["content"] = [self.block(block) for block in message.content]
        if isinstance(message, models.UserMessage):
            fields["context_extensions"] = [self.extension(block) for block in message.context_extensions]
        if isinstance(message, models.ToolResultMessage):
            fields["tool_call_id"] = self.text(message.tool_call_id)
            fields["embedded_messages"] = [self.embedded(item) for item in message.embedded_messages]
            if message.call_meta is not None:
                meta = self.memo.get(id(message.call_meta))
                if not isinstance(meta, models.ToolCallMeta):
                    meta = message.call_meta.model_copy(update={"application_time": self.text(message.call_meta.application_time)})
                    self.memo[id(message.call_meta)] = meta
                fields["call_meta"] = meta
        result = message.model_copy(update=fields)
        self.memo[id(message)] = result
        return result

    def history(self, history: models.History) -> models.History:
        return history.model_copy(update={
            "messages": [self.message(message) for message in history.messages],
            # 字典键不是 easysave 引用，不需要转义；名单里的值仍按字符串处理。
            "mod_load": {character: [self.text(name) for name in names] for character, names in history.mod_load.items()},
        })


def encode_history_for_storage(history: models.History) -> models.History:
    check_history_links(history)
    return _HistoryStrings(encode=True).history(history)


def decode_history_strings(history: models.History) -> models.History:
    check_history_links(history)
    unescaped = _HistoryStrings(encode=False).history(history)
    check_history_links(unescaped)
    return unescaped
