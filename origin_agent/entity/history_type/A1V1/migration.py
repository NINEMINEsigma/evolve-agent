"""Validate current History and convert supported earlier versions to it."""

import json
import re
from collections.abc import Sequence
from typing import Any

from entity.constant import (
    ALL_AGENTS_CHARACTER_REF_NAME, CONTEXT_EXTENSION_TAG_PATTERN, LEGACY_CONTEXT_EXTENSION_TAG,
    MOD_NAME_PATTERN, SESSION_MEDIA_ID_PATTERN,
)
from entity.content_block import MessageBlock as LegacyBlock
from entity.history_type import v1, v2, v3
from entity.history_type.v1.blocks import AudioBlock as LegacyAudioBlock, ImageBlock as LegacyImageBlock
from entity.history_type.v1.blocks import TextBlock as LegacyTextBlock, VideoBlock as LegacyVideoBlock
from entity.history_type.v2.blocks import ModTextBlock
from entity.puretype import JSONObject, Role, ToolCallMeta as LegacyToolCallMeta
from util.json_value import validate_json_value

from .history_tool_pairing import index_tool_pairs
from .message_models import (
    AssistantReplyMessage, AudioBlock, ContextExtensionBlock, EmbeddedUserMessage, ExtensionMode, FormalBlock,
    History, HistoryMessage, ImageBlock, ReasoningPart, ReplyBodyPart, ReplyPart, ReplyToolCallPart,
    StructuredDataBlock, SystemPromptMessage, SystemStatusMessage, TextBlock, ToolCallMeta, ToolResultMessage,
    UserMessage, VideoBlock,
)


def _text(value: object, *, optional: bool = False, nonempty: bool = False) -> None:
    if value is None and optional:
        return
    if type(value) is not str or (nonempty and not value):
        raise TypeError("Invalid History text field")


def _names(values: object) -> None:
    if values is None:
        return
    if type(values) is not list:
        raise TypeError("History character lists must be lists")
    for value in values:
        _text(value, nonempty=True)


def _object(value: object) -> None:
    if type(value) is not dict:
        raise TypeError("History structured data must be a JSON object")
    validate_json_value(value)


def _blocks(blocks: Sequence[FormalBlock], media_ids: set[str]) -> None:
    if type(blocks) is not list:
        raise TypeError("History blocks must be a list")
    for block in blocks:
        if type(block) is TextBlock:
            if block.kind != "text" or type(block.refused) is not bool:
                raise TypeError("Invalid History text block")
            _text(block.text)
        elif type(block) is StructuredDataBlock:
            if block.kind != "structured_data":
                raise TypeError("Invalid History structured data block")
            _object(block.data)
        elif isinstance(block, (ImageBlock, AudioBlock, VideoBlock)):
            _media_block(block, media_ids)
        else:
            raise TypeError("Unsupported History body block")


def _media_block(block: ImageBlock | AudioBlock | VideoBlock, media_ids: set[str]) -> None:
    if type(block) is ImageBlock and block.kind == "image":
        _text(block.image_url, nonempty=True)
    elif type(block) is AudioBlock and block.kind == "audio":
        _text(block.data, nonempty=True)
        _text(block.format, nonempty=True)
        if block.data.startswith("data:") or not block.data.strip():
            raise ValueError("Invalid History audio payload")
    elif type(block) is VideoBlock and block.kind == "video":
        _text(block.video_url, nonempty=True)
    else:
        raise TypeError("Invalid History media block")

    _text(block.media_id)
    if block.media_id:
        if not re.fullmatch(SESSION_MEDIA_ID_PATTERN, block.media_id):
            raise ValueError("Invalid History media ID")
        if block.media_id in media_ids:
            raise ValueError("Duplicate persisted History media identity")
        media_ids.add(block.media_id)
    if type(block.media_policy) is not str or block.media_policy not in ("auto", "no_forward", "fixed_forward"):
        raise ValueError("Invalid History media policy")
    if type(block.forward_result_verified) is not bool:
        raise TypeError("History media verification must be boolean")
    _text(block.source_path, optional=True)
    _text(block.source_tool_call_id, optional=True)
    _text(block.forward_result_content, optional=True)


