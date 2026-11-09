"""Resolve runtime paths through the registered physical filesystem."""

from pathlib import Path

from interface.filesystem import IFileSystem
from util import pathutils


def find_repo_root() -> Path:
    """Find the host repository using the original utility module as the base."""
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    path = filesystem.resolve(Path(pathutils.__file__))
    for _ in range(6):
        path = path.parent
        if filesystem.exists(path / "run.py"):
            return path
    raise RuntimeError("Failed to find repo root")


def get_agent_dir() -> Path:
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    return filesystem.resolve(Path(pathutils.__file__)).parent.parent


def get_templates_dir() -> Path:
    return get_agent_dir() / "templates"


def get_template_path(*segments: str) -> Path:
    return get_templates_dir().joinpath(*segments)
