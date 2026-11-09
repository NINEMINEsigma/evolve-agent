"""Implement platform atomic replacement and operations that forbid overwrite."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import shutil
import sys
import time
from typing import BinaryIO

from entity.constant.filesystem import (
    FILESYSTEM_ATOMIC_REPLACE_ATTEMPTS,
    FILESYSTEM_ATOMIC_REPLACE_INITIAL_DELAY_SECONDS,
    FILESYSTEM_ATOMIC_TMP_SUFFIX,
)
from interface.filesystem import PhysicalPath

logger = logging.getLogger(__name__)

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.MoveFileExW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
    _kernel32.MoveFileExW.restype = wintypes.BOOL
    _kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    _kernel32.CreateFileW.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    _MOVEFILE_REPLACE_EXISTING = 0x00000001
    _MOVEFILE_WRITE_THROUGH = 0x00000008

    def _win_move_file_replace(source: str, target: str) -> None:
        if not _kernel32.MoveFileExW(
            source, target, _MOVEFILE_REPLACE_EXISTING | _MOVEFILE_WRITE_THROUGH,
        ):
            error_code = ctypes.get_last_error()
            raise ctypes.WinError(error_code)


def read_bytes_shared_delete(path: PhysicalPath) -> bytes:
    """Read without preventing Windows rename, replacement or deletion."""
    target = Path(path)
    if sys.platform != "win32":
        return target.read_bytes()

    import ctypes
    import msvcrt

    # Win32 ABI参数仅在此函数使用，保持原有共享模式。
    generic_read = 0x80000000
    share_mode = 0x00000001 | 0x00000002 | 0x00000004
    open_existing = 3
    file_attribute_normal = 0x00000080
    invalid_handle_value = ctypes.c_void_p(-1).value
    handle = _kernel32.CreateFileW(
        str(target.resolve()), generic_read, share_mode, None,
        open_existing, file_attribute_normal, None,
    )
    if handle == invalid_handle_value:
        error_code = ctypes.get_last_error()
        raise ctypes.WinError(error_code)

    fd: int | None = None
    stream: BinaryIO | None = None
    errors: list[BaseException] = []
    data = b""
    try:
        # fd接管原HANDLE；流只借用fd，每个资源最多关闭一次。
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        stream = os.fdopen(fd, "rb", closefd=False)
        data = stream.read()
    except BaseException as exc:
        errors.append(exc)
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as exc:
                errors.append(exc)
                logger.error(
                    "Shared file read cleanup failed | stage=stream.close path=%s",
                    target, exc_info=True,
                )
        if fd is not None:
            try:
                os.close(fd)
            except BaseException as exc:
                errors.append(exc)
                logger.error(
                    "Shared file read cleanup failed | stage=os.close path=%s",
                    target, exc_info=True,
                )
        else:
            try:
                if not _kernel32.CloseHandle(handle):
                    error_code = ctypes.get_last_error()
                    raise ctypes.WinError(error_code)
            except BaseException as exc:
                errors.append(exc)
                logger.error(
                    "Shared file read cleanup failed | stage=CloseHandle path=%s",
                    target, exc_info=True,
                )
    if len(errors) == 1:
        raise errors[0]
    if errors:
        raise BaseExceptionGroup("Shared file read and resource cleanup failed", errors)
    return data


def replace_atomic(source: PhysicalPath, target: PhysicalPath) -> None:
    """Replace a target, preserving the existing Windows retry policy."""
    source_path = Path(source)
    target_path = Path(target)
    if sys.platform != "win32":
        os.replace(source_path, target_path)
        return

    source_text = str(source_path.resolve())
    target_text = str(target_path.resolve())
    last_error: OSError | None = None
    for attempt in range(FILESYSTEM_ATOMIC_REPLACE_ATTEMPTS):
        try:
            _win_move_file_replace(source_text, target_text)
            return
        except OSError as exc:
            last_error = exc
            if attempt == FILESYSTEM_ATOMIC_REPLACE_ATTEMPTS - 1:
                break
            delay = FILESYSTEM_ATOMIC_REPLACE_INITIAL_DELAY_SECONDS * (2 ** attempt)
            logger.warning(
                "Atomic replace failed for %s -> %s on attempt %d: %s. "
                "Retrying in %.0f ms.",
                source_text, target_text, attempt + 1, exc, delay * 1000,
            )
            time.sleep(delay)
    raise last_error  # type: ignore[misc]


def write_text_atomic(
    path: PhysicalPath, content: str, *, tmp_suffix: str = FILESYSTEM_ATOMIC_TMP_SUFFIX,
    encoding: str = "utf-8",
) -> None:
    """Write a fixed sibling temporary file, then replace its target."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f"{target.name}{tmp_suffix}")
    temporary.write_text(content, encoding=encoding)
    replace_atomic(temporary, target)


def create_text_exclusive(
    path: PhysicalPath, content: str, *, encoding: str = "utf-8",
) -> None:
    """Create once, flush and synchronize without overwriting a target."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding=encoding) as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())


def _file_identity(path: Path) -> tuple[int, int, int, int]:
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def move_file_no_replace(source: PhysicalPath, target: PhysicalPath) -> None:
    """Reserve a new target before replacing only that owned reservation."""
    source_path = Path(source)
    target_path = Path(target)
    if not source_path.is_file():
        raise FileNotFoundError(f"Source file not found: {source_path}")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with target_path.open("xb") as reservation:
        reservation.flush()
        os.fsync(reservation.fileno())
    identity = _file_identity(target_path)
    try:
        if _file_identity(target_path) != identity or target_path.stat().st_size != 0:
            raise FileExistsError(f"Destination reservation changed: {target_path}")
        replace_atomic(source_path, target_path)
    except BaseException:
        try:
            if target_path.exists() and _file_identity(target_path) == identity:
                target_path.unlink()
        except OSError:
            logger.warning(
                "Failed to clean destination reservation: %s", target_path, exc_info=True,
            )
        raise


def copy_tree_no_replace(source: PhysicalPath, target: PhysicalPath) -> None:
    """Copy a new directory, rolling back the owned destination on failure."""
    source_path = Path(source)
    target_path = Path(target)
    if not source_path.is_dir():
        raise FileNotFoundError(f"Source directory not found: {source_path}")
    if target_path.exists():
        raise FileExistsError(f"Destination already exists: {target_path}")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copytree(source_path, target_path, symlinks=True)
    except BaseException:
        shutil.rmtree(target_path, ignore_errors=True)
        raise


def move_tree_no_replace(source: PhysicalPath, target: PhysicalPath) -> None:
    """Copy without overwrite before deleting the original directory."""
    source_path = Path(source)
    target_path = Path(target)
    copy_tree_no_replace(source_path, target_path)
    try:
        shutil.rmtree(source_path)
    except BaseException:
        logger.error(
            "Directory copied but source cleanup failed: %s -> %s",
            source_path, target_path, exc_info=True,
        )
        raise
