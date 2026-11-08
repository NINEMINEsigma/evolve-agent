"""Versioned History decoding, in-memory migration and graph validation."""

from __future__ import annotations

import json
from collections.abc import Collection
from pathlib import Path
from typing import Any

from entity.constant import History_Version, LEGACY_HISTORY_VERSION, LEGACY_HISTORY_V2_VERSION
from entity.puretype import JSONObject, Role, ToolCallMeta
from entity.messages import (
    BaseMessage, CharacterConversationMessage, CharacterMessage, CharacterSystemMessage,
    EmbeddedUserMessage, FunctionCall, History, MediaBlock, MessageBlock, ModTextBlock,
    StructuredDataBlock, SystemStatusMessage, TextBlock, ToolCall, ToolResultMessage,
    validate_formal_blocks,
)
from entity.puretype_after import LegacyHistoryV1, LegacyHistoryV2, LegacyToolResultV1, LegacyToolResultV2
from entity.typeref import make_config, make_history_read_config
from util.message_content import parse_content_blocks


def select_history_key(available_keys: Collection[str]) -> str:
    for key in (History_Version, LEGACY_HISTORY_V2_VERSION, LEGACY_HISTORY_VERSION):
        if key in available_keys:
            return key
    raise ValueError("History file has no supported version key")


def _json_object(value: object) -> JSONObject:
    if not isinstance(value, dict):
        raise TypeError("Persisted structured data must be a JSON object")
    try:
        StructuredDataBlock._validate_data(value)
    except (TypeError, ValueError):
        raise ValueError("Invalid persisted JSON data") from None
    return value


def _optional_names(value: object) -> list[str] | None:
    if value is None:
        return None
    if not isinstance(value, list):
        raise TypeError("Persisted character audiences must be lists")
    names: list[str] = []
    for name in value:
        if not isinstance(name, str):
            raise TypeError("Persisted character names must be strings")
        names.append(name)
    return names


def _validate_call_meta(meta: ToolCallMeta) -> None:
    if type(meta) is not ToolCallMeta or not isinstance(meta.application_time, str):
        raise TypeError("Invalid persisted tool call metadata")
    for value in (
        meta.application_time_ms, meta.approval_duration_ms, meta.invocation_start_offset_ms,
        meta.invocation_duration_ms, meta.end_time_offset_ms,
    ):
        if type(value) is not int:
            raise TypeError("Persisted tool timings must be integers")


def _legacy_call_meta(value: object) -> ToolCallMeta | None:
    if value is None:
        return None
    data = _json_object(value)
    if set(data) != {
        "application_time", "application_time_ms", "approval_duration_ms",
        "invocation_start_offset_ms", "invocation_duration_ms", "end_time_offset_ms",
    }:
        raise ValueError("Invalid legacy tool metadata fields")
    try:
        meta = ToolCallMeta.model_validate(data, strict=True)
    except ValueError:
        raise ValueError("Invalid legacy tool metadata values") from None
    _validate_call_meta(meta)
    return meta


def _has_legacy_protocol_fields(data: JSONObject) -> bool:
    return any(key in data for key in (
        "_meta", "_queued_messages", "queued_messages", "_blocks", "_user_blocks",
    ))


def _json_text_object(text: str) -> dict[str, Any] | None:
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(value, dict):
        return None
    return value


def _legacy_embedded_messages(
    value: object,
    memo: dict[int, History | BaseMessage | EmbeddedUserMessage],
) -> list[EmbeddedUserMessage]:
    if not isinstance(value, list):
        raise TypeError("Legacy embedded messages must be a list")
    messages: list[EmbeddedUserMessage] = []
    for item in value:
        data = _json_object(item)
        if "queued_message" in data:
            if set(data) != {"queued_message"}:
                raise ValueError("Unknown legacy embedded wrapper fields")
            data = _json_object(data["queued_message"])
        if set(data) - {
            "role", "content", "character_name", "source", "timestamp",
            "visible_characters", "response_characters",
        }:
            raise ValueError("Unknown legacy embedded message fields")
        previous = memo.get(id(item))
        if previous is not None:
            if not isinstance(previous, EmbeddedUserMessage):
                raise TypeError("Conflicting legacy embedded message identity")
            messages.append(previous)
            continue
        if data.get("role", "user") != "user":
            raise ValueError("Legacy embedded messages must have the user role")
        if "content" not in data:
            raise ValueError("Legacy embedded message content is missing")
        content = data["content"]
        if not isinstance(content, (str, list)):
            raise TypeError("Legacy embedded content must be text or wire blocks")
        source_fields: dict[str, str] = {}
        for key in ("character_name", "source", "timestamp"):
            field = data.get(key, "")
            if not isinstance(field, str):
                raise TypeError("Legacy embedded source fields must be strings")
            source_fields[key] = field
        # 先做逐项对象检查，避免依赖可变 list 的协变推断。
        if isinstance(content, list):
            wire_content: list[dict[str, Any]] = []
            for block in content:
                if not isinstance(block, dict):
                    raise TypeError("Legacy embedded wire blocks must be objects")
                wire_content.append(block)
            blocks = parse_content_blocks(wire_content)
        else:
            blocks = parse_content_blocks(content)
        message = EmbeddedUserMessage(
            character_name=source_fields["character_name"], source=source_fields["source"],
            timestamp=source_fields["timestamp"], content=blocks,
            visible_characters=_optional_names(data.get("visible_characters")),
            response_characters=_optional_names(data.get("response_characters")),
        )
        memo[id(item)] = message
        messages.append(message)
    return messages


