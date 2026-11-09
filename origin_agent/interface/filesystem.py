"""Declare synchronous physical file I/O without a Runtime dependency."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
import os
from pathlib import Path
from typing import Any, BinaryIO, Literal, TextIO, TypeVar, overload

from easysave import EasySaveConfig
from pydantic import BaseModel

from entity.constant.filesystem import FILESYSTEM_ATOMIC_TMP_SUFFIX, FILESYSTEM_READ_DEFAULT_LINES

from .logger_system import ILoggableSystem

PhysicalPath = str | Path
BinaryMode = Literal["rb", "wb", "ab", "xb", "r+b", "w+b", "a+b", "x+b"]
TextMode = Literal["r", "w", "a", "x", "r+", "w+", "a+", "x+"]
LoadT = TypeVar("LoadT")


class IFileSystemEntry(ABC):
    """Expose lazy directory metadata while its scan context remains open."""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    @abstractmethod
    def path(self) -> Path: ...

    @abstractmethod
    def is_file(self, *, follow_symlinks: bool = True) -> bool: ...

    @abstractmethod
    def is_dir(self, *, follow_symlinks: bool = True) -> bool: ...

    @abstractmethod
    def is_symlink(self) -> bool: ...

    @abstractmethod
    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result: ...


class IFileSystem(ILoggableSystem, ABC):
    """Provide physical operations; callers own returned streams and descriptors."""

    @abstractmethod
    def resolve(self, path: PhysicalPath, *, strict: bool = False) -> Path: ...

    @abstractmethod
    def exists(self, path: PhysicalPath) -> bool: ...

    @abstractmethod
    def is_file(self, path: PhysicalPath) -> bool: ...

    @abstractmethod
    def is_dir(self, path: PhysicalPath) -> bool: ...

    @abstractmethod
    def is_symlink(self, path: PhysicalPath) -> bool: ...

    @abstractmethod
    def stat(self, path: PhysicalPath, *, follow_symlinks: bool = True) -> os.stat_result: ...

    @abstractmethod
    def lstat(self, path: PhysicalPath) -> os.stat_result: ...

    @abstractmethod
    def fstat(self, fd: int) -> os.stat_result: ...

    @abstractmethod
    def iterdir(self, path: PhysicalPath) -> Iterator[Path]: ...

    @abstractmethod
    def glob(self, path: PhysicalPath, pattern: str) -> Iterator[Path]: ...

    @abstractmethod
    def rglob(self, path: PhysicalPath, pattern: str) -> Iterator[Path]: ...

    @abstractmethod
    def walk(
        self, path: PhysicalPath, *, topdown: bool = True,
        onerror: Callable[[OSError], None] | None = None, followlinks: bool = False,
    ) -> Iterator[tuple[Path, list[str], list[str]]]: ...

    @abstractmethod
    def scandir(
        self, path: PhysicalPath,
    ) -> AbstractContextManager[Iterator[IFileSystemEntry]]: ...

    @abstractmethod
    def mkdir(
        self, path: PhysicalPath, *, mode: int = 0o777,
        parents: bool = False, exist_ok: bool = False,
    ) -> None: ...

    @abstractmethod
    def unlink(self, path: PhysicalPath, *, missing_ok: bool = False) -> None: ...

    @abstractmethod
    def rmdir(self, path: PhysicalPath) -> None: ...

    @abstractmethod
    def rmtree(self, path: PhysicalPath, *, ignore_errors: bool = False) -> None: ...

    @abstractmethod
    def chmod(self, path: PhysicalPath, mode: int) -> None: ...

    @abstractmethod
    def link(self, source: PhysicalPath, target: PhysicalPath) -> None: ...

    @abstractmethod
    def rename(self, source: PhysicalPath, target: PhysicalPath) -> Path: ...

    @abstractmethod
    def replace(self, source: PhysicalPath, target: PhysicalPath) -> Path: ...

    @abstractmethod
    def touch(self, path: PhysicalPath, *, mode: int = 0o666, exist_ok: bool = True) -> None: ...

    @abstractmethod
    def copy_file(
        self, source: PhysicalPath, target: PhysicalPath, *,
        preserve_metadata: bool = True, follow_symlinks: bool = True,
    ) -> Path: ...

    @abstractmethod
    def copy_tree(
        self, source: PhysicalPath, target: PhysicalPath, *,
        symlinks: bool = False, dirs_exist_ok: bool = False,
    ) -> Path: ...

    @abstractmethod
    def move(self, source: PhysicalPath, target: PhysicalPath) -> Path: ...

    @abstractmethod
    def which(self, command: str, *, path: str | None = None) -> str | None: ...

    @abstractmethod
    def access(self, path: PhysicalPath, mode: int) -> bool: ...

    @abstractmethod
    def open_binary(self, path: PhysicalPath, mode: BinaryMode = "rb") -> BinaryIO: ...

    @abstractmethod
    def open_text(
        self, path: PhysicalPath, mode: TextMode = "r", *, encoding: str = "utf-8",
        errors: str = "strict", newline: str | None = None, buffering: int = -1,
    ) -> TextIO: ...

    @abstractmethod
    def read_bytes(self, path: PhysicalPath) -> bytes: ...

    @abstractmethod
    def read_text(
        self, path: PhysicalPath, *, encoding: str = "utf-8", errors: str = "strict",
    ) -> str: ...

    @abstractmethod
    def read_decoded_text(self, path: PhysicalPath, *, strict_utf8: bool = False) -> str: ...

    @abstractmethod
    def read_lines(
        self, path: PhysicalPath, offset: int = 0, limit: int = FILESYSTEM_READ_DEFAULT_LINES, *,
        strict_utf8: bool = False,
    ) -> str: ...

    @abstractmethod
    def count_lines(self, path: PhysicalPath) -> int: ...

    @abstractmethod
    def write_bytes(self, path: PhysicalPath, content: bytes) -> int: ...

    @abstractmethod
    def write_text(
        self, path: PhysicalPath, content: str, *, encoding: str = "utf-8",
        errors: str = "strict", newline: str | None = None,
    ) -> int: ...

    @abstractmethod
    def append_text(
        self, path: PhysicalPath, content: str, *, encoding: str = "utf-8",
        errors: str = "strict", newline: str | None = None,
    ) -> int: ...

    @abstractmethod
    def mkstemp(
        self, *, directory: Path, prefix: str, suffix: str, text: bool = False,
    ) -> tuple[int, Path]: ...

    @abstractmethod
    def close_fd(self, fd: int) -> None: ...

    @abstractmethod
    def fdopen_binary(self, fd: int, mode: str, *, closefd: bool = True) -> BinaryIO: ...

    @abstractmethod
    def fdopen_text(
        self, fd: int, mode: str, *, encoding: str = "utf-8",
        newline: str | None = None, closefd: bool = True,
    ) -> TextIO: ...

    @abstractmethod
    def open_fd(self, path: PhysicalPath, flags: int, mode: int = 0o777) -> int: ...

    @abstractmethod
    def fsync(self, fd: int) -> None: ...

    @abstractmethod
    def read_bytes_shared_delete(self, path: PhysicalPath) -> bytes: ...

    @abstractmethod
    def replace_atomic(self, source: PhysicalPath, target: PhysicalPath) -> None: ...

    @abstractmethod
    def write_text_atomic(
        self, path: PhysicalPath, content: str, *, tmp_suffix: str = FILESYSTEM_ATOMIC_TMP_SUFFIX,
        encoding: str = "utf-8",
    ) -> None: ...

    @abstractmethod
    def create_text_exclusive(
        self, path: PhysicalPath, content: str, *, encoding: str = "utf-8",
    ) -> None: ...

    @abstractmethod
    def move_file_no_replace(self, source: PhysicalPath, target: PhysicalPath) -> None: ...

    @abstractmethod
    def copy_tree_no_replace(self, source: PhysicalPath, target: PhysicalPath) -> None: ...

    @abstractmethod
    def move_tree_no_replace(self, source: PhysicalPath, target: PhysicalPath) -> None: ...

    @abstractmethod
    def contains(self, key: str, config: EasySaveConfig) -> bool: ...

    @overload
    def load(
        self, key: str, config: EasySaveConfig, *, ignore_missing_fields: bool = False,
    ) -> Any: ...

    @overload
    def load(
        self, key: str, config: EasySaveConfig, dtype: type[LoadT], *,
        ignore_missing_fields: bool = False,
    ) -> LoadT: ...

    @abstractmethod
    def load(
        self, key: str, config: EasySaveConfig, dtype: type[LoadT] | None = None, *,
        ignore_missing_fields: bool = False,
    ) -> LoadT | Any: ...

    @abstractmethod
    def save(self, key: str, config: EasySaveConfig, data: Any) -> None: ...

    @abstractmethod
    def save_model_atomic(self, key: str, config: EasySaveConfig, data: BaseModel) -> None: ...
