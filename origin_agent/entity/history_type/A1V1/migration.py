"""Convert supported storage graphs into the A1V1 message graph."""

from __future__ import annotations

import json
from typing import Any

from entity.history_type import v1, v2, v3, v4, v5
from entity.puretype import JSONObject, Role, ToolCallMeta, AssistantContent, PresentedAssistantContent, CallPosition
from .history import History
from .messages import (
    BaseMessage, CharacterConversationMessage, CharacterMessage, CharacterSystemMessage,
    EmbeddedUserMessage, MediaBlock, MessageBlock, ModTextBlock,
    StructuredDataBlock, SystemStatusMessage, TextBlock, ToolCall, ToolResultMessage,
    ImageBlock, AudioBlock, VideoBlock,
)
from util.json_value import validate_json_value
from util.assistant_content import answer_text, reasoning_text


def _json_object(value: object) -> JSONObject:
    if not isinstance(value, dict):
        raise TypeError("Persisted structured data must be a JSON object")
    validate_json_value(value)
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
    memo: dict[int, tuple[object, EmbeddedUserMessage]],
) -> list[EmbeddedUserMessage]:
    from util.message_content import parse_content_blocks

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
            messages.append(previous[1])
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
        # Keep parsed JSON objects alive for as long as their identities are cached.
        memo[id(item)] = (item, message)
        messages.append(message)
    return messages


def _legacy_tool_data(
    raw: JSONObject,
    memo: dict[int, tuple[object, EmbeddedUserMessage]],
) -> tuple[list[MessageBlock], ToolCallMeta | None, list[EmbeddedUserMessage], bool]:
    from util.message_content import parse_content_blocks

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
    memo: dict[int, tuple[object, EmbeddedUserMessage]],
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
    blocks = list(content)
    if blocks and type(blocks[-1]) is TextBlock:
        tail = blocks[-1]
        data = _json_text_object(tail.text)
        if data is not None and _has_legacy_protocol_fields(data):
            migrated, meta, embedded, is_error = _legacy_tool_data(_json_object(data), memo)
            return [*blocks[:-1], *migrated], meta, embedded, is_error
        return blocks, None, [], bool(data and data.get("error"))
    return blocks, None, [], False


def _convert_tool_result(
    message: v1.ToolResultMessage,
    embedded_memo: dict[int, tuple[object, EmbeddedUserMessage]],
) -> ToolResultMessage:
    if not isinstance(message.role, Role) or message.role != Role.TOOL:
        raise ValueError("Legacy tool results must have the tool role")
    if not isinstance(message.character_name, str) or not isinstance(message.tool_call_id, str):
        raise TypeError("Invalid legacy tool identity fields")
    blocks, meta, embedded, is_error = _legacy_tool_content(message.content, embedded_memo)
    processed = True
    if isinstance(message, v2.ToolResultMessage):
        if not isinstance(message.result_text_blocks, list) or any(
            not isinstance(block, TextBlock) for block in message.result_text_blocks
        ):
            raise TypeError("Invalid legacy tool text blocks")
        blocks.extend(message.result_text_blocks)
        if not isinstance(message.mod_fixators, list) or type(message.mod_keywords_processed) is not bool:
            raise TypeError("Invalid legacy mod processing fields")
        if message.mod_fixators:
            raise ValueError("Legacy tool results must not carry user mod fixators")
        processed = message.mod_keywords_processed
    return ToolResultMessage(
        role=message.role, character_name=message.character_name, tool_call_id=message.tool_call_id,
        content=blocks, is_error=is_error, call_meta=meta, embedded_messages=embedded,
        mod_keywords_processed=processed,
    )


def _stored_block(block: MessageBlock, media_ids: set[str] | None) -> None:
    if type(block) not in (TextBlock, ModTextBlock, StructuredDataBlock, ImageBlock, AudioBlock, VideoBlock):
        raise TypeError("Unsupported block type in persisted History")
    if isinstance(block, MediaBlock) and block.media_id and media_ids is not None:
        if block.media_id in media_ids:
            raise ValueError("Duplicate persisted History media identity")
        media_ids.add(block.media_id)


def _validate_loaded_blocks(blocks: list[MessageBlock], media_ids: set[str] | None) -> None:
    for block in blocks:
        _stored_block(block, media_ids)
        # easysave constructs objects without Pydantic. Reuse the declared field
        # schema at this boundary and retain the original graph and identities.
        type(block).model_validate(dict(block), strict=True)


