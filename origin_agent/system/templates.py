"""Read runtime templates through the registered physical filesystem."""

import logging

from interface.filesystem import IFileSystem
from system.paths import get_templates_dir

logger = logging.getLogger(__name__)


def read_template(name: str) -> str:
    """Return stripped template text, or an empty string for unavailable files."""
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    path = get_templates_dir() / name
    if not filesystem.is_file(path):
        return ""
    try:
        return filesystem.read_text(path, encoding="utf-8").strip()
    except OSError as exc:
        logger.warning("Failed to read template %s: %s", path, exc)
        return ""
