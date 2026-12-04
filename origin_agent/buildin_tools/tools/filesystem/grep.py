"""Expose content search with Sandbox access tracking."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING

from abstract.tools.tool import BaseToolSet, TypedTool, TypedToolExecution, ToolHandlerResult, tool_error
from entity.constant import GREP_DEFAULT_MAX_LINE_CHARS, GREP_MAX_LINE_CHARS, TEXT_PREVIEW_LINE_TRUNCATION_MARKER
from entity.error import SandboxError
from util.tool_results import output_from_data

from ._access import _s, _track_agentspace_access

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext


async def _handle_grep(args: dict[str, Any], context: ToolContext | None = None) -> dict:
    path: str = str(args.get("path", "")).strip()
    max_line_chars = args.get("max_line_chars", GREP_DEFAULT_MAX_LINE_CHARS)
    if type(max_line_chars) is not int or not 1 <= max_line_chars <= GREP_MAX_LINE_CHARS:
        return tool_error(f"max_line_chars must be an integer between 1 and {GREP_MAX_LINE_CHARS}", path=path)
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
    return await grep(args, context, max_line_chars=max_line_chars)


_GREP_SCHEMA = {
    "description": f"""Recursively search text file contents in a directory or a single file. Uses bundled ripgrep on supported Windows x64 builds and falls back to Python when ripgrep is unavailable or a single query is incompatible. By default, respects .gitignore/.ignore/.rgignore, skips hidden paths, skips binary files, and skips files larger than max_file_size. The limit is a real result cap unless exhaustive=true.

## Prerequisites
- The search path must be an existing directory or file.
- The path must use a namespace prefix.
- In regex mode, pattern must be a valid regex for the active engine or the tool will fall back to Python / return a Python regex error.

## Effect
Returns matches with file path, 1-based line number, matched line text, and surrounding context lines. Searches the complete original line. The match text and each context line are independent previews: if a line body exceeds max_line_chars Unicode code points, the preview keeps the first max_line_chars code points and adds `{TEXT_PREVIEW_LINE_TRUNCATION_MARKER}`. LF and CRLF line endings are removed; the marker does not count toward the limit. A hit beyond the preview still counts as a match. Each match has text_truncated=true if its own text or any attached context line was shortened. In the default non-exhaustive mode, stops soon after limit matches are found; top-level truncated only indicates omitted matches, not shortened text. In exhaustive mode, scans the full tree; if total results exceed limit, writes all matches with the same line previews to ws:logs/grep_<timestamp>.log and returns log_path. The log is not a copy of full source lines. The per-line limit is not a total output limit.

## Returns
```json
{{"matches": [{{"file": "ws:src/main.py", "line": 42, "match": "def foo():", "context_before": [], "context_after": [], "text_truncated": false}}], "count": 1, "truncated": false, "engine": "ripgrep", "limit": 100, "max_line_chars": {GREP_DEFAULT_MAX_LINE_CHARS}, "full_scan": false, "exhaustive": false, "literal": false}}
```
Fallback results include warning and engine="python".

## When to Use
- Search for specific functions, variables, error messages, etc. in a codebase.
- To inspect more of a shortened line, use Read with offset equal to the Grep line number minus one, limit=1, and a larger max_line_chars.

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
            "max_line_chars": {
                "type": "integer",
                "description": (
                    f"Maximum Unicode code points per source line body (default {GREP_DEFAULT_MAX_LINE_CHARS}). "
                    "Applies to the match and each context line. The truncation marker does not count."
                ),
                "default": GREP_DEFAULT_MAX_LINE_CHARS,
                "minimum": 1,
                "maximum": GREP_MAX_LINE_CHARS,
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
                "description": "If true, scan the full tree and count all matches; when results exceed limit, ws:logs/ receives the full match list with line previews.",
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
