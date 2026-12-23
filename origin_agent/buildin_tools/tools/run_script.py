"""Run one reviewed Python script in an independent process or an owned Shell."""
from __future__ import annotations

import asyncio
from typing import Any

from abstract.tools.tool import BaseToolSet, ToolHandlerResult, TypedTool, TypedToolExecution
from entity.constant import (
    EDIT_FILE_MAX_CHARS, RUN_SCRIPT_NAME, SCRIPT_MAX_ARGS, SCRIPT_MAX_ARG_BYTES,
    SCRIPT_MAX_BYTES, SCRIPT_MAX_EDITS, SCRIPT_MAX_MS, SCRIPT_TIMEOUT_MS, SCRIPT_WAIT_MS,
    TOOL_INTERNAL_ARG_KEYS,
)
from entity.error import ShellError
from entity.puretype import ScriptOwner, ToolDangerLevel
from interface.session_manager import ISessionManager
from system.lifecycle import requires_lifecycle_propagation
from util.tool_results import error_output, output_from_data
from ._script_files import commit_script, normalize_script


_EDIT_TEXT = {"type": "string", "maxLength": EDIT_FILE_MAX_CHARS}
_SCHEMA = {
    "description": (
        "Save, edit or rerun a UTF-8 Python script and execute it once. Main Agent only. "
        "Use code alone for a retained temporary file, path + code to create or overwrite, "
        "path alone to rerun, or path + edits to apply ordered PatchEdit replacements before running. "
        "Each edit sees the preceding result. All edits must succeed before saving. "
        f"Each version must fit in {SCRIPT_MAX_BYTES} bytes. Use the returned script_path for later edits; "
        "delete it when no longer needed. Execution can have irreversible effects. "
        "If saved is true, the change remains even on execution failure. Do not reapply it blindly. "
        "submitted means a background result will be routed by execution_id, not that the script succeeded."
    ),
    "parameters": {
        "type": "object", "additionalProperties": False,
        "properties": {
            "language": {"type": "string", "enum": ["python"], "default": "python"},
            "path": {"type": "string", "description": "Readable and writable logical .py path, e.g. ws:work/report.py."},
            "code": {"type": "string", "description": "Full script source; mutually exclusive with edits."},
            "edits": {
                "type": "array", "minItems": 1, "maxItems": SCRIPT_MAX_EDITS,
                "description": "Requires an existing path. Preserve CRLF explicitly. Exact and regex require old_string; range replaces both markers and everything between them.",
                "items": {
                    "type": "object", "additionalProperties": False, "required": ["new_string"],
                    "properties": {
                        "match_mode": {"type": "string", "enum": ["exact", "regex", "range"], "default": "exact"},
                        "old_string": _EDIT_TEXT, "new_string": _EDIT_TEXT,
                        "start_marker": _EDIT_TEXT, "end_marker": _EDIT_TEXT,
                        "replace_all": {"type": "boolean", "default": False, "description": "Otherwise the match must be unique."},
                    },
                },
            },
            "args": {"type": "array", "items": {"type": "string"}, "maxItems": SCRIPT_MAX_ARGS,
                     "description": f"Script arguments without shell quoting, up to {SCRIPT_MAX_ARG_BYTES} UTF-8 bytes total."},
            "cwd": {"type": "string", "description": "Independent process only. Logical working directory, defaults to ws:."},
            "shell_id": {"type": "string", "description": "Idle PowerShell or pwsh. Inherits its directory and Python environment. Use cd separately. Omit cwd and timeout_ms."},
            "wait_ms": {"type": ["integer", "null"], "minimum": 0, "maximum": SCRIPT_MAX_MS, "default": SCRIPT_WAIT_MS,
                        "description": "Wait budget in milliseconds. Zero returns immediately; null waits for completion. Expiry does not kill the process."},
            "timeout_ms": {"type": "integer", "minimum": 1, "maximum": SCRIPT_MAX_MS, "default": SCRIPT_TIMEOUT_MS,
                           "description": "Independent process runtime limit. For a Shell use InterruptShell or StopShell instead."},
        },
    },
}


async def _commit(execution: TypedToolExecution[None]) -> bool:
    prepared = execution.context.prepared_script
    if prepared is None:
        raise ValueError("Missing reviewed script")
    worker = asyncio.create_task(asyncio.to_thread(commit_script, prepared, execution),
                                 name=f"script-commit-{prepared.execution_id}")
    try:
        return await asyncio.shield(worker)
    except asyncio.CancelledError:
        # 文件操作不可通过取消包装任务终止；持有路径预留直至写入和必要记录结束。
        while not worker.done():
            try:
                await asyncio.wait({worker})
            except asyncio.CancelledError:
                continue
        if not worker.cancelled():
            error = worker.exception()
            if error is not None and requires_lifecycle_propagation(error):
                raise error
        raise


class RunScriptTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None), name=RUN_SCRIPT_NAME, toolset="shell", schema=_SCHEMA,
            is_async=True, main_agent_only=True, no_timeout=True, danger_level=ToolDangerLevel.dangerous,
        )

    def ensure_arguments(self, arguments: dict[str, Any]) -> dict[str, Any]:
        normalize_script(arguments)
        # 保留字段是否出现的区别，包括省略 wait_ms 与显式 null。
        return dict(arguments)

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        context = execution.context
        prepared = context.prepared_script
        if prepared is None or execution.arguments.get("_pre_approved") is not True:
            return ToolHandlerResult[None](output=error_output("RunScript requires a reviewed script"))
        owner = ScriptOwner(session_id=context.resource_session_id, character_name=context.character_name,
                            tool_call_id=execution.tool_call_id)
        scripts = context.app.get_system(ISessionManager).scripts
        saved = False
        reserved = False
        try:
            supplied = {k: v for k, v in execution.arguments.items() if k not in TOOL_INTERNAL_ARG_KEYS}
            if normalize_script(supplied) != prepared.request:
                raise ValueError("Script arguments changed after review")
            if execution.cancel_requested or context.is_interrupted:
                raise ValueError("Script cancelled before reservation")
            scripts.reserve(owner, prepared)
            reserved = True
            saved = await _commit(execution)
            if execution.cancel_requested or context.is_interrupted:
                raise ValueError("Script cancelled before submission")
            result = await scripts.submit(owner, prepared, saved)
        except (ShellError, OSError, ValueError) as exc:
            if requires_lifecycle_propagation(exc):
                raise
            return ToolHandlerResult[None](output=error_output(
                str(exc), script_path=prepared.script_path, execution_id=prepared.execution_id,
                tool_call_id=owner.tool_call_id, saved=saved, status="failed",
            ))
        finally:
            if reserved:
                scripts.abandon(prepared.execution_id)
        data = result.model_dump(mode="json")
        if result.error_code is not None:
            data["error"] = result.error_code.value
        return ToolHandlerResult[None](output=output_from_data(data))


TOOLSET = BaseToolSet(name="shell", tools=(RunScriptTool(),))
