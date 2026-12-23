"""Prepare immutable script versions before approval and publish only after admission."""
from __future__ import annotations

import codecs
import io
from pathlib import Path
from tokenize import detect_encoding
from typing import Any
from uuid import uuid4

from abstract.tools.tool import ToolExecution
from entity.constant import (
    EDIT_FILE_MAX_CHARS, RUN_SCRIPT_NAME, SCRIPT_MAX_ARG_BYTES, SCRIPT_MAX_BYTES,
    SCRIPT_TEMP_DIRECTORY, SCRIPT_TIMEOUT_MS,
)
from entity.error import SandboxError
from entity.puretype import PreparedScript, ScriptRequest, SessionFileChangeOperation
from interface.sandbox import ISandbox
from ._file_changes import FileChangeRecorder
from .filesystem._access import _record_created_directories
from .filesystem._patch import apply_text_edit, validate_edit


def normalize_script(arguments: dict[str, Any]) -> ScriptRequest:
    fields = dict(arguments)
    for key, value in fields.items():
        if value is None and key != "wait_ms":
            raise ValueError(f"{key} cannot be null")
    for key in ("args", "edits"):
        if key in fields:
            if not isinstance(fields[key], (list, tuple)):
                raise ValueError(f"{key} must be an array")
            fields[key] = tuple(fields[key])
    if "edits" in fields and not fields["edits"]:
        raise ValueError("edits cannot be empty")
    if "shell_id" in fields:
        if "cwd" in fields or "timeout_ms" in fields:
            raise ValueError("shell_id cannot be combined with cwd or timeout_ms")
    else:
        fields.setdefault("cwd", "ws:")
        fields.setdefault("timeout_ms", SCRIPT_TIMEOUT_MS)
    request = ScriptRequest.model_validate(fields)
    if request.path is None and request.code is None:
        raise ValueError("A script path or code is required")
    if request.edits and request.code is not None:
        raise ValueError("edits requires path without code")
    if request.path is not None and not request.path.endswith(".py"):
        raise ValueError("Expected a .py script path")
    if request.shell_id is not None and not request.shell_id.strip():
        raise ValueError("shell_id cannot be blank")
    if any("\0" in item for item in request.args):
        raise ValueError("Script arguments cannot contain NUL")
    if sum(len(item.encode()) for item in request.args) > SCRIPT_MAX_ARG_BYTES:
        raise ValueError(f"Script arguments exceed {SCRIPT_MAX_ARG_BYTES} bytes")
    if request.code is not None:
        _check_size(request.code.encode())
    for index, edit in enumerate(request.edits):
        try:
            validate_edit(edit)
            if max(len(edit.old_string), len(edit.start_marker), len(edit.end_marker)) > EDIT_FILE_MAX_CHARS:
                raise ValueError("Edit field exceeds the character limit")
        except ValueError as exc:
            raise ValueError(f"edits[{index}]: {exc}") from exc
    return request


def _check_size(content: bytes) -> None:
    if len(content) > SCRIPT_MAX_BYTES:
        raise ValueError(f"Script exceeds {SCRIPT_MAX_BYTES} bytes")


def _read_version(sandbox: ISandbox, path: str) -> tuple[Path, bytes | None]:
    target = sandbox.resolve_write(path).real
    access = sandbox.bind_read(path)
    if access.real != target:
        raise SandboxError("Script target changed during authorization")
    if not access.exists():
        return target, None
    if not access.is_file():
        raise SandboxError("Expected a regular script file")
    with access.open_binary() as stream:
        original = stream.read(SCRIPT_MAX_BYTES + 1)
    _check_size(original)
    original.decode("utf-8")
    return target, original


def _directory(sandbox: ISandbox, cwd: str | None) -> Path | None:
    if cwd is None:
        return None
    target = sandbox.resolve_write(cwd).real
    access = sandbox.bind_read(cwd)
    if target != access.real or not access.is_dir():
        raise SandboxError("Invalid or changed working directory")
    return target


def script_path(request: ScriptRequest, execution_id: str) -> str:
    return request.path or f"{SCRIPT_TEMP_DIRECTORY}/{execution_id}.py"


def prepare_script(
    request: ScriptRequest, sandbox: ISandbox, *, execution_id: str | None = None,
) -> PreparedScript:
    execution_id = execution_id or uuid4().hex
    path = script_path(request, execution_id)
    target, original = _read_version(sandbox, path)
    if request.path is None and original is not None:
        raise SandboxError("Temporary script already exists")
    if request.code is not None:
        content = request.code.encode()
    elif original is None:
        raise SandboxError("Script not found")
    else:
        content = original
        bom = codecs.BOM_UTF8 if original.startswith(codecs.BOM_UTF8) else b""
        text = original[len(bom):].decode()
        for index, edit in enumerate(request.edits):
            try:
                text, _ = apply_text_edit(text, edit, max_bytes=SCRIPT_MAX_BYTES - len(bom))
            except ValueError as exc:
                raise ValueError(f"edits[{index}]: {exc.args[0]}") from exc
        if request.edits:
            content = bom + text.encode()
    _check_size(content)
    try:
        encoding, _ = detect_encoding(io.BytesIO(content).readline)
        if codecs.lookup(encoding).name not in ("utf-8", "utf-8-sig"):
            raise ValueError("Python script must use UTF-8")
    except (SyntaxError, LookupError) as exc:
        raise ValueError("Invalid Python source encoding") from exc
    return PreparedScript(
        request=request, execution_id=execution_id, script_path=path,
        expected_script=target, expected_cwd=_directory(sandbox, request.cwd),
        original=original, content=content,
    )


def commit_script(prepared: PreparedScript, execution: ToolExecution) -> bool:
    sandbox = execution.context.app.get_system(ISandbox)
    path, request = prepared.script_path, prepared.request
    target, original = _read_version(sandbox, path)
    if (target != prepared.expected_script or original != prepared.original
            or _directory(sandbox, request.cwd) != prepared.expected_cwd):
        raise SandboxError("Script or working directory changed since approval")
    if request.code is None and not request.edits:
        return False
    recorder = FileChangeRecorder(execution)
    if recorder.is_cancelled():
        raise SandboxError("Script publication cancelled")
    parents = sandbox.ensure_parent_directories(path)
    if recorder.is_cancelled() or sandbox.resolve_write(path).real != target:
        raise SandboxError("Script publication cancelled or target changed")
    sandbox.write_bytes_atomic(path, prepared.content, overwrite=original is not None)
    _record_created_directories(recorder, RUN_SCRIPT_NAME, parents)
    if not recorder.record(SessionFileChangeOperation(
        tool_name=RUN_SCRIPT_NAME, operation="create" if original is None else "modify",
        path=path, kind="file",
    )):
        raise SandboxError("Script saved but recording cancelled; execution blocked")
    return True
