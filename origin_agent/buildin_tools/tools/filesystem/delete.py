"""Delete logical files and directories through Sandbox."""

from __future__ import annotations

from abstract.tools.tool import (
    BaseToolSet, ToolExecution, TypedTool, TypedToolExecution, ToolHandlerResult, tool_error, tool_result,
)
from entity.puretype import SessionFileChangeOperation, ToolDangerLevel
from util.tool_results import output_from_data

from .._file_changes import FileChangeRecorder
from ._access import _s, _track_agentspace_access


def _handle_delete(execution: ToolExecution) -> dict:
    args = execution.arguments
    context = execution.context
    recorder = FileChangeRecorder(execution)
    paths_raw = args.get("paths", [])
    if not isinstance(paths_raw, list) or not paths_raw:
        return tool_error("paths is required as a non-empty array of strings")
    results: list[dict] = []
    succeeded = 0
    failed = 0
    for p in paths_raw:
        path = str(p).strip()
        if not path:
            results.append({"path": str(p), "success": False, "error": "path is empty"})
            failed += 1
            continue
        try:
            is_directory = _s().is_dir(path)
            _track_agentspace_access(context, [(path, is_directory)])
            if is_directory:
                _s().delete_folder(path)
            else:
                _s().delete(path)
        except Exception as exc:
            results.append({"path": path, "success": False, "error": str(exc)})
            failed += 1
            continue
        recorder.record(SessionFileChangeOperation(
            tool_name="Delete", operation="delete", path=path,
            kind="directory" if is_directory else "file",
        ))
        results.append({"path": path, "success": True, "deleted": True})
        succeeded += 1
    return tool_result(results=results, summary={"total": len(results), "succeeded": succeeded, "failed": failed})


_DELETE_SCHEMA = {
    "description": """Delete multiple files or directories. Only writable namespaces are allowed (ws:, fork:, fix:, skills:). The branch is auto-detected from the path type: files are deleted directly; directories are deleted recursively with all their contents. Best-effort: all paths are attempted, each result reports success or failure.

## Prerequisites
- The paths must exist.
- Paths must use a writable namespace prefix.

## Effect
Deletes each specified path. File branch deletes a single file; directory branch recursively deletes the directory and all its contents. Failures for individual paths do not affect others.

## Returns
```json
{"results": [{"path": "ws:a.txt", "success": true, "deleted": true}, {"path": "ws:b.txt", "success": false, "error": "File not found"}], "summary": {"total": 2, "succeeded": 1, "failed": 1}}
```

## When to Use
- Remove files or directories that are no longer needed.
- Clean up temporary files/directories in the workspace.

## Side Effects / Notes
- DANGEROUS: Deletion is irreversible (no trash/recycle bin in the sandbox); directory branch is recursive.
- Read-only namespaces return an access error.
- **Prefer ``Move`` over ``Delete``**: move the file/directory to a trash directory (e.g. ``ws:.trash/``)
  or a temporary directory (e.g. ``ws:tmp/``) first, so the content remains recoverable. Only use
  ``Delete`` for confirmed cleanup of trash/temp directories or when the content is certain to be unneeded.""",
    "parameters": {
        "type": "object",
        "properties": {
            "paths": {
                "type": "array", "items": {"type": "string"},
                "description": "Logical paths (files or directories to delete). "
                "Each must use a namespace prefix: fork:, ws:, fix:, or skills:.",
            },
        },
        "required": ["paths"],
    },
}


class DeleteTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None), name="Delete", toolset="filesystem", schema=_DELETE_SCHEMA,
            danger_level=ToolDangerLevel.write,
        )

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(_handle_delete(execution)))


TOOLSET = BaseToolSet(name="filesystem", tools=(DeleteTool(),))
