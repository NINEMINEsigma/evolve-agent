"""Implement streams, ordinary writes and text decoding for physical files."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import tempfile
from typing import BinaryIO, TextIO

from entity.constant.filesystem import FILESYSTEM_READ_DEFAULT_LINES
from interface.filesystem import BinaryMode, PhysicalPath, TextMode
from util.text_codec import decode_text, split_lf_lines

logger = logging.getLogger(__name__)


def open_binary(path: PhysicalPath, mode: BinaryMode = "rb") -> BinaryIO:
    return open(path, mode)


def open_text(
    path: PhysicalPath, mode: TextMode = "r", *, encoding: str = "utf-8",
    errors: str = "strict", newline: str | None = None, buffering: int = -1,
) -> TextIO:
    return open(path, mode, encoding=encoding, errors=errors, newline=newline, buffering=buffering)


def read_bytes(path: PhysicalPath) -> bytes:
    return Path(path).read_bytes()


def read_text(
    path: PhysicalPath, *, encoding: str = "utf-8", errors: str = "strict",
) -> str:
    return Path(path).read_text(encoding=encoding, errors=errors)


def read_decoded_text(path: PhysicalPath, *, strict_utf8: bool = False) -> str:
    content, encoding, fallback_used = decode_text(read_bytes(path), strict_utf8=strict_utf8)
    if fallback_used:
        logger.warning("Decoded non-UTF-8 text | path=%s | encoding=%s", path, encoding)
    return content


def read_lines(
    path: PhysicalPath, offset: int = 0, limit: int = FILESYSTEM_READ_DEFAULT_LINES, *,
    strict_utf8: bool = False,
) -> str:
    content = read_decoded_text(path, strict_utf8=strict_utf8)
    if limit <= 0:
        return content
    lines = split_lf_lines(content)
    if offset <= 0 and limit >= len(lines):
        return content
    start = sum(len(line) + 1 for line in lines[:offset])
    end = start + sum(len(line) + 1 for line in lines[offset:offset + limit])
    return content[start:end]


def count_lines(path: PhysicalPath) -> int:
    content = read_decoded_text(path)
    if content:
        return content.count("\n") + (1 if not content.endswith("\n") else 0)
    return 0


def write_bytes(path: PhysicalPath, content: bytes) -> int:
    return Path(path).write_bytes(content)


def write_text(
    path: PhysicalPath, content: str, *, encoding: str = "utf-8",
    errors: str = "strict", newline: str | None = None,
) -> int:
    with open_text(path, "w", encoding=encoding, errors=errors, newline=newline) as stream:
        return stream.write(content)


def append_text(
    path: PhysicalPath, content: str, *, encoding: str = "utf-8",
    errors: str = "strict", newline: str | None = None,
) -> int:
    with open_text(path, "a", encoding=encoding, errors=errors, newline=newline) as stream:
        return stream.write(content)


def mkstemp(
    *, directory: Path, prefix: str, suffix: str, text: bool = False,
) -> tuple[int, Path]:
    descriptor, name = tempfile.mkstemp(dir=directory, prefix=prefix, suffix=suffix, text=text)
    return descriptor, Path(name)


def close_fd(fd: int) -> None:
    os.close(fd)


def fdopen_binary(fd: int, mode: str, *, closefd: bool = True) -> BinaryIO:
    return os.fdopen(fd, mode, closefd=closefd)


def fdopen_text(
    fd: int, mode: str, *, encoding: str = "utf-8",
    newline: str | None = None, closefd: bool = True,
) -> TextIO:
    return os.fdopen(fd, mode, encoding=encoding, newline=newline, closefd=closefd)


def open_fd(path: PhysicalPath, flags: int, mode: int = 0o777) -> int:
    return os.open(path, flags, mode)


def fsync(fd: int) -> None:
    os.fsync(fd)
