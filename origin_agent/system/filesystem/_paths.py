"""Implement physical path metadata, enumeration and transfer operations."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
import os
from pathlib import Path
import shutil

from interface.filesystem import IFileSystemEntry, PhysicalPath


class _FileSystemEntry(IFileSystemEntry):
    def __init__(self, entry: os.DirEntry[str]) -> None:
        self._entry = entry

    @property
    def name(self) -> str:
        return self._entry.name

    @property
    def path(self) -> Path:
        return Path(self._entry.path)

    def is_file(self, *, follow_symlinks: bool = True) -> bool:
        return self._entry.is_file(follow_symlinks=follow_symlinks)

    def is_dir(self, *, follow_symlinks: bool = True) -> bool:
        return self._entry.is_dir(follow_symlinks=follow_symlinks)

    def is_symlink(self) -> bool:
        return self._entry.is_symlink()

    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
        return self._entry.stat(follow_symlinks=follow_symlinks)


def resolve(path: PhysicalPath, *, strict: bool = False) -> Path:
    return Path(path).resolve(strict=strict)


def exists(path: PhysicalPath) -> bool:
    return Path(path).exists()


def is_file(path: PhysicalPath) -> bool:
    return Path(path).is_file()


def is_dir(path: PhysicalPath) -> bool:
    return Path(path).is_dir()


def is_symlink(path: PhysicalPath) -> bool:
    return Path(path).is_symlink()


def stat(path: PhysicalPath, *, follow_symlinks: bool = True) -> os.stat_result:
    return Path(path).stat(follow_symlinks=follow_symlinks)


def lstat(path: PhysicalPath) -> os.stat_result:
    return Path(path).lstat()


def fstat(fd: int) -> os.stat_result:
    return os.fstat(fd)


def iterdir(path: PhysicalPath) -> Iterator[Path]:
    return Path(path).iterdir()


def glob(path: PhysicalPath, pattern: str) -> Iterator[Path]:
    return Path(path).glob(pattern)


def rglob(path: PhysicalPath, pattern: str) -> Iterator[Path]:
    return Path(path).rglob(pattern)


def walk(
    path: PhysicalPath, *, topdown: bool = True,
    onerror: Callable[[OSError], None] | None = None, followlinks: bool = False,
) -> Iterator[tuple[Path, list[str], list[str]]]:
    for directory, directories, files in os.walk(
        path, topdown=topdown, onerror=onerror, followlinks=followlinks,
    ):
        yield Path(directory), directories, files


@contextmanager
def scandir(path: PhysicalPath) -> Iterator[Iterator[IFileSystemEntry]]:
    with os.scandir(path) as entries:
        yield (_FileSystemEntry(entry) for entry in entries)


def mkdir(
    path: PhysicalPath, *, mode: int = 0o777,
    parents: bool = False, exist_ok: bool = False,
) -> None:
    Path(path).mkdir(mode=mode, parents=parents, exist_ok=exist_ok)


def unlink(path: PhysicalPath, *, missing_ok: bool = False) -> None:
    Path(path).unlink(missing_ok=missing_ok)


def rmdir(path: PhysicalPath) -> None:
    Path(path).rmdir()


def rmtree(path: PhysicalPath, *, ignore_errors: bool = False) -> None:
    shutil.rmtree(path, ignore_errors=ignore_errors)


def chmod(path: PhysicalPath, mode: int) -> None:
    os.chmod(path, mode)


def link(source: PhysicalPath, target: PhysicalPath) -> None:
    os.link(source, target)


def rename(source: PhysicalPath, target: PhysicalPath) -> Path:
    return Path(source).rename(target)


def replace(source: PhysicalPath, target: PhysicalPath) -> Path:
    return Path(source).replace(target)


def touch(path: PhysicalPath, *, mode: int = 0o666, exist_ok: bool = True) -> None:
    Path(path).touch(mode=mode, exist_ok=exist_ok)


def copy_file(
    source: PhysicalPath, target: PhysicalPath, *,
    preserve_metadata: bool = True, follow_symlinks: bool = True,
) -> Path:
    if preserve_metadata:
        return Path(shutil.copy2(source, target, follow_symlinks=follow_symlinks))
    return Path(shutil.copyfile(source, target, follow_symlinks=follow_symlinks))


def copy_tree(
    source: PhysicalPath, target: PhysicalPath, *,
    symlinks: bool = False, dirs_exist_ok: bool = False,
) -> Path:
    return Path(shutil.copytree(source, target, symlinks=symlinks, dirs_exist_ok=dirs_exist_ok))


def move(source: PhysicalPath, target: PhysicalPath) -> Path:
    return Path(shutil.move(str(source), str(target)))


def which(command: str, *, path: str | None = None) -> str | None:
    return shutil.which(command, path=path)


def access(path: PhysicalPath, mode: int) -> bool:
    return os.access(path, mode)