def _check_message_layout(message: BaseMessage) -> None:
    if type(message) not in (
        BaseMessage, SystemStatusMessage, CharacterMessage, CharacterSystemMessage,
        CharacterConversationMessage, ToolResultMessage,
    ):
        raise TypeError("Unknown or legacy model in current History")
    if message.mod_fixators and message.role != Role.USER:
        raise ValueError("Only formal user messages may carry mod fixators")
    if isinstance(message.content, AssistantContent):
        if message.role != Role.ASSISTANT or not isinstance(message, CharacterConversationMessage):
            raise ValueError("Structured assistant output requires an assistant message")
        positions = [part.call_id for part in message.content.parts if isinstance(part, CallPosition)]
        if positions != [call.id for call in message.tool_calls or ()]:
            raise ValueError("Assistant call positions do not match local calls")


def check_history_links(history: History) -> None:
    """Check storage type support and links before publishing the graph."""
    from util.message_content import iter_message_blocks

    media_ids: set[str] = set()
    for message in history.messages:
        _check_message_layout(message)
        for _, block in iter_message_blocks(message):
            _stored_block(block, media_ids)
        for fixator in message.mod_fixators:
            _stored_block(fixator, None)
    if history.last_user_message is not None and history.last_user_message.role != Role.USER:
        raise ValueError("History last_user_message must refer to a user message")


def _validate_message(message: BaseMessage, media_ids: set[str] | None) -> None:
    if not isinstance(message.role, Role):
        raise TypeError("Persisted message roles must be Role instances")
    if type(message.mod_keywords_processed) is not bool or not isinstance(message.mod_fixators, list):
        raise TypeError("Invalid persisted mod processing fields")
    if any(type(block) is not ModTextBlock for block in message.mod_fixators):
        raise TypeError("Invalid persisted mod fixator type")
    _validate_loaded_blocks(message.mod_fixators, None)
    if isinstance(message, CharacterMessage) and not isinstance(message.character_name, str):
        raise TypeError("Persisted character names must be strings")
    if isinstance(message.content, list):
        _validate_loaded_blocks(message.content, media_ids)
    elif isinstance(message.content, dict):
        _json_object(message.content)
    elif isinstance(message.content, AssistantContent):
        # easysave rebuilds models without validators. Verify nested fields without coercion.
        if isinstance(message.content, PresentedAssistantContent):
            PresentedAssistantContent.model_validate(message.content, strict=True)
            if isinstance(message.content.presentation, list):
                _validate_loaded_blocks(message.content.presentation, media_ids)
        else:
            AssistantContent.model_validate(message.content, strict=True)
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
                if type(call) is not ToolCall:
                    raise TypeError("Invalid persisted tool call type")
                if not isinstance(call.id, str) or not isinstance(call.name, str):
                    raise TypeError("Invalid persisted tool call fields")
                if not isinstance(call.arguments, str):
                    _json_object(call.arguments)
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
            _validate_loaded_blocks(embedded.content, media_ids)
            _optional_names(embedded.visible_characters)
            _optional_names(embedded.response_characters)
    _check_message_layout(message)


def _validate_decoded_history(history: History) -> None:
    """Accept a reconstructed or migrated graph before publishing it to callers."""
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


def _convert_conversation(
    message: v1.CharacterConversationMessage,
    calls_by_identity: dict[int, ToolCall],
) -> CharacterConversationMessage:
    calls = None
    if message.tool_calls is not None:
        calls = []
        for old in message.tool_calls:
            if type(old) is not v1.ToolCall or old.type != "function" or type(old.function) is not v1.FunctionCall:
                raise TypeError("Unexpected legacy function call")
            identity = id(old)
            if identity not in calls_by_identity:
                raw = old.function.arguments
                arguments = _json_text_object(raw)
                calls_by_identity[identity] = ToolCall(
                    id=old.id, name=old.function.name, arguments=raw if arguments is None else arguments,
                )
            calls.append(calls_by_identity[identity])

    body = message.content
    reasoning = message.reasoning
    if isinstance(message, v4.CharacterConversationMessage):
        if "responses_turn" not in message.model_fields_set:
            raise ValueError("Legacy conversation is missing its replay field")
        turn = message.responses_turn
        if turn is not None:
            from llm_clients.responses_codec import decode_items

            if message.role != Role.ASSISTANT:
                raise ValueError("Legacy replay on a non-assistant message")
            expected = v5.StoredResponsesTurn if isinstance(message, v5.CharacterConversationMessage) else v4.ResponsesTurn
            if type(turn) is not expected:
                raise TypeError("Unexpected legacy replay version")
            if not isinstance(turn.scope, str) or not isinstance(turn.items, list):
                raise TypeError("Invalid legacy replay scope or output items")
            output = decode_items("responses/" + turn.scope, turn.items)
            derive_text = derive_reasoning = False
            if isinstance(turn, v5.StoredResponsesTurn):
                if type(turn.derive_content) is not bool or type(turn.derive_reasoning) is not bool:
                    raise TypeError("Invalid legacy projection flags")
                derive_text, derive_reasoning = turn.derive_content, turn.derive_reasoning
                if (derive_text and body != "") or (derive_reasoning and reasoning is not None):
                    raise ValueError("Conflicting legacy display projections")
            if derive_text or body == answer_text(output):
                body = output
            else:
                body = PresentedAssistantContent(source=output.source, parts=output.parts, presentation=body)
            if derive_reasoning or reasoning == reasoning_text(output):
                reasoning = None
            elif reasoning is None:
                reasoning = ""  # Preserve the explicitly empty legacy display.

    return CharacterConversationMessage.model_construct(
        role=message.role, character_name=message.character_name, content=body, reasoning=reasoning,
        visible_characters=message.visible_characters, response_characters=message.response_characters,
        tool_calls=calls, message_suffix=message.message_suffix, dynamic_message_suffix=message.dynamic_message_suffix,
        mod_fixators=message.mod_fixators if isinstance(message, v2.CharacterConversationMessage) else [],
        mod_keywords_processed=message.mod_keywords_processed if isinstance(message, v2.CharacterConversationMessage) else True,
    )