def _extensions(blocks: list[ContextExtensionBlock]) -> None:
    if type(blocks) is not list:
        raise TypeError("History context extensions must be a list")
    for block in blocks:
        if type(block) is not ContextExtensionBlock or type(block.mode) is not ExtensionMode:
            raise TypeError("Invalid History context extension")
        _text(block.tag, nonempty=True)
        _text(block.text, nonempty=True)
        if not re.fullmatch(CONTEXT_EXTENSION_TAG_PATTERN, block.tag):
            raise ValueError("Invalid History context extension tag")
        if block.mode is ExtensionMode.Mod and not re.fullmatch(MOD_NAME_PATTERN, block.tag):
            raise ValueError("Invalid History mod name")


def _reply(message: AssistantReplyMessage, media_ids: set[str]) -> None:
    _text(message.character_name, nonempty=True)
    _text(message.source, optional=True)
    if type(message.parts) is not list:
        raise TypeError("History reply parts must be a list")
    for part in message.parts:
        if type(part) is ReplyBodyPart and part.kind == "body":
            _blocks(part.blocks, media_ids)
            _text(part.phase, optional=True)
            _text(part.separator)
        elif type(part) is ReasoningPart and part.kind == "reasoning":
            for fragments in (part.text, part.summary):
                if type(fragments) is not list or any(type(item) is not TextBlock for item in fragments):
                    raise TypeError("History reasoning requires text blocks")
                _blocks(fragments, media_ids)
            _text(part.encrypted, optional=True)
            _text(part.signature, optional=True)
            if part.index is not None and type(part.index) is not int:
                raise TypeError("Invalid History reasoning index")
        elif type(part) is ReplyToolCallPart and part.kind == "tool_call":
            _text(part.id, nonempty=True)
            _text(part.name, nonempty=True)
            if type(part.arguments) is not str:
                _object(part.arguments)
        else:
            raise TypeError("Invalid History reply part")
        _text(part.reference, optional=True)

    if isinstance(message.presentation, list):
        _blocks(message.presentation, media_ids)
    elif isinstance(message.presentation, dict):
        _object(message.presentation)
    else:
        _text(message.presentation, optional=True)


def _tool_result(message: ToolResultMessage, media_ids: set[str]) -> None:
    _text(message.character_name, nonempty=True)
    _text(message.tool_call_id, nonempty=True)
    if type(message.is_error) is not bool:
        raise TypeError("Invalid History tool failure marker")
    if message.call_meta is not None:
        meta = message.call_meta
        if type(meta) is not ToolCallMeta:
            raise TypeError("Invalid History tool timing metadata")
        _text(meta.application_time)
        if any(type(value) is not int for value in (
            meta.application_time_ms, meta.approval_duration_ms, meta.invocation_start_offset_ms,
            meta.invocation_duration_ms, meta.end_time_offset_ms,
        )):
            raise TypeError("History tool timings must be integers")
    if type(message.embedded_messages) is not list:
        raise TypeError("Invalid History embedded user message list")
    for embedded in message.embedded_messages:
        if type(embedded) is not EmbeddedUserMessage:
            raise TypeError("Invalid History embedded user message")
        _text(embedded.character_name)
        _text(embedded.source)
        _text(embedded.timestamp)
        _names(embedded.visible_characters)
        _names(embedded.response_characters)
        _blocks(embedded.content, media_ids)


def _validate_message(message: HistoryMessage, media_ids: set[str]) -> None:
    if type(message) is AssistantReplyMessage and message.kind == "assistant_reply":
        _names(message.visible_characters)
        _names(message.response_characters)
        _reply(message, media_ids)
        return
    if type(message) is UserMessage and message.kind == "user":
        _names(message.visible_characters)
        _names(message.response_characters)
        if type(message.mod_keywords_processed) is not bool:
            raise TypeError("Invalid History mod keyword marker")
        _extensions(message.context_extensions)
    elif type(message) is ToolResultMessage and message.kind == "tool_result":
        _tool_result(message, media_ids)
    elif type(message) is SystemPromptMessage and message.kind == "system_prompt":
        pass
    elif type(message) is SystemStatusMessage and message.kind == "system_status":
        pass
    else:
        raise TypeError("Unknown message type in A1V1 History")
    _text(message.character_name, optional=True, nonempty=True)
    _blocks(message.content, media_ids)


