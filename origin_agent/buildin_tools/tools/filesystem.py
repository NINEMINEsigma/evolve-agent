"""文件系统工具 — 所有路径均为逻辑路径（带命名空间前缀）。

模块导出 ``TOOLSET`` 对象，工具类通过调用态材料访问当前会话。
每个工具 handler 通过 ``Application.current().get_system(ISandbox)`` 获取共享的 ``Sandbox`` 实例解析路径。

路径格式：``namespace:relative/path``
  - ``fork:``    读写（进化代码目标）
  - ``ws:``      读写（通用 agent 工作空间）
  - ``fix:``     读写（修复目标，仅 fallback 模式）
  - ``skills:``  读写（skill 文件目录）
  - ``third:``   只读（第三方子模块）
  - ``custom_hooks:``      只读（自定义钩子）
  - ``custom_llm_client:`` 只读（自定义 LLM 客户端）
  - ``custom_tools:``      只读（自定义工具）
  - ``custom_mods:``       只读（功能指导原文件）
  - fast 模式还可使用 Sandbox 单例全局注册的动态命名空间；动态列表不是固定闭集，
    每个空间按自身配置提供工具层只读或读写权限。
"""
from __future__ import annotations

from interface.agentspace_service import IAgentspaceService
from interface.lsp_manager import ILSPManager
from interface.modality_capability_system import IModalityCapabilitySystem
from interface.sandbox import ISandbox

import base64
import io
import json
import logging
import mimetypes
import re
from typing import Any, Dict, Literal, TYPE_CHECKING

from abstract.tools.tool import (
    TypedTool, BaseToolSet, ToolExecution, TypedToolExecution, ToolHandlerResult, tool_error, tool_result,
)
from entity.puretype import JSONObject, ModalityCapability, ModalityType, ToolDangerLevel, SessionFileChangeOperation
from entity.messages import AudioBlock, ImageBlock, MessageBlock, StructuredDataBlock, VideoBlock
from entity.puretype_after import ToolOutput
from util.tool_results import output_from_data
from ._file_changes import FileChangeRecorder
from entity.constant import (
    EDIT_FILE_MAX_CHARS,
    META_FILE_SUFFIX,
    READ_FILE_DEFAULT_LIMIT,
    READ_FILE_DEFAULT_MAX_LINE_CHARS,
    READ_FILE_LINE_TRUNCATION_MARKER,
    READ_FILE_MAX_LINES,
    WRITE_FILE_MAX_CHARS,
    WRITE_FILE_TRUNCATION_TAIL,
)
from entity.error import MetaFormatError, SandboxError
from util.file_metadata import parse_meta_content
from system.sandbox import Access
from util.text_codec import split_lf_lines
from util.text_preview import truncate_lf_lines
from pathlib import Path

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext

try:
    from PIL import Image as PILImage
except Exception:  # pragma: no cover — PIL is optional
    logger = logging.getLogger(__name__)
    logger.debug("PIL not available; image size parsing disabled", exc_info=True)
    PILImage = None  # type: ignore

from system.modality_capability import (
    resolve_active_model_base_url,
    wrap_forwarded_description,
    forwarded_tag_for_media,
)

logger = logging.getLogger(__name__)


def _s() -> ISandbox:
    """委托到 Application 已注册的 Sandbox System。"""
    from system.application import Application
    return Application.current().get_system(ISandbox)


def _mcs() -> IModalityCapabilitySystem:
    """委托到 Application 已注册的 ModalityCapabilitySystem。"""
    from system.application import Application
    return Application.current().get_system(IModalityCapabilitySystem)


def _read_meta_fields(
    path: str,
    is_directory: bool,
    context: ToolContext | None = None
    ) -> JSONObject:
    """读取已校验目标的同级元数据；缺失省略字段，失败不影响正文。"""
    namespace, relative = path.split(":", 1)
    # 原目标已经过 resolve_read 校验；这里只统一分隔符和当前目录写法，
    # 保留逻辑别名，而不是从符号链接的物理目标反推同级路径。
    parts = [part for part in relative.replace("\\", "/").split("/") if part not in ("", ".")]
    if not parts or parts[-1].lower().endswith(META_FILE_SUFFIX):
        return {}
    logical = f"{namespace.strip()}:{'/'.join(parts)}"
    meta_path = logical + META_FILE_SUFFIX
    from system.application import Application
    from entity.constant import VISUAL_REDIRECT_KEY
    visual_service = Application.current().get_system(IAgentspaceService).visual_resources
    visual_source = visual_service.match_source_directory(logical) if is_directory else None
    try:
        sandbox = _s()
        if is_directory:
            target = sandbox.resolve_read(path)
            root = sandbox.resolve_read(f"{namespace.strip()}:")
            if target.real == root.real:
                return {}
        meta_resolved = sandbox.resolve_read(meta_path)
        # stat 区分真正缺失与权限/I/O 错误，不用 Sandbox.exists 隐藏拒绝。
        try:
            meta_resolved.real.stat()
        except FileNotFoundError:
            return {}
        if not meta_resolved.real.is_file():
            raise SandboxError("metadata path is not a file")
        _track_agentspace_access(context, [(meta_path, False)])
        content = sandbox.read(meta_path, limit=0)
        metadata = parse_meta_content(content)
        if visual_source is not None:
            state = visual_service.resolve_from_metadata(
                visual_source.session_id, visual_source.kind, metadata,
            )
            if state.redirect_error:
                metadata = {**metadata, VISUAL_REDIRECT_KEY: state.redirect_error}
        json_metadata: JSONObject = {key: value for key, value in metadata.items()}
        return {"meta": json_metadata}
    except MetaFormatError as exc:
        if visual_source is not None:
            return {"meta": {VISUAL_REDIRECT_KEY: f"元数据格式错误（第 {exc.line_number} 行）"}}
        return {"meta": f"元数据存在但解析失败（{meta_path}）：{exc}"}
    except Exception as exc:
        if visual_source is not None:
            return {"meta": {VISUAL_REDIRECT_KEY: "元数据无法读取或文件接触登记失败"}}
        return {"meta": f"元数据读取失败（{meta_path}）：{exc}"}


def _track_agentspace_access(
    context: ToolContext | None,
    paths: list[tuple[str, bool]],
) -> None:
    """登记明确的 ws: 路径；登记失败时让调用方返回工具错误。"""
    if context is None:
        return
    with context.agentspace_access(paths):
        pass


def _record_created_directories(
    recorder: FileChangeRecorder,
    tool_name: str,
    paths: list[str]
    ) -> None:
    for path in paths:
        recorder.record(SessionFileChangeOperation(
            tool_name=tool_name, operation="create", path=path, kind="directory",
        ))


# ---------------------------------------------------------------------------
# 图片读取支持（从 read_image.py 合并）
# ---------------------------------------------------------------------------

_SUPPORTED_MIMES: set[str] = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "image/bmp",
    "image/tiff",
    "image/svg+xml",
}

_MAX_IMAGE_SIZE: int = 20 * 1024 * 1024

# 音频读取支持（OpenAI input_audio 仅支持 wav 和 mp3）
_SUPPORTED_AUDIO_MIMES: set[str] = {
    "audio/wav",
    "audio/mpeg",
    "audio/mp3",
}

_MAX_AUDIO_SIZE: int = 25 * 1024 * 1024

_AUDIO_FORMAT_MAP: dict[str, str] = {
    "audio/wav": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
}

# 视频读取支持（OpenAI 兼容协议 video_url 扩展，Qwen-VL/vLLM 已验证）
_SUPPORTED_VIDEO_MIMES: set[str] = {
    "video/mp4",
}

_MAX_VIDEO_SIZE: int = 50 * 1024 * 1024


def _guess_mime(path: str) -> str:
    mime, _ = mimetypes.guess_type(path)
    return mime or "application/octet-stream"


def _parse_size(raw_bytes: bytes, mime_type: str) -> tuple[int | None, int | None]:
    """用 Pillow 解析图片宽高；SVG 返回 (None, None)。"""
    if mime_type == "image/svg+xml" or PILImage is None:
        return None, None
    try:
        with PILImage.open(io.BytesIO(raw_bytes)) as im:
            return im.width, im.height
    except Exception:
        logger.warning("Failed to parse image dimensions", exc_info=True)
        return None, None


# ---------------------------------------------------------------------------
# LSP diagnostics 附加（写入/编辑后自动附加）
# ---------------------------------------------------------------------------

# pyright 支持的代码文件扩展名
_LSP_CODE_EXTENSIONS: frozenset[str] = frozenset({".py"})

_LSP_DIAGNOSTICS_SETTLE_TIME: float = 0.8  # didChange 后等待 diagnostics 推送的短暂 sleep


def _try_attach_lsp_diagnostics(logical_path: str, content: str) -> list[dict] | None:
    """写入/编辑后尝试附加 LSP diagnostics。

    条件: LSP 已启动 + 文件在 LSP 根目录范围内 + 文件是 .py 代码文件。
    流程: notify_did_change → sleep → get_cached_diagnostics → 序列化。
    不满足条件或 LSP 未启动时返回 None（不附加字段）。
    """
    from system.application import Application
    manager = Application.current().get_system(ILSPManager)
    if not manager.is_ready():
        return None

    # 检查文件扩展名
    if Path(logical_path.split(":")[-1]).suffix.lower() not in _LSP_CODE_EXTENSIONS:
        return None

    # 检查文件是否在 LSP workspace 范围内
    try:
        resolved = _s().resolve_read(logical_path)
    except SandboxError:
        return None
    if not manager.is_in_workspace(resolved.real):
        return None

    # 发送 didChange 通知
    uri = resolved.real.as_uri()
    from entity.error import ApplicationStoppingError
    try:
        manager.notify_did_change(logical_path, content)
    except ApplicationStoppingError:
        # 写入已经完成；关闭只跳过可选诊断，不把真实写入改报失败。
        return None

    # 短暂等待 diagnostics 推送
    import time as _time
    _time.sleep(_LSP_DIAGNOSTICS_SETTLE_TIME)

    # 从缓存读取
    diags = manager.get_cached_diagnostics(uri)
    if not diags:
        return None
    return [d.model_dump() for d in diags]


