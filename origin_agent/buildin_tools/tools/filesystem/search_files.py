"""Expose filename search while leaving orchestration in SearchEngine."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from abstract.tools.tool import BaseToolSet, TypedTool, TypedToolExecution, ToolHandlerResult
from util.tool_results import output_from_data

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext


async def _handle_search_files(args: dict[str, Any], context: ToolContext | None = None) -> dict:
    from system.search_engine import search_files
    return await search_files(args, context)


_SEARCHFILES_SCHEMA = {
    "description": """Recursively search for files matching a filename glob pattern in a directory. Uses bundled ripgrep on supported Windows x64 builds and falls back to Python when ripgrep is unavailable. By default, respects .gitignore/.ignore/.rgignore and skips hidden paths. Set full_scan=true to include ignored and hidden paths. The limit is a real result cap unless exhaustive=true.

## Prerequisites
- The search path must be an existing directory.
- The path must use a namespace prefix.

## Effect
Returns logical paths of matching files (e.g. ws:src/main.py). In the default non-exhaustive mode, stops soon after limit matches are found and returns truncated=true when more results exist. In exhaustive mode, scans the full tree; if total results exceed limit, writes the full list to ws:logs/search_files_<timestamp>.log and returns log_path.

## Returns
```json
{"matches": ["ws:src/a.py"], "count": 1, "truncated": false, "engine": "ripgrep", "limit": 100, "full_scan": false, "exhaustive": false}
```
Fallback results include warning and engine="python".

## When to Use
- Find files by name pattern.
- Discover what files exist in a directory tree.

## Side Effects / Notes
- No side effects unless exhaustive=true and results exceed limit, in which case a log file is written under ws:logs/.
- Uses glob patterns (e.g. *.py), NOT regex.
- For searching file contents, use Grep.""",
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Directory logical path to search in (e.g. 'ws:', 'fork:src'). Must use a namespace prefix.",
            },
            "pattern": {
                "type": "string", "description": "Filename glob pattern (e.g. '*.py', '**/test_*.py'). NOT regex.",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum number of results to return (default 100). In non-exhaustive mode, search stops after enough matches are found.",
                "default": 100,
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
        },
        "required": ["path", "pattern"],
    },
}


class SearchFilesTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None), name="SearchFiles", toolset="filesystem", schema=_SEARCHFILES_SCHEMA,
            is_async=True,
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(await _handle_search_files(execution.arguments, execution.context)))


TOOLSET = BaseToolSet(name="filesystem", tools=(SearchFilesTool(),))
