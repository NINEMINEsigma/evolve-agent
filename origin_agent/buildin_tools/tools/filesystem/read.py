"""Read logical files, directories and media through Sandbox."""

from __future__ import annotations

import base64
import io
import logging
from typing import Any, Literal, TYPE_CHECKING

from abstract.tools.tool import BaseToolSet, TypedTool, TypedToolExecution, ToolHandlerResult, tool_error
from entity.constant import (
    META_FILE_SUFFIX, READ_FILE_DEFAULT_LIMIT, READ_FILE_DEFAULT_MAX_LINE_CHARS,
    READ_FILE_LINE_TRUNCATION_MARKER, READ_FILE_MAX_LINES, READ_IMAGE_MIME_TYPES,
    READ_AUDIO_MIME_TYPES, READ_VIDEO_MIME_TYPES, READ_IMAGE_MAX_BYTES,
    READ_AUDIO_MAX_BYTES, READ_VIDEO_MAX_BYTES, READ_AUDIO_FORMAT_BY_MIME,
)
from entity.error import SandboxError
from entity.messages import AudioBlock, ImageBlock, MessageBlock, StructuredDataBlock, VideoBlock
from entity.puretype import JSONObject, ModalityCapability, ModalityType
from entity.puretype_after import ToolOutput
from system.modality_capability import (
    resolve_active_model_base_url, wrap_forwarded_description, forwarded_tag_for_media,
)
from util.media_files import guess_file_media_type
from util.text_codec import split_lf_lines
from util.text_preview import truncate_lf_lines
from util.tool_results import output_from_data

from ._access import _s, _mcs, _track_agentspace_access
from ._metadata import _read_meta_fields

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext

logger = logging.getLogger(__name__)

try:
    from PIL import Image as PILImage
except Exception:  # pragma: no cover
    logger.debug("PIL not available; image size parsing disabled", exc_info=True)
    PILImage = None  # type: ignore


def _parse_size(raw_bytes: bytes, mime_type: str) -> tuple[int | None, int | None]:
    if mime_type == "image/svg+xml" or PILImage is None:
        return None, None
    try:
        with PILImage.open(io.BytesIO(raw_bytes)) as im:
            return im.width, im.height
    except Exception:
        logger.warning("Failed to parse image dimensions", exc_info=True)
        return None, None


def _select_read_media_route(
    capability: ModalityCapability, media_type: ModalityType, *, force_user: bool,
) -> Literal["tool", "user", "forward"]:
    if media_type == "image":
        tool_support, user_support = capability.vision, capability.user_vision
    elif media_type == "audio":
        tool_support, user_support = capability.audio, capability.user_audio
    elif media_type == "video":
        tool_support, user_support = capability.video, capability.user_video
    else:
        raise ValueError(f"Unsupported Read media type: {media_type!r}")
    if type(force_user) is not bool:
        raise TypeError("Read force_user must be a boolean")
    if type(tool_support) is not bool or type(user_support) is not bool:
        raise TypeError(f"Read {media_type} capability must contain complete boolean support values")
    if not force_user and tool_support:
        return "tool"
    if user_support:
        return "user"
    return "forward"


def _read_media_output(data: JSONObject, block: MessageBlock, *, as_user: bool) -> ToolOutput:
    metadata = StructuredDataBlock(data=data)
    if as_user:
        return ToolOutput(blocks=(metadata,), user_blocks=(block,))
    return ToolOutput(blocks=(block, metadata))


