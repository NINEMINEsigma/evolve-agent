"""Frontend artifact location and file metadata without runtime caches."""

import hashlib
from pathlib import Path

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
