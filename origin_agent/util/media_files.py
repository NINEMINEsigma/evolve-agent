"""Infer file MIME types without reading target files."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import TYPE_CHECKING

from entity.constant import (
    HTTP_DEFAULT_MIME_TYPE,
    HTTP_MIME_TYPES,
    HTTP_TEXT_MIME_TYPES,
    READ_AUDIO_MAX_BYTES,
    READ_AUDIO_MIME_TYPES,
    READ_IMAGE_MAX_BYTES,
    READ_IMAGE_MIME_TYPES,
    READ_VIDEO_MAX_BYTES,
    READ_VIDEO_MIME_TYPES,
)

if TYPE_CHECKING:
    from entity.puretype.modality import ModalityType


def guess_file_media_type(path: str | Path, *, charset: bool = False) -> str:
    """Use the project MIME table before standard-library inference."""
    media_type = HTTP_MIME_TYPES.get(Path(path).suffix.lower())
    if media_type is None:
        media_type, _ = mimetypes.guess_type(str(path))
    if media_type is None:
        return HTTP_DEFAULT_MIME_TYPE
    if not charset or "charset=" in media_type.lower():
        return media_type
    mime = media_type.lower()
    is_text = mime.startswith("text/") or mime.endswith(("+json", "+xml"))
    if is_text or mime in HTTP_TEXT_MIME_TYPES:
        return f"{media_type}; charset=utf-8"
    return media_type


def classify_media_mime(mime_type: str) -> tuple[ModalityType, int] | None:
    """Return the supported modality and its per-file byte limit."""
    if mime_type in READ_IMAGE_MIME_TYPES:
        return "image", READ_IMAGE_MAX_BYTES
    if mime_type in READ_AUDIO_MIME_TYPES:
        return "audio", READ_AUDIO_MAX_BYTES
    if mime_type in READ_VIDEO_MIME_TYPES:
        return "video", READ_VIDEO_MAX_BYTES
    return None