def _legacy_tool_data(
    raw: JSONObject,
    memo: dict[int, History | BaseMessage | EmbeddedUserMessage],
) -> tuple[list[MessageBlock], ToolCallMeta | None, list[EmbeddedUserMessage], bool]:
    data = dict(raw)
    if "_user_blocks" in data:
        raise ValueError("Legacy persisted _user_blocks require manual delivery review")
    meta = _legacy_call_meta(data.pop("_meta", None))
    has_primary = "_queued_messages" in data
    has_alias = "queued_messages" in data
    if has_primary and has_alias and data["_queued_messages"] != data["queued_messages"]:
        raise ValueError("Conflicting legacy embedded message fields")
    embedded: list[EmbeddedUserMessage] = []
    if has_primary or has_alias:
        embedded = _legacy_embedded_messages(
            data["_queued_messages"] if has_primary else data["queued_messages"], memo,
        )
    data.pop("_queued_messages", None)
    data.pop("queued_messages", None)
    blocks: list[MessageBlock] = []
    has_wire_blocks = "_blocks" in data
    if has_wire_blocks:
        wire = data.pop("_blocks")
        if not isinstance(wire, list):
            raise TypeError("Legacy _blocks must be a wire block list")
        wire_blocks: list[dict[str, Any]] = []
        for block in wire:
            if not isinstance(block, dict):
                raise TypeError("Legacy wire blocks must be objects")
            wire_blocks.append(block)
        blocks.extend(parse_content_blocks(wire_blocks))
    is_error = bool(data.get("error"))
    if data or not has_wire_blocks:
        blocks.append(StructuredDataBlock(data=data))
    return blocks, meta, embedded, is_error


def _legacy_tool_content(
    content: str | dict[str, Any] | list[MessageBlock],
    memo: dict[int, History | BaseMessage | EmbeddedUserMessage],
) -> tuple[list[MessageBlock], ToolCallMeta | None, list[EmbeddedUserMessage], bool]:
    if isinstance(content, dict):
        return _legacy_tool_data(_json_object(content), memo)
    if isinstance(content, str):
        data = _json_text_object(content)
        if data is not None and _has_legacy_protocol_fields(data):
            return _legacy_tool_data(_json_object(data), memo)
        return [TextBlock(text=content)], None, [], bool(data and data.get("error"))
    if not isinstance(content, list):
        raise TypeError("Invalid legacy tool content")
    validate_formal_blocks(content)
    blocks = list(content)
    if blocks and type(blocks[-1]) is TextBlock:
        tail = blocks[-1]
        if not isinstance(tail, TextBlock):
            raise TypeError("Invalid legacy trailing text block")
        data = _json_text_object(tail.text)
        if data is not None and _has_legacy_protocol_fields(data):
            migrated, meta, embedded, is_error = _legacy_tool_data(_json_object(data), memo)
            return [*blocks[:-1], *migrated], meta, embedded, is_error
        return blocks, None, [], bool(data and data.get("error"))
    return blocks, None, [], False


