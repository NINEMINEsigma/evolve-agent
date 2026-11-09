"""Attach sibling metadata while preserving logical aliases and read errors."""

from __future__ import annotations

from typing import TYPE_CHECKING

from entity.constant import META_FILE_SUFFIX, VISUAL_REDIRECT_KEY
from entity.error import MetaFormatError, SandboxError
from entity.puretype import JSONObject
from interface.agentspace_service import IAgentspaceService
from util.file_metadata import parse_meta_content

from ._access import _s, _track_agentspace_access

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext


def _read_meta_fields(
    path: str, is_directory: bool, context: ToolContext | None = None,
) -> JSONObject:
    namespace, relative = path.split(":", 1)
    # 保留逻辑别名，不能从符号链接的物理目标反推同级元数据。
    parts = [part for part in relative.replace("\\", "/").split("/") if part not in ("", ".")]
    if not parts or parts[-1].lower().endswith(META_FILE_SUFFIX):
        return {}
    logical = f"{namespace.strip()}:{'/'.join(parts)}"
    meta_path = logical + META_FILE_SUFFIX
    from system.application import Application
    visual_service = Application.current().get_system(IAgentspaceService).visual_resources
    visual_source = visual_service.match_source_directory(logical) if is_directory else None
    try:
        sandbox = _s()
        if is_directory:
            target = sandbox.bind_read(path)
            root = sandbox.bind_read(f"{namespace.strip()}:")
            if target.real == root.real:
                return {}
        meta_access = sandbox.bind_read(meta_path)
        try:
            meta_access.stat()
        except FileNotFoundError:
            return {}
        if not meta_access.is_file():
            raise SandboxError("metadata path is not a file")
        _track_agentspace_access(context, [(meta_path, False)])
        content = meta_access.read(limit=0)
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