# ---------------------------------------------------------------------------
# 工具 handler
# ---------------------------------------------------------------------------

def _select_read_media_route(
    capability: ModalityCapability,
    media_type: ModalityType,
    *,
    force_user: bool,
) -> Literal["tool", "user", "forward"]:
    """把实测能力与单配置策略分开，仅选择当前 Read 的媒体出口。"""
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

    # 类型探测 — resolve_read 可能抛 SandboxError，is_dir/is_file 不抛错
    try:
        resolved = _s().resolve_read(path)
    except SandboxError as exc:
        return tool_error(str(exc), path=path)

    if not resolved.real.exists():
        return tool_error("Path not found", path=path)

    # 目录分支
    if resolved.real.is_dir():
        try:
            raw: list[str] = _s().list_dir(path)
        except SandboxError as exc:
            return tool_error(str(exc), path=path)
        metadata_fields = _read_meta_fields(path, is_directory=True, context=context)
        entries: list[str] = []
        for name in raw:
            fp = resolved.real / name
            if name.lower().endswith(META_FILE_SUFFIX) and fp.is_file():
                continue
            entries.append(f"{name}/" if fp.is_dir() else name)
        return {
            "type": "directory",
            "path": path,
            "absolute_path": str(resolved.real),
            "total_lines": 0,
            "content": "",
            "remaining": 0,
            "offset": 0,
            "limit": 0,
            "entries": entries,
            "count": len(entries),
            **metadata_fields,
        }

    # 文件分支
    if resolved.real.is_file():
        try:
            _track_agentspace_access(context, [(path, False)])
        except Exception as exc:
            return tool_error(f"Agentspace access lock failed: {exc}", path=path)
        # --- 图片分支（MIME 自动检测，从 read_image.py 合并）---
        mime_type = _guess_mime(str(resolved.real))
        if mime_type in _SUPPORTED_MIMES:
            # vision 预检
            model_name, _, _profile = resolve_active_model_base_url(context)
            if not model_name:
                return tool_error(
                    "No LLM model configured; cannot determine vision capability.",
                    path=path,
                )
            force_user = _profile.force_read_media_as_user if _profile is not None else False
            capability = await _mcs().ensure_modality_capability(context)
            route = _select_read_media_route(capability, "image", force_user=force_user)
            if route != "tool":
                if route == "forward":
                    # 当前可用路径均不支持 → 检查是否配置了引用字段
                    active_profile = _profile
                    forward_profile = (
                        _mcs().resolve_effective_modality_reference_profile(
                            active_profile,
                            "image",
                        )
                        if active_profile is not None else None
                    )
                    if active_profile and forward_profile:
                        # 读取文件 + base64
                        file_size = resolved.real.stat().st_size
                        if file_size > _MAX_IMAGE_SIZE:
                            return tool_error(
                                f"Image too large: {file_size} bytes (max {_MAX_IMAGE_SIZE})",
                                path=path, size=file_size,
                            )
                        try:
                            raw_bytes = resolved.real.read_bytes()
                            b64 = base64.b64encode(raw_bytes).decode("ascii")
                        except Exception as exc:
                            return tool_error(f"Failed to read image: {exc}", path=path)
                        width, height = _parse_size(raw_bytes, mime_type)
                        logger.info(
                            "read_image | path=%s mime=%s size=%d w=%s h=%s (forwarding to ref profile)",
                            path, mime_type, file_size, width, height,
                        )
                        description = await _mcs().forward_modality_to_ref_profile(
                            context, active_profile,
                            {"base64": b64, "mime_type": mime_type}, "image",
                        )
                        description = wrap_forwarded_description(description, forwarded_tag_for_media("image"))
                        return {
                            "type": "image",
                            "path": path,
                            "absolute_path": str(resolved.real),
                            "mime_type": mime_type,
                            "size": file_size,
                            "width": width,
                            "height": height,
                            "description": description,
                            "_note": (
                                "Image content was forwarded to the referenced vision profile for description. "
                                "The description field contains the model's analysis of the image."
                            ),
                            "total_lines": 0,
                            "content": "",
                            "remaining": 0,
                            "offset": 0,
                            "limit": 0,
                            "entries": [],
                            "count": None,
                            **_read_meta_fields(path, is_directory=False, context=context),
                        }
                    if force_user:
                        return tool_error(
                            "force_read_media_as_user is enabled; the model does not support images "
                            "in user messages; no active or global image reference Profile is configured.",
                            path=path, model=model_name,
                        )
                    return tool_error(
                        f"This provider does not support images inside either tool messages or user messages, "
                        f"and no active or global image reference profile is configured, "
                        f"so the Read tool cannot deliver image content to the model.",
                        path=path,
                        model=model_name,
                    )
                # user 消息支持 → 走 follow_up 路径
                # 大小检查
                file_size: int = resolved.real.stat().st_size
                if file_size > _MAX_IMAGE_SIZE:
                    return tool_error(
                        f"Image too large: {file_size} bytes (max {_MAX_IMAGE_SIZE})",
                        path=path,
                        size=file_size,
                    )
                try:
                    raw_bytes: bytes = resolved.real.read_bytes()
                    b64: str = base64.b64encode(raw_bytes).decode("ascii")
                except Exception as exc:
                    return tool_error(f"Failed to read image: {exc}", path=path)
                width, height = _parse_size(raw_bytes, mime_type)
                logger.info(
                    "read_image | path=%s mime=%s size=%d w=%s h=%s (user-message route, force_user=%s)",
                    path, mime_type, file_size, width, height, force_user,
                )
                return _read_media_output({
                    "type": "image",
                    "path": path,
                    "absolute_path": str(resolved.real),
                    "mime_type": mime_type,
                    "size": file_size,
                    "width": width,
                    "height": height,
                    "_note": (
                        "Image content will be delivered as a user message after this tool round. "
                        "Do NOT call any more tools — respond directly to receive the image. "
                        "width/height are parsed via Pillow (None for SVG or on failure)."
                    ),
                    "total_lines": 0,
                    "content": "",
                    "remaining": 0,
                    "offset": 0,
                    "limit": 0,
                    "entries": [],
                    "count": None,
                    **_read_meta_fields(path, is_directory=False, context=context),
                }, ImageBlock(image_url=f"data:{mime_type};base64,{b64}", source_path=path), as_user=True)
            # route 为 tool → 直接返回正式媒体块。
            # 大小检查
            file_size = resolved.real.stat().st_size
            if file_size > _MAX_IMAGE_SIZE:
                return tool_error(
                    f"Image too large: {file_size} bytes (max {_MAX_IMAGE_SIZE})",
                    path=path,
                    size=file_size,
                )
            # 读取 + base64
            try:
                raw_bytes = resolved.real.read_bytes()
                b64 = base64.b64encode(raw_bytes).decode("ascii")
            except Exception as exc:
                return tool_error(f"Failed to read image: {exc}", path=path)
            width, height = _parse_size(raw_bytes, mime_type)
            logger.info(
                "read_image | path=%s mime=%s size=%d w=%s h=%s",
                path, mime_type, file_size, width, height,
            )
            return _read_media_output({
                "type": "image",
                "path": path,
                "absolute_path": str(resolved.real),
                "mime_type": mime_type,
                "size": file_size,
                "width": width,
                "height": height,
                "_note": (
                    "Image metadata returned. width/height are parsed via Pillow "
                    "(None for SVG or on failure). The image content is attached "
                    "as a multimodal block for direct analysis."
                ),
                "total_lines": 0,
                "content": "",
                "remaining": 0,
                "offset": 0,
                "limit": 0,
                "entries": [],
                "count": None,
                **_read_meta_fields(path, is_directory=False, context=context),
            }, ImageBlock(image_url=f"data:{mime_type};base64,{b64}", source_path=path), as_user=False)
        # --- 音频分支（MIME 自动检测）---
        if mime_type in _SUPPORTED_AUDIO_MIMES:
            model_name, _, _profile = resolve_active_model_base_url(context)
            if not model_name:
                return tool_error(
                    "No LLM model configured; cannot determine audio capability.",
                    path=path,
                )
            force_user = _profile.force_read_media_as_user if _profile is not None else False
            capability = await _mcs().ensure_modality_capability(context)
            route = _select_read_media_route(capability, "audio", force_user=force_user)
            if route != "tool":
                if route == "forward":
                    # 当前可用路径均不支持 → 检查是否配置了引用字段
                    active_profile = _profile
                    forward_profile = (
                        _mcs().resolve_effective_modality_reference_profile(
                            active_profile,
                            "audio",
                        )
                        if active_profile is not None else None
                    )
                    if active_profile and forward_profile:
                        file_size = resolved.real.stat().st_size
                        if file_size > _MAX_AUDIO_SIZE:
                            return tool_error(
                                f"Audio too large: {file_size} bytes (max {_MAX_AUDIO_SIZE})",
                                path=path, size=file_size,
                            )
                        try:
                            raw_bytes = resolved.real.read_bytes()
                            b64 = base64.b64encode(raw_bytes).decode("ascii")
                        except Exception as exc:
                            return tool_error(f"Failed to read audio: {exc}", path=path)
                        audio_format = _AUDIO_FORMAT_MAP.get(mime_type, "wav")
                        logger.info(
                            "read_audio | path=%s mime=%s size=%d format=%s (forwarding to ref profile)",
                            path, mime_type, file_size, audio_format,
                        )
                        description = await _mcs().forward_modality_to_ref_profile(
                            context, active_profile,
                            {"base64": b64, "format": audio_format}, "audio",
                        )
                        description = wrap_forwarded_description(description, forwarded_tag_for_media("audio"))
                        return {
                            "type": "audio",
                            "path": path,
                            "absolute_path": str(resolved.real),
                            "mime_type": mime_type,
                            "size": file_size,
                            "description": description,
                            "_note": (
                                "Audio content was forwarded to the referenced audio profile for description. "
                                "The description field contains the model's analysis of the audio."
                            ),
                            "total_lines": 0,
                            "content": "",
                            "remaining": 0,
                            "offset": 0,
                            "limit": 0,
                            "entries": [],
                            "count": None,
                            **_read_meta_fields(path, is_directory=False, context=context),
                        }
                    if force_user:
                        return tool_error(
                            "force_read_media_as_user is enabled; the model does not support audio "
                            "in user messages; no active or global audio reference Profile is configured.",
                            path=path, model=model_name,
                        )
                    return tool_error(
                        f"This provider does not support audio inside either tool messages or user messages, "
                        f"and no active or global audio reference profile is configured, "
                        f"so the Read tool cannot deliver audio content to the model.",
                        path=path,
                        model=model_name,
                    )
                # user 消息支持 → 走 follow_up 路径
                file_size = resolved.real.stat().st_size
                if file_size > _MAX_AUDIO_SIZE:
                    return tool_error(
                        f"Audio too large: {file_size} bytes (max {_MAX_AUDIO_SIZE})",
                        path=path,
                        size=file_size,
                    )
                try:
                    raw_bytes = resolved.real.read_bytes()
                    b64 = base64.b64encode(raw_bytes).decode("ascii")
                except Exception as exc:
                    return tool_error(f"Failed to read audio: {exc}", path=path)
                audio_format: str = _AUDIO_FORMAT_MAP.get(mime_type, "wav")
                logger.info(
                    "read_audio | path=%s mime=%s size=%d format=%s (user-message route, force_user=%s)",
                    path, mime_type, file_size, audio_format, force_user,
                )
                return _read_media_output({
                    "type": "audio",
                    "path": path,
                    "absolute_path": str(resolved.real),
                    "mime_type": mime_type,
                    "size": file_size,
                    "_note": (
                        "Audio content will be delivered as a user message after this tool round. "
                        "Do NOT call any more tools — respond directly to receive the audio."
                    ),
                    "total_lines": 0,
                    "content": "",
                    "remaining": 0,
                    "offset": 0,
                    "limit": 0,
                    "entries": [],
                    "count": None,
                    **_read_meta_fields(path, is_directory=False, context=context),
                }, AudioBlock(data=b64, format=audio_format, source_path=path), as_user=True)
            # route 为 tool → 直接返回正式媒体块。
            file_size = resolved.real.stat().st_size
            if file_size > _MAX_AUDIO_SIZE:
                return tool_error(
                    f"Audio too large: {file_size} bytes (max {_MAX_AUDIO_SIZE})",
                    path=path,
                    size=file_size,
                )
            try:
                raw_bytes = resolved.real.read_bytes()
                b64 = base64.b64encode(raw_bytes).decode("ascii")
            except Exception as exc:
                return tool_error(f"Failed to read audio: {exc}", path=path)
            audio_format = _AUDIO_FORMAT_MAP.get(mime_type, "wav")
            logger.info(
                "read_audio | path=%s mime=%s size=%d format=%s",
                path, mime_type, file_size, audio_format,
            )
            return _read_media_output({
                "type": "audio",
                "path": path,
                "absolute_path": str(resolved.real),
                "mime_type": mime_type,
                "size": file_size,
                "_note": (
                    "Audio content attached as a multimodal block for direct analysis."
                ),
                "total_lines": 0,
                "content": "",
                "remaining": 0,
                "offset": 0,
                "limit": 0,
                "entries": [],
                "count": None,
                **_read_meta_fields(path, is_directory=False, context=context),
            }, AudioBlock(data=b64, format=audio_format, source_path=path), as_user=False)
        # --- 视频分支（MIME 自动检测）---
        if mime_type in _SUPPORTED_VIDEO_MIMES:
            model_name, _, _profile = resolve_active_model_base_url(context)
            if not model_name:
                return tool_error(
                    "No LLM model configured; cannot determine video capability.",
                    path=path,
                )
            force_user = _profile.force_read_media_as_user if _profile is not None else False
            capability = await _mcs().ensure_modality_capability(context)
            route = _select_read_media_route(capability, "video", force_user=force_user)
            if route != "tool":
                if route == "forward":
                    # 当前可用路径均不支持 → 检查是否配置了引用字段
                    active_profile = _profile
                    forward_profile = (
                        _mcs().resolve_effective_modality_reference_profile(
                            active_profile,
                            "video",
                        )
                        if active_profile is not None else None
                    )
                    if active_profile and forward_profile:
                        file_size = resolved.real.stat().st_size
                        if file_size > _MAX_VIDEO_SIZE:
                            return tool_error(
                                f"Video too large: {file_size} bytes (max {_MAX_VIDEO_SIZE})",
                                path=path, size=file_size,
                            )
                        try:
                            raw_bytes = resolved.real.read_bytes()
                            b64 = base64.b64encode(raw_bytes).decode("ascii")
                        except Exception as exc:
                            return tool_error(f"Failed to read video: {exc}", path=path)
                        logger.info(
                            "read_video | path=%s mime=%s size=%d (forwarding to ref profile)",
                            path, mime_type, file_size,
                        )
                        description = await _mcs().forward_modality_to_ref_profile(
                            context, active_profile,
                            {"base64": b64, "mime_type": mime_type}, "video",
                        )
                        description = wrap_forwarded_description(description, forwarded_tag_for_media("video"))
                        return {
                            "type": "video",
                            "path": path,
                            "absolute_path": str(resolved.real),
                            "mime_type": mime_type,
                            "size": file_size,
                            "description": description,
                            "_note": "Video content forwarded to the referenced profile for analysis.",
                            "total_lines": 0,
                            "content": "",
                            "remaining": 0,
                            "offset": 0,
                            "limit": 0,
                            "entries": [],
                            "count": None,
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
                        f"and no active or global vision_video reference profile is configured.",
                        path=path, model=model_name,
                    )
                if route == "user":
                    # user 能力支持且策略选择该路径 → 显式后续用户块。
                    file_size = resolved.real.stat().st_size
                    if file_size > _MAX_VIDEO_SIZE:
                        return tool_error(
                            f"Video too large: {file_size} bytes (max {_MAX_VIDEO_SIZE})",
                            path=path, size=file_size,
                        )
                    try:
                        raw_bytes = resolved.real.read_bytes()
                        b64 = base64.b64encode(raw_bytes).decode("ascii")
                    except Exception as exc:
                        return tool_error(f"Failed to read video: {exc}", path=path)
                    logger.info(
                        "read_video | path=%s mime=%s size=%d (user-message route, force_user=%s)",
                        path, mime_type, file_size, force_user,
                    )
                    return _read_media_output({
                        "type": "video",
                        "path": path,
                        "absolute_path": str(resolved.real),
                        "mime_type": mime_type,
                        "size": file_size,
                        "_note": (
                            "Video content will be delivered as a user message after this tool round. "
                            "Do NOT call any more tools — respond directly to receive the video."
                        ),
                        "total_lines": 0,
                        "content": "",
                        "remaining": 0,
                        "offset": 0,
                        "limit": 0,
                        "entries": [],
                        "count": None,
                        **_read_meta_fields(path, is_directory=False, context=context),
                    }, VideoBlock(video_url=f"data:{mime_type};base64,{b64}", source_path=path), as_user=True)
            # route 为 tool → 直接返回正式媒体块。
            file_size = resolved.real.stat().st_size
            if file_size > _MAX_VIDEO_SIZE:
                return tool_error(
                    f"Video too large: {file_size} bytes (max {_MAX_VIDEO_SIZE})",
                    path=path, size=file_size,
                )
            try:
                raw_bytes = resolved.real.read_bytes()
                b64 = base64.b64encode(raw_bytes).decode("ascii")
            except Exception as exc:
                return tool_error(f"Failed to read video: {exc}", path=path)
            logger.info(
                "read_video | path=%s mime=%s size=%d",
                path, mime_type, file_size,
            )
            return _read_media_output({
                "type": "video",
                "path": path,
                "absolute_path": str(resolved.real),
                "mime_type": mime_type,
                "size": file_size,
                "_note": "Video content attached as a multimodal block for direct analysis.",
                "total_lines": 0,
                "content": "",
                "remaining": 0,
                "offset": 0,
                "limit": 0,
                "entries": [],
                "count": None,
                **_read_meta_fields(path, is_directory=False, context=context),
            }, VideoBlock(video_url=f"data:{mime_type};base64,{b64}", source_path=path), as_user=False)
        # --- 文本分支：先按原文统计分页，再截断长行用于展示 ---
        try:
            content: str = _s().read(path, offset=offset, limit=limit)
        except SandboxError as exc:
            return tool_error(str(exc), path=path)
        line_count = len(split_lf_lines(content))
        try:
            total: int = _s().count_lines(path)
        except SandboxError as exc:
            return tool_error(str(exc), path=path)
        last_line: int = offset + line_count
        remaining: int = max(0, total - last_line)
        preview, relative_truncated_lines = truncate_lf_lines(
            content,
            max_line_chars=max_line_chars,
            marker=READ_FILE_LINE_TRUNCATION_MARKER,
        )
        truncated_lines = [offset + index for index in relative_truncated_lines]
        return {
            "type": "file",
            "path": path,
            "absolute_path": str(resolved.real),
            "total_lines": total,
            "content": preview,
            "max_line_chars": max_line_chars,
            "truncated": bool(truncated_lines),
            "truncated_lines": truncated_lines,
            "remaining": remaining,
            "offset": offset,
            "limit": limit,
            "entries": [],
            "count": None,
            **_read_meta_fields(path, is_directory=False, context=context),
        }

    return tool_error("Unsupported path type — must be a file or directory", path=path)


