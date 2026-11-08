"""Move logical files only after checking write access to the source."""

from __future__ import annotations

from abstract.tools.tool import (
    BaseToolSet, ToolExecution, TypedTool, TypedToolExecution, ToolHandlerResult, tool_error, tool_result,
)
from entity.puretype import SessionFileChangeOperation, ToolDangerLevel
from util.tool_results import output_from_data

from .._file_changes import FileChangeRecorder
from ._access import _s, _track_agentspace_access, _record_created_directories


def _handle_move(execution: ToolExecution) -> dict:
    args = execution.arguments
    context = execution.context
    recorder = FileChangeRecorder(execution)
    source: str = str(args.get("source", "")).strip()
    destination: str = str(args.get("destination", "")).strip()
    if not source:
        return tool_error("source is required")
    if not destination:
        return tool_error("destination is required")
    created_parent_directories: list[str] = []
    try:
        # 保留源写权限拒绝先于目标父目录创建的顺序。
        _s().resolve_write(source)
        resolved = _s().bind_read(source)
        if not resolved.exists():
            return tool_error("Source not found", source=source)
        is_directory = resolved.is_dir()
        _track_agentspace_access(context, [(source, is_directory), (destination, is_directory)])
        created_parent_directories = _s().ensure_parent_directories(destination)
        actual = _s().move(source, destination)
    except Exception as exc:
        return tool_error(str(exc), source=source, destination=destination)
    _record_created_directories(recorder, "Move", created_parent_directories)
    recorder.record(SessionFileChangeOperation(
        tool_name="Move", operation="move", path=actual.logical,
        kind="directory" if is_directory else "file", source_path=source, destination_path=actual.logical,
    ))
    return tool_result(success=True, source=source, destination=destination)


_MOVE_SCHEMA = {
    "description": """Move or rename a file/directory. The destination can include a new name, effectively renaming. Both source and destination must use a namespace available in the current mode and must be writable. Supports cross-namespace moving (implemented as copy + delete, not atomic).

## Prerequisites
- The source file or directory must exist.
- Both source and destination namespaces must be writable.

## Effect
Moves a file or directory to the destination path. If the destination includes a different filename, the move also acts as a rename. If the destination already exists and is a file, it will be overwritten.

## Returns
```json
{"success": true, "source": "ws:src/old.py", "destination": "ws:src/new.py"}
```

## When to Use
- Move files/directories to a different path.
- Move and rename a file in one operation.
- Reorganize directory structure.

## Side Effects / Notes
- Writes to the file system. Overwrites destination if it already exists.
- The source path no longer exists after the move.
- Read-only sources such as custom_mods: cannot be moved out or renamed.
- Cross-namespace moves use shutil.move (copy + delete internally), not atomic.""",
    "parameters": {
        "type": "object",
        "properties": {
            "source": {"type": "string", "description": "Source file/directory logical path."},
            "destination": {"type": "string", "description": "Destination path (can include a new filename)."},
        },
        "required": ["source", "destination"],
    },
}


class MoveTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None), name="Move", toolset="filesystem", schema=_MOVE_SCHEMA,
            danger_level=ToolDangerLevel.write,
        )

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(_handle_move(execution)))


TOOLSET = BaseToolSet(name="filesystem", tools=(MoveTool(),))
