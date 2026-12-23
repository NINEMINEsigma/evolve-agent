"""Immutable per-invocation script data, independent of messages and runtime services."""
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from entity.constant import (
    SCRIPT_MAX_ARGS, SCRIPT_MAX_EDITS, SCRIPT_MAX_MS, SCRIPT_WAIT_MS, ScriptErrorCode,
)


class ScriptEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    match_mode: Literal["exact", "regex", "range"] = "exact"
    old_string: str = ""
    new_string: str
    replace_all: bool = False
    start_marker: str = ""
    end_marker: str = ""


class ScriptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    language: Literal["python"] = "python"
    path: str | None = Field(default=None, min_length=1)
    code: str | None = None
    edits: tuple[ScriptEdit, ...] = Field(default=(), max_length=SCRIPT_MAX_EDITS)
    cwd: str | None = Field(default=None, min_length=1)
    shell_id: str | None = Field(default=None, min_length=1)
    args: tuple[str, ...] = Field(default=(), max_length=SCRIPT_MAX_ARGS)
    wait_ms: int | None = Field(default=SCRIPT_WAIT_MS, ge=0, le=SCRIPT_MAX_MS)
    timeout_ms: int | None = Field(default=None, ge=1, le=SCRIPT_MAX_MS)


class PreparedScript(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    request: ScriptRequest
    execution_id: str
    script_path: str
    expected_script: Path
    expected_cwd: Path | None
    original: bytes | None
    content: bytes


class ScriptOwner(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    session_id: str
    character_name: str
    tool_call_id: str


class ShellReservation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    shell_id: str
    command_id: int
    token: str = Field(repr=False)


class BoundedProcessResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    exit_code: int | None
    stdout: bytes
    stderr: bytes
    truncated: bool
    timed_out: bool


class ScriptResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    execution_id: str
    tool_call_id: str
    script_path: str
    language: Literal["python"]
    shell_id: str | None
    cwd: str | None
    saved: bool
    status: Literal["submitted", "completed", "failed", "timed_out", "cancelled", "unknown"]
    exit_code: int | None = None
    duration_ms: int = Field(ge=0)
    stdout: str | None = None
    stderr: str | None = None
    output: str | None = None
    truncated: bool = False
    error_code: ScriptErrorCode | None = None