def _handle_write(execution: ToolExecution) -> dict:
    args = execution.arguments
    context = execution.context
    recorder = FileChangeRecorder(execution)
    path: str = str(args.get("path", "")).strip()
    has_content = "content" in args and args["content"] is not None
    content: str = str(args["content"]) if has_content else ""
    mode: str = str(args.get("mode", "overwrite")).strip()
    if not path:
        return tool_error("path is required", path=path)
    try:
        _track_agentspace_access(context, [(path, False)])
    except Exception as exc:
        return tool_error(f"Agentspace access lock failed: {exc}", path=path)

    # 仅登记显式目录目标，成功的 already_exists 也计操作次数。
    if not has_content:
        try:
            already_exists = _s().is_dir(path)
            if not already_exists:
                if _s().exists(path):
                    return tool_error(f"Path already exists as a file: {path}", path=path)
                _s().create_folder(path, parents=True)
        except SandboxError as exc:
            return tool_error(str(exc), path=path)
        recorder.record(SessionFileChangeOperation(
            tool_name="Write", operation="create", path=path, kind="directory",
        ))
        return tool_result(success=True, path=path, type="directory", already_exists=already_exists)

    if mode not in ("overwrite", "append"):
        return tool_error(f"Invalid mode '{mode}'. Valid values: overwrite, append.", path=path)
    truncated: bool = False
    tail: str = ""
    created_parent_directories: list[str] = []
    if len(content) > WRITE_FILE_MAX_CHARS:
        tail = content[WRITE_FILE_MAX_CHARS:WRITE_FILE_MAX_CHARS + WRITE_FILE_TRUNCATION_TAIL]
        content = content[:WRITE_FILE_MAX_CHARS]
        truncated = True
        logger.warning(
            "Write | content truncated from %d to %d chars | path=%s | tail=%s",
            len(args.get("content", "")), WRITE_FILE_MAX_CHARS, path, repr(tail),
        )
    try:
        existed = _s().exists(path)
        if mode == "append":
            if not existed:
                return tool_error("File not found — use Write with mode='overwrite' to create it first", path=path)
            _s().append(path, content)
        else:
            created_parent_directories = _s().ensure_parent_directories(path)
            _s().write(path, content)
    except SandboxError as exc:
        return tool_error(str(exc), path=path)
    # 必要持久化必须在文件错误转换范围之外，不能伪装成普通工具失败。
    _record_created_directories(recorder, "Write", created_parent_directories)
    recorder.record(SessionFileChangeOperation(
        tool_name="Write", operation="modify" if existed else "create", path=path, kind="file",
    ))
    _lsp_diags = _try_attach_lsp_diagnostics(path, content)
    if truncated:
        result = tool_result(success=True, path=path, bytes=len(content.encode("utf-8")),
                             truncated=True, tail=tail, type="file")
    else:
        result = tool_result(success=True, path=path, bytes=len(content.encode("utf-8")), type="file")
    if _lsp_diags is not None:
        result["diagnostics"] = _lsp_diags
    return result


