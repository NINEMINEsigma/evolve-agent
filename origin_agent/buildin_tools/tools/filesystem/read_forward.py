"""Forward ordered media files to an explicit Profile through filesystem tools."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from collections.abc import Iterable

from abstract.tools.tool import (
    BaseToolSet,
    ToolHandlerResult,
    TypedTool,
    TypedToolExecution,
)
from entity.constant import READ_AUDIO_FORMAT_BY_MIME, READ_FORWARD_MAX_PAYLOAD_BYTES
from entity.error import (
    AgentspaceError,
    LLMAPIStatusError,
    LLMEmptyResponseError,
    ProfileNotFoundError,
    SandboxError,
    UnsupportedModalityError,
)
from entity.history_type import FormalBlock, History, TextBlock, UserMessage
from entity.puretype import ModalityType, ToolAvailability, ToolDangerLevel
from util.message_content import block_as_object
from entity.puretype_after import ToolOutput
from interface.llm_profile_store import ILLMProfileStore
from interface.runtime_system import IRuntimeSystem
from interface.sandbox import ISandbox, ISandboxReadAccess
from system.lifecycle import requires_lifecycle_propagation
from system.llm_clients import LLMClientScope
from system.modality_capability import build_media_content_block
from util.media_files import classify_media_mime, guess_file_media_type
from util.tool_results import error_output, output_from_data

logger = logging.getLogger(__name__)


def _base64_encoded_size(raw_size: int) -> int:
    """Calculate a lower bound before reading and encoding any media."""
    return 4 * ((raw_size + 2) // 3)


def _measure_content_payload(blocks: Iterable[FormalBlock]) -> int:
    """Measure the compact content-block JSON as UTF-8 bytes, one block at a time."""
    payload_size = 2  # JSON 数组的左右括号
    for index, block in enumerate(blocks):
        if index:
            payload_size += 1  # 块间逗号
        serialized = json.dumps(
            block_as_object(block),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        payload_size += len(serialized.encode("utf-8"))
    return payload_size


async def _handle_read_forward(execution: TypedToolExecution[None]) -> ToolOutput:
    args = execution.arguments
    context = execution.context
    raw_paths = args.get("paths")
    profile_name = str(args.get("profile_name", "")).strip()
    prompt = str(args.get("prompt", "")).strip()

    if not isinstance(raw_paths, list) or not raw_paths:
        return error_output("paths must be a non-empty array of strings")

    paths: list[str] = []
    for index, raw_path in enumerate(raw_paths, start=1):
        if not isinstance(raw_path, str) or not raw_path.strip():
            return error_output(
                "Each item in paths must be a non-empty string",
                index=index,
                path=raw_path if isinstance(raw_path, str) else "",
            )
        paths.append(raw_path.strip())

    if not profile_name:
        return error_output("profile_name is required")
    if not prompt:
        return error_output("prompt is required")

    sandbox = context.app.get_system(ISandbox)
    # 序号、逻辑路径、已授权绑定读取、MIME、模态、初检大小、单文件上限。
    validated_files: list[tuple[int, str, ISandboxReadAccess, str, ModalityType, int, int]] = []
    for index, path in enumerate(paths, start=1):
        try:
            resolved = sandbox.bind_read(path)
        except SandboxError as exc:
            return error_output(str(exc), index=index, path=path)

        try:
            if not resolved.exists():
                return error_output("Path not found", index=index, path=path)
            if resolved.is_dir():
                return error_output(
                    "ReadForward only supports image/audio/video files, not directories",
                    index=index,
                    path=path,
                )
            if not resolved.is_file():
                return error_output("Path is not a regular file", index=index, path=path)
        except OSError as exc:
            return error_output(f"Failed to inspect file: {exc}", index=index, path=path)

        mime_type = guess_file_media_type(resolved.real)
        classification = classify_media_mime(mime_type)
        if classification is None:
            return error_output(
                "Unsupported file type: only image/audio/video files are supported",
                index=index,
                path=path,
                mime_type=mime_type,
            )
        media_type, max_size = classification

        try:
            file_size = resolved.stat().st_size
        except OSError as exc:
            return error_output(f"Failed to inspect file: {exc}", index=index, path=path)
        if file_size <= 0:
            return error_output(
                "Empty media file is not supported",
                index=index,
                path=path,
                size=file_size,
            )
        if file_size > max_size:
            return error_output(
                f"File too large: {file_size} bytes (max {max_size})",
                index=index,
                path=path,
                mime_type=mime_type,
                size=file_size,
                max_size=max_size,
            )
        validated_files.append(
            (index, path, resolved, mime_type, media_type, file_size, max_size)
        )

    store = context.app.get_system(ILLMProfileStore)
    try:
        # 名称解析与完整引用图快照共用原Store锁；锁内没有文件正文读取或await。
        with store.locked():
            root_profile = store.get_profile(profile_name)
            ref_profile = store.snapshot_profile(root_profile)
    except ProfileNotFoundError as exc:
        return error_output(str(exc), profile_name=profile_name)

    if not ref_profile.llm_client_name:
        return error_output(
            f"Profile '{profile_name}' has no llm_client_name configured",
            profile_name=profile_name,
        )

    minimum_payload_size = sum(
        _base64_encoded_size(file_size)
        for _, _, _, _, _, file_size, _ in validated_files
    )
    if minimum_payload_size > READ_FORWARD_MAX_PAYLOAD_BYTES:
        return error_output(
            "ReadForward payload exceeds the 45 MiB limit",
            minimum_payload_size=minimum_payload_size,
            max_payload_size=READ_FORWARD_MAX_PAYLOAD_BYTES,
        )

    # 先登记全部明确文件；登记上下文不跨模型等待，轮次锁由所属Loop统一释放。
    for index, path, _, _, _, _, _ in validated_files:
        try:
            with context.agentspace_access([(path, False)]):
                pass
        except AgentspaceError as exc:
            return error_output(
                f"Agentspace access lock failed: {exc}", index=index, path=path,
            )

    blocks: list[FormalBlock] = []
    for index, path, read_access, mime_type, media_type, _, max_size in validated_files:
        try:
            raw_bytes = read_access.read_bytes()
        except OSError as exc:
            return error_output(f"Failed to read file: {exc}", index=index, path=path)

        if not raw_bytes:
            return error_output(
                "Media file became empty while reading", index=index, path=path,
            )
        if len(raw_bytes) > max_size:
            return error_output(
                f"File too large after reading: {len(raw_bytes)} bytes (max {max_size})",
                index=index,
                path=path,
                mime_type=mime_type,
                size=len(raw_bytes),
                max_size=max_size,
            )

        b64 = base64.b64encode(raw_bytes).decode("ascii")
        blocks.append(TextBlock(text=f"File {index}: {path} ({mime_type})"))
        if media_type == "audio":
            media_data = {
                "base64": b64,
                "format": READ_AUDIO_FORMAT_BY_MIME.get(mime_type, "wav"),
            }
        else:
            media_data = {"base64": b64, "mime_type": mime_type}
        media_block = build_media_content_block(media_data, media_type)
        if media_block is None:
            return error_output(
                "Failed to construct media content block",
                index=index,
                path=path,
                mime_type=mime_type,
            )
        blocks.append(media_block)

    blocks.append(TextBlock(text=prompt))
    payload_size = _measure_content_payload(blocks)
    if payload_size > READ_FORWARD_MAX_PAYLOAD_BYTES:
        return error_output(
            "ReadForward payload exceeds the 45 MiB limit",
            payload_size=payload_size,
            max_payload_size=READ_FORWARD_MAX_PAYLOAD_BYTES,
        )

    messages = [UserMessage(content=blocks)]
    runtime = context.app.get_system(IRuntimeSystem)
    if context.is_interrupted:
        raise asyncio.CancelledError
    runtime.require_running()
    logger.info(
        "read_forward | session=%s files=%d payload=%d profile=%s started",
        context.session_id, len(validated_files), payload_size, profile_name,
    )

    scope = LLMClientScope(
        runtime,
        owner=f"read-forward:{context.session_id}:{context.character_name}:{context.round_id}",
    )
    primary_error: BaseException | None = None
    try:
        try:
            client = scope.get_client(ref_profile)
            response = await client.chat(History(messages=messages))
            content = response.content or ""
            if not content.strip():
                raise LLMEmptyResponseError(
                    f"Profile '{profile_name}' returned an empty response"
                )
        except BaseException as error:
            primary_error = error
            raise
        finally:
            try:
                scope.close()
            except BaseException as error:
                if primary_error is not None and error is not primary_error:
                    raise BaseExceptionGroup(
                        "ReadForward request and cleanup failed", [primary_error, error],
                    ) from None
                raise
    except (UnsupportedModalityError, LLMAPIStatusError, LLMEmptyResponseError) as exc:
        if requires_lifecycle_propagation(exc):
            raise
        logger.warning(
            "read_forward | session=%s files=%d payload=%d profile=%s error_type=%s",
            context.session_id, len(validated_files), payload_size, profile_name,
            type(exc).__name__,
        )
        return error_output(
            f"Forwarding failed: {type(exc).__name__}: {exc}", profile_name=profile_name,
        )

    logger.info(
        "read_forward | session=%s files=%d payload=%d profile=%s success",
        context.session_id, len(validated_files), payload_size, profile_name,
    )
    return output_from_data({"content": content})


class ReadForwardTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            name="ReadForward",
            toolset="filesystem",
            state_type=type(None),
            schema={
                "description": """Read multiple image/audio/video files and forward them to a specified LLM profile in one user message and one logical LLM call, with one custom prompt appended after all media. Load the filesystem toolset first.

