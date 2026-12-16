"""Map SDK HTTP failures to the shared client exception."""

from __future__ import annotations

import re

from entity.error import LLMAPIStatusError


def _diagnostic_token(value: object) -> str | None:
    # 仅记录短标识符或参数路径，不接受自由文本、多行值或 URL。
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.\[\]-]{0,127}", value):
        return value
    return None


def _diagnostic_text(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def api_status_error(
    cause: Exception,
    *,
    status_code: int,
    body: object,
    request_id: str | None,
) -> LLMAPIStatusError:
    # OpenAI SDK 可能已解包 error；Anthropic SDK 也可能返回完整 JSON。
    fields = body if isinstance(body, dict) else {}
    nested = fields.get("error")
    if isinstance(nested, dict):
        fields = nested
    return LLMAPIStatusError(
        str(cause),
        status_code,
        request_id=_diagnostic_token(request_id),
        provider_code=_diagnostic_token(fields.get("code")),
        provider_type=_diagnostic_token(fields.get("type")),
        param=_diagnostic_text(fields.get("param")),
        provider_message=_diagnostic_text(fields.get("message")),
    )