def normalize_history(history: object) -> History:
    if isinstance(history, History):
        _validate_decoded_history(history)
        return history
    if not isinstance(history, (v1.History, v2.History, v3.History, v4.History, v5.History)):
        raise TypeError("Unsupported History migration source")
    if not isinstance(history.messages, list):
        raise TypeError("Legacy History messages must be a list")

    messages_by_identity: dict[int, BaseMessage] = {}
    calls_by_identity: dict[int, ToolCall] = {}
    embedded_by_identity: dict[int, tuple[object, EmbeddedUserMessage]] = {}

    def convert(message: v1.BaseMessage | v1.ToolResultMessage) -> BaseMessage:
        identity = id(message)
        if identity in messages_by_identity:
            return messages_by_identity[identity]
        result: BaseMessage
        if isinstance(message, v1.CharacterConversationMessage):
            result = _convert_conversation(message, calls_by_identity)
        elif isinstance(message, v1.ToolResultMessage):
            if not (
                (type(history) is v1.History and type(message) is v1.ToolResultMessage)
                or (type(history) is v2.History and type(message) is v2.ToolResultMessage)
            ):
                raise TypeError("Legacy tool result version does not match its key")
            result = _convert_tool_result(message, embedded_by_identity)
        elif isinstance(message, v3.ToolResultMessage):
            if isinstance(history, (v1.History, v2.History)):
                raise TypeError("Unexpected formal tool result in legacy History")
            result = ToolResultMessage.model_construct(
                role=message.role, character_name=message.character_name, content=message.content,
                mod_fixators=message.mod_fixators, mod_keywords_processed=message.mod_keywords_processed,
                tool_call_id=message.tool_call_id, is_error=message.is_error,
                call_meta=message.call_meta, embedded_messages=message.embedded_messages,
            )
        elif isinstance(message, v1.BaseMessage):
            fields = dict(
                role=message.role, content=message.content,
                mod_fixators=message.mod_fixators if isinstance(message, v2.BaseMessage) else [],
                mod_keywords_processed=message.mod_keywords_processed if isinstance(message, v2.BaseMessage) else True,
            )
            if type(message) in (v1.CharacterSystemMessage, v2.CharacterSystemMessage):
                result = CharacterSystemMessage.model_construct(character_name=message.character_name, **fields)
            elif type(message) in (v1.CharacterMessage, v2.CharacterMessage):
                result = CharacterMessage.model_construct(character_name=message.character_name, **fields)
            elif type(message) in (v1.SystemStatusMessage, v2.SystemStatusMessage):
                result = SystemStatusMessage.model_construct(**fields)
            elif type(message) in (v1.BaseMessage, v2.BaseMessage):
                result = BaseMessage.model_construct(**fields)
            else:
                raise TypeError(f"Unsupported legacy message type: {type(message).__name__}")
        else:
            raise TypeError("Invalid legacy History message")
        messages_by_identity[identity] = result
        return result

    messages = [convert(message) for message in history.messages]
    last = convert(history.last_user_message) if history.last_user_message is not None else None
    current = History.model_construct(messages=messages, last_user_message=last)
    _validate_decoded_history(current)
    return current
