"""Edit logical UTF-8 files with the existing exact, regex and range matching."""

from __future__ import annotations

import re

from abstract.tools.tool import (
    BaseToolSet, ToolExecution, TypedTool, TypedToolExecution, ToolHandlerResult, tool_error, tool_result,
)
from entity.constant import EDIT_FILE_MAX_CHARS
from entity.error import SandboxError
from entity.puretype import SessionFileChangeOperation, ToolDangerLevel
from util.tool_results import output_from_data

from .._file_changes import FileChangeRecorder
from ._access import _s, _track_agentspace_access
from ._lsp import _try_attach_lsp_diagnostics


def _find_ranges(content: str, start_marker: str, end_marker: str) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    search_from = 0
    while True:
        s_idx = content.find(start_marker, search_from)
        if s_idx == -1:
            break
        e_start = s_idx + len(start_marker)
        e_idx = content.find(end_marker, e_start)
        if e_idx == -1:
            break
        e_end = e_idx + len(end_marker)
        ranges.append((s_idx, e_end))
        search_from = e_end
    return ranges


def _handle_edit(execution: ToolExecution) -> dict:
    args = execution.arguments
    context = execution.context
    recorder = FileChangeRecorder(execution)
    path: str = str(args.get("path", "")).strip()
    old_string: str = str(args.get("old_string", ""))
    new_string: str = str(args.get("new_string", ""))
    replace_all: bool = bool(args.get("replace_all", False))
    match_mode: str = str(args.get("match_mode", "exact")).strip()
    start_marker: str = str(args.get("start_marker", ""))
    end_marker: str = str(args.get("end_marker", ""))
    if not path:
        return tool_error("path is required")
    if len(new_string) > EDIT_FILE_MAX_CHARS:
        return tool_error(
            f"new_string exceeds {EDIT_FILE_MAX_CHARS} characters (got {len(new_string)}). "
            "Split the change into multiple sequential PatchEdit calls.", path=path,
        )
    if match_mode == "range":
        if not start_marker:
            return tool_error("start_marker is required when match_mode='range'", path=path)
        if not end_marker:
            return tool_error("end_marker is required when match_mode='range'", path=path)
        if len(start_marker) > EDIT_FILE_MAX_CHARS:
            return tool_error(
                f"start_marker exceeds {EDIT_FILE_MAX_CHARS} characters (got {len(start_marker)}).", path=path,
            )
        if len(end_marker) > EDIT_FILE_MAX_CHARS:
            return tool_error(
                f"end_marker exceeds {EDIT_FILE_MAX_CHARS} characters (got {len(end_marker)}).", path=path,
            )
    else:
        if not old_string:
            return tool_error("old_string is required")
        if len(old_string) > EDIT_FILE_MAX_CHARS:
            return tool_error(
                f"old_string exceeds {EDIT_FILE_MAX_CHARS} characters (got {len(old_string)}). "
                "Use a smaller, unique snippet with surrounding context instead.", path=path,
            )
    if not _s().exists(path):
        return tool_error("File not found — use Write to create it first", path=path)
    try:
        _track_agentspace_access(context, [(path, False)])
        content: str = _s().read(path, limit=0, strict_utf8=True)
    except Exception as exc:
        return tool_error(str(exc), path=path)

    if match_mode == "exact":
        if old_string == new_string:
            return tool_error("old_string and new_string are identical — nothing to change", path=path)
        if old_string not in content:
            return tool_error("old_string not found in file", path=path)
        if replace_all:
            new_content = content.replace(old_string, new_string)
            diffs = []
            search_from = 0
            while True:
                pos = content.find(old_string, search_from)
                if pos == -1:
                    break
                start_line = content[:pos].count("\n") + 1
                diffs.append([old_string, new_string, start_line])
                search_from = pos + len(old_string)
        else:
            count = content.count(old_string)
            if count > 1:
                return tool_error(
                    f"old_string matches {count} locations. Use more surrounding "
                    "context to make it unique, or set replace_all=true.", path=path, matches=count,
                )
            new_content = content.replace(old_string, new_string, 1)
            start_pos = content.find(old_string)
            start_line = content[:start_pos].count("\n") + 1
            diffs = [[old_string, new_string, start_line]]
    elif match_mode == "regex":
        if old_string == new_string:
            return tool_error("old_string and new_string are identical — nothing to change", path=path)
        try:
            pattern = re.compile(old_string)
        except re.error as exc:
            return tool_error(f"Invalid regex pattern: {exc}", path=path)
        iter_matches = list(pattern.finditer(content))
        if not iter_matches:
            return tool_error("regex pattern did not match anything in file", path=path)
        if replace_all:
            new_content = pattern.sub(new_string, content)
            diffs = [[m.group(0), m.expand(new_string), content[:m.start()].count("\n") + 1] for m in iter_matches]
        else:
            if len(iter_matches) > 1:
                return tool_error(
                    f"regex matches {len(iter_matches)} locations. "
                    "Use replace_all=true or make the pattern more specific.", path=path, matches=len(iter_matches),
                )
            new_content = pattern.sub(new_string, content, count=1)
            m = iter_matches[0]
            diffs = [[m.group(0), m.expand(new_string), content[:m.start()].count("\n") + 1]]
    elif match_mode == "range":
        ranges = _find_ranges(content, start_marker, end_marker)
        if not ranges:
            if start_marker not in content:
                return tool_error("start_marker not found in file", path=path)
            return tool_error("end_marker not found after start_marker", path=path)
        if not replace_all and len(ranges) > 1:
            return tool_error(
                f"range matches {len(ranges)} locations. "
                "Use replace_all=true or use more specific markers.", path=path, matches=len(ranges),
            )
        target_ranges = ranges if replace_all else ranges[:1]
        diffs = [[content[s:e], new_string, content[:s].count("\n") + 1] for s, e in target_ranges]
        new_content = content
        for start, end in reversed(target_ranges):
            new_content = new_content[:start] + new_string + new_content[end:]
    else:
        return tool_error(f"Invalid match_mode '{match_mode}'. Valid values: exact, regex, range.", path=path)
    try:
        _s().write(path, new_content)
    except SandboxError as exc:
        return tool_error(str(exc), path=path)
    recorder.record(SessionFileChangeOperation(
        tool_name="PatchEdit", operation="modify", path=path, kind="file",
    ))
    _lsp_diags = _try_attach_lsp_diagnostics(path, new_content)
    result = tool_result(success=True, path=path, replaced=True, diffs=diffs)
    if _lsp_diags is not None:
        result["diagnostics"] = _lsp_diags
    return result