def _handle_delete(execution: ToolExecution) -> dict:
    args = execution.arguments
    context = execution.context
    recorder = FileChangeRecorder(execution)
    paths_raw = args.get("paths", [])
    if not isinstance(paths_raw, list) or not paths_raw:
        return tool_error("paths is required as a non-empty array of strings")
    results: list[dict] = []
    succeeded = 0
    failed = 0
    for p in paths_raw:
        path = str(p).strip()
        if not path:
            results.append({"path": str(p), "success": False, "error": "path is empty"})
            failed += 1
            continue
        try:
            is_directory = _s().is_dir(path)
            _track_agentspace_access(context, [(path, is_directory)])
            if is_directory:
                _s().delete_folder(path)
            else:
                _s().delete(path)
        except Exception as exc:
            results.append({"path": path, "success": False, "error": str(exc)})
            failed += 1
            continue
        recorder.record(SessionFileChangeOperation(
            tool_name="Delete", operation="delete", path=path,
            kind="directory" if is_directory else "file",
        ))
        results.append({"path": path, "success": True, "deleted": True})
        succeeded += 1
    return tool_result(results=results, summary={"total": len(results), "succeeded": succeeded, "failed": failed})


# ---------------------------------------------------------------------------
# PatchEdit / Copy / Move / SearchFiles / Grep handlers
# ---------------------------------------------------------------------------


def _find_ranges(
    content: str,
    start_marker: str,
    end_marker: str
    ) -> list[tuple[int, int]]:
    """扫描 content 中所有 start_marker..end_marker 区间（含标记本身）。

    返回 [(start_idx, end_idx), ...]，其中 start_idx 是 start_marker 的起始位置，
    end_idx 是 end_marker 结束后的位置（即区间为 content[start_idx:end_idx]）。
    找到 start_marker 后从其后搜索最近的 end_marker；未配对的 start_marker 跳过。
    """
    ranges: list[tuple[int, int]] = []
    search_from = 0
    while True:
        s_idx = content.find(start_marker, search_from)
        if s_idx == -1:
            break
        e_start = s_idx + len(start_marker)
        e_idx = content.find(end_marker, e_start)
        if e_idx == -1:
            break
        e_end = e_idx + len(end_marker)
        ranges.append((s_idx, e_end))
        search_from = e_end
    return ranges


def _handle_edit(execution: ToolExecution) -> dict:
    """文本替换 — 支持 exact / regex / range 三种匹配模式。"""
    args = execution.arguments
    context = execution.context
    recorder = FileChangeRecorder(execution)
    path: str = str(args.get("path", "")).strip()
    old_string: str = str(args.get("old_string", ""))
    new_string: str = str(args.get("new_string", ""))
    replace_all: bool = bool(args.get("replace_all", False))
    match_mode: str = str(args.get("match_mode", "exact")).strip()
    start_marker: str = str(args.get("start_marker", ""))
    end_marker: str = str(args.get("end_marker", ""))

    if not path:
        return tool_error("path is required")

    # --- 通用长度校验 ---
    if len(new_string) > EDIT_FILE_MAX_CHARS:
        return tool_error(
            f"new_string exceeds {EDIT_FILE_MAX_CHARS} characters (got {len(new_string)}). "
            "Split the change into multiple sequential PatchEdit calls.",
            path=path,
        )

    if match_mode == "range":
        # range 模式：start_marker + end_marker + new_string 必填，old_string 忽略
        if not start_marker:
            return tool_error("start_marker is required when match_mode='range'", path=path)
        if not end_marker:
            return tool_error("end_marker is required when match_mode='range'", path=path)
        if len(start_marker) > EDIT_FILE_MAX_CHARS:
            return tool_error(
                f"start_marker exceeds {EDIT_FILE_MAX_CHARS} characters (got {len(start_marker)}).",
                path=path,
            )
        if len(end_marker) > EDIT_FILE_MAX_CHARS:
            return tool_error(
                f"end_marker exceeds {EDIT_FILE_MAX_CHARS} characters (got {len(end_marker)}).",
                path=path,
            )
    else:
        # exact / regex 模式：old_string + new_string 必填
        if not old_string:
            return tool_error("old_string is required")
        if len(old_string) > EDIT_FILE_MAX_CHARS:
            return tool_error(
                f"old_string exceeds {EDIT_FILE_MAX_CHARS} characters (got {len(old_string)}). "
                "Use a smaller, unique snippet with surrounding context instead.",
                path=path,
            )

    if not _s().exists(path):
        return tool_error("File not found — use Write to create it first", path=path)

    try:
        _track_agentspace_access(context, [(path, False)])
        content: str = _s().read(path, limit=0, strict_utf8=True)
    except Exception as exc:
        return tool_error(str(exc), path=path)

    # --- exact 模式：仅按原始文本匹配，替换文本原样写入 ---
    if match_mode == "exact":
        if old_string == new_string:
            return tool_error("old_string and new_string are identical — nothing to change", path=path)
        if old_string not in content:
            return tool_error("old_string not found in file", path=path)
        if replace_all:
            new_content = content.replace(old_string, new_string)
            diffs = []
            search_from = 0
            while True:
                pos = content.find(old_string, search_from)
                if pos == -1:
                    break
                start_line = content[:pos].count("\n") + 1
                diffs.append([old_string, new_string, start_line])
                search_from = pos + len(old_string)
        else:
            count = content.count(old_string)
            if count > 1:
                return tool_error(
                    f"old_string matches {count} locations. Use more surrounding "
                    f"context to make it unique, or set replace_all=true.",
                    path=path, matches=count,
                )
            new_content = content.replace(old_string, new_string, 1)
            start_pos = content.find(old_string)
            start_line = content[:start_pos].count("\n") + 1
            diffs = [[old_string, new_string, start_line]]

    # --- regex 模式 ---
    elif match_mode == "regex":
        if old_string == new_string:
            return tool_error("old_string and new_string are identical — nothing to change", path=path)
        try:
            pattern = re.compile(old_string)
        except re.error as exc:
            return tool_error(f"Invalid regex pattern: {exc}", path=path)
        iter_matches = list(pattern.finditer(content))
        if not iter_matches:
            return tool_error("regex pattern did not match anything in file", path=path)
        if replace_all:
            new_content = pattern.sub(new_string, content)
            diffs = [[m.group(0), m.expand(new_string), content[:m.start()].count("\n") + 1] for m in iter_matches]
        else:
            if len(iter_matches) > 1:
                return tool_error(
                    f"regex matches {len(iter_matches)} locations. "
                    f"Use replace_all=true or make the pattern more specific.",
                    path=path, matches=len(iter_matches),
                )
            new_content = pattern.sub(new_string, content, count=1)
            m = iter_matches[0]
            diffs = [[m.group(0), m.expand(new_string), content[:m.start()].count("\n") + 1]]

    # --- range 模式：按原始文本匹配标记并原样写入替换文本 ---
    elif match_mode == "range":
        ranges = _find_ranges(content, start_marker, end_marker)
        if not ranges:
            if start_marker not in content:
                return tool_error("start_marker not found in file", path=path)
            return tool_error("end_marker not found after start_marker", path=path)
        if not replace_all and len(ranges) > 1:
            return tool_error(
                f"range matches {len(ranges)} locations. "
                f"Use replace_all=true or use more specific markers.",
                path=path, matches=len(ranges),
            )
        target_ranges = ranges if replace_all else ranges[:1]
        diffs = [[content[s:e], new_string, content[:s].count("\n") + 1] for s, e in target_ranges]
        new_content = content
        for start, end in reversed(target_ranges):
            new_content = new_content[:start] + new_string + new_content[end:]

    else:
        return tool_error(
            f"Invalid match_mode '{match_mode}'. Valid values: exact, regex, range.",
            path=path,
        )

    try:
        _s().write(path, new_content)
    except SandboxError as exc:
        return tool_error(str(exc), path=path)

    recorder.record(SessionFileChangeOperation(
        tool_name="PatchEdit", operation="modify", path=path, kind="file",
    ))
    _lsp_diags = _try_attach_lsp_diagnostics(path, new_content)
    result = tool_result(success=True, path=path, replaced=True, diffs=diffs)
    if _lsp_diags is not None:
        result["diagnostics"] = _lsp_diags
    return result


