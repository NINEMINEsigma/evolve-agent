"""Construct and validate typed tool outputs without runtime services."""

from __future__ import annotations

from collections.abc import Sequence

from entity.messages import (
    EmbeddedUserMessage,
    MediaBlock,
    MessageBlock,
    ModTextBlock,
    StructuredDataBlock,
    ToolResultMessage,
    validate_formal_blocks,
)
from entity.puretype import JSONObject, JSONValue, Role, ToolCallMeta
from entity.puretype_after import ToolOutput


def output_from_data(data: JSONObject) -> ToolOutput:
    block = StructuredDataBlock(data=data)
    return ToolOutput(blocks=(block,), is_error=bool(data.get("error")))


def error_output(message: str, **extra: JSONValue) -> ToolOutput:
    if not isinstance(message, str):
        raise TypeError("Tool error messages must be strings")
    data: JSONObject = dict(extra)
    data["error"] = message
    return ToolOutput(blocks=(StructuredDataBlock(data=data),), is_error=True)


def validate_tool_output(output: ToolOutput) -> None:
    if not isinstance(output, ToolOutput):
        raise TypeError("Tools must return a ToolOutput")
    if type(output.is_error) is not bool:
        raise TypeError("Tool error status must be a boolean")
    if not isinstance(output.blocks, tuple) or not isinstance(output.user_blocks, tuple):
        raise TypeError("Tool output block sequences must be tuples")
    validate_formal_blocks(output.blocks)
    validate_formal_blocks(output.user_blocks)
    if output.is_error and (
        output.user_blocks or any(isinstance(block, ModTextBlock) for block in output.blocks)
    ):
        raise ValueError("Error results must not publish mod guidance or user follow-ups")


def require_single_data(output: ToolOutput) -> JSONObject:
    validate_tool_output(output)
    if len(output.blocks) != 1 or not isinstance(output.blocks[0], StructuredDataBlock):
        raise TypeError("This operation requires exactly one structured data block")
    return output.blocks[0].data


def _copy_result_block(block: MessageBlock, tool_call_id: str) -> MessageBlock:
    copied = block.model_copy(deep=True)
    if isinstance(copied, MediaBlock):
        copied.source_tool_call_id = tool_call_id
    return copied


def make_tool_result_message(
    output: ToolOutput,
    *,
    tool_call_id: str,
    character_name: str,
    call_meta: ToolCallMeta | None,
    embedded_messages: Sequence[EmbeddedUserMessage] = (),
) -> ToolResultMessage:
    validate_tool_output(output)
    copied_embedded: list[EmbeddedUserMessage] = []
    for embedded in embedded_messages:
        if not isinstance(embedded, EmbeddedUserMessage):
            raise TypeError("Embedded inputs must be formal user messages")
        validate_formal_blocks(embedded.content)
        copied_embedded.append(embedded.model_copy(update={
            "content": [_copy_result_block(block, tool_call_id) for block in embedded.content],
            "visible_characters": list(embedded.visible_characters) if embedded.visible_characters is not None else None,
            "response_characters": list(embedded.response_characters) if embedded.response_characters is not None else None,
        }))
    return ToolResultMessage(
        role=Role.TOOL, character_name=character_name, tool_call_id=tool_call_id,
        content=[_copy_result_block(block, tool_call_id) for block in output.blocks],
        is_error=output.is_error,
        call_meta=call_meta.model_copy() if call_meta is not None else None,
        embedded_messages=copied_embedded,
    )