def check_history_links(history: History) -> None:
    if type(history) is not History or type(history.messages) is not list or type(history.mod_load) is not dict:
        raise TypeError("Invalid A1V1 History root")
    for character_name, names in history.mod_load.items():
        _text(character_name, nonempty=True)
        if character_name == ALL_AGENTS_CHARACTER_REF_NAME or type(names) is not list:
            raise TypeError("Invalid History mod registry entry")
        seen: set[str] = set()
        for name in names:
            if type(name) is not str or not re.fullmatch(MOD_NAME_PATTERN, name) or name in seen:
                raise ValueError("Invalid or duplicate History mod name")
            seen.add(name)
    media_ids: set[str] = set()
    for index, message in enumerate(history.messages):
        if isinstance(message, AssistantReplyMessage) and (
            not isinstance(message.character_name, str) or not message.character_name.strip()
        ):
            raise ValueError(f"History message at index {index} requires an assistant character name")
        _validate_message(message, media_ids)
    index_tool_pairs(history.messages)


def _json_object(value: object) -> JSONObject:
    if not isinstance(value, dict):
        raise TypeError("Persisted structured data must be a JSON object")
    validate_json_value(value)
    return value


def _optional_names(value: object) -> list[str] | None:
    if value is None:
        return None
    if not isinstance(value, list) or any(not isinstance(name, str) for name in value):
        raise TypeError("Persisted character audiences must be lists of strings")
    return list(value)


def _json_text_object(text: str) -> dict[str, Any] | None:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def _required_wire_text(data: dict[str, Any], key: str, *, nonempty: bool = True) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise TypeError(f"Content field {key!r} must be a string")
    if nonempty and not value.strip():
        raise ValueError(f"Content field {key!r} must not be empty")
    return value