async def _handle_read(args: dict[str, Any], context: ToolContext | None = None) -> dict | ToolOutput:
    path: str = str(args.get("path", "")).strip()
    if not path:
        return tool_error("path is required", path=path)
    offset: int = int(args.get("offset", 0))
    limit: int = int(args.get("limit", READ_FILE_DEFAULT_LIMIT))
    if offset < 0:
        return tool_error("offset must be >= 0", path=path, offset=offset)
    if limit < 1:
        return tool_error("limit must be >= 1", path=path, limit=limit)
    if limit > READ_FILE_MAX_LINES:
        limit = READ_FILE_MAX_LINES
    max_line_chars = args.get("max_line_chars", READ_FILE_DEFAULT_MAX_LINE_CHARS)
    if type(max_line_chars) is not int or max_line_chars < 1:
        return tool_error("max_line_chars must be a positive integer", path=path)

    try:
        resolved = _s().bind_read(path)
    except SandboxError as exc:
        return tool_error(str(exc), path=path)
    if not resolved.exists():
        return tool_error("Path not found", path=path)

    if resolved.is_dir():
        try:
            raw = sorted(resolved.iterdir(), key=lambda entry: entry.name)
        except SandboxError as exc:
            return tool_error(str(exc), path=path)
        metadata_fields = _read_meta_fields(path, is_directory=True, context=context)
        entries: list[str] = []
        for entry in raw:
            name = entry.name
            if name.lower().endswith(META_FILE_SUFFIX) and entry.is_file():
                continue
            entries.append(f"{name}/" if entry.is_dir() else name)
        return {
            "type": "directory", "path": path, "absolute_path": str(resolved.real),
            "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0,
            "entries": entries, "count": len(entries), **metadata_fields,
        }

    if resolved.is_file():
        try:
            _track_agentspace_access(context, [(path, False)])
        except Exception as exc:
            return tool_error(f"Agentspace access lock failed: {exc}", path=path)
        mime_type = guess_file_media_type(resolved.real)
        if mime_type in READ_IMAGE_MIME_TYPES:
            model_name, _, _profile = resolve_active_model_base_url(context)
            if not model_name:
                return tool_error("No LLM model configured; cannot determine vision capability.", path=path)
            force_user = _profile.force_read_media_as_user if _profile is not None else False
            capability = await _mcs().ensure_modality_capability(context)
            route = _select_read_media_route(capability, "image", force_user=force_user)
            if route != "tool":
                if route == "forward":
                    active_profile = _profile
                    forward_profile = (
                        _mcs().resolve_effective_modality_reference_profile(active_profile, "image")
                        if active_profile is not None else None
                    )
                    if active_profile and forward_profile:
                        file_size = resolved.stat().st_size
                        if file_size > READ_IMAGE_MAX_BYTES:
                            return tool_error(
                                f"Image too large: {file_size} bytes (max {READ_IMAGE_MAX_BYTES})",
                                path=path, size=file_size,
                            )
                        try:
                            raw_bytes = resolved.read_bytes()
                            b64 = base64.b64encode(raw_bytes).decode("ascii")
                        except Exception as exc:
                            return tool_error(f"Failed to read image: {exc}", path=path)
                        width, height = _parse_size(raw_bytes, mime_type)
                        logger.info(
                            "read_image | path=%s mime=%s size=%d w=%s h=%s (forwarding to ref profile)",
                            path, mime_type, file_size, width, height,
                        )
                        description = await _mcs().forward_modality_to_ref_profile(
                            context, active_profile, {"base64": b64, "mime_type": mime_type}, "image",
                        )
                        description = wrap_forwarded_description(description, forwarded_tag_for_media("image"))
                        return {
                            "type": "image", "path": path, "absolute_path": str(resolved.real),
                            "mime_type": mime_type, "size": file_size, "width": width, "height": height,
                            "description": description,
                            "_note": (
                                "Image content was forwarded to the referenced vision profile for description. "
                                "The description field contains the model's analysis of the image."
                            ),
                            "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0,
                            "entries": [], "count": None,
                            **_read_meta_fields(path, is_directory=False, context=context),
                        }
                    if force_user:
                        return tool_error(
                            "force_read_media_as_user is enabled; the model does not support images "
                            "in user messages; no active or global image reference Profile is configured.",
                            path=path, model=model_name,
                        )
                    return tool_error(
                        "This provider does not support images inside either tool messages or user messages, "
                        "and no active or global image reference profile is configured, "
                        "so the Read tool cannot deliver image content to the model.",
                        path=path, model=model_name,
                    )
                file_size = resolved.stat().st_size
                if file_size > READ_IMAGE_MAX_BYTES:
                    return tool_error(
                        f"Image too large: {file_size} bytes (max {READ_IMAGE_MAX_BYTES})",
                        path=path, size=file_size,
                    )
                try:
                    raw_bytes = resolved.read_bytes()
                    b64 = base64.b64encode(raw_bytes).decode("ascii")
                except Exception as exc:
                    return tool_error(f"Failed to read image: {exc}", path=path)
                width, height = _parse_size(raw_bytes, mime_type)
                logger.info(
                    "read_image | path=%s mime=%s size=%d w=%s h=%s (user-message route, force_user=%s)",
                    path, mime_type, file_size, width, height, force_user,
                )
                return _read_media_output({
                    "type": "image", "path": path, "absolute_path": str(resolved.real),
                    "mime_type": mime_type, "size": file_size, "width": width, "height": height,
                    "_note": (
                        "Image content will be delivered as a user message after this tool round. "
                        "Do NOT call any more tools — respond directly to receive the image. "
                        "width/height are parsed via Pillow (None for SVG or on failure)."
                    ),
                    "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0,
                    "entries": [], "count": None,
                    **_read_meta_fields(path, is_directory=False, context=context),
                }, ImageBlock(image_url=f"data:{mime_type};base64,{b64}", source_path=path), as_user=True)
            file_size = resolved.stat().st_size
            if file_size > READ_IMAGE_MAX_BYTES:
                return tool_error(
                    f"Image too large: {file_size} bytes (max {READ_IMAGE_MAX_BYTES})",
                    path=path, size=file_size,
                )
            try:
                raw_bytes = resolved.read_bytes()
                b64 = base64.b64encode(raw_bytes).decode("ascii")
            except Exception as exc:
                return tool_error(f"Failed to read image: {exc}", path=path)
            width, height = _parse_size(raw_bytes, mime_type)
            logger.info(
                "read_image | path=%s mime=%s size=%d w=%s h=%s",
                path, mime_type, file_size, width, height,
            )
            return _read_media_output({
                "type": "image", "path": path, "absolute_path": str(resolved.real),
                "mime_type": mime_type, "size": file_size, "width": width, "height": height,
                "_note": (
                    "Image metadata returned. width/height are parsed via Pillow "
                    "(None for SVG or on failure). The image content is attached "
                    "as a multimodal block for direct analysis."
                ),
                "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0,
                "entries": [], "count": None,
                **_read_meta_fields(path, is_directory=False, context=context),
            }, ImageBlock(image_url=f"data:{mime_type};base64,{b64}", source_path=path), as_user=False)
        if mime_type in READ_AUDIO_MIME_TYPES:
            model_name, _, _profile = resolve_active_model_base_url(context)
            if not model_name:
                return tool_error("No LLM model configured; cannot determine audio capability.", path=path)
            force_user = _profile.force_read_media_as_user if _profile is not None else False
            capability = await _mcs().ensure_modality_capability(context)
            route = _select_read_media_route(capability, "audio", force_user=force_user)
            if route != "tool":
                if route == "forward":
                    active_profile = _profile
                    forward_profile = (
                        _mcs().resolve_effective_modality_reference_profile(active_profile, "audio")
                        if active_profile is not None else None
                    )
                    if active_profile and forward_profile:
                        file_size = resolved.stat().st_size
                        if file_size > READ_AUDIO_MAX_BYTES:
                            return tool_error(
                                f"Audio too large: {file_size} bytes (max {READ_AUDIO_MAX_BYTES})",
                                path=path, size=file_size,
                            )
                        try:
                            raw_bytes = resolved.read_bytes()
                            b64 = base64.b64encode(raw_bytes).decode("ascii")
                        except Exception as exc:
                            return tool_error(f"Failed to read audio: {exc}", path=path)
                        audio_format = READ_AUDIO_FORMAT_BY_MIME.get(mime_type, "wav")
                        logger.info(
                            "read_audio | path=%s mime=%s size=%d format=%s (forwarding to ref profile)",
                            path, mime_type, file_size, audio_format,
                        )
                        description = await _mcs().forward_modality_to_ref_profile(
                            context, active_profile, {"base64": b64, "format": audio_format}, "audio",
                        )
                        description = wrap_forwarded_description(description, forwarded_tag_for_media("audio"))
                        return {
                            "type": "audio", "path": path, "absolute_path": str(resolved.real),
                            "mime_type": mime_type, "size": file_size, "description": description,
                            "_note": (
                                "Audio content was forwarded to the referenced audio profile for description. "
                                "The description field contains the model's analysis of the audio."
                            ),
                            "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0,
                            "entries": [], "count": None,
                            **_read_meta_fields(path, is_directory=False, context=context),
                        }
                    if force_user:
                        return tool_error(
                            "force_read_media_as_user is enabled; the model does not support audio "
                            "in user messages; no active or global audio reference Profile is configured.",
                            path=path, model=model_name,
                        )
                    return tool_error(
                        "This provider does not support audio inside either tool messages or user messages, "
                        "and no active or global audio reference profile is configured, "
                        "so the Read tool cannot deliver audio content to the model.",
                        path=path, model=model_name,
                    )
                file_size = resolved.stat().st_size
                if file_size > READ_AUDIO_MAX_BYTES:
                    return tool_error(
                        f"Audio too large: {file_size} bytes (max {READ_AUDIO_MAX_BYTES})",
                        path=path, size=file_size,
                    )
                try:
                    raw_bytes = resolved.read_bytes()
                    b64 = base64.b64encode(raw_bytes).decode("ascii")
                except Exception as exc:
                    return tool_error(f"Failed to read audio: {exc}", path=path)
                audio_format = READ_AUDIO_FORMAT_BY_MIME.get(mime_type, "wav")
                logger.info(
                    "read_audio | path=%s mime=%s size=%d format=%s (user-message route, force_user=%s)",
                    path, mime_type, file_size, audio_format, force_user,
                )
                return _read_media_output({
                    "type": "audio", "path": path, "absolute_path": str(resolved.real),
                    "mime_type": mime_type, "size": file_size,
                    "_note": (
                        "Audio content will be delivered as a user message after this tool round. "
                        "Do NOT call any more tools — respond directly to receive the audio."
                    ),
                    "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0,
                    "entries": [], "count": None,
                    **_read_meta_fields(path, is_directory=False, context=context),
                }, AudioBlock(data=b64, format=audio_format, source_path=path), as_user=True)
            file_size = resolved.stat().st_size
            if file_size > READ_AUDIO_MAX_BYTES:
                return tool_error(
                    f"Audio too large: {file_size} bytes (max {READ_AUDIO_MAX_BYTES})",
                    path=path, size=file_size,
                )
            try:
                raw_bytes = resolved.read_bytes()
                b64 = base64.b64encode(raw_bytes).decode("ascii")
            except Exception as exc:
                return tool_error(f"Failed to read audio: {exc}", path=path)
            audio_format = READ_AUDIO_FORMAT_BY_MIME.get(mime_type, "wav")
            logger.info(
                "read_audio | path=%s mime=%s size=%d format=%s",
                path, mime_type, file_size, audio_format,
            )
            return _read_media_output({
                "type": "audio", "path": path, "absolute_path": str(resolved.real),
                "mime_type": mime_type, "size": file_size,
                "_note": "Audio content attached as a multimodal block for direct analysis.",
                "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0,
                "entries": [], "count": None,
                **_read_meta_fields(path, is_directory=False, context=context),
            }, AudioBlock(data=b64, format=audio_format, source_path=path), as_user=False)
        if mime_type in READ_VIDEO_MIME_TYPES:
            model_name, _, _profile = resolve_active_model_base_url(context)
            if not model_name:
                return tool_error("No LLM model configured; cannot determine video capability.", path=path)
            force_user = _profile.force_read_media_as_user if _profile is not None else False
            capability = await _mcs().ensure_modality_capability(context)
            route = _select_read_media_route(capability, "video", force_user=force_user)
            if route != "tool":
                if route == "forward":
                    active_profile = _profile
                    forward_profile = (
                        _mcs().resolve_effective_modality_reference_profile(active_profile, "video")
                        if active_profile is not None else None
                    )
                    if active_profile and forward_profile:
                        file_size = resolved.stat().st_size
                        if file_size > READ_VIDEO_MAX_BYTES:
                            return tool_error(
                                f"Video too large: {file_size} bytes (max {READ_VIDEO_MAX_BYTES})",
                                path=path, size=file_size,
                            )
                        try:
                            raw_bytes = resolved.read_bytes()
                            b64 = base64.b64encode(raw_bytes).decode("ascii")
                        except Exception as exc:
                            return tool_error(f"Failed to read video: {exc}", path=path)
                        logger.info(
                            "read_video | path=%s mime=%s size=%d (forwarding to ref profile)",
                            path, mime_type, file_size,
                        )
                        description = await _mcs().forward_modality_to_ref_profile(
                            context, active_profile, {"base64": b64, "mime_type": mime_type}, "video",
                        )
                        description = wrap_forwarded_description(description, forwarded_tag_for_media("video"))
                        return {
                            "type": "video", "path": path, "absolute_path": str(resolved.real),
                            "mime_type": mime_type, "size": file_size, "description": description,
                            "_note": "Video content forwarded to the referenced profile for analysis.",
                            "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0,
                            "entries": [], "count": None,
                            **_read_meta_fields(path, is_directory=False, context=context),
                        }
                    if force_user:
                        return tool_error(
                            "force_read_media_as_user is enabled; the model does not support video "
                            "in user messages; no active or global vision_video reference Profile is configured.",
                            path=path, model=model_name,
                        )
                    return tool_error(
                        f"Video not supported by model '{model_name}' in either tool or user messages, "
                        "and no active or global vision_video reference profile is configured.",
                        path=path, model=model_name,
                    )
                if route == "user":
                    file_size = resolved.stat().st_size
                    if file_size > READ_VIDEO_MAX_BYTES:
                        return tool_error(
                            f"Video too large: {file_size} bytes (max {READ_VIDEO_MAX_BYTES})",
                            path=path, size=file_size,
                        )
                    try:
                        raw_bytes = resolved.read_bytes()
                        b64 = base64.b64encode(raw_bytes).decode("ascii")
                    except Exception as exc:
                        return tool_error(f"Failed to read video: {exc}", path=path)
                    logger.info(
                        "read_video | path=%s mime=%s size=%d (user-message route, force_user=%s)",
                        path, mime_type, file_size, force_user,
                    )
                    return _read_media_output({
                        "type": "video", "path": path, "absolute_path": str(resolved.real),
                        "mime_type": mime_type, "size": file_size,
                        "_note": (
                            "Video content will be delivered as a user message after this tool round. "
                            "Do NOT call any more tools — respond directly to receive the video."
                        ),
                        "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0,
                        "entries": [], "count": None,
                        **_read_meta_fields(path, is_directory=False, context=context),
                    }, VideoBlock(video_url=f"data:{mime_type};base64,{b64}", source_path=path), as_user=True)
            file_size = resolved.stat().st_size
            if file_size > READ_VIDEO_MAX_BYTES:
                return tool_error(
                    f"Video too large: {file_size} bytes (max {READ_VIDEO_MAX_BYTES})",
                    path=path, size=file_size,
                )
            try:
                raw_bytes = resolved.read_bytes()
                b64 = base64.b64encode(raw_bytes).decode("ascii")
            except Exception as exc:
                return tool_error(f"Failed to read video: {exc}", path=path)
            logger.info("read_video | path=%s mime=%s size=%d", path, mime_type, file_size)
            return _read_media_output({
                "type": "video", "path": path, "absolute_path": str(resolved.real),
                "mime_type": mime_type, "size": file_size,
                "_note": "Video content attached as a multimodal block for direct analysis.",
                "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0,
                "entries": [], "count": None,
                **_read_meta_fields(path, is_directory=False, context=context),
            }, VideoBlock(video_url=f"data:{mime_type};base64,{b64}", source_path=path), as_user=False)
        try:
            content = resolved.read(offset=offset, limit=limit)
        except SandboxError as exc:
            return tool_error(str(exc), path=path)
        line_count = len(split_lf_lines(content))
        try:
            if not resolved.exists():
                raise SandboxError(f"File not found: {path}")
            if not resolved.is_file():
                raise SandboxError(f"Not a file: {path}")
            # 保留原先独立的全文计行读取，但仍访问同一绑定目标。
            whole_content = resolved.read(limit=0)
            total = whole_content.count("\n") + (
                1 if whole_content and not whole_content.endswith("\n") else 0
            )
            del whole_content
        except SandboxError as exc:
            return tool_error(str(exc), path=path)
        last_line = offset + line_count
        remaining = max(0, total - last_line)
        preview, relative_truncated_lines = truncate_lf_lines(
            content, max_line_chars=max_line_chars, marker=READ_FILE_LINE_TRUNCATION_MARKER,
        )
        truncated_lines = [offset + index for index in relative_truncated_lines]
        return {
            "type": "file", "path": path, "absolute_path": str(resolved.real),
            "total_lines": total, "content": preview, "max_line_chars": max_line_chars,
            "truncated": bool(truncated_lines), "truncated_lines": truncated_lines,
            "remaining": remaining, "offset": offset, "limit": limit, "entries": [], "count": None,
            **_read_meta_fields(path, is_directory=False, context=context),
        }
    return tool_error("Unsupported path type — must be a file or directory", path=path)