def _handle_copy(execution: ToolExecution) -> dict:
    args = execution.arguments
    context = execution.context
    recorder = FileChangeRecorder(execution)
    source: str = str(args.get("source", "")).strip()
    destination: str = str(args.get("destination", "")).strip()
    if not source:
        return tool_error("source is required")
    if not destination:
        return tool_error("destination is required")
    created_parent_directories: list[str] = []
    try:
        resolved = _s().resolve_read(source)
        if not resolved.real.exists():
            return tool_error("Source not found", source=source)
        is_directory = resolved.real.is_dir()
        _track_agentspace_access(
            context,
            [(source, is_directory), (destination, is_directory)],
        )
        if resolved.real.is_file():
            created_parent_directories = _s().ensure_parent_directories(destination)
            actual = _s().copy(source, destination)
        elif resolved.real.is_dir():
            created_parent_directories = _s().ensure_parent_directories(destination)
            actual = _s().copy_folder(source, destination)
        else:
            return tool_error("Source must be a file or directory", source=source)
    except Exception as exc:
        return tool_error(str(exc), source=source, destination=destination)
    _record_created_directories(recorder, "Copy", created_parent_directories)
    recorder.record(SessionFileChangeOperation(
        tool_name="Copy", operation="copy", path=actual.logical,
        kind="directory" if is_directory else "file", source_path=source, destination_path=actual.logical,
    ))
    return tool_result(success=True, source=source, destination=destination)


def _handle_move(execution: ToolExecution) -> dict:
    args = execution.arguments
    context = execution.context
    recorder = FileChangeRecorder(execution)
    source: str = str(args.get("source", "")).strip()
    destination: str = str(args.get("destination", "")).strip()
    if not source:
        return tool_error("source is required")
    if not destination:
        return tool_error("destination is required")
    created_parent_directories: list[str] = []
    try:
        resolved = _s().resolve_write(source)
        if not resolved.real.exists():
            return tool_error("Source not found", source=source)
        is_directory = resolved.real.is_dir()
        _track_agentspace_access(
            context,
            [(source, is_directory), (destination, is_directory)],
        )
        created_parent_directories = _s().ensure_parent_directories(destination)
        actual = _s().move(source, destination)
    except Exception as exc:
        return tool_error(str(exc), source=source, destination=destination)
    _record_created_directories(recorder, "Move", created_parent_directories)
    recorder.record(SessionFileChangeOperation(
        tool_name="Move", operation="move", path=actual.logical,
        kind="directory" if is_directory else "file", source_path=source, destination_path=actual.logical,
    ))
    return tool_result(success=True, source=source, destination=destination)


async def _handle_search_files(
    args: dict[str, Any],
    context: ToolContext | None = None,
) -> dict:
    from system.search_engine import search_files

    return await search_files(args, context)


async def _handle_grep(
    args: dict[str, Any],
    context: ToolContext | None = None,
) -> dict:
    path: str = str(args.get("path", "")).strip()
    if path:
        try:
            resolved = _s().resolve_read(path)
            if resolved.real.is_file():
                _track_agentspace_access(context, [(path, False)])
        except SandboxError as exc:
            return tool_error(str(exc), path=path)
        except Exception as exc:
            return tool_error(f"Agentspace access lock failed: {exc}", path=path)

    from system.search_engine import grep

    return await grep(args, context)


# ---------------------------------------------------------------------------
# 工具字段、schema 常量和无状态业务处理在本模块声明；ToolDiscoverySystem 注册 TOOLSET 对象。
# ---------------------------------------------------------------------------


def _param(path_desc: str, required: bool = True) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                # 逻辑路径（{path_desc}）。必须使用命名空间前缀：fork:、ws:、fix: 或 skills:。
                "description": f"Logical path ({path_desc}). "
                "Must use a namespace prefix: fork:, ws:, fix:, or skills:.",
            },
        },
        "required": (["path"] if required else []),
    }


def _param_paths(paths_desc: str) -> dict[str, Any]:
    """生成 paths: array of strings 的 parameters schema 片段。"""
    return {
        "type": "object",
        "properties": {
            "paths": {
                "type": "array",
                "items": {"type": "string"},
                # 逻辑路径列表（{paths_desc}）。每个路径必须使用命名空间前缀：fork:、ws:、fix: 或 skills:。
                "description": f"Logical paths ({paths_desc}). "
                "Each must use a namespace prefix: fork:, ws:, fix:, or skills:.",
            },
        },
        "required": ["paths"],
    }


# -- Read 工具（统一文件/目录/图片读取）

# ---------------------------------------------------------------------------
# schema constants
# ---------------------------------------------------------------------------

_READ_SCHEMA = {
        # 读取文件文本（保留 CRLF/LF/孤立 CR 和末尾换行，超长行截断展示）、列出目录条目、或读取图片/音频/视频文件。
        # 支持命名空间前缀：ws:、fork:、fix:、skills: 及其他只读命名空间。
        # 文本按 offset/limit 分页，再按 max_line_chars 截断；目录和媒体忽略这些参数的有效值。
        # max_line_chars 默认 1000，只接受正整数；所有分支均在 I/O 前校验，不允许关闭。
        # 每行保留前 N 个 Unicode 码点并附加 " ... [truncated]"；行尾和标识不占额度。
        # 元数据文件：完整目标名称追加 .meta，目录读取同级而非内部文件；命名空间根目录不附带。
        # 成功结果的 meta 为 [key] 分段的一层字符串字典；缺失省略，读取/解析失败返回错误字符串。
        # 自动附带的元数据值保留全部原始空白与换行，不受正文分页/字符上限影响；显式 .meta 目标的正文受限且不继续嵌套。
        # 目录列表隐藏 .meta 文件（后缀不区分大小写），同后缀目录保留；count 为过滤后条目数。
        #
        # ## 图片/音频/视频分支（MIME 自动检测）
        # 当文件 MIME 类型命中图片白名单（PNG/JPEG/WebP/GIF/BMP/TIFF/SVG）、音频白名单（WAV/MP3）或视频白名单（MP4）时自动走对应分支。
        # 多模态能力自动探测：首次读图/音频/视频时六路探测并缓存，无需手动探查。
        # 默认策略：tool 支持时直接交付正式媒体块；否则 user 支持时使用后续用户消息。
        # Profile.force_read_media_as_user 开启时跳过真实媒体的 tool 交付，仍尊重 user 能力。
        # 显式后续用户块在当前批次工具调用完成后通过 follow_up 用户消息交付。
        # 可用路径均不支持时按活动引用优先、全局回退次之转发描述，无引用则返回错误、不读媒体。
        # 开关只影响新 Read，不修改历史、其他工具或六路能力缓存。
        # 支持最大图片 20MB、音频 25MB、视频 50MB。
        # 工具正文使用 ImageBlock/AudioBlock/VideoBlock 与独立结构化元数据块。
        # 后续用户块由提交管线构造为 CharacterConversationMessage
        # （role=USER, character_name=system, visible_characters=[当前角色]）。
        # offset/limit 在图片/音频/视频分支中被忽略（固定填充为 0）。
        #
        # ## 前置条件
        # - 路径必须存在（文件或目录均可）。
        # - 路径必须使用命名空间前缀。
        # - 图片/音频/视频分支：多模态能力自动探测（首次访问时自动探查并缓存），
        #   至少 tool 或 user 消息之一支持该模态时才读取文件。
        #
        # ## 调用效果
        # **文件分支**：未截断内容保持原文；超长行仅返回前缀加标识。不添加行号，不转换换行。
        # offset（0-indexed 起始行）和 limit（最大行数）先选择原文行，再逐行应用 max_line_chars。
        # 每行正文以 Python str 的 Unicode 码点计数；孤立 CR、空格和制表符均计入，LF/CRLF 行尾除外。
        # **目录分支**：返回条目名称列表，目录条目以 "/" 后缀标识。
        # offset/limit 在目录分支中被忽略（固定填充为 0）。
        # **图片分支**：按 MIME 自动检测。默认 tool 支持时交付正式工具媒体，否则 user 支持则使用后续用户消息。
        # force_read_media_as_user 开启时不走 tool，user 支持才交付后续用户媒体。
        # 当前策略下无可用路径则按活动/全局引用转发描述，无引用返回错误；批次交付时机不变。
        # **音频分支**：与图片分支对称。
        # **视频分支**：与图片分支对称，使用工具媒体、后续用户媒体或 vision_video_profile 描述。
        # offset/limit 在图片/音频/视频分支中被忽略（固定填充为 0）。
        #
        # ## 返回
        # ```json
        # {{"path": "ws:example.txt", "content": "first line\r\nsecond line\r\n", "total_lines": 100, "remaining": 98, "offset": 0, "limit": 2, "max_line_chars": 1000, "truncated": false, "truncated_lines": []}}
        # ```
        # `total_lines` 为原文件总行数，`remaining` 为当前分页后剩余行数，不表示省略的字符数。
        # `truncated` 只表示本次正文逐行字符截断；`truncated_lines` 为原文件绝对 0-indexed 索引。
        # 例如正文 abcdef 配上限 3 返回 "abc ... [truncated]"；末页仍可 remaining=0 且 truncated=true。
        #
        # ## 何时使用
        # - 编辑前查看文件内容。
        # - 分页浏览大文件。
        # - 通过 offset 和 total_lines 定位具体行；content 本身不插入行号。
        # - 利用 `remaining` 判断是否需要继续分页读取。
        # - 读取图片/音频/视频文件（多模态能力自动探测，无需手动探查）。
        # - 即使 provider 不支持 tool 消息多模态，只要支持 user 消息多模态，Read 仍可通过
        #   follow_up 用户消息回退路径传递图片/音频/视频内容。
        #
        # ## 副作用/注意
        # - 无副作用，纯查询，不修改原文件。截断标识不是原文，不得直接作为 PatchEdit 的匹配或写回内容。
        # - 查看完整长行时保持 offset/limit 并显式提高有限的 max_line_chars；没有字符偏移续读。
        # - offset < 0 或 limit < 1 返回错误；max_line_chars 非正整数（含 bool/float/字符串/null）返回错误。
        # - 文件不存在或沙箱拒绝访问返回描述性错误。
        # - 图片/音频/视频无可用交付路径且无引用时返回错误，不读取目标媒体载荷。
        # - 当前策略下无可用交付路径但有活动/全局引用时，单跳转发并返回 description 字段。
        # - user 能力支持且默认回退或强制策略选择 user 时，媒体在当前工具批次后通过用户消息交付；
        #   媒体仍在当前批次工具完成后注入，六路探测和旧历史不因开关改变。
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
                    # 文件逻辑路径。必须使用命名空间前缀：fork:、ws: 或 fix:。
                    "description": "File logical path. "
                    "Must use a namespace prefix: fork:, ws:, fix:, or skills:.",
                },
                "offset": {
                    "type": "integer",
                    # 起始行号（0-indexed，默认 0）；选定原文行后应用单行字符限制，不插入行号。
                    "description": "Starting line number, 0-indexed (default 0). "
                    "Selects original lines before per-line truncation; no line-number prefixes are added.",
                    "default": 0,
                    "minimum": 0,
                },
                "limit": {
                    "type": "integer",
                    # 最大返回行数（默认 100，硬上限见 READ_FILE_MAX_LINES）。
                    "description": "Maximum number of lines to return (default 100, hard cap defined by READ_FILE_MAX_LINES).",
                    "default": 100,
                    "minimum": 1,
                    "maximum": READ_FILE_MAX_LINES,
                },
                "max_line_chars": {
                    "type": "integer",
                    # 每行正文 Unicode 码点上限；所有分支校验，仅文本正文应用。
                    "description": "Maximum Unicode code points per text line (default 1000). "
                    "Must be a positive integer; cannot be disabled. Line endings and the "
                    "' ... [truncated]' marker do not count toward the limit. "
                    "Validated for all targets; ignored for directories and media. "
                    "Automatically attached metadata is not truncated.",
                    "default": READ_FILE_DEFAULT_MAX_LINE_CHARS,
                    "minimum": 1,
                },
            },
            "required": ["path"],
        },
    }


