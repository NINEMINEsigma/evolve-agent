"""Pure text transformations shared by PatchEdit and RunScript."""
from collections.abc import Iterator
import re

from entity.constant import EDIT_FILE_MAX_CHARS
from entity.puretype import ScriptEdit


def validate_edit(edit: ScriptEdit) -> None:
    if len(edit.new_string) > EDIT_FILE_MAX_CHARS:
        raise ValueError(
            f"new_string exceeds {EDIT_FILE_MAX_CHARS} characters (got {len(edit.new_string)}). "
            "Split the change into multiple sequential PatchEdit calls."
        )
    if edit.match_mode == "range":
        for name, marker in (("start_marker", edit.start_marker), ("end_marker", edit.end_marker)):
            if not marker:
                raise ValueError(f"{name} is required when match_mode='range'")
        for name, marker in (("start_marker", edit.start_marker), ("end_marker", edit.end_marker)):
            if len(marker) > EDIT_FILE_MAX_CHARS:
                raise ValueError(f"{name} exceeds {EDIT_FILE_MAX_CHARS} characters (got {len(marker)}).")
    elif not edit.old_string:
        raise ValueError("old_string is required")
    elif len(edit.old_string) > EDIT_FILE_MAX_CHARS:
        raise ValueError(
            f"old_string exceeds {EDIT_FILE_MAX_CHARS} characters (got {len(edit.old_string)}). "
            "Use a smaller, unique snippet with surrounding context instead."
        )


def _matches(content: str, edit: ScriptEdit) -> Iterator[tuple[int, int, re.Match[str] | None]]:
    if edit.match_mode == "regex":
        try:
            pattern = re.compile(edit.old_string)
        except (re.error, OverflowError) as exc:
            raise ValueError(f"Invalid regex pattern: {exc}") from exc
        for match in pattern.finditer(content):
            yield match.start(), match.end(), match
        return
    start = edit.start_marker if edit.match_mode == "range" else edit.old_string
    cursor = 0
    while (pos := content.find(start, cursor)) >= 0:
        cursor = pos + len(start)
        if edit.match_mode == "range":
            end = content.find(edit.end_marker, cursor)
            if end < 0:
                break
            cursor = end + len(edit.end_marker)
        yield pos, cursor, None


def apply_text_edit(
    content: str, edit: ScriptEdit, *, max_bytes: int | None = None,
) -> tuple[str, list[dict]]:
    validate_edit(edit)
    if edit.match_mode != "range" and edit.old_string == edit.new_string:
        raise ValueError("old_string and new_string are identical — nothing to change")
    matches = list(_matches(content, edit))
    if not matches:
        if edit.match_mode == "exact":
            raise ValueError("old_string not found in file")
        if edit.match_mode == "regex":
            raise ValueError("regex pattern did not match anything in file")
        if edit.start_marker not in content:
            raise ValueError("start_marker not found in file")
        raise ValueError("end_marker not found after start_marker")
    count = len(matches)
    if count > 1 and not edit.replace_all:
        if edit.match_mode == "exact":
            message = (f"old_string matches {count} locations. Use more surrounding "
                       "context to make it unique, or set replace_all=true.")
        elif edit.match_mode == "regex":
            message = f"regex matches {count} locations. Use replace_all=true or make the pattern more specific."
        else:
            message = f"range matches {count} locations. Use replace_all=true or use more specific markers."
        raise ValueError(message, count)

    parts: list[str] = []
    diffs: list[dict] = []
    cursor, line, size = 0, 1, 0
    for start, end, match in matches:
        gap, original = content[cursor:start], content[start:end]
        try:
            replacement = match.expand(edit.new_string) if match is not None else edit.new_string
        except (re.error, IndexError, OverflowError) as exc:
            raise ValueError(f"Invalid regex replacement: {exc}") from exc
        if max_bytes is not None:
            size += len(gap.encode()) + len(replacement.encode())
            if size > max_bytes:
                raise ValueError(f"Edited script exceeds {max_bytes} bytes")
        line += gap.count("\n")
        diffs.append({"old": original, "new": replacement, "line": line})
        parts.extend((gap, replacement))
        line += original.count("\n")
        cursor = end
    tail = content[cursor:]
    if max_bytes is not None and size + len(tail.encode()) > max_bytes:
        raise ValueError(f"Edited script exceeds {max_bytes} bytes")
    parts.append(tail)
    return "".join(parts), diffs
