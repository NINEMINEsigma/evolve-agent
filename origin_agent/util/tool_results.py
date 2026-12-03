"""Construct and project current tool results without runtime services."""

from collections.abc import Sequence
import json

from entity.constant import EMBEDDED_USER_MESSAGE_END, EMBEDDED_USER_MESSAGE_START, TOOL_CALL_META_PREFIX
from entity.history_type import (
    EmbeddedUserMessage, FormalBlock, IMediaBlock, StructuredDataBlock, TextBlock, ToolCallMeta, ToolResultMessage,
)
from entity.puretype import JSONObject, JSONValue
from entity.puretype_after import ToolOutput
from util.tool_result_metadata import project_tool_result_time_metadata


def output_from_data(data: JSONObject) -> ToolOutput:
    return ToolOutput(blocks=(StructuredDataBlock(data=data),), is_error=bool(data.get("error")))


def error_output(message: str, **extra: JSONValue) -> ToolOutput:
    if not isinstance(message, str):
        raise TypeError("Tool error messages must be strings")
    return ToolOutput(blocks=(StructuredDataBlock(data={**extra, "error": message}),), is_error=True)


def check_error_result_effects(output: ToolOutput) -> None:
    if output.is_error and (output.user_blocks or output.loaded_mod_names):
        raise ValueError("Error results must not publish mod guidance or user follow-ups")


def require_single_data(output: ToolOutput) -> JSONObject:
    if len(output.blocks) != 1 or not isinstance(output.blocks[0], StructuredDataBlock):
        raise TypeError("This operation requires exactly one structured data block")
    return output.blocks[0].data


def copy_result_block(block: FormalBlock, tool_call_id: str) -> FormalBlock:
    copied = block.model_copy(deep=True)
    if isinstance(copied, IMediaBlock):
        copied.source_tool_call_id = tool_call_id
    return copied


def make_tool_result_message(
    output: ToolOutput, *, tool_call_id: str, character_name: str,
    call_meta: ToolCallMeta | None, embedded_messages: Sequence[EmbeddedUserMessage] = (),
) -> ToolResultMessage:
    check_error_result_effects(output)
    embedded = [message.model_copy(deep=True, update={
        "content": [copy_result_block(block, tool_call_id) for block in message.content],
    }) for message in embedded_messages]
    return ToolResultMessage(
        character_name=character_name, tool_call_id=tool_call_id,
        content=[copy_result_block(block, tool_call_id) for block in output.blocks],
        is_error=output.is_error, call_meta=call_meta.model_copy() if call_meta is not None else None,
        embedded_messages=embedded,
    )


def embedded_blocks(message: EmbeddedUserMessage) -> list[FormalBlock]:
    header = EMBEDDED_USER_MESSAGE_START.format(
        character_name=message.character_name, source=message.source, timestamp=message.timestamp,
        visible_characters=json.dumps(message.visible_characters, ensure_ascii=False),
        response_characters=json.dumps(message.response_characters, ensure_ascii=False),
    )
    return [TextBlock(text=header), *message.content, TextBlock(text=EMBEDDED_USER_MESSAGE_END)]


def tool_result_blocks(message: ToolResultMessage) -> list[FormalBlock]:
    blocks = list(message.content)
    if message.call_meta is not None:
        payload = project_tool_result_time_metadata({"_meta": message.call_meta.model_dump(mode="json")})
        blocks.append(TextBlock(text=TOOL_CALL_META_PREFIX + json.dumps(
            payload["_meta"], ensure_ascii=False, allow_nan=False,
        )))
    for embedded in message.embedded_messages:
        blocks.extend(embedded_blocks(embedded))
    return blocks