## Prerequisites
- `paths` must be a non-empty array of logical file paths. There is no separate file-count limit.
- Every path must exist, resolve to a regular file, and use a supported image/audio/video MIME type.
- Every individual file must satisfy its modality limit: images 20 MiB, audio 25 MiB, video 50 MiB.
- The generated compact JSON content-block payload, including Base64 data, labels, and prompt, must not exceed 45 MiB.
- `profile_name` must identify an existing LLMProfile with `llm_client_name` configured. Its complete configuration is captured for this call.

## File Labels and Accurate References
Files preserve the exact `paths` order, including duplicates. Immediately before each media block, the target profile receives a text label in this format:
`File <1-based index>: <logical path> (<MIME type>)`
Use the file number or logical path in `prompt` when asking the target profile to compare or reference specific files.

## Effect
Validates every file before sending anything, registers explicit workspace file access for this reply, reads and Base64-encodes all files in order, builds ordered `label + media` pairs, appends `prompt` exactly once, and sends all blocks in one user message through one logical `client.chat()` call. Images, audio, and video may be mixed in the same request. If any file is invalid, the entire call fails and no partial request is sent. File validation is not a transactional content snapshot.

## Returns
```json
{"content": "AI response text"}
```
On error: `{"error": "..."}`. File-specific errors also identify the 1-based index and logical path. Only response text is returned; raw media is not added to the caller's History or delivered as a user follow-up.

