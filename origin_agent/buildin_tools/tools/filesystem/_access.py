"""Share Sandbox and business access helpers without import-time lookups."""

from __future__ import annotations

from typing import TYPE_CHECKING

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
