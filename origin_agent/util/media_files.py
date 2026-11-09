"""Infer media MIME types without reading target media files."""

from __future__ import annotations

import mimetypes
from typing import TYPE_CHECKING

from entity.constant import (
    READ_AUDIO_MAX_BYTES,
    READ_AUDIO_MIME_TYPES,
    READ_IMAGE_MAX_BYTES,
    READ_IMAGE_MIME_TYPES,
    READ_VIDEO_MAX_BYTES,
    READ_VIDEO_MIME_TYPES,
)

if TYPE_CHECKING:
    from entity.puretype.modality import ModalityType


def guess_media_mime(path: str) -> str:
    """Preserve standard MIME inference and its existing initialization behavior."""
    mime, _ = mimetypes.guess_type(path)
    return mime or "application/octet-stream"


def classify_media_mime(mime_type: str) -> tuple[ModalityType, int] | None:
    """Return the supported modality and its per-file byte limit."""
    if mime_type in READ_IMAGE_MIME_TYPES:
        return "image", READ_IMAGE_MAX_BYTES
    if mime_type in READ_AUDIO_MIME_TYPES:
        return "audio", READ_AUDIO_MAX_BYTES
    if mime_type in READ_VIDEO_MIME_TYPES:
        return "video", READ_VIDEO_MAX_BYTES
    return None
