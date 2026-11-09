"""Provide the single physical FileSystem service."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
import os
from pathlib import Path
from typing import Any, BinaryIO, TextIO, overload

from easysave import EasySaveConfig
from pydantic import BaseModel

from entity.constant.filesystem import FILESYSTEM_ATOMIC_TMP_SUFFIX, FILESYSTEM_READ_DEFAULT_LINES
from interface.filesystem import (
    BinaryMode, IFileSystem, IFileSystemEntry, LoadT, PhysicalPath, TextMode,
)

from . import _atomic, _easysave, _paths, _streams


class FileSystem(IFileSystem):
    """Execute synchronous I/O without Runtime state or background resources."""

    async def virtual_awake(self) -> None:
        pass

    async def virtual_shotdown(self) -> None:
        pass

    def resolve(self, path: PhysicalPath, *, strict: bool = False) -> Path:
        return _paths.resolve(path, strict=strict)

    def exists(self, path: PhysicalPath) -> bool:
        return _paths.exists(path)

    def is_file(self, path: PhysicalPath) -> bool:
        return _paths.is_file(path)

    def is_dir(self, path: PhysicalPath) -> bool:
        return _paths.is_dir(path)

    def is_symlink(self, path: PhysicalPath) -> bool:
        return _paths.is_symlink(path)

    def stat(self, path: PhysicalPath, *, follow_symlinks: bool = True) -> os.stat_result:
        return _paths.stat(path, follow_symlinks=follow_symlinks)

    def lstat(self, path: PhysicalPath) -> os.stat_result:
        return _paths.lstat(path)

    def fstat(self, fd: int) -> os.stat_result:
        return _paths.fstat(fd)

    def iterdir(self, path: PhysicalPath) -> Iterator[Path]:
        return _paths.iterdir(path)

    def glob(self, path: PhysicalPath, pattern: str) -> Iterator[Path]:
        return _paths.glob(path, pattern)

    def rglob(self, path: PhysicalPath, pattern: str) -> Iterator[Path]:
        return _paths.rglob(path, pattern)

    def walk(
        self, path: PhysicalPath, *, topdown: bool = True,
        onerror: Callable[[OSError], None] | None = None, followlinks: bool = False,
    ) -> Iterator[tuple[Path, list[str], list[str]]]:
        return _paths.walk(path, topdown=topdown, onerror=onerror, followlinks=followlinks)

    def scandir(self, path: PhysicalPath) -> AbstractContextManager[Iterator[IFileSystemEntry]]:
        return _paths.scandir(path)

    def mkdir(
        self, path: PhysicalPath, *, mode: int = 0o777,
        parents: bool = False, exist_ok: bool = False,
    ) -> None:
        _paths.mkdir(path, mode=mode, parents=parents, exist_ok=exist_ok)

    def unlink(self, path: PhysicalPath, *, missing_ok: bool = False) -> None:
        _paths.unlink(path, missing_ok=missing_ok)

    def rmdir(self, path: PhysicalPath) -> None:
        _paths.rmdir(path)

    def rmtree(self, path: PhysicalPath, *, ignore_errors: bool = False) -> None:
        _paths.rmtree(path, ignore_errors=ignore_errors)

    def chmod(self, path: PhysicalPath, mode: int) -> None:
        _paths.chmod(path, mode)

    def link(self, source: PhysicalPath, target: PhysicalPath) -> None:
        _paths.link(source, target)

    def rename(self, source: PhysicalPath, target: PhysicalPath) -> Path:
        return _paths.rename(source, target)

    def replace(self, source: PhysicalPath, target: PhysicalPath) -> Path:
        return _paths.replace(source, target)

    def touch(self, path: PhysicalPath, *, mode: int = 0o666, exist_ok: bool = True) -> None:
        _paths.touch(path, mode=mode, exist_ok=exist_ok)

    def copy_file(
        self, source: PhysicalPath, target: PhysicalPath, *,
        preserve_metadata: bool = True, follow_symlinks: bool = True,
    ) -> Path:
        return _paths.copy_file(
            source, target, preserve_metadata=preserve_metadata, follow_symlinks=follow_symlinks,
        )

    def copy_tree(
        self, source: PhysicalPath, target: PhysicalPath, *,
        symlinks: bool = False, dirs_exist_ok: bool = False,
    ) -> Path:
        return _paths.copy_tree(source, target, symlinks=symlinks, dirs_exist_ok=dirs_exist_ok)

    def move(self, source: PhysicalPath, target: PhysicalPath) -> Path:
        return _paths.move(source, target)

    def which(self, command: str, *, path: str | None = None) -> str | None:
        return _paths.which(command, path=path)

    def access(self, path: PhysicalPath, mode: int) -> bool:
        return _paths.access(path, mode)

    def open_binary(self, path: PhysicalPath, mode: BinaryMode = "rb") -> BinaryIO:
        return _streams.open_binary(path, mode)

    def open_text(
        self, path: PhysicalPath, mode: TextMode = "r", *, encoding: str = "utf-8",
        errors: str = "strict", newline: str | None = None, buffering: int = -1,
    ) -> TextIO:
        return _streams.open_text(
            path, mode, encoding=encoding, errors=errors, newline=newline, buffering=buffering,
        )

    def read_bytes(self, path: PhysicalPath) -> bytes:
        return _streams.read_bytes(path)

    def read_text(
        self, path: PhysicalPath, *, encoding: str = "utf-8", errors: str = "strict",
    ) -> str:
        return _streams.read_text(path, encoding=encoding, errors=errors)

    def read_decoded_text(self, path: PhysicalPath, *, strict_utf8: bool = False) -> str:
        return _streams.read_decoded_text(path, strict_utf8=strict_utf8)

    def read_lines(
        self, path: PhysicalPath, offset: int = 0, limit: int = FILESYSTEM_READ_DEFAULT_LINES, *,
        strict_utf8: bool = False,
    ) -> str:
        return _streams.read_lines(path, offset, limit, strict_utf8=strict_utf8)

    def count_lines(self, path: PhysicalPath) -> int:
        return _streams.count_lines(path)

    def write_bytes(self, path: PhysicalPath, content: bytes) -> int:
        return _streams.write_bytes(path, content)

    def write_text(
        self, path: PhysicalPath, content: str, *, encoding: str = "utf-8",
        errors: str = "strict", newline: str | None = None,
    ) -> int:
        return _streams.write_text(path, content, encoding=encoding, errors=errors, newline=newline)

    def append_text(
        self, path: PhysicalPath, content: str, *, encoding: str = "utf-8",
        errors: str = "strict", newline: str | None = None,
    ) -> int:
        return _streams.append_text(path, content, encoding=encoding, errors=errors, newline=newline)

    def mkstemp(
        self, *, directory: Path, prefix: str, suffix: str, text: bool = False,
    ) -> tuple[int, Path]:
        return _streams.mkstemp(directory=directory, prefix=prefix, suffix=suffix, text=text)

    def close_fd(self, fd: int) -> None:
        _streams.close_fd(fd)

    def fdopen_binary(self, fd: int, mode: str, *, closefd: bool = True) -> BinaryIO:
        return _streams.fdopen_binary(fd, mode, closefd=closefd)

    def fdopen_text(
        self, fd: int, mode: str, *, encoding: str = "utf-8",
        newline: str | None = None, closefd: bool = True,
    ) -> TextIO:
        return _streams.fdopen_text(fd, mode, encoding=encoding, newline=newline, closefd=closefd)

    def open_fd(self, path: PhysicalPath, flags: int, mode: int = 0o777) -> int:
        return _streams.open_fd(path, flags, mode)

    def fsync(self, fd: int) -> None:
        _streams.fsync(fd)

    def read_bytes_shared_delete(self, path: PhysicalPath) -> bytes:
        return _atomic.read_bytes_shared_delete(path)

    def replace_atomic(self, source: PhysicalPath, target: PhysicalPath) -> None:
        _atomic.replace_atomic(source, target)

    def write_text_atomic(
        self, path: PhysicalPath, content: str, *, tmp_suffix: str = FILESYSTEM_ATOMIC_TMP_SUFFIX,
        encoding: str = "utf-8",
    ) -> None:
        _atomic.write_text_atomic(path, content, tmp_suffix=tmp_suffix, encoding=encoding)

    def create_text_exclusive(
        self, path: PhysicalPath, content: str, *, encoding: str = "utf-8",
    ) -> None:
        _atomic.create_text_exclusive(path, content, encoding=encoding)

    def move_file_no_replace(self, source: PhysicalPath, target: PhysicalPath) -> None:
        _atomic.move_file_no_replace(source, target)

    def copy_tree_no_replace(self, source: PhysicalPath, target: PhysicalPath) -> None:
        _atomic.copy_tree_no_replace(source, target)

    def move_tree_no_replace(self, source: PhysicalPath, target: PhysicalPath) -> None:
        _atomic.move_tree_no_replace(source, target)

    def contains(self, key: str, config: EasySaveConfig) -> bool:
        return _easysave.contains(key, config)

    @overload
    def load(
        self, key: str, config: EasySaveConfig, *, ignore_missing_fields: bool = False,
    ) -> Any: ...

    @overload
    def load(
        self, key: str, config: EasySaveConfig, dtype: type[LoadT], *,
        ignore_missing_fields: bool = False,
    ) -> LoadT: ...

    def load(
        self, key: str, config: EasySaveConfig, dtype: type[LoadT] | None = None, *,
        ignore_missing_fields: bool = False,
    ) -> LoadT | Any:
        if dtype is None:
            return _easysave.load(key, config, ignore_missing_fields=ignore_missing_fields)
        return _easysave.load(key, config, dtype, ignore_missing_fields=ignore_missing_fields)

    def save(self, key: str, config: EasySaveConfig, data: Any) -> None:
        _easysave.save(key, config, data)

    def save_model_atomic(self, key: str, config: EasySaveConfig, data: BaseModel) -> None:
        _easysave.save_model_atomic(key, config, data)
