"""Keep Sandbox read authorization bound to its original physical target."""

from __future__ import annotations

from collections.abc import Iterator
import os
from pathlib import Path
from typing import BinaryIO, TYPE_CHECKING

from entity.constant.filesystem import FILESYSTEM_READ_DEFAULT_LINES
from entity.error import SandboxError
from interface.filesystem import IFileSystem
from interface.sandbox import ISandboxDirectoryEntry, ISandboxReadAccess

if TYPE_CHECKING:
    from system.sandbox import ResolvedPath


class _SandboxDirectoryEntry(ISandboxDirectoryEntry):
    """Inspect a listed child without providing a content-reading capability."""

    def __init__(self, logical: str, real: Path) -> None:
        self._logical = logical
        self._real = real

    @property
    def _filesystem(self) -> IFileSystem:
        from system.application import Application
        return Application.current().get_system(IFileSystem)

    @property
    def name(self) -> str:
        return self._real.name

    @property
    def logical(self) -> str:
        return self._logical

    def is_file(self) -> bool:
        return self._filesystem.is_file(self._real)

    def is_dir(self) -> bool:
        return self._filesystem.is_dir(self._real)

    def is_symlink(self) -> bool:
        return self._filesystem.is_symlink(self._real)

    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
        return self._filesystem.stat(self._real, follow_symlinks=follow_symlinks)

    def lstat(self) -> os.stat_result:
        return self._filesystem.lstat(self._real)


class _SandboxReadAccess(ISandboxReadAccess):
    """Hold a resolved target and its root without owning any open resources."""

    def __init__(self, resolved: ResolvedPath, namespace_base: Path) -> None:
        self._resolved = resolved
        self._namespace_base = namespace_base

    @property
    def _filesystem(self) -> IFileSystem:
        from system.application import Application
        return Application.current().get_system(IFileSystem)

    @property
    def logical(self) -> str:
        return self._resolved.logical

    @property
    def real(self) -> Path:
        return self._resolved.real

    @property
    def namespace(self) -> str:
        return self._resolved.namespace

    def exists(self) -> bool:
        return self._filesystem.exists(self.real)

    def is_file(self) -> bool:
        return self._filesystem.is_file(self.real)

    def is_dir(self) -> bool:
        return self._filesystem.is_dir(self.real)

    def is_symlink(self) -> bool:
        return self._filesystem.is_symlink(self.real)

    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
        return self._filesystem.stat(self.real, follow_symlinks=follow_symlinks)

    def lstat(self) -> os.stat_result:
        return self._filesystem.lstat(self.real)

    def read_bytes(self) -> bytes:
        return self._filesystem.read_bytes(self.real)

    def read_text(self, *, encoding: str = "utf-8", errors: str = "strict") -> str:
        return self._filesystem.read_text(self.real, encoding=encoding, errors=errors)

    def read(
        self, offset: int = 0, limit: int = FILESYSTEM_READ_DEFAULT_LINES, *,
        strict_utf8: bool = False,
    ) -> str:
        try:
            return self._filesystem.read_lines(self.real, offset, limit, strict_utf8=strict_utf8)
        except FileNotFoundError:
            raise SandboxError(f"File not found: {self.logical}")
        except UnicodeDecodeError as exc:
            raise SandboxError(
                f"File is not valid UTF-8 and cannot be edited: {self.logical}"
            ) from exc

    def open_binary(self) -> BinaryIO:
        return self._filesystem.open_binary(self.real)

    def iterdir(self) -> Iterator[ISandboxDirectoryEntry]:
        if not self.is_dir():
            raise SandboxError(f"Not a directory: {self.logical}")
        # 目录项仅保留原枚举元信息语义，内容读取仍须从逻辑路径独立授权。
        logical_base = self.logical.rstrip("/\\")
        separator = "" if logical_base.endswith(":") else "/"
        for path in self._filesystem.iterdir(self.real):
            yield _SandboxDirectoryEntry(
                f"{logical_base}{separator}{path.name}", path,
            )
