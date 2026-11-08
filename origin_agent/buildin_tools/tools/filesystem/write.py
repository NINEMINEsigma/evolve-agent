"""Write logical files or create directories through Sandbox."""

from __future__ import annotations

import logging

from abstract.tools.tool import (
    BaseToolSet, ToolExecution, TypedTool, TypedToolExecution, ToolHandlerResult, tool_error, tool_result,
)
from entity.constant import WRITE_FILE_MAX_CHARS, WRITE_FILE_TRUNCATION_TAIL
from entity.error import SandboxError
from entity.puretype import SessionFileChangeOperation, ToolDangerLevel
from util.tool_results import output_from_data

from .._file_changes import FileChangeRecorder
from ._access import _s, _track_agentspace_access, _record_created_directories
from ._lsp import _try_attach_lsp_diagnostics

logger = logging.getLogger(__name__)


def _handle_write(execution: ToolExecution) -> dict:
    args = execution.arguments
    context = execution.context
    recorder = FileChangeRecorder(execution)
    path: str = str(args.get("path", "")).strip()
    has_content = "content" in args and args["content"] is not None
    content: str = str(args["content"]) if has_content else ""
    mode: str = str(args.get("mode", "overwrite")).strip()
    if not path:
        return tool_error("path is required", path=path)
    try:
        _track_agentspace_access(context, [(path, False)])
    except Exception as exc:
        return tool_error(f"Agentspace access lock failed: {exc}", path=path)
    if not has_content:
        try:
            already_exists = _s().is_dir(path)
            if not already_exists:
                if _s().exists(path):
                    return tool_error(f"Path already exists as a file: {path}", path=path)
                _s().create_folder(path, parents=True)
        except SandboxError as exc:
            return tool_error(str(exc), path=path)
        recorder.record(SessionFileChangeOperation(
            tool_name="Write", operation="create", path=path, kind="directory",
        ))
        return tool_result(success=True, path=path, type="directory", already_exists=already_exists)
    if mode not in ("overwrite", "append"):
        return tool_error(f"Invalid mode '{mode}'. Valid values: overwrite, append.", path=path)
    truncated = False
    tail = ""
    created_parent_directories: list[str] = []
    if len(content) > WRITE_FILE_MAX_CHARS:
        tail = content[WRITE_FILE_MAX_CHARS:WRITE_FILE_MAX_CHARS + WRITE_FILE_TRUNCATION_TAIL]
        content = content[:WRITE_FILE_MAX_CHARS]
        truncated = True
        logger.warning(
            "Write | content truncated from %d to %d chars | path=%s | tail=%s",
            len(args.get("content", "")), WRITE_FILE_MAX_CHARS, path, repr(tail),
        )
    try:
        existed = _s().exists(path)
        if mode == "append":
            if not existed:
                return tool_error("File not found — use Write with mode='overwrite' to create it first", path=path)
            _s().append(path, content)
        else:
            created_parent_directories = _s().ensure_parent_directories(path)
            _s().write(path, content)
    except SandboxError as exc:
        return tool_error(str(exc), path=path)
    _record_created_directories(recorder, "Write", created_parent_directories)
    recorder.record(SessionFileChangeOperation(
        tool_name="Write", operation="modify" if existed else "create", path=path, kind="file",
    ))
    _lsp_diags = _try_attach_lsp_diagnostics(path, content)
    if truncated:
        result = tool_result(
            success=True, path=path, bytes=len(content.encode("utf-8")),
            truncated=True, tail=tail, type="file",
        )
    else:
        result = tool_result(success=True, path=path, bytes=len(content.encode("utf-8")), type="file")
    if _lsp_diags is not None:
        result["diagnostics"] = _lsp_diags
    return result


_WRITE_SCHEMA = {
    "description": f"""Write content to a file (overwrite or append), or create a directory when content is omitted. Path must use a namespace prefix.

## Prerequisites
- mode="overwrite" (default): The file does not exist yet (new file creation), or the file content is confirmed to be completely invalid and needs overwriting.
- mode="append": The file must already exist.
- For small edits, use PatchEdit instead.

## Effect
If `content` is omitted or null, `path` is treated as a directory path — creates it recursively (including all parent directories). If the directory already exists, returns `already_exists: true` (no error). In this mode, the `mode` parameter is ignored.
When `content` is provided, writes it to the target file. Max {WRITE_FILE_MAX_CHARS} characters per call.
mode="overwrite" (default): Overwrites the target file entirely, creating it if it doesn't exist.
mode="append": Appends to the end of the target file without affecting existing content; errors if the file doesn't exist.
Content exceeding the limit is automatically truncated to {WRITE_FILE_MAX_CHARS}; the result includes `truncated=true` to indicate incomplete content.
When truncated, a `tail` field is also returned containing the first {WRITE_FILE_TRUNCATION_TAIL} characters of the truncated portion — use it as the `old_string` for a follow-up PatchEdit call, and append the remaining content with Write(mode="append").
Do NOT use run_python as a substitute for this tool.
Use the `skills:` prefix to write files inside a skill package (e.g. skills:my-skill/scripts/hello.py) — replaces the old write_skill_file tool.

## Returns
File write (without truncation):
```json
{{"success": true, "path": "ws:example.txt", "bytes": 42, "type": "file"}}
```
File write (truncated, additionally includes `truncated=true` and `tail`):
```json
{{"success": true, "path": "ws:example.txt", "bytes": {WRITE_FILE_MAX_CHARS}, "truncated": true, "tail": "...", "type": "file"}}
```
`tail` contains the first {WRITE_FILE_TRUNCATION_TAIL} characters of the truncated portion to use as old_string for PatchEdit.
Directory creation (content omitted):
```json
{{"success": true, "path": "ws:src/subdir", "type": "directory", "already_exists": false}}
```

## When to Use
- Create directories (omit `content`; path is treated as a directory path).
- Create new files.
- Completely overwrite small files (within {WRITE_FILE_MAX_CHARS} characters).
- Append new content to the end of an existing file (mode="append").
- Write skill ancillary files (skills: prefix, replaces the old write_skill_file).

## Side Effects / Notes
- Writes to the file system; mode="overwrite" overwrites existing files.
- Content exceeding {WRITE_FILE_MAX_CHARS} is auto-truncated; continue with PatchEdit using `tail` as old_string, or use Write(mode="append") to add the remaining content.
- Use namespace prefixes: 'ws:' for workspace data, 'fork:' for evolution code, 'skills:' for skill files.""",
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string", "description": "Logical path. Must use ws:, fork:, or skills: prefix.",
            },
            "content": {
                "type": "string",
                "description": f"Content to write to the file. Max {WRITE_FILE_MAX_CHARS} characters. Omit or set to null to create a directory at `path` instead of writing a file.",
            },
            "mode": {
                "type": "string", "enum": ["overwrite", "append"],
                "description": "Write mode: 'overwrite' (default, overwrite or create) or 'append' (append to end, file must exist).",
                "default": "overwrite",
            },
        },
        "required": ["path"],
    },
}


class WriteTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None), name="Write", toolset="filesystem", schema=_WRITE_SCHEMA,
            danger_level=ToolDangerLevel.write,
        )

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(_handle_write(execution)))


TOOLSET = BaseToolSet(name="filesystem", tools=(WriteTool(),))