_READ_SCHEMA = {
    "description": """Read file text with per-line truncation (preserving original line endings), list directory entries, or read an image/audio/video file (auto-detected by MIME type). Returns total lines and absolute path separately. Supports namespace prefixes: ws:, fork:, fix:, skills:, and read-only namespaces.

## Prerequisites
- The path must exist (file or directory).
- The path must use a namespace prefix.
- Image/audio/video branches automatically probe all six modality/message-path combinations on first access and cache the results. No manual probe is needed. Unknown capability is not unsupported.

## Effect
**File branch**: Select original lines via offset (0-indexed start) and limit (max lines), then apply max_line_chars to each line's body. The default is 1000 Unicode code points per line; any positive integer is allowed, with no disable value. Overlong lines retain their first N code points followed by the literal marker ` ... [truncated]` (including its leading space), followed by the original line ending. Line endings and the marker do not count toward N. Lines at or below N remain verbatim.
Only LF separates lines. CRLF, LF, and trailing newlines are preserved; a lone CR, spaces, and tabs count as body characters. No line-number prefixes, newline normalization, or line wrapping are added. Code-point counting is not UTF-8 byte counting or grapheme-cluster counting; a combining/ZWJ sequence may be cut.
Text results also include max_line_chars (effective value), truncated (whether any body line was shortened), and truncated_lines (absolute 0-indexed original-file line indices, consistent with offset). No truncation means false and an empty list, even if the original text contains the marker. total_lines and remaining are based on the original lines: remaining=0 can coexist with truncated=true. Empty files and offsets at/beyond EOF return empty content, false, and an empty list.
max_line_chars is validated before any target/metadata read or media probe for ALL branches. A valid value is only applied to text content, not directory entries, media payloads/descriptions, or automatically attached metadata; those branches do not gain the three text truncation fields.
**Directory branch**: Returns entry names; directory entries suffixed with '/'. Files ending in `.meta` (case-insensitive) are hidden; directories with that suffix remain visible. `count` is the filtered entry count. offset and limit are ignored for directories (filled as 0).
**Image branch**: Auto-detected by MIME type (PNG, JPEG, WebP, GIF, BMP, TIFF, SVG; max 20 MB). With the default Profile policy:
- Tool-message support is true: deliver media blocks directly in the tool message, followed by the metadata below.
- Tool-message support is false but user-message support is true: deliver via a follow-up user message after the current tool round completes. The metadata includes a note advising you NOT to call any more tools; the media is appended after the current tool batch.
- Neither path is supported: forward to the active `vision_image_profile`, or the global image reference when the active reference is unset, and return a `description` without raw media blocks. An explicitly configured active reference never falls back to the global reference on failure.
- Neither path is supported and no reference is configured: return an error without reading the target media payload.

When the active Profile has `force_read_media_as_user=true`, new Read calls never deliver raw media in tool messages, even when tool-message support is true. User-message support must still be true to use follow-up delivery; otherwise use the same reference-forwarding or error path, never fall back to tool delivery. This policy applies to images, audio and video. It does not change existing History, other tools, media-instance sending controls, or the six capability probes (which may still send tool-message test media). The policy is not a Read argument.
offset and limit are ignored for images (filled as 0).

**Audio branch**: Auto-detected by MIME type (WAV, MP3; max 25 MB). Same four-state delivery as the image branch: tool media, follow-up user media, forwarded description, or error. offset and limit are ignored for audio (filled as 0).

**Video branch**: Auto-detected by MIME type (MP4; max 50 MB). Same four-state delivery as the image branch: tool media, follow-up user media, forwarded description (via `vision_video_profile`), or error. offset and limit are ignored for video (filled as 0).

All branches return absolute_path (resolved absolute path), total_lines (line count; 0 for directories/images/audio/video), entries (directory entries; empty array for files/images/audio/video), and a type discriminant ("file", "directory", "image", "audio", or "video").

## Metadata files
After a successful read, the complete target name plus `.meta` is read as a sibling metadata file: `ws:a.py` uses `ws:a.py.meta`; `ws:docs/` uses `ws:docs.meta`, never `ws:docs/.meta`. Namespace roots do not attach metadata. Reading a `.meta` target explicitly does not look for another `.meta` layer. Suffix recognition is case-insensitive; automatic lookup appends lowercase `.meta`.
- A standalone `[key]` line starts a string field. The value extends up to the next key line or EOF; all indentation, blank lines and trailing newlines are preserved. Keys are case-sensitive, are not trimmed, and cannot be empty/whitespace-only or contain brackets or line breaks. Key markers have no surrounding whitespace. LF and CRLF delimit lines; a lone CR remains content.
- Duplicate keys, invalid bracketed key lines and non-whitespace text before the first key are format errors. Empty/whitespace-only files yield an empty object; an empty field yields an empty string. There is no escape syntax for a standalone `[key]` line inside a value.
- A valid metadata file adds `meta` as a flat string-to-string object. A missing file omits `meta`. A read/access/format failure adds `meta` as an error string without failing the original read. Metadata file access uses the same sandbox checks and workspace file access registration.
- Automatically attached metadata is read in full, independently of the target's offset/limit/max_line_chars, including for images/audio/video. When a `.meta` file is explicitly the Read target, its text content is subject to pagination and max_line_chars, without looking for `.meta.meta`. Metadata is returned only as data; it does not configure or execute any application behavior, and reading never creates or updates it.
- Example fields in an otherwise unchanged successful result: `"meta": {"title": "Example"}`; on failure: `"meta": "元数据存在但解析失败（ws:a.py.meta）：line 3: duplicate metadata key: title"`. Tool timing metadata is delivered independently.

## Returns
File branch:
```json
{"type": "file", "path": "ws:a.py", "absolute_path": "...", "total_lines": 100, "content": "first line\r\nsecond line\r\n", "remaining": 98, "offset": 0, "limit": 2, "max_line_chars": 1000, "truncated": false, "truncated_lines": [], "entries": [], "count": null}
```
For a file containing only `abcdef` with no trailing newline, max_line_chars=3 returns:
```json
{"type": "file", "path": "ws:short.txt", "absolute_path": "...", "total_lines": 1, "content": "abc ... [truncated]", "remaining": 0, "offset": 0, "limit": 100, "max_line_chars": 3, "truncated": true, "truncated_lines": [0], "entries": [], "count": null}
```
Directory branch:
```json
{"type": "directory", "path": "ws:src", "absolute_path": "...", "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0, "entries": ["a.py", "sub/"], "count": 2}
```
Image branch metadata (the tool-message path also includes the image block):
```json
{"type": "image", "path": "ws:uploads/screenshot.png", "absolute_path": "...", "mime_type": "image/png", "size": 12345, "width": 800, "height": 600, "_note": "Image metadata returned...", "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0, "entries": [], "count": null}
```
Image branch (user-message fallback path):
```json
{"type": "image", "path": "ws:uploads/screenshot.png", "absolute_path": "...", "mime_type": "image/png", "size": 12345, "width": 800, "height": 600, "_note": "Image content will be delivered as a user message after this tool round. Do NOT call any more tools...", "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0, "entries": [], "count": null}
```
`width`/`height` are parsed via Pillow; `null` for SVG or on parse failure.

Video branch metadata (the tool-message path also includes the video block):
```json
{"type": "video", "path": "ws:uploads/demo.mp4", "absolute_path": "...", "mime_type": "video/mp4", "size": 123456, "_note": "Video content attached as a multimodal block for direct analysis.", "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0, "entries": [], "count": null}
```
Video branch (user-message fallback path):
```json
{"type": "video", "path": "ws:uploads/demo.mp4", "absolute_path": "...", "mime_type": "video/mp4", "size": 123456, "_note": "Video content will be delivered as a user message after this tool round. Do NOT call any more tools...", "total_lines": 0, "content": "", "remaining": 0, "offset": 0, "limit": 0, "entries": [], "count": null}
```

## When to Use
- Targets a file → file branch; targets a directory → directory branch; image/audio/video files → image/audio/video branch (auto-detected).
- Use skills: prefix to replace the old read_skill_file tool (e.g. Read(path="skills:my-skill/scripts/hello.py")).
- Use absolute_path to resolve paths when you have a readable target.
- Read image/audio/video files: multimodal capability is automatically probed on first access. Even if the provider rejects multimodal in tool messages, Read can still deliver images/audio/video via a follow-up user message when the provider accepts multimodal in user messages.

## Side Effects / Notes
- No file system side effects, read-only query; truncation never modifies the file.
- The truncation marker is not original file content. Do not copy an inserted marker into PatchEdit matches or write it back as file text. A shortened line is not the complete original line, even when its prefix could be used for a unique substring match.
- To inspect more of a long line, repeat the same offset/limit with a larger finite max_line_chars; there is no character-offset continuation or unlimited mode.
- offset < 0 or limit < 1 returns an error; limit above READ_FILE_MAX_LINES is capped at that line limit.
- max_line_chars must be a positive integer for every target. Explicit null, booleans, strings, floats, arrays/objects, zero, and negative values return an error; only an omitted value uses the default.
- Per-line truncation is not a total output limit or a bound on full-file reading/decoding memory usage.
- Non-existent or unsupported paths return a descriptive error.
- For directories, images, and audio, offset/limit are ignored and filled as 0.
- Image/audio/video branches return an error when no delivery path allowed by the active Profile policy is supported and no reference Profile is configured; the target media payload is not read.
- User-message delivery: when user-message capability is supported and either the default fallback or force_read_media_as_user policy selects it, the media arrives as a follow-up user message after the current tool batch. Existing tool-call pairing and batch timing remain unchanged.""",
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "File logical path. "
                "Must use a namespace prefix: fork:, ws:, fix:, or skills:.",
            },
            "offset": {
                "type": "integer",
                "description": "Starting line number, 0-indexed (default 0). "
                "Selects original lines before per-line truncation; no line-number prefixes are added.",
                "default": 0, "minimum": 0,
            },
            "limit": {
                "type": "integer",
                "description": "Maximum number of lines to return (default 100, hard cap defined by READ_FILE_MAX_LINES).",
                "default": 100, "minimum": 1, "maximum": READ_FILE_MAX_LINES,
            },
            "max_line_chars": {
                "type": "integer",
                "description": "Maximum Unicode code points per text line (default 1000). "
                "Must be a positive integer; cannot be disabled. Line endings and the "
                "' ... [truncated]' marker do not count toward the limit. "
                "Validated for all targets; ignored for directories and media. "
                "Automatically attached metadata is not truncated.",
                "default": READ_FILE_DEFAULT_MAX_LINE_CHARS, "minimum": 1,
            },
        },
        "required": ["path"],
    },
}


class ReadTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None), name="Read", toolset="filesystem", schema=_READ_SCHEMA,
            no_timeout=True, is_async=True,
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        result = await _handle_read(execution.arguments, execution.context)
        return ToolHandlerResult[None](output=result if isinstance(result, ToolOutput) else output_from_data(result))


TOOLSET = BaseToolSet(name="filesystem", tools=(ReadTool(),))
