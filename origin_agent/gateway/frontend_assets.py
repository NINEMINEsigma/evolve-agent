"""Frontend artifact location and file metadata without runtime caches."""

import hashlib
import mimetypes
from pathlib import Path

from entity.constant import HTTP_TEXT_MIME_EXTENSIONS, HTTP_TEXT_MIME_PREFIXES
from interface.filesystem import IFileSystem


def frontend_dist() -> Path:
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    return filesystem.resolve(Path(__file__)).parent.parent / "frontend" / "dist"


def compute_build_hash() -> str:
    from system.application import Application

    index = frontend_dist() / "index.html"
    filesystem = Application.current().get_system(IFileSystem)
    if not filesystem.exists(index):
        return ""
    return hashlib.md5(filesystem.read_bytes(index)).hexdigest()[:12]


def guess_media_type_with_charset(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    if mime is None:
        mime = "application/octet-stream"
    if mime.startswith(HTTP_TEXT_MIME_PREFIXES) or path.suffix.lower() in HTTP_TEXT_MIME_EXTENSIONS:
        if "charset" not in mime:
            mime = f"{mime}; charset=utf-8"
    return mime