_WRITE_SCHEMA = {
        # 将内容写入文件（覆写或追加），或在省略 content 时创建目录。路径必须使用命名空间前缀。
        #
        # ## 前置条件
        # - mode="overwrite"（默认）：确定文件不存在需要新建文件，或确定文件内容已完全无效需要覆写。
        # - mode="append"：文件必须已存在。
        # - 小范围修改应使用 PatchEdit。
        #
        # ## 目录创建模式
        # 当 `content` 省略或为 null 时，`path` 被视为目录路径，递归创建该目录（含所有父目录）。
        # 目录已存在时返回 `already_exists: true`，不报错。
        # 此模式下 `mode` 参数无意义，被忽略。
        #
        # ## 调用效果
        # 以 `content` 写入目标文件。每次调用最多 {WRITE_FILE_MAX_CHARS} 个字符。
        # mode="overwrite"（默认）：完整覆盖，若文件已存在则被覆盖，若不存在则创建。
        # mode="append"：追加到文件末尾，不影响已有内容；文件不存在时返回错误。
        # 超出限制时自动截断至 {WRITE_FILE_MAX_CHARS}，返回结果中 `truncated=true` 提示内容不完整。
        # 同时返回 `tail` 字段（被截断内容的前 {WRITE_FILE_TRUNCATION_TAIL} 个字符），可作为 PatchEdit 的 old_string 继续写入，剩余内容也可用 Write(mode="append") 追加。
        # 不得使用 run_python 替代此工具写文件。
        # 使用 `skills:` 前缀可写入 skill 包内文件（如 skills:my-skill/scripts/hello.py）。
        #
        # ## 返回
        # 文件写入（未截断）：
        # ```json
        # {{"success": true, "path": "ws:example.txt", "bytes": 42, "type": "file"}}
        # ```
        # 文件写入（截断时额外包含 `truncated=true` 和 `tail` 字段）：
        # ```json
        # {{"success": true, "path": "ws:example.txt", "bytes": {WRITE_FILE_MAX_CHARS}, "truncated": true, "tail": "...", "type": "file"}}
        # ```
        # `tail` 为被截断部分的前 {WRITE_FILE_TRUNCATION_TAIL} 个字符，用作 PatchEdit 的 old_string。
        # 目录创建：
        # ```json
        # {{"success": true, "path": "ws:src/subdir", "type": "directory", "already_exists": false}}
        # ```
        #
        # ## 何时使用
        # - 创建目录（省略 content，path 被视为目录路径）。
        # - 创建新文件。
        # - 完整覆写小文件（不超过 {WRITE_FILE_MAX_CHARS} 字符）。
        # - 向已有文件末尾追加新内容（mode="append"）。
        # - 写入 skill 附属文件（skills: 前缀，替代原 write_skill_file）。
        #
        # ## 副作用/注意
        # - 写入文件系统，mode="overwrite" 覆盖已有文件。
        # - 超出 {WRITE_FILE_MAX_CHARS} 限制时自动截断，应继续用 `tail` 作为 old_string 调用 PatchEdit，或用 Write(mode="append") 追加剩余内容。
        # - 路径使用命名空间前缀：'ws:' 用于 workspace 数据，'fork:' 用于进化代码，'skills:' 用于 skill 文件。
        "description": f"""Write content to a file (overwrite or append), or create a directory when content is omitted. Path must use a namespace prefix.

## Prerequisites
- mode="overwrite" (default): The file does not exist yet (new file creation), or the file content is confirmed to be completely invalid and needs overwriting.
- mode="append": The file must already exist.
- For small edits, use PatchEdit instead.

## Effect
If `content` is omitted or null, `path` is treated as a directory path — creates it recursively (including all parent directories). If the directory already exists, returns `already_exists: true` (no error). In this mode, the `mode` parameter is ignored.
When `content` is provided, writes it to the target file. Max {WRITE_FILE_MAX_CHARS} characters per call.
mode="overwrite" (default): Overwrites the target file entirely, creating it if it doesn't exist.
mode="append": Appends to the end of the target file without affecting existing content; errors if the file doesn't exist.
Content exceeding the limit is automatically truncated to {WRITE_FILE_MAX_CHARS}; the result includes `truncated=true` to indicate incomplete content.
When truncated, a `tail` field is also returned containing the first {WRITE_FILE_TRUNCATION_TAIL} characters of the truncated portion — use it as the `old_string` for a follow-up PatchEdit call, and append the remaining content with Write(mode="append").
Do NOT use run_python as a substitute for this tool.
Use the `skills:` prefix to write files inside a skill package (e.g. skills:my-skill/scripts/hello.py) — replaces the old write_skill_file tool.

## Returns
File write (without truncation):
```json
{{"success": true, "path": "ws:example.txt", "bytes": 42, "type": "file"}}
```
File write (truncated, additionally includes `truncated=true` and `tail`):
```json
{{"success": true, "path": "ws:example.txt", "bytes": {WRITE_FILE_MAX_CHARS}, "truncated": true, "tail": "...", "type": "file"}}
```
`tail` contains the first {WRITE_FILE_TRUNCATION_TAIL} characters of the truncated portion to use as old_string for PatchEdit.
Directory creation (content omitted):
```json
{{"success": true, "path": "ws:src/subdir", "type": "directory", "already_exists": false}}
```

## When to Use
- Create directories (omit `content`; path is treated as a directory path).
- Create new files.
- Completely overwrite small files (within {WRITE_FILE_MAX_CHARS} characters).
- Append new content to the end of an existing file (mode="append").
- Write skill ancillary files (skills: prefix, replaces the old write_skill_file).

## Side Effects / Notes
- Writes to the file system; mode="overwrite" overwrites existing files.
- Content exceeding {WRITE_FILE_MAX_CHARS} is auto-truncated; continue with PatchEdit using `tail` as old_string, or use Write(mode="append") to add the remaining content.
- Use namespace prefixes: 'ws:' for workspace data, 'fork:' for evolution code, 'skills:' for skill files.""",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    # 逻辑路径。必须使用 ws:、fork: 或 skills: 前缀。
                    "description": "Logical path. Must use ws:, fork:, or skills: prefix.",
                },
                "content": {
                    "type": "string",
                    # 要写入文件的内容。最多 WRITE_FILE_MAX_CHARS 个字符。省略或为 null 时，path 被视为目录路径创建目录。
                    "description": f"Content to write to the file. Max {WRITE_FILE_MAX_CHARS} characters. Omit or set to null to create a directory at `path` instead of writing a file.",
                },
                "mode": {
                    "type": "string",
                    # 写入模式：overwrite（默认，覆写或创建）、append（追加，文件必须存在）。
                    "enum": ["overwrite", "append"],
                    "description": "Write mode: 'overwrite' (default, overwrite or create) or 'append' (append to end, file must exist).",
                    "default": "overwrite",
                },
            },
            "required": ["path"],
        },
    }


_DELETE_SCHEMA = {
        "description": """Delete multiple files or directories. Only writable namespaces are allowed (ws:, fork:, fix:, skills:). The branch is auto-detected from the path type: files are deleted directly; directories are deleted recursively with all their contents. Best-effort: all paths are attempted, each result reports success or failure.

## Prerequisites
- The paths must exist.
- Paths must use a writable namespace prefix.

## Effect
Deletes each specified path. File branch deletes a single file; directory branch recursively deletes the directory and all its contents. Failures for individual paths do not affect others.

## Returns
```json
{"results": [{"path": "ws:a.txt", "success": true, "deleted": true}, {"path": "ws:b.txt", "success": false, "error": "File not found"}], "summary": {"total": 2, "succeeded": 1, "failed": 1}}
```

## When to Use
- Remove files or directories that are no longer needed.
- Clean up temporary files/directories in the workspace.

## Side Effects / Notes
- DANGEROUS: Deletion is irreversible (no trash/recycle bin in the sandbox); directory branch is recursive.
- Read-only namespaces return an access error.
- **Prefer ``Move`` over ``Delete``**: move the file/directory to a trash directory (e.g. ``ws:.trash/``)
  or a temporary directory (e.g. ``ws:tmp/``) first, so the content remains recoverable. Only use
  ``Delete`` for confirmed cleanup of trash/temp directories or when the content is certain to be unneeded.""",
        "parameters": _param_paths("files or directories to delete"),
    }