def migrate_legacy_history(
    history: LegacyHistoryV1 | LegacyHistoryV2,
    stored_key: str,
) -> History:
    if stored_key == LEGACY_HISTORY_VERSION:
        if type(history) is not LegacyHistoryV1:
            raise TypeError("History v1 must decode to its frozen root")
    elif stored_key == LEGACY_HISTORY_V2_VERSION:
        if type(history) is not LegacyHistoryV2:
            raise TypeError("History v2 must decode to its frozen root")
    else:
        raise ValueError("Only supported legacy History keys may be migrated")
    if not isinstance(history.messages, list):
        raise TypeError("Legacy History messages must be a list")
    current = History()
    memo: dict[int, History | BaseMessage | EmbeddedUserMessage] = {id(history): current}

    def convert(message: BaseMessage | LegacyToolResultV1 | LegacyToolResultV2) -> BaseMessage:
        converted: BaseMessage
        previous = memo.get(id(message))
        if previous is not None:
            if not isinstance(previous, BaseMessage):
                raise TypeError("Conflicting legacy message identity")
            return previous
        if isinstance(message, (LegacyToolResultV1, LegacyToolResultV2)):
            if (
                (stored_key == LEGACY_HISTORY_VERSION and type(message) is not LegacyToolResultV1)
                or (stored_key == LEGACY_HISTORY_V2_VERSION and type(message) is not LegacyToolResultV2)
            ):
                raise TypeError("Legacy tool result version does not match its key")
            if not isinstance(message.role, Role) or message.role != Role.TOOL:
                raise ValueError("Legacy tool results must have the tool role")
            if not isinstance(message.character_name, str) or not isinstance(message.tool_call_id, str):
                raise TypeError("Invalid legacy tool identity fields")
            blocks, meta, embedded, is_error = _legacy_tool_content(message.content, memo)
            fixators: list[ModTextBlock] = []
            processed = True
            if isinstance(message, LegacyToolResultV2):
                if not isinstance(message.result_text_blocks, list):
                    raise TypeError("Legacy tool text blocks must be a list")
                if any(not isinstance(block, TextBlock) for block in message.result_text_blocks):
                    raise TypeError("Invalid legacy tool text block")
                validate_formal_blocks(message.result_text_blocks)
                blocks.extend(message.result_text_blocks)
                if not isinstance(message.mod_fixators, list) or type(message.mod_keywords_processed) is not bool:
                    raise TypeError("Invalid legacy mod processing fields")
                if message.mod_fixators:
                    raise ValueError("Legacy tool results must not carry user mod fixators")
                fixators = message.mod_fixators
                processed = message.mod_keywords_processed
            converted = ToolResultMessage(
                role=message.role, character_name=message.character_name,
                tool_call_id=message.tool_call_id, content=blocks, is_error=is_error,
                call_meta=meta, embedded_messages=embedded,
                mod_fixators=fixators, mod_keywords_processed=processed,
            )
        elif isinstance(message, BaseMessage) and not isinstance(message, ToolResultMessage):
            converted = message
            if stored_key == LEGACY_HISTORY_VERSION:
                converted.mod_fixators = []
                converted.mod_keywords_processed = True
        else:
            raise TypeError("Invalid or mixed-version legacy History message")
        memo[id(message)] = converted
        return converted

    current.messages = [convert(message) for message in history.messages]
    if history.last_user_message is not None:
        last_user = convert(history.last_user_message)
        if not isinstance(last_user, CharacterConversationMessage):
            raise TypeError("History last user reference must be a conversation message")
        current.last_user_message = last_user
    validate_current_history(current)
    return current


def _validate_message_blocks(blocks: list[MessageBlock], media_ids: set[str] | None) -> None:
    validate_formal_blocks(blocks)
    for block in blocks:
        if isinstance(block, MediaBlock) and block.media_id and media_ids is not None:
            if block.media_id in media_ids:
                raise ValueError("Duplicate persisted History media identity")
            media_ids.add(block.media_id)


