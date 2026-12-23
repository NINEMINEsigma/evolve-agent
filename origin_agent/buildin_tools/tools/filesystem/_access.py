"""Share Sandbox and business access helpers without import-time lookups."""

from __future__ import annotations

from typing import TYPE_CHECKING

from entity.constant import DREAM_MEMORY_LOGICAL_PREFIX
from entity.puretype import SessionFileChangeOperation
from interface.modality_capability_system import IModalityCapabilitySystem
from interface.sandbox import ISandbox

from .._file_changes import FileChangeRecorder

if TYPE_CHECKING:
    from entity.puretype.session_file_changes import FileChangeToolName
    from entry.base_agent_loop import ToolContext


def _s() -> ISandbox:
    from system.application import Application
    return Application.current().get_system(ISandbox)


def _mcs() -> IModalityCapabilitySystem:
    from system.application import Application
    return Application.current().get_system(IModalityCapabilitySystem)


def is_dream_memory_markdown_path(path: str) -> bool:
    """Return whether a logical path is an ordinary Dream Memory Markdown file."""
    value = path.strip()
    if not value.startswith(DREAM_MEMORY_LOGICAL_PREFIX) or not value.casefold().endswith(".md"):
        return False
    relative = value[len(DREAM_MEMORY_LOGICAL_PREFIX):]
    parts = relative.split("/")
    return bool(relative) and all(part not in {"", ".", ".."} for part in parts)


def _is_existing_directory(path: str) -> bool:
    return _s().exists(path) and _s().is_dir(path)


def validate_dream_memory_review_call(tool_name: str, arguments: dict) -> None:
    """Restrict review-time filesystem calls to Dream Memory Markdown files."""
    if tool_name == "Delete":
        paths = arguments.get("paths")
        if not isinstance(paths, list) or not paths or any(
            not isinstance(path, str) or not is_dream_memory_markdown_path(path) or _is_existing_directory(path)
            for path in paths
        ):
            raise ValueError("Memory review Delete only accepts Dream Memory .md files")
        return
    path = arguments.get("path")
    if not isinstance(path, str) or not is_dream_memory_markdown_path(path) or _is_existing_directory(path):
        raise ValueError("Memory review filesystem tools only accept Dream Memory .md files")
    if tool_name == "Write" and ("content" not in arguments or not isinstance(arguments["content"], str)):
        raise ValueError("Memory review Write must create or replace an .md file with string content")


def _track_agentspace_access(
    context: ToolContext | None, paths: list[tuple[str, bool]],
) -> None:
    if context is None:
        return
    with context.agentspace_access(paths):
        pass


def _record_created_directories(
    recorder: FileChangeRecorder, tool_name: FileChangeToolName, paths: list[str],
) -> None:
    for path in paths:
        recorder.record(SessionFileChangeOperation(
            tool_name=tool_name, operation="create", path=path, kind="directory",
        ))