_PATCHEDIT_SCHEMA = {
        # 通过替换匹配文本为 new_string 来编辑文件。支持三种匹配模式：
        #   - exact（默认）：old_string 按原文逐字符匹配，必须唯一出现或设置 replace_all=true。
        #     new_string 原样写入，绝不自动转换换行；CRLF 文件的跨行片段需显式使用 \r\n。
        #   - regex：在原始文本上匹配，显式使用 \r 匹配原始 CR；new_string 遵循 Python re.sub 替换语法。
        #     \1~\99（编号组）、\g<1>（显式编号组，推荐）、\g<name>（命名组）、\g<0>（整个匹配）、\\（字面反斜杠）。
        #     注意：$1、$& 等 JS/Perl 语法不被支持，会被当作字面文本。
        #   - range：start_marker/end_marker 按原文逐字符定位区间（含标记），new_string 原样写入。
        #
        # exact / regex 模式下 old_string 必填，range 模式下 start_marker + end_marker 必填。
        # old_string / start_marker / end_marker / new_string 各自不能超过 {EDIT_FILE_MAX_CHARS} 字符。
        # 仅需修改几行时使用此工具替代 Write — 避免重新发送整个文件内容。
        # 如需更大更改，请多次顺序调用 PatchEdit。
        #
        # 使用方式：
        # - 必须先使用 Read 查看文本及分页 offset/total_lines，并检查 truncated/truncated_lines。
        # - Read 未截断内容保持原文；截断标识不属于文件，截断行不是完整原文，不得直接用于匹配或写回。
        # - 需要完整长行时保持 offset/limit 并提高有限的 max_line_chars 重读，不能把已见前缀误当成整行。
        # - exact 模式：跨行 old_string 必须保留原文件实际换行（包括 CRLF），保留缩进。
        # - exact 模式：包含 2-3 行周围上下文以确保唯一匹配。
        # - regex 模式：old_string 为 Python 正则表达式，new_string 用 \1 或 \g<1> 引用捕获组（不支持 $1）。
        # - range 模式：start_marker 到其后最近 end_marker（含两端）的整个区间被替换。
        # - 设置 replace_all=true 可替换所有匹配项（跳过唯一性检查），所有模式通用。
        # - 修改少量行时始终优先使用此工具替代 Write。
        #
        # 参数：
        #   path:         带命名空间前缀的逻辑路径（ws:/fork:/fix:/skills:）（必需）
        #   new_string:   替换文本，使用 '' 表示删除，最多 {EDIT_FILE_MAX_CHARS} 字符（必需）
        #   match_mode:   匹配模式：exact | regex | range（默认 exact）
        #   old_string:   exact/regex 模式下要查找的文本或正则，最多 {EDIT_FILE_MAX_CHARS} 字符
        #   start_marker: range 模式下区间起始标记（必需）
        #   end_marker:   range 模式下区间结束标记（必需）
        #   replace_all:  替换所有匹配项而非仅第一处（默认 false）
        #
        # 错误：
        #   - exact: 文件中未找到 old_string → 编辑失败
        #   - exact: old_string 匹配到 2+ 处（replace_all=false）→ 提示设 replace_all=true 或加上下文
        #   - regex: 正则编译失败 → 返回 re.error 详情
        #   - regex: 正则未匹配 → 编辑失败
        #   - regex: 正则匹配 2+ 处（replace_all=false）→ 提示设 replace_all=true 或收窄 pattern
        #   - range: start_marker 未找到 → 编辑失败
        #   - range: start_marker 后无 end_marker → 编辑失败
        #   - range: 匹配 2+ 个区间（replace_all=false）→ 提示设 replace_all=true 或用更具体标记
        #   - 文件不存在 → 提示先使用 Write 创建
        #   - 字符串相同（exact/regex）→ 无变更，报错
        "description": f"""Edit a file by replacing matched text with new_string. Supports three matching modes via `match_mode`:

- **exact** (default): `old_string` must match the original file text exactly once (or set `replace_all=true`). `new_string` is written verbatim, including its newline characters. For CRLF files, supply CRLF explicitly in multiline strings.
- **regex**: `old_string` matches the original text, so use `\\r` explicitly to match CR in CRLF. Replacement newlines are used verbatim; Python `re.sub` replacement syntax still expands backreferences: `\\1`-`\\99` (numbered group), `\\g<1>` (explicit numbered, recommended), `\\g<name>` (named group via `(?P<name>...)`), `\\g<0>` (full match), `\\\\` (literal backslash). Do NOT use `$1` or `$&` — these are JS/Perl syntax and will be inserted as literal text.
- **range**: Locate `start_marker` through the nearest `end_marker` (inclusive) in the original file text; write `new_string` verbatim.

All modes share `replace_all` (default false): when false, multiple matches return an error; when true, all matches are replaced.

Both `old_string` and `new_string` are limited to {EDIT_FILE_MAX_CHARS} characters each. Use this instead of Write when only a few lines need changing — avoids resending the entire file content. For larger changes, make multiple sequential PatchEdit calls.

Usage:
- You must use Read first to inspect the text (offset and total_lines give line positions), and check truncated/truncated_lines.
- Read preserves untruncated text, but shortened lines are not complete original lines and inserted truncation markers are not file content. Do not use these markers in matches or write them back as original text. If a complete long line is needed, repeat the same offset/limit with a larger finite max_line_chars; do not mistake a visible prefix for the whole line.
- exact: `old_string` must match the original UTF-8 file text, including its actual newline characters. Preserve indentation and include 2-3 surrounding lines for uniqueness.
- regex: old_string is a Python regex. new_string uses Python replacement syntax: \\1, \\g<1>, \\g<name>, \\g<0>. Do NOT use $1 (JS/Perl) — it will be literal text.
- range: provide start_marker and end_marker. The entire span from start_marker to the nearest end_marker (inclusive) is replaced by new_string.
- Set replace_all=true to replace all matches (skips uniqueness check).
- ALWAYS prefer editing existing files over Write for small changes.

Parameters:
  path:         Logical path with namespace prefix (ws:/fork:/fix:/skills:) (required)
  new_string:   Replacement text, use '' to delete, max {EDIT_FILE_MAX_CHARS} chars (required)
  match_mode:   Matching mode: exact | regex | range (default exact)
  old_string:   Text to find (exact) or regex pattern (regex mode), max {EDIT_FILE_MAX_CHARS} chars. Required for exact/regex, ignored for range.
  start_marker: Range start marker. Required for range mode, ignored otherwise.
  end_marker:   Range end marker. Required for range mode, ignored otherwise.
  replace_all:  Replace all matches instead of just the first one (default false, all modes)

Errors:
  - exact: old_string not found in file → edit fails
  - exact: old_string matches 2+ locations (replace_all=false) → set replace_all=true or add context
  - regex: invalid regex pattern → returns re.error detail
  - regex: pattern did not match → edit fails
  - regex: pattern matches 2+ locations (replace_all=false) → set replace_all=true or narrow the pattern
  - range: start_marker not found → edit fails
  - range: end_marker not found after start_marker → edit fails
  - range: 2+ ranges matched (replace_all=false) → set replace_all=true or use more specific markers
  - File does not exist → error telling caller to use Write first
  - Strings identical (exact/regex) → error, nothing to change""",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    # 逻辑路径（ws:/fork:/fix:/skills: 前缀）。
                    "description": "Logical path (ws:/fork:/fix:/skills: prefix).",
                },
                "new_string": {
                    "type": "string",
                    # 替换文本（使用 '' 表示删除）。
                    "description": "Replacement text (use '' to delete).",
                },
                "match_mode": {
                    "type": "string",
                    # 匹配模式：exact（精确匹配，默认）、regex（正则匹配）、range（首尾标记区间）。
                    "enum": ["exact", "regex", "range"],
                    "description": "Matching mode: 'exact' (default, precise string match), 'regex' (old_string as Python regex), 'range' (replace from start_marker to nearest end_marker, inclusive).",
                    "default": "exact",
                },
                "old_string": {
                    "type": "string",
                    # exact 模式下为要查找的精确文本；regex 模式下为正则 pattern。range 模式下忽略。
                    "description": "Text to find (exact mode) or regex pattern (regex mode). Ignored in range mode.",
                },
                "start_marker": {
                    "type": "string",
                    # range 模式下区间起始标记。exact/regex 模式下忽略。
                    "description": "Range start marker. The region from this marker to the nearest end_marker (inclusive) is replaced. Only used when match_mode='range'.",
                },
                "end_marker": {
                    "type": "string",
                    # range 模式下区间结束标记。exact/regex 模式下忽略。
                    "description": "Range end marker. Only used when match_mode='range'. The region from start_marker to the nearest end_marker (inclusive) is replaced.",
                },
                "replace_all": {
                    "type": "boolean",
                    # 如为 true，替换所有匹配项而非仅替换第一处（默认 false，所有模式通用）。
                    "description": "If true, replace ALL matches instead of just the first one (default false, applies to all modes).",
                    "default": False,
                },
            },
            "required": ["path", "new_string"],
        },
    }


_COPY_SCHEMA = {
        "description": """Copy a file or directory. Both source and destination must use a namespace available in the current mode. Supports cross-namespace copying (e.g. from custom_mods: to ws:). The branch is auto-detected from the source type:
- **File branch**: copies a single file; the destination is overwritten if it already exists.
- **Directory branch**: recursively copies the whole directory tree; the destination must **not** already exist (shutil.copytree limitation) — delete it first with Delete if needed.

## Prerequisites
- The source file or directory must exist and its namespace must be readable.
- The destination must not be the same path as the source.
- The destination namespace must be writable.

## Effect
Copies the source file/directory to the destination path. File branch overwrites an existing destination; directory branch requires the destination to not exist. Returns both source and destination paths for confirmation.

## Returns
```json
{"success": true, "source": "fork:src/a.py", "destination": "ws:a.py"}
```

## When to Use
- Copy files/directories between different namespaces (e.g. from fork: to ws:).
- Back up files/directories to a different path within the same namespace.

## Side Effects / Notes
- Writes to the file system. File branch overwrites the destination if it already exists.
- Directory branch requires the destination to **not** exist (unlike the file branch, copytree does not overwrite).
- Cross-namespace copy requires a readable source and a writable destination namespace; read-only sources such as custom_mods: may be copied without modifying them.""",
        "parameters": {
            "type": "object",
            "properties": {
                "source": {
                    "type": "string",
                    # 要复制的源文件/目录逻辑路径（命名空间前缀 + 路径）。
                    "description": "Source file/directory logical path (namespace prefix + path).",
                },
                "destination": {
                    "type": "string",
                    # 目标文件/目录逻辑路径（命名空间前缀 + 路径）。目录分支时目标必须不存在。
                    "description": "Destination file/directory logical path (namespace prefix + path). Must not exist for the directory branch.",
                },
            },
            "required": ["source", "destination"],
        },
    }


