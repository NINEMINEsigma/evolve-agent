"""Project framework timing metadata into independent model-facing payloads."""

import json
from typing import Any

from util.time_format import format_unix_milliseconds


def project_tool_result_time_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    meta = payload.get("_meta")
    if not isinstance(meta, dict) or "application_time_ms" not in meta:
        return payload
    application_time = format_unix_milliseconds(meta["application_time_ms"])
    projected_meta = dict(meta)
    projected_meta["application_time"] = application_time
    del projected_meta["application_time_ms"]
    projected = dict(payload)
    projected["_meta"] = projected_meta
    return projected


def project_tool_result_time_text(text: str) -> str:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return text
    if not isinstance(payload, dict):
        return text
    projected = project_tool_result_time_metadata(payload)
    if projected is payload:
        return text
    return json.dumps(projected, ensure_ascii=False)
