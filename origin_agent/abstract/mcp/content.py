"""Map MCP content to formal message blocks without fetching resources."""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Sequence

try:
    from mcp.types import (
        AudioContent,
        BlobResourceContents,
        CallToolResult,
        ContentBlock,
        EmbeddedResource,
        ImageContent,
        ResourceLink,
        TextContent,
        TextResourceContents,
    )
except ImportError as exc:
    raise RuntimeError(
        "The installed MCP SDK must provide text, image, audio, resource link, "
        "embedded resource, and CallToolResult content types"
    ) from exc

from entity.constant import (
    MCP_AUDIO_MIME_FORMATS,
    MCP_CONTENT_INDEX_FIELD,
    MCP_IMAGE_MIME_TYPES,
    MCP_RESULT_META_FIELD,
    MCP_VIDEO_MIME_TYPES,
)
from entity.messages import (
    AudioBlock,
    ImageBlock,
    MessageBlock,
    StructuredDataBlock,
    TextBlock,
    VideoBlock,
)
from entity.puretype import JSONObject
from entity.puretype_after import ToolOutput


def _json_data(data: JSONObject) -> JSONObject:
    try:
        return StructuredDataBlock(data=data).data
    except (TypeError, ValueError):
        raise ValueError("MCP structured data must contain only valid JSON values") from None


def _binary_block(data: str, mime_type: str, category: str) -> MessageBlock:
    if not isinstance(data, str) or not data:
        raise ValueError("MCP binary content requires non-empty Base64 data")
    try:
        decoded = base64.b64decode(data, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("MCP binary content contains invalid Base64 data") from exc
    if not decoded:
        raise ValueError("MCP binary content must not decode to empty data")
    mime = mime_type.strip().lower()
    if category in ("image", "resource") and mime in MCP_IMAGE_MIME_TYPES:
        return ImageBlock(image_url=f"data:{mime};base64,{data}")
    if category in ("audio", "resource") and mime in MCP_AUDIO_MIME_FORMATS:
        return AudioBlock(data=data, format=MCP_AUDIO_MIME_FORMATS[mime])
    if category == "resource" and mime in MCP_VIDEO_MIME_TYPES:
        return VideoBlock(video_url=f"data:{mime};base64,{data}")
    raise ValueError(f"Unsupported MCP {category} MIME type")


def mcp_resource_to_blocks(
    resource: TextResourceContents | BlobResourceContents,
) -> tuple[MessageBlock, ...]:
    if not isinstance(resource, (TextResourceContents, BlobResourceContents)):
        raise TypeError(f"Unsupported MCP resource type: {type(resource).__name__}")
    source: JSONObject = {"uri": str(resource.uri)}
    if resource.mimeType is not None:
        source["mimeType"] = resource.mimeType
    if resource.meta is not None:
        source["_meta"] = _json_data(resource.meta)
    source_block = StructuredDataBlock(data=source)
    if isinstance(resource, TextResourceContents):
        return source_block, TextBlock(text=resource.text)
    if resource.mimeType is None:
        raise ValueError("MCP binary resources require a supported MIME type")
    media = _binary_block(resource.blob, resource.mimeType, "resource")
    return source_block, media


def _matches_structured_json(text: str, canonical_json: str) -> bool:
    try:
        parsed = json.loads(text)
        candidate = json.dumps(parsed, sort_keys=True, ensure_ascii=False, allow_nan=False)
    except (ValueError, RecursionError):
        # 非JSON说明、无效数字或过深文本仍是原始正文，不参与去重。
        return False
    return candidate == canonical_json


def mcp_content_to_blocks(
    content: Sequence[ContentBlock], *, structured_content: JSONObject | None = None,
) -> tuple[MessageBlock, ...]:
    canonical_json = (
        json.dumps(structured_content, sort_keys=True, ensure_ascii=False, allow_nan=False)
        if structured_content is not None else None
    )
    blocks: list[MessageBlock] = []
    for index, item in enumerate(content):
        if not isinstance(item, (TextContent, ImageContent, AudioContent, ResourceLink, EmbeddedResource)):
            raise TypeError(f"Unsupported MCP content type: {type(item).__name__}")
        try:
            if isinstance(item, TextContent):
                if canonical_json is None or not _matches_structured_json(item.text, canonical_json):
                    blocks.append(TextBlock(text=item.text))
            elif isinstance(item, ImageContent):
                blocks.append(_binary_block(item.data, item.mimeType, "image"))
            elif isinstance(item, AudioContent):
                blocks.append(_binary_block(item.data, item.mimeType, "audio"))
            elif isinstance(item, ResourceLink):
                link: JSONObject = {
                    "type": "resource_link", "uri": str(item.uri), "name": item.name,
                }
                if item.title is not None:
                    link["title"] = item.title
                if item.description is not None:
                    link["description"] = item.description
                if item.mimeType is not None:
                    link["mimeType"] = item.mimeType
                if item.size is not None:
                    link["size"] = item.size
                blocks.append(StructuredDataBlock(data=link))
            else:
                blocks.extend(mcp_resource_to_blocks(item.resource))

            metadata: JSONObject = {MCP_CONTENT_INDEX_FIELD: index}
            if item.annotations is not None:
                annotations = item.annotations.model_dump(
                    mode="python", by_alias=True, exclude_none=True,
                )
                metadata["annotations"] = _json_data(annotations)
            if item.meta is not None:
                metadata["_meta"] = _json_data(item.meta)
            if item.annotations is not None or item.meta is not None:
                blocks.append(StructuredDataBlock(data=metadata))
        except (TypeError, ValueError):
            # SDK validation errors can contain original inputs; never expose them.
            raise ValueError(
                f"Cannot map MCP content index {index} of type {type(item).__name__}"
            ) from None
    return tuple(blocks)


def mcp_result_meta_blocks(meta: JSONObject | None) -> tuple[MessageBlock, ...]:
    if meta is None:
        return ()
    data: JSONObject = {MCP_RESULT_META_FIELD: _json_data(meta)}
    return (StructuredDataBlock(data=data),)


def mcp_tool_output(result: CallToolResult) -> ToolOutput:
    structured = _json_data(result.structuredContent) if result.structuredContent is not None else None
    blocks = list(mcp_content_to_blocks(result.content, structured_content=structured))
    if structured is not None:
        blocks.append(StructuredDataBlock(data=structured))
    blocks.extend(mcp_result_meta_blocks(result.meta))
    return ToolOutput(blocks=tuple(blocks), is_error=result.isError)