_MOVE_SCHEMA = {
        "description": """Move or rename a file/directory. The destination can include a new name, effectively renaming. Both source and destination must use a namespace available in the current mode and must be writable. Supports cross-namespace moving (implemented as copy + delete, not atomic).

## Prerequisites
- The source file or directory must exist.
- Both source and destination namespaces must be writable.

## Effect
Moves a file or directory to the destination path. If the destination includes a different filename, the move also acts as a rename. If the destination already exists and is a file, it will be overwritten.

## Returns
```json
{"success": true, "source": "ws:src/old.py", "destination": "ws:src/new.py"}
```

## When to Use
- Move files/directories to a different path.
- Move and rename a file in one operation.
- Reorganize directory structure.

## Side Effects / Notes
- Writes to the file system. Overwrites destination if it already exists.
- The source path no longer exists after the move.
- Read-only sources such as custom_mods: cannot be moved out or renamed.
- Cross-namespace moves use shutil.move (copy + delete internally), not atomic.""",
        "parameters": {
            "type": "object",
            "properties": {
                "source": {
                    "type": "string",
                    # 要移动的源文件/目录逻辑路径。
                    "description": "Source file/directory logical path.",
                },
                "destination": {
                    "type": "string",
                    # 目标路径（可包含新文件名）。
                    "description": "Destination path (can include a new filename).",
                },
            },
            "required": ["source", "destination"],
        },
    }


_SEARCHFILES_SCHEMA = {
        "description": """Recursively search for files matching a filename glob pattern in a directory. Uses bundled ripgrep on supported Windows x64 builds and falls back to Python when ripgrep is unavailable. By default, respects .gitignore/.ignore/.rgignore and skips hidden paths. Set full_scan=true to include ignored and hidden paths. The limit is a real result cap unless exhaustive=true.

## Prerequisites
- The search path must be an existing directory.
- The path must use a namespace prefix.

## Effect
Returns logical paths of matching files (e.g. ws:src/main.py). In the default non-exhaustive mode, stops soon after limit matches are found and returns truncated=true when more results exist. In exhaustive mode, scans the full tree; if total results exceed limit, writes the full list to ws:logs/search_files_<timestamp>.log and returns log_path.

## Returns
```json
{"matches": ["ws:src/a.py"], "count": 1, "truncated": false, "engine": "ripgrep", "limit": 100, "full_scan": false, "exhaustive": false}
```
Fallback results include warning and engine="python".

## When to Use
- Find files by name pattern.
- Discover what files exist in a directory tree.

## Side Effects / Notes
- No side effects unless exhaustive=true and results exceed limit, in which case a log file is written under ws:logs/.
- Uses glob patterns (e.g. *.py), NOT regex.
- For searching file contents, use Grep.""",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    # 要搜索的目录逻辑路径（如 'ws:'、'fork:src'）。必须使用命名空间前缀。
                    "description": "Directory logical path to search in (e.g. 'ws:', 'fork:src'). Must use a namespace prefix.",
                },
                "pattern": {
                    "type": "string",
                    # 文件名 glob 模式（如 '*.py'、'**/test_*.py'）。不是正则表达式。
                    "description": "Filename glob pattern (e.g. '*.py', '**/test_*.py'). NOT regex.",
                },
                "limit": {
                    "type": "integer",
                    # 返回结果上限（默认 100）。非 exhaustive 模式达到上限后提前停止。
                    "description": "Maximum number of results to return (default 100). In non-exhaustive mode, search stops after enough matches are found.",
                    "default": 100,
                },
                "full_scan": {
                    "type": "boolean",
                    # 是否搜索隐藏路径和 ignore 规则命中的路径。
                    "description": "If true, include hidden paths and paths ignored by .gitignore/.ignore/.rgignore.",
                    "default": False,
                },
                "exhaustive": {
                    "type": "boolean",
                    # 是否完整扫描并统计全部结果。
                    "description": "If true, scan the full tree and count all matches; when results exceed limit, the full list is written to ws:logs/.",
                    "default": False,
                },
            },
            "required": ["path", "pattern"],
        },
    }


_GREP_SCHEMA = {
        "description": f"""Recursively search text file contents in a directory or a single file. Uses bundled ripgrep on supported Windows x64 builds and falls back to Python when ripgrep is unavailable or a single query is incompatible. By default, respects .gitignore/.ignore/.rgignore, skips hidden paths, skips binary files, and skips files larger than max_file_size. The limit is a real result cap unless exhaustive=true.

## Prerequisites
- The search path must be an existing directory or file.
- The path must use a namespace prefix.
- In regex mode, pattern must be a valid regex for the active engine or the tool will fall back to Python / return a Python regex error.

## Effect
Returns matches with file path, line number, matched line text, and surrounding context lines. In the default non-exhaustive mode, stops soon after limit matches are found and returns truncated=true when more results exist. In exhaustive mode, scans the full tree; if total results exceed limit, writes the full list to ws:logs/grep_<timestamp>.log and returns log_path.

## Returns
```json
{{"matches": [{{"file": "ws:src/main.py", "line": 42, "match": "def foo():", "context_before": [], "context_after": []}}], "count": 1, "truncated": false, "engine": "ripgrep", "limit": 100, "full_scan": false, "exhaustive": false, "literal": false}}
```
Fallback results include warning and engine="python".

## When to Use
- Search for specific functions, variables, error messages, etc. in a codebase.
- Use with Read by line number from grep results.

## Side Effects / Notes
- No side effects unless exhaustive=true and results exceed limit, in which case a log file is written under ws:logs/.
- Pattern is a regex by default; set literal=true for fixed-string search.
- full_scan=true includes hidden and ignored paths.
- For searching by filename, use SearchFiles.""",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    # 要搜索的目录或文件逻辑路径（如 'ws:'、'fork:src'、'ws:eve-site.html'）。必须使用命名空间前缀。
                    "description": "Directory or file logical path to search in (e.g. 'ws:', 'fork:src', 'ws:eve-site.html'). Must use a namespace prefix.",
                },
                "pattern": {
                    "type": "string",
                    # 用于匹配文件内容的正则表达式或固定字符串。
                    "description": "Regex pattern to search for in file contents, or a fixed string when literal=true.",
                },
                "limit": {
                    "type": "integer",
                    # 返回结果上限（默认 100）。非 exhaustive 模式达到上限后提前停止。
                    "description": "Maximum number of results to return (default 100). In non-exhaustive mode, search stops after enough matches are found.",
                    "default": 100,
                },
                "max_file_size": {
                    "type": "integer",
                    # 跳过大于此字节数的文件（默认 524288000 = 500MB）。
                    "description": "Skip files larger than this many bytes (default 524288000 = 500MB).",
                    "default": 524288000,
                },
                "context_lines": {
                    "type": "integer",
                    # 每条匹配结果前后包含的上下文行数（默认 2）。
                    "description": "Number of context lines to include before and after each match (default 2).",
                    "default": 2,
                },
                "full_scan": {
                    "type": "boolean",
                    # 是否搜索隐藏路径和 ignore 规则命中的路径。
                    "description": "If true, include hidden paths and paths ignored by .gitignore/.ignore/.rgignore.",
                    "default": False,
                },
                "exhaustive": {
                    "type": "boolean",
                    # 是否完整扫描并统计全部结果。
                    "description": "If true, scan the full tree and count all matches; when results exceed limit, the full list is written to ws:logs/.",
                    "default": False,
                },
                "literal": {
                    "type": "boolean",
                    # 是否按固定字符串搜索。
                    "description": "If true, search pattern as a fixed string instead of a regex.",
                    "default": False,
                },
            },
            "required": ["path", "pattern"],
        },
    }


# ---------------------------------------------------------------------------
# register
# ---------------------------------------------------------------------------

class ReadTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None), name="Read", toolset="filesystem", schema=_READ_SCHEMA, no_timeout=True, is_async=True,
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        result = await _handle_read(execution.arguments, execution.context)
        return ToolHandlerResult[None](output=result if isinstance(result, ToolOutput) else output_from_data(result))


class WriteTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(state_type=type(None), name="Write", toolset="filesystem", schema=_WRITE_SCHEMA, danger_level=ToolDangerLevel.write)

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(_handle_write(execution)))


class DeleteTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(state_type=type(None), name="Delete", toolset="filesystem", schema=_DELETE_SCHEMA, danger_level=ToolDangerLevel.write)

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(_handle_delete(execution)))


class PatchEditTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(state_type=type(None), name="PatchEdit", toolset="filesystem", schema=_PATCHEDIT_SCHEMA, danger_level=ToolDangerLevel.write)

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(_handle_edit(execution)))


class CopyTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(state_type=type(None), name="Copy", toolset="filesystem", schema=_COPY_SCHEMA, danger_level=ToolDangerLevel.write)

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(_handle_copy(execution)))


class MoveTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(state_type=type(None), name="Move", toolset="filesystem", schema=_MOVE_SCHEMA, danger_level=ToolDangerLevel.write)

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(_handle_move(execution)))


class SearchFilesTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(state_type=type(None), name="SearchFiles", toolset="filesystem", schema=_SEARCHFILES_SCHEMA, is_async=True)

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(await _handle_search_files(execution.arguments, execution.context)))


class GrepTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(state_type=type(None), name="Grep", toolset="filesystem", schema=_GREP_SCHEMA, is_async=True)

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(await _handle_grep(execution.arguments, execution.context)))


TOOLSET = BaseToolSet(
    name="filesystem",
    tools=(ReadTool(), WriteTool(), DeleteTool(), PatchEditTool(), CopyTool(), MoveTool(), SearchFilesTool(), GrepTool()),
)

