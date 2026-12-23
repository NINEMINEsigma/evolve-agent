"""Edit logical UTF-8 files with the existing exact, regex and range matching."""

from __future__ import annotations

from abstract.tools.tool import (
    BaseToolSet, ToolExecution, TypedTool, TypedToolExecution, ToolHandlerResult, tool_error, tool_result,
)
from entity.constant import EDIT_FILE_MAX_CHARS
from entity.error import SandboxError
from entity.puretype import ScriptEdit, SessionFileChangeOperation, ToolDangerLevel
from util.tool_results import output_from_data

from .._file_changes import FileChangeRecorder
from ._access import _s, _track_agentspace_access
from ._lsp import _try_attach_lsp_diagnostics
from ._patch import apply_text_edit, validate_edit


def _handle_edit(execution: ToolExecution) -> dict:
    args = execution.arguments
    context = execution.context
    recorder = FileChangeRecorder(execution)
    path = str(args.get("path", "")).strip()
    if not path:
        return tool_error("path is required")
    mode = str(args.get("match_mode", "exact")).strip()
    if mode not in ("exact", "regex", "range"):
        return tool_error(f"Invalid match_mode '{mode}'. Valid values: exact, regex, range.", path=path)
    edit = ScriptEdit(
        match_mode=mode, old_string=str(args.get("old_string", "")),
        new_string=str(args.get("new_string", "")), replace_all=bool(args.get("replace_all", False)),
        start_marker=str(args.get("start_marker", "")), end_marker=str(args.get("end_marker", "")),
    )
    try:
        validate_edit(edit)
    except ValueError as exc:
        if not edit.old_string and str(exc) == "old_string is required":
            return tool_error(str(exc))
        return tool_error(str(exc), path=path)
    if not _s().exists(path):
        return tool_error("File not found — use Write to create it first", path=path)
    try:
        _track_agentspace_access(context, [(path, False)])
        content = _s().read(path, limit=0, strict_utf8=True)
    except Exception as exc:
        return tool_error(str(exc), path=path)
    try:
        new_content, changes = apply_text_edit(content, edit)
    except ValueError as exc:
        if len(exc.args) == 2:
            return tool_error(exc.args[0], path=path, matches=exc.args[1])
        return tool_error(str(exc), path=path)
    diffs = [[item["old"], item["new"], item["line"]] for item in changes]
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