def _validate_message(message: BaseMessage, media_ids: set[str] | None) -> None:
    if type(message) not in (
        BaseMessage, SystemStatusMessage, CharacterMessage, CharacterSystemMessage,
        CharacterConversationMessage, ToolResultMessage,
    ):
        raise TypeError("Unknown or legacy model in current History")
    if not isinstance(message.role, Role):
        raise TypeError("Persisted message roles must be Role instances")
    if type(message.mod_keywords_processed) is not bool or not isinstance(message.mod_fixators, list):
        raise TypeError("Invalid persisted mod processing fields")
    if message.mod_fixators and message.role != Role.USER:
        raise ValueError("Only formal user messages may carry mod fixators")
    if any(type(block) is not ModTextBlock for block in message.mod_fixators):
        raise TypeError("Invalid persisted mod fixator type")
    validate_formal_blocks(message.mod_fixators)
    if isinstance(message, CharacterMessage) and not isinstance(message.character_name, str):
        raise TypeError("Persisted character names must be strings")
    if isinstance(message.content, list):
        _validate_message_blocks(message.content, media_ids)
    elif isinstance(message.content, dict):
        _json_object(message.content)
    elif not isinstance(message.content, str):
        raise TypeError("Invalid persisted message content")
    if isinstance(message, CharacterConversationMessage):
        for value in (message.reasoning, message.message_suffix, message.dynamic_message_suffix):
            if value is not None and not isinstance(value, str):
                raise TypeError("Invalid persisted conversation text")
        _optional_names(message.visible_characters)
        _optional_names(message.response_characters)
        if message.tool_calls is not None:
            if not isinstance(message.tool_calls, list):
                raise TypeError("Persisted tool calls must be a list")
            for call in message.tool_calls:
                if type(call) is not ToolCall or type(call.function) is not FunctionCall:
                    raise TypeError("Invalid persisted tool call type")
                if any(not isinstance(value, str) for value in (
                    call.id, call.type, call.function.name, call.function.arguments,
                )):
                    raise TypeError("Invalid persisted tool call fields")
    if isinstance(message, ToolResultMessage):
        if message.role != Role.TOOL or not isinstance(message.content, list):
            raise TypeError("Current tool results require the tool role and formal blocks")
        if not isinstance(message.tool_call_id, str) or not message.tool_call_id:
            raise ValueError("Current tool results require a call identity")
        if type(message.is_error) is not bool:
            raise TypeError("Current tool errors must be booleans")
        if message.call_meta is not None:
            _validate_call_meta(message.call_meta)
        if not isinstance(message.embedded_messages, list):
            raise TypeError("Current embedded messages must be a list")
        for embedded in message.embedded_messages:
            if type(embedded) is not EmbeddedUserMessage:
                raise TypeError("Invalid or nested embedded message type")
            if not isinstance(embedded.role, Role) or embedded.role != Role.USER:
                raise ValueError("Embedded messages must have the user role")
            if any(not isinstance(value, str) for value in (
                embedded.character_name, embedded.source, embedded.timestamp,
            )):
                raise TypeError("Invalid embedded message source fields")
            if not isinstance(embedded.content, list):
                raise TypeError("Embedded messages require formal content blocks")
            _validate_message_blocks(embedded.content, media_ids)
            _optional_names(embedded.visible_characters)
            _optional_names(embedded.response_characters)


def validate_current_history(history: History) -> None:
    """Validate known fields in place; never rebuild the persisted object graph."""
    if type(history) is not History or not isinstance(history.messages, list):
        raise TypeError("Current storage requires a formal History root and message list")
    media_ids: set[str] = set()
    for message in history.messages:
        if not isinstance(message, BaseMessage):
            raise TypeError("Invalid persisted History message")
        _validate_message(message, media_ids)
    last_user = history.last_user_message
    if last_user is not None:
        if type(last_user) is not CharacterConversationMessage or last_user.role != Role.USER:
            raise TypeError("Invalid persisted last user reference")
        if all(message is not last_user for message in history.messages):
            _validate_message(last_user, None)


def normalize_loaded_history(
    history: History | LegacyHistoryV1 | LegacyHistoryV2,
    stored_key: str,
) -> History:
    if stored_key == History_Version:
        if not isinstance(history, History):
            raise TypeError("Current History key must decode to the current root")
        validate_current_history(history)
        return history
    if not isinstance(history, (LegacyHistoryV1, LegacyHistoryV2)):
        raise TypeError("Legacy History keys must decode to frozen legacy roots")
    return migrate_legacy_history(history, stored_key)


def load_history_file(path: Path) -> History:
    from interface.filesystem import IFileSystem
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    if not filesystem.exists(path):
        raise FileNotFoundError(f"History file not found: {path}")
    config = make_config(path)
    keys = [
        key for key in (History_Version, LEGACY_HISTORY_V2_VERSION, LEGACY_HISTORY_VERSION)
        if filesystem.contains(key, config)
    ]
    selected = select_history_key(keys)
    loaded = filesystem.load(
        selected, make_history_read_config(path, selected),
        ignore_missing_fields=selected == LEGACY_HISTORY_VERSION,
    )
    if not isinstance(loaded, (History, LegacyHistoryV1, LegacyHistoryV2)):
        raise TypeError("The selected storage root is not a supported History")
    return normalize_loaded_history(loaded, selected)