## Side Effects / Notes
- Read-only file access plus a logical LLM call; no file-system writes.
- The selected Profile handles the media request directly.
- The explicit target is used directly, without falling back to the active or global reference profiles. Read's `force_read_media_as_user` policy does not control this tool.
- A client must faithfully send every media block or raise an error; it must not silently drop or replace unsupported media.
- Mixed-modality support ultimately depends on the target client and provider, which may reject the request explicitly.
- Existing client/provider retries still apply, so one logical call is not a guarantee of one HTTP request. This tool adds no retries or split requests.
- The 45 MiB limit measures generated content-block JSON, not the final provider HTTP request body or total process memory.
- Client retirement uses the existing managed cleanup flow; retirement does not mean physical SDK closure has already completed.""",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "paths": {
                            "type": "array",
                            "minItems": 1,
                            "items": {"type": "string"},
                            "description": "Ordered logical paths of image/audio/video files. Each file is labeled for the target profile as `File <1-based index>: <logical path> (<MIME type>)`; use these numbers or paths in `prompt` for accurate references. Namespace prefixes such as fork:, ws:, fix:, skills:, and available read-only namespaces are required.",
                        },
                        "profile_name": {
                            "type": "string",
                            "description": "Name of the target LLM profile to forward to (matched by LLMProfile.name).",
                        },
                        "prompt": {
                            "type": "string",
                            "description": "The single analysis instruction appended after all labeled media blocks. Refer to specific inputs by their `File N` label or logical path.",
                        },
                    },
                    "required": ["paths", "profile_name", "prompt"],
                },
            },
            no_timeout=True,
            is_async=True,
            danger_level=ToolDangerLevel.safe,
            availability=ToolAvailability.EVERY,
            accepts_following_calls=True,
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=await _handle_read_forward(execution))


TOOLSET = BaseToolSet(
    name="filesystem", tools=(ReadForwardTool(),), loaded_by_default=False,
)
