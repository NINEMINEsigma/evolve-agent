"""Copy logical files and directories with Sandbox permissions."""

from __future__ import annotations

from abstract.tools.tool import (
    BaseToolSet, ToolExecution, TypedTool, TypedToolExecution, ToolHandlerResult, tool_error, tool_result,
)
from entity.puretype import SessionFileChangeOperation, ToolDangerLevel
from util.tool_results import output_from_data

from .._file_changes import FileChangeRecorder
from ._access import _s, _track_agentspace_access, _record_created_directories


def _handle_copy(execution: ToolExecution) -> dict:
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
        resolved = _s().bind_read(source)
        if not resolved.exists():
            return tool_error("Source not found", source=source)
        is_directory = resolved.is_dir()
        _track_agentspace_access(context, [(source, is_directory), (destination, is_directory)])
        if resolved.is_file():
            created_parent_directories = _s().ensure_parent_directories(destination)
            actual = _s().copy(source, destination)
        elif resolved.is_dir():
            created_parent_directories = _s().ensure_parent_directories(destination)
            actual = _s().copy_folder(source, destination)
        else:
            return tool_error("Source must be a file or directory", source=source)
    except Exception as exc:
        return tool_error(str(exc), source=source, destination=destination)
    _record_created_directories(recorder, "Copy", created_parent_directories)
    recorder.record(SessionFileChangeOperation(
        tool_name="Copy", operation="copy", path=actual.logical,
        kind="directory" if is_directory else "file", source_path=source, destination_path=actual.logical,
    ))
    return tool_result(success=True, source=source, destination=destination)


_COPY_SCHEMA = {
    "description": """Copy a file or directory. Both source and destination must use a namespace available in the current mode. Supports cross-namespace copying (e.g. from custom_mods: to ws:). The branch is auto-detected from the source type:
- **File branch**: copies a single file; the destination is overwritten if it already exists.
- **Directory branch**: recursively copies the whole directory tree; the destination must **not** already exist (shutil.copytree limitation) — delete it first with Delete if needed.

## Prerequisites
- The source file or directory must exist and its namespace must be readable.
- The destination must not be the same path as the source.
- The destination namespace must be writable.

## Effect
Copies the source file/directory to the destination path. File branch overwrites an existing destination; directory branch requires the destination to not exist. Returns both source and destination paths for confirmation.

## Returns
```json
{"success": true, "source": "fork:src/a.py", "destination": "ws:a.py"}
```

## When to Use
- Copy files/directories between different namespaces (e.g. from fork: to ws:).
- Back up files/directories to a different path within the same namespace.

## Side Effects / Notes
- Writes to the file system. File branch overwrites the destination if it already exists.
- Directory branch requires the destination to **not** exist (unlike the file branch, copytree does not overwrite).
- Cross-namespace copy requires a readable source and a writable destination namespace; read-only sources such as custom_mods: may be copied without modifying them.""",
    "parameters": {
        "type": "object",
        "properties": {
            "source": {
                "type": "string", "description": "Source file/directory logical path (namespace prefix + path).",
            },
            "destination": {
                "type": "string",
                "description": "Destination file/directory logical path (namespace prefix + path). Must not exist for the directory branch.",
            },
        },
        "required": ["source", "destination"],
    },
}


class CopyTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None), name="Copy", toolset="filesystem", schema=_COPY_SCHEMA,
            danger_level=ToolDangerLevel.write,
        )

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(_handle_copy(execution)))


TOOLSET = BaseToolSet(name="filesystem", tools=(CopyTool(),))
