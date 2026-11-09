"""Keep optional post-write LSP diagnostics above the physical filesystem."""

from __future__ import annotations

from pathlib import Path

from entity.error import ApplicationStoppingError, SandboxError
from interface.lsp_manager import ILSPManager

from ._access import _s

# 保留原有pyright后缀和诊断等待策略，单位为秒。
_LSP_CODE_EXTENSIONS: frozenset[str] = frozenset({".py"})
_LSP_DIAGNOSTICS_SETTLE_TIME: float = 0.8


def _try_attach_lsp_diagnostics(logical_path: str, content: str) -> list[dict] | None:
    from system.application import Application
    manager = Application.current().get_system(ILSPManager)
    if not manager.is_ready():
        return None
    if Path(logical_path.split(":")[-1]).suffix.lower() not in _LSP_CODE_EXTENSIONS:
        return None
    try:
        resolved = _s().resolve_read(logical_path)
    except SandboxError:
        return None
    if not manager.is_in_workspace(resolved.real):
        return None
    uri = resolved.real.as_uri()
    try:
        manager.notify_did_change(logical_path, content)
    except ApplicationStoppingError:
        # 已完成的写入不因关闭期间跳过可选诊断而变成失败。
        return None
    import time as _time
    _time.sleep(_LSP_DIAGNOSTICS_SETTLE_TIME)
    diags = manager.get_cached_diagnostics(uri)
    if not diags:
        return None
    return [diagnostic.model_dump() for diagnostic in diags]