_PATCHEDIT_SCHEMA = {
    "description": f"""Edit a file by replacing matched text with new_string. Supports three matching modes via `match_mode`:

- **exact** (default): `old_string` must match the original file text exactly once (or set `replace_all=true`). `new_string` is written verbatim, including its newline characters. For CRLF files, supply CRLF explicitly in multiline strings.
- **regex**: `old_string` matches the original text, so use `\\r` explicitly to match CR in CRLF. Replacement newlines are used verbatim; Python `re.sub` replacement syntax still expands backreferences: `\\1`-`\\99` (numbered group), `\\g<1>` (explicit numbered, recommended), `\\g<name>` (named group via `(?P<name>...)`), `\\g<0>` (full match), `\\\\` (literal backslash). Do NOT use `$1` or `$&` — these are JS/Perl syntax and will be inserted as literal text.
- **range**: Locate `start_marker` through the nearest `end_marker` (inclusive) in the original file text; write `new_string` verbatim.

All modes share `replace_all` (default false): when false, multiple matches return an error; when true, all matches are replaced.

Both `old_string` and `new_string` are limited to {EDIT_FILE_MAX_CHARS} characters each. Use this instead of Write when only a few lines need changing — avoids resending the entire file content. For larger changes, make multiple sequential PatchEdit calls.

Usage:
- You must use Read first to inspect the text (offset and total_lines give line positions), and check truncated/truncated_lines.
- Read preserves untruncated text, but shortened lines are not complete original lines and inserted truncation markers are not file content. Do not use these markers in matches or write them back as original text. If a complete long line is needed, repeat the same offset/limit with a larger finite max_line_chars; do not mistake a visible prefix for the whole line.
- exact: `old_string` must match the original UTF-8 file text, including its actual newline characters. Preserve indentation and include 2-3 surrounding lines for uniqueness.
- regex: old_string is a Python regex. new_string uses Python replacement syntax: \\1, \\g<1>, \\g<name>, \\g<0>. Do NOT use $1 (JS/Perl) — it will be literal text.
- range: provide start_marker and end_marker. The entire span from start_marker to the nearest end_marker (inclusive) is replaced by new_string.
- Set replace_all=true to replace all matches (skips uniqueness check).
- ALWAYS prefer editing existing files over Write for small changes.

Parameters:
  path:         Logical path with namespace prefix (ws:/fork:/fix:/skills:) (required)
  new_string:   Replacement text, use '' to delete, max {EDIT_FILE_MAX_CHARS} chars (required)
  match_mode:   Matching mode: exact | regex | range (default exact)
  old_string:   Text to find (exact) or regex pattern (regex mode), max {EDIT_FILE_MAX_CHARS} chars. Required for exact/regex, ignored for range.
  start_marker: Range start marker. Required for range mode, ignored otherwise.
  end_marker:   Range end marker. Required for range mode, ignored otherwise.
  replace_all:  Replace all matches instead of just the first one (default false, all modes)

Errors:
  - exact: old_string not found in file → edit fails
  - exact: old_string matches 2+ locations (replace_all=false) → set replace_all=true or add context
  - regex: invalid regex pattern → returns re.error detail
  - regex: pattern did not match → edit fails
  - regex: pattern matches 2+ locations (replace_all=false) → set replace_all=true or narrow the pattern
  - range: start_marker not found → edit fails
  - range: end_marker not found after start_marker → edit fails
  - range: 2+ ranges matched (replace_all=false) → set replace_all=true or use more specific markers
  - File does not exist → error telling caller to use Write first
  - Strings identical (exact/regex) → error, nothing to change""",
    "parameters": {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Logical path (ws:/fork:/fix:/skills: prefix)."},
            "new_string": {"type": "string", "description": "Replacement text (use '' to delete)."},
            "match_mode": {
                "type": "string", "enum": ["exact", "regex", "range"],
                "description": "Matching mode: 'exact' (default, precise string match), 'regex' (old_string as Python regex), 'range' (replace from start_marker to nearest end_marker, inclusive).",
                "default": "exact",
            },
            "old_string": {
                "type": "string",
                "description": "Text to find (exact mode) or regex pattern (regex mode). Ignored in range mode.",
            },
            "start_marker": {
                "type": "string",
                "description": "Range start marker. The region from this marker to the nearest end_marker (inclusive) is replaced. Only used when match_mode='range'.",
            },
            "end_marker": {
                "type": "string",
                "description": "Range end marker. Only used when match_mode='range'. The region from start_marker to the nearest end_marker (inclusive) is replaced.",
            },
            "replace_all": {
                "type": "boolean",
                "description": "If true, replace ALL matches instead of just the first one (default false, applies to all modes).",
                "default": False,
            },
        },
        "required": ["path", "new_string"],
    },
}


class PatchEditTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None), name="PatchEdit", toolset="filesystem", schema=_PATCHEDIT_SCHEMA,
            danger_level=ToolDangerLevel.write,
        )

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(_handle_edit(execution)))


TOOLSET = BaseToolSet(name="filesystem", tools=(PatchEditTool(),))