def _required_wire_object(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise TypeError(f"Content field {key!r} must be an object")
    return value


def _parse_legacy_wire_blocks(content: object) -> list[LegacyBlock]:
    if isinstance(content, str):
        return [LegacyTextBlock(text=content)]
    if not isinstance(content, list):
        raise TypeError("Legacy wire content must be text or a list of blocks")
    blocks: list[LegacyBlock] = []
    for item in content:
        if not isinstance(item, dict):
            raise TypeError("Legacy wire blocks must be objects")
        kind = _required_wire_text(item, "type")
        if kind == "text":
            blocks.append(LegacyTextBlock(text=_required_wire_text(item, "text", nonempty=False)))
        elif kind == "image_url":
            image = _required_wire_object(item, "image_url")
            blocks.append(LegacyImageBlock(image_url=_required_wire_text(image, "url")))
        elif kind == "input_audio":
            audio = _required_wire_object(item, "input_audio")
            data = _required_wire_text(audio, "data")
            audio_format = _required_wire_text(audio, "format")
            if data.startswith("data:"):
                header, separator, payload = data.partition(",")
                if not separator or not header.startswith("data:audio/") or not header.endswith(";base64"):
                    raise ValueError("Audio data URL must contain Base64 audio")
                if not payload.strip():
                    raise ValueError("Audio data URL payload must not be empty")
                data = payload
            blocks.append(LegacyAudioBlock(data=data, format=audio_format))
        elif kind == "video_url":
            video = _required_wire_object(item, "video_url")
            blocks.append(LegacyVideoBlock(video_url=_required_wire_text(video, "url")))
        else:
            raise ValueError(f"Unsupported wire content type: {kind}")
    return blocks


def _legacy_embedded_messages(
    value: object, memo: dict[int, tuple[object, v3.EmbeddedUserMessage]],
) -> list[v3.EmbeddedUserMessage]:
    if not isinstance(value, list):
        raise TypeError("Legacy embedded messages must be a list")
    messages: list[v3.EmbeddedUserMessage] = []
    for item in value:
        data = _json_object(item)
        if "queued_message" in data:
            if set(data) != {"queued_message"}:
                raise ValueError("Unknown legacy embedded wrapper fields")
            data = _json_object(data["queued_message"])
        if set(data) - {"role", "content", "character_name", "source", "timestamp", "visible_characters", "response_characters"}:
            raise ValueError("Unknown legacy embedded message fields")
        previous = memo.get(id(item))
        if previous is not None:
            messages.append(previous[1])
            continue
        if data.get("role", "user") != "user" or "content" not in data:
            raise ValueError("Invalid legacy embedded message role or content")
        source_fields: dict[str, str] = {}
        for name in ("character_name", "source", "timestamp"):
            field = data.get(name, "")
            if not isinstance(field, str):
                raise TypeError("Legacy embedded source fields must be strings")
            source_fields[name] = field
        message = v3.EmbeddedUserMessage(
            character_name=source_fields["character_name"], source=source_fields["source"],
            timestamp=source_fields["timestamp"], content=_parse_legacy_wire_blocks(data["content"]),
            visible_characters=_optional_names(data.get("visible_characters")),
            response_characters=_optional_names(data.get("response_characters")),
        )
        memo[id(item)] = (item, message)
        messages.append(message)
    return messages


def _legacy_tool_data(
    raw: JSONObject, memo: dict[int, tuple[object, v3.EmbeddedUserMessage]],
) -> tuple[list[LegacyBlock], LegacyToolCallMeta | None, list[v3.EmbeddedUserMessage], bool]:
    data = dict(raw)
    if "_user_blocks" in data:
        raise ValueError("Legacy persisted _user_blocks require manual delivery review")
    meta_value = data.pop("_meta", None)
    meta = None
    if meta_value is not None:
        fields = _json_object(meta_value)
        if set(fields) != {
            "application_time", "application_time_ms", "approval_duration_ms", "invocation_start_offset_ms",
            "invocation_duration_ms", "end_time_offset_ms",
        }:
            raise ValueError("Invalid legacy tool metadata fields")
        meta = LegacyToolCallMeta.model_validate(fields, strict=True)
    has_primary, has_alias = "_queued_messages" in data, "queued_messages" in data
    if has_primary and has_alias and data["_queued_messages"] != data["queued_messages"]:
        raise ValueError("Conflicting legacy embedded message fields")
    embedded: list[v3.EmbeddedUserMessage] = []
    if has_primary or has_alias:
        embedded = _legacy_embedded_messages(data["_queued_messages" if has_primary else "queued_messages"], memo)
    data.pop("_queued_messages", None)
    data.pop("queued_messages", None)
    has_wire_blocks = "_blocks" in data
    blocks: list[LegacyBlock] = []
    if has_wire_blocks:
        wire = data.pop("_blocks")
        if not isinstance(wire, list):
            raise TypeError("Legacy _blocks must be a wire block list")
        blocks.extend(_parse_legacy_wire_blocks(wire))
    is_error = bool(data.get("error"))
    if data or not has_wire_blocks:
        blocks.append(v3.StructuredDataBlock(data=data))
    return blocks, meta, embedded, is_error


def _legacy_tool_fields(
    message: v1.ToolResultMessage, memo: dict[int, tuple[object, v3.EmbeddedUserMessage]],
) -> tuple[list[LegacyBlock], LegacyToolCallMeta | None, list[v3.EmbeddedUserMessage], bool]:
    if message.role is not Role.TOOL:
        raise ValueError("Legacy tool results must have the tool role")
    content = message.content
    if isinstance(content, dict):
        blocks, meta, embedded, is_error = _legacy_tool_data(_json_object(content), memo)
    else:
        if isinstance(content, str):
            blocks: list[LegacyBlock] = [LegacyTextBlock(text=content)]
        elif isinstance(content, list):
            blocks = list(content)
        else:
            raise TypeError("Invalid legacy tool content")
        data = _json_text_object(blocks[-1].text) if blocks and type(blocks[-1]) is LegacyTextBlock else None
        meta, embedded, is_error = None, [], bool(data and data.get("error"))
        if data is not None and any(name in data for name in ("_meta", "_queued_messages", "queued_messages", "_blocks", "_user_blocks")):
            migrated, meta, embedded, is_error = _legacy_tool_data(_json_object(data), memo)
            blocks = [*blocks[:-1], *migrated]
    if isinstance(message, v2.ToolResultMessage):
        if not isinstance(message.result_text_blocks, list) or any(
            not isinstance(block, LegacyTextBlock) for block in message.result_text_blocks
        ):
            raise TypeError("Invalid legacy tool text blocks")
        if not isinstance(message.mod_fixators, list) or message.mod_fixators or type(message.mod_keywords_processed) is not bool:
            raise ValueError("Invalid legacy tool mod fields")
        blocks.extend(message.result_text_blocks)
    return blocks, meta, embedded, is_error


def _legacy_blocks(
    content: object, memo: dict[int, FormalBlock],
) -> tuple[list[FormalBlock], list[ModTextBlock]]:
    if isinstance(content, str):
        return ([TextBlock(text=content)] if content else []), []
    if isinstance(content, dict):
        return [StructuredDataBlock(data=_json_object(content))], []
    if not isinstance(content, list):
        raise TypeError("Invalid legacy message body")
    blocks: list[FormalBlock] = []
    mods: list[ModTextBlock] = []
    for block in content:
        if type(block) is ModTextBlock:
            mods.append(block)
            continue
        if not isinstance(block, LegacyBlock):
            raise TypeError("Invalid legacy body block")
        converted = memo.get(id(block))
        if converted is None:
            if type(block) is LegacyTextBlock:
                converted = TextBlock(text=block.text)
            elif type(block) is v3.StructuredDataBlock:
                converted = StructuredDataBlock(data=_json_object(block.data))
            elif isinstance(block, (LegacyImageBlock, LegacyAudioBlock, LegacyVideoBlock)):
                converted = _legacy_media(block)
            else:
                raise TypeError("Unsupported legacy body block")
            memo[id(block)] = converted
        blocks.append(converted)
    return blocks, mods


def _legacy_media(block: LegacyImageBlock | LegacyAudioBlock | LegacyVideoBlock) -> ImageBlock | AudioBlock | VideoBlock:
    if type(block) is LegacyImageBlock:
        converted = ImageBlock(image_url=block.image_url)
    elif type(block) is LegacyAudioBlock:
        converted = AudioBlock(data=block.data, format=block.format)
    elif type(block) is LegacyVideoBlock:
        converted = VideoBlock(video_url=block.video_url)
    else:
        raise TypeError("Unsupported legacy media block")
    converted.media_id = block.media_id
    if type(block.send_multimodal) is not bool:
        raise TypeError("Legacy History media switch must be boolean")
    converted.media_policy = "auto" if block.send_multimodal else "fixed_forward"
    converted.source_path = block.source_path
    converted.source_tool_call_id = block.source_tool_call_id
    converted.forward_result_verified = block.forward_result_verified
    converted.forward_result_content = block.forward_result_content
    return converted


def _legacy_calls(calls: list[v1.ToolCall] | None) -> list[ReplyToolCallPart]:
    if calls is None:
        return []
    if not isinstance(calls, list):
        raise TypeError("Legacy assistant tool calls must be a list")
    parts: list[ReplyToolCallPart] = []
    for call in calls:
        if type(call) is not v1.ToolCall or call.type != "function" or type(call.function) is not v1.FunctionCall:
            raise TypeError("Invalid legacy function call")
        raw = call.function.arguments
        _text(raw)
        parsed = _json_text_object(raw)
        parts.append(ReplyToolCallPart(
            id=call.id, name=call.function.name, arguments=raw if parsed is None else _json_object(parsed),
        ))
    return parts


def _legacy_context(message: v1.CharacterConversationMessage) -> list[ContextExtensionBlock]:
    blocks: list[ContextExtensionBlock] = []
    for text, mode in (
        (message.message_suffix, ExtensionMode.Fixator),
        (message.dynamic_message_suffix, ExtensionMode.Lastest),
    ):
        _text(text, optional=True)
        if text:
            blocks.append(ContextExtensionBlock(tag=LEGACY_CONTEXT_EXTENSION_TAG, text=text, mode=mode))
    return blocks


def _legacy_meta(meta: LegacyToolCallMeta | None) -> ToolCallMeta | None:
    if meta is None:
        return None
    if type(meta) is not LegacyToolCallMeta:
        raise TypeError("Invalid legacy tool timing metadata")
    return ToolCallMeta(
        application_time=meta.application_time,
        application_time_ms=meta.application_time_ms,
        approval_duration_ms=meta.approval_duration_ms,
        invocation_start_offset_ms=meta.invocation_start_offset_ms,
        invocation_duration_ms=meta.invocation_duration_ms,
        end_time_offset_ms=meta.end_time_offset_ms,
    )


def _legacy_mod_applies(block: ModTextBlock, resource_session_id: str | None, audience: set[str]) -> bool:
    if type(block) is not ModTextBlock:
        raise TypeError("Invalid legacy mod block")
    if type(block.visible_characters) is not tuple:
        raise TypeError("Invalid legacy mod audience")
    return (
        resource_session_id is not None and block.resource_session_id == resource_session_id
        and bool(audience) and audience.issubset(block.visible_characters)
    )


class _LegacyMigration:
    def __init__(self, source: v1.History | v2.History | v3.History, resource_session_id: str | None) -> None:
        self.source = source
        self.resource_session_id = resource_session_id
        self.history = History()
        self.blocks: dict[int, FormalBlock] = {}
        self.embedded: dict[int, EmbeddedUserMessage] = {}
        self.parsed_embedded: dict[int, tuple[object, v3.EmbeddedUserMessage]] = {}
        self.tool_mods: dict[int, list[ModTextBlock]] = {}

    def convert(self) -> History:
        if not isinstance(self.source.messages, list):
            raise TypeError("Legacy History messages must be a list")
        messages: dict[int, HistoryMessage] = {}
        for index, original in enumerate(self.source.messages):
            try:
                result = messages.get(id(original))
                if result is None:
                    result = self._message(original, index)
                    messages[id(original)] = result
                self.history.messages.append(result)
            except (AttributeError, TypeError, ValueError) as error:
                raise ValueError(f"Invalid legacy History message at index {index}: {error}") from error

        last_user = self.source.last_user_message
        if last_user is not None:
            if not isinstance(last_user, v1.CharacterConversationMessage) or last_user.role is not Role.USER:
                raise TypeError("Legacy History last_user_message must refer to a user message")
            if id(last_user) not in messages:
                isolated = _LegacyMigration(self.source, self.resource_session_id)
                _validate_message(isolated._message(last_user, -1), set())
        self._restore_tool_mods()
        check_history_links(self.history)
        return self.history

    def _message(self, original: object, index: int) -> HistoryMessage:
        if isinstance(original, (v1.ToolResultMessage, v3.ToolResultMessage)):
            return self._tool_result(original, index)
        if not isinstance(original, v1.BaseMessage) or not isinstance(original.role, Role):
            raise TypeError("Invalid legacy History message type or role")
        blocks, mods = _legacy_blocks(original.content, self.blocks)
        character = original.character_name if isinstance(original, (v1.CharacterMessage, v2.CharacterMessage)) else None
        conversation = original if isinstance(original, v1.CharacterConversationMessage) else None
        visible = _optional_names(conversation.visible_characters) if conversation is not None else None
        response = _optional_names(conversation.response_characters) if conversation is not None else None
        if original.role is Role.USER:
            context = _legacy_context(conversation) if conversation is not None else []
            if isinstance(original, (v2.CharacterConversationMessage, v2.BaseMessage)):
                if not isinstance(original.mod_fixators, list):
                    raise TypeError("Invalid legacy mod fixator list")
                mods = [*original.mod_fixators, *mods]
                processed = original.mod_keywords_processed
            else:
                processed = True
            self._user_mods(context, mods, character, visible)
            return UserMessage(
                character_name=character, content=blocks, visible_characters=visible,
                response_characters=response, context_extensions=context, mod_keywords_processed=processed,
            )
        if mods:
            raise ValueError("Unexpected legacy mod blocks outside user or tool messages")
        if original.role is Role.ASSISTANT:
            if not isinstance(character, str) or not character.strip():
                raise ValueError("An assistant message requires a character name")
            parts: list[ReplyPart] = []
            if conversation is not None:
                _text(conversation.reasoning, optional=True)
                if conversation.reasoning:
                    parts.append(ReasoningPart(text=[TextBlock(text=conversation.reasoning)]))
            if blocks:
                parts.append(ReplyBodyPart(blocks=blocks))
            if conversation is not None:
                parts.extend(_legacy_calls(conversation.tool_calls))
            return AssistantReplyMessage(
                character_name=character, visible_characters=visible, response_characters=response, parts=parts,
            )
        if original.role is Role.SYSTEM:
            if isinstance(original, (v1.SystemStatusMessage, v2.SystemStatusMessage)):
                return SystemStatusMessage(content=blocks)
            return SystemPromptMessage(character_name=character, content=blocks)
        raise TypeError("Legacy tool role requires a formal tool result")

    def _user_mods(
        self, context: list[ContextExtensionBlock], mods: list[ModTextBlock],
        character: str | None, visible: list[str] | None,
    ) -> None:
        if ALL_AGENTS_CHARACTER_REF_NAME in (visible or ()) or (character is None and visible is None):
            return
        audience = set(visible or ())
        if character is not None:
            audience.add(character)
        for block in mods:
            if _legacy_mod_applies(block, self.resource_session_id, audience):
                context.append(ContextExtensionBlock(tag=block.mod_name, text=block.text, mode=ExtensionMode.Mod))
                for name in sorted(audience):
                    self.history.record_mod_load(name, block.mod_name)

    def _tool_result(self, original: v1.ToolResultMessage | v3.ToolResultMessage, index: int) -> ToolResultMessage:
        if type(original) is v3.ToolResultMessage and type(self.source) is v3.History:
            if original.role is not Role.TOOL:
                raise ValueError("Legacy tool results must have the tool role")
            old_blocks, meta, embedded, is_error = original.content, original.call_meta, original.embedded_messages, original.is_error
        elif (
            (type(original) is v1.ToolResultMessage and type(self.source) is v1.History)
            or (type(original) is v2.ToolResultMessage and type(self.source) is v2.History)
        ):
            old_blocks, meta, embedded, is_error = _legacy_tool_fields(original, self.parsed_embedded)
        else:
            raise TypeError("Legacy tool result type does not match its storage version")
        if not isinstance(old_blocks, list) or not isinstance(embedded, list):
            raise TypeError("Invalid legacy tool result body or embedded input")
        content, mods = _legacy_blocks(old_blocks, self.blocks)
        if mods:
            self.tool_mods[index] = mods
        return ToolResultMessage(
            character_name=original.character_name, tool_call_id=original.tool_call_id,
            content=content, is_error=is_error, call_meta=_legacy_meta(meta),
            embedded_messages=[self._embedded(message) for message in embedded],
        )

    def _embedded(self, original: v3.EmbeddedUserMessage) -> EmbeddedUserMessage:
        if type(original) is not v3.EmbeddedUserMessage or original.role is not Role.USER:
            raise TypeError("Invalid legacy embedded user message")
        converted = self.embedded.get(id(original))
        if converted is None:
            if not isinstance(original.content, list):
                raise TypeError("Invalid legacy embedded message body")
            content, mods = _legacy_blocks(original.content, self.blocks)
            if mods:
                raise ValueError("Unexpected legacy mod in embedded input")
            converted = EmbeddedUserMessage(
                character_name=original.character_name, source=original.source, timestamp=original.timestamp,
                visible_characters=_optional_names(original.visible_characters),
                response_characters=_optional_names(original.response_characters), content=content,
            )
            self.embedded[id(original)] = converted
        return converted

    def _restore_tool_mods(self) -> None:
        for call_id, (reply_index, result_index) in index_tool_pairs(self.history.messages).items():
            if result_index is None or result_index not in self.tool_mods:
                continue
            reply, result = self.history.messages[reply_index], self.history.messages[result_index]
            if not isinstance(reply, AssistantReplyMessage) or not isinstance(result, ToolResultMessage):
                raise TypeError("Invalid legacy mod tool pairing")
            if result.is_error or not any(call.id == call_id and call.name == "RecallMod" for call in reply.get_tool_calls()):
                continue
            mods = [
                block for block in self.tool_mods[result_index]
                if _legacy_mod_applies(block, self.resource_session_id, {result.character_name})
            ]
            if not mods:
                continue
            data = [{"name": block.mod_name, "text": block.text} for block in mods]
            for i, block in enumerate(result.content):
                if isinstance(block, StructuredDataBlock) and block.data.get("success") is True and "order" in block.data:
                    if "mods" in block.data:
                        raise ValueError("Conflicting legacy RecallMod body")
                    result.content[i] = StructuredDataBlock(data={**block.data, "mods": data})
                    break
            else:
                result.content.append(StructuredDataBlock(data={"mods": data}))
            for block in mods:
                self.history.record_mod_load(result.character_name, block.mod_name)


def normalize_history(history: object, *, resource_session_id: str | None = None) -> History:
    if type(history) is History:
        check_history_links(history)
        return history
    if not isinstance(history, (v1.History, v2.History, v3.History)):
        raise TypeError("Unsupported History migration source")
    return _LegacyMigration(history, resource_session_id).convert()
