"""Internal atomic file operations used by easysave.save()."""

from __future__ import annotations

import errno
import logging
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import BinaryIO

logger = logging.getLogger(__name__)

_path_lock_guard = threading.Lock()
_path_locks: dict[str, threading.RLock] = {}


def normalized_path_key(path: Path) -> str:
    """Return a stable in-process lock key for a target path."""
    try:
        resolved = path.resolve(strict=False)
    except OSError:
        resolved = path.absolute()
    return os.path.normcase(os.path.normpath(str(resolved)))


def get_path_lock(path: Path) -> threading.RLock:
    """Return the re-entrant lock associated with *path*."""
    key = normalized_path_key(path)
    with _path_lock_guard:
        lock = _path_locks.get(key)
        if lock is None:
            lock = threading.RLock()
            _path_locks[key] = lock
        return lock


def _flush_and_sync(stream: BinaryIO) -> None:
    stream.flush()
    os.fsync(stream.fileno())


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.MoveFileExW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
    ]
    _kernel32.MoveFileExW.restype = wintypes.BOOL

    _MOVEFILE_REPLACE_EXISTING = 0x00000001
    _MOVEFILE_WRITE_THROUGH = 0x00000008

    def _move_file(src: Path, dst: Path, flags: int) -> None:
        if not _kernel32.MoveFileExW(
            str(src.resolve()),
            str(dst.resolve()),
            flags,
        ):
            raise ctypes.WinError(ctypes.get_last_error())

else:
    _kernel32 = None


def _fsync_directory(path: Path) -> None:
    """Persist a POSIX directory entry after an atomic rename."""
    if sys.platform == "win32":
        return
    fd = os.open(str(path), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace_atomic(source: Path, target: Path) -> None:
    """Atomically replace *target* with *source* in the same directory."""
    source = Path(source)
    target = Path(target)
    if sys.platform != "win32":
        os.replace(source, target)
        _fsync_directory(target.parent)
        return

    last_error: OSError | None = None
    for attempt in range(5):
        try:
            _move_file(
                source,
                target,
                _MOVEFILE_REPLACE_EXISTING | _MOVEFILE_WRITE_THROUGH,
            )
            return
        except OSError as exc:
            last_error = exc
            if attempt == 4:
                break
            delay = 0.005 * (2 ** attempt)
            logger.warning(
                "easysave atomic replace failed for %s -> %s on attempt %d: %s; retrying in %.0f ms",
                source,
                target,
                attempt + 1,
                exc,
                delay * 1000,
            )
            time.sleep(delay)
    raise last_error  # type: ignore[misc]


def move_no_replace(source: Path, target: Path) -> None:
    """Move *source* to *target* without replacing an existing target."""
    source = Path(source)
    target = Path(target)
    if sys.platform == "win32":
        try:
            _move_file(source, target, _MOVEFILE_WRITE_THROUGH)
        except OSError as exc:
            if getattr(exc, "winerror", None) == 183 or exc.errno == errno.EEXIST:
                raise FileExistsError(f"Destination already exists: {target}") from exc
            raise
        return

    try:
        os.link(source, target)
    except FileExistsError:
        raise
    else:
        source.unlink()


def create_backup_no_replace(source: Path, backup: Path) -> None:
    """Create a complete sibling backup and never replace an existing backup."""
    source = Path(source)
    backup = Path(backup)
    backup.parent.mkdir(parents=True, exist_ok=True)
    if backup.exists():
        raise FileExistsError(f"Backup already exists: {backup}")

    fd, temp_name = tempfile.mkstemp(
        prefix=f"{backup.name}.",
        suffix=".tmp",
        dir=str(backup.parent),
    )
    os.close(fd)
    temp = Path(temp_name)
    try:
        with source.open("rb") as source_stream, temp.open("wb") as backup_stream:
            shutil.copyfileobj(source_stream, backup_stream)
            _flush_and_sync(backup_stream)
        move_no_replace(temp, backup)
        temp = None  # type: ignore[assignment]
    finally:
        if temp is not None and temp.exists():
            temp.unlink()


def remove_temp(path: Path) -> None:
    """Remove a temporary file created by the current transaction."""
    path = Path(path)
    if path.exists():
        path.unlink()
