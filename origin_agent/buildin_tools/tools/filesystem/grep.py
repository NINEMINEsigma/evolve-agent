"""Expose content search with Sandbox access tracking."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from abstract.tools.tool import BaseToolSet, TypedTool, TypedToolExecution, ToolHandlerResult, tool_error
from entity.error import SandboxError
from util.tool_results import output_from_data

from ._access import _s, _track_agentspace_access

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext


async def _handle_grep(args: dict[str, Any], context: ToolContext | None = None) -> dict:
    path: str = str(args.get("path", "")).strip()
    if path:
        try:
            resolved = _s().bind_read(path)
            if resolved.is_file():
                _track_agentspace_access(context, [(path, False)])
        except SandboxError as exc:
            return tool_error(str(exc), path=path)
        except Exception as exc:
            return tool_error(f"Agentspace access lock failed: {exc}", path=path)
    from system.search_engine import grep
    return await grep(args, context)


_GREP_SCHEMA = {
    "description": f"""Recursively search text file contents in a directory or a single file. Uses bundled ripgrep on supported Windows x64 builds and falls back to Python when ripgrep is unavailable or a single query is incompatible. By default, respects .gitignore/.ignore/.rgignore, skips hidden paths, skips binary files, and skips files larger than max_file_size. The limit is a real result cap unless exhaustive=true.

## Prerequisites
- The search path must be an existing directory or file.
- The path must use a namespace prefix.
- In regex mode, pattern must be a valid regex for the active engine or the tool will fall back to Python / return a Python regex error.

## Effect
Returns matches with file path, line number, matched line text, and surrounding context lines. In the default non-exhaustive mode, stops soon after limit matches are found and returns truncated=true when more results exist. In exhaustive mode, scans the full tree; if total results exceed limit, writes the full list to ws:logs/grep_<timestamp>.log and returns log_path.

## Returns
```json
{{"matches": [{{"file": "ws:src/main.py", "line": 42, "match": "def foo():", "context_before": [], "context_after": []}}], "count": 1, "truncated": false, "engine": "ripgrep", "limit": 100, "full_scan": false, "exhaustive": false, "literal": false}}
```
Fallback results include warning and engine="python".

## When to Use
- Search for specific functions, variables, error messages, etc. in a codebase.
- Use with Read by line number from grep results.

## Side Effects / Notes
- No side effects unless exhaustive=true and results exceed limit, in which case a log file is written under ws:logs/.
- Pattern is a regex by default; set literal=true for fixed-string search.
- full_scan=true includes hidden and ignored paths.
- For searching by filename, use SearchFiles.""",
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Directory or file logical path to search in (e.g. 'ws:', 'fork:src', 'ws:eve-site.html'). Must use a namespace prefix.",
            },
            "pattern": {
                "type": "string",
                "description": "Regex pattern to search for in file contents, or a fixed string when literal=true.",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum number of results to return (default 100). In non-exhaustive mode, search stops after enough matches are found.",
                "default": 100,
            },
            "max_file_size": {
                "type": "integer", "description": "Skip files larger than this many bytes (default 524288000 = 500MB).",
                "default": 524288000,
            },
            "context_lines": {
                "type": "integer", "description": "Number of context lines to include before and after each match (default 2).",
                "default": 2,
            },
            "full_scan": {
                "type": "boolean",
                "description": "If true, include hidden paths and paths ignored by .gitignore/.ignore/.rgignore.",
                "default": False,
            },
            "exhaustive": {
                "type": "boolean",
                "description": "If true, scan the full tree and count all matches; when results exceed limit, the full list is written to ws:logs/.",
                "default": False,
            },
            "literal": {
                "type": "boolean", "description": "If true, search pattern as a fixed string instead of a regex.",
                "default": False,
            },
        },
        "required": ["path", "pattern"],
    },
}


class GrepTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None), name="Grep", toolset="filesystem", schema=_GREP_SCHEMA, is_async=True,
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(await _handle_grep(execution.arguments, execution.context)))


TOOLSET = BaseToolSet(name="filesystem", tools=(GrepTool(),))
