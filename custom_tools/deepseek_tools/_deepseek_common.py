"""Shared validation, Profile authentication and invocation-owned HTTP transport."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Literal, TYPE_CHECKING
from urllib.parse import SplitResult, urlsplit, urlunsplit

import httpx

from entity.constant import TOOL_INTERNAL_ARG_KEYS
from entity.error import ProfileNotFoundError
from interface.llm_profile_store import ILLMProfileStore

from ._deepseek_constants import (
    DEEPSEEK_API_VERSION_PATH,
    DEEPSEEK_ASR_ENDPOINT_PATH,
    DEEPSEEK_FETCH_ENDPOINT_PATH,
    DEEPSEEK_HTTP_TIMEOUT_SECONDS,
    DEEPSEEK_OCR_ENDPOINT_PATH,
    DEEPSEEK_SEARCH_ENDPOINT_PATH,
    DEEPSEEK_TTS_ENDPOINT_PATH,
)

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext


DeepSeekOperation = Literal["search", "fetch", "ocr", "asr", "tts"]


def require_string(
    value: Any, field: str, *, max_chars: int | None = None, nonblank: bool = False,
) -> str:
    """Validate a required string without changing its original text."""
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a non-empty string")
    if max_chars is not None and len(value) > max_chars:
        raise ValueError(f"{field} must not exceed {max_chars} Unicode characters")
    if nonblank and not value.strip():
        raise ValueError(f"{field} must not be all whitespace")
    return value


def validate_public_keys(arguments: dict[str, Any], public_keys: frozenset[str]) -> None:
    """Reject unknown public arguments while accepting framework-only keys."""
    unknown = arguments.keys() - public_keys - TOOL_INTERNAL_ARG_KEYS
    if unknown:
        raise ValueError(f"Unknown arguments: {', '.join(sorted(unknown))}")


def validate_http_url(
    value: str, field: str, *, allow_query: bool, allow_fragment: bool,
) -> SplitResult:
    """Validate an HTTP URL without resolving hosts or changing its text."""
    if any(char.isspace() or ord(char) < 32 or 127 <= ord(char) <= 159 for char in value):
        raise ValueError(f"{field} must not contain whitespace or control characters")
    parsed = urlsplit(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"{field} must be an HTTP or HTTPS URL with a host")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(f"{field} must not contain a username or password")
    # 访问公开 port 属性，让标准库拒绝非法端口，不进行网络探测。
    _ = parsed.port
    if not allow_query and "?" in value:
        raise ValueError(f"{field} must not contain a query")
    if not allow_fragment and "#" in value:
        raise ValueError(f"{field} must not contain a fragment")
    return parsed


def build_endpoint(base_url: str, operation: DeepSeekOperation) -> str:
    """Preserve gateway prefixes and append the API version exactly once."""
    parsed = validate_http_url(base_url, "base_url", allow_query=False, allow_fragment=False)
    path = parsed.path.rstrip("/")
    if not path.endswith(DEEPSEEK_API_VERSION_PATH):
        path += DEEPSEEK_API_VERSION_PATH
    endpoint = {
        "search": DEEPSEEK_SEARCH_ENDPOINT_PATH,
        "fetch": DEEPSEEK_FETCH_ENDPOINT_PATH,
        "ocr": DEEPSEEK_OCR_ENDPOINT_PATH,
        "asr": DEEPSEEK_ASR_ENDPOINT_PATH,
        "tts": DEEPSEEK_TTS_ENDPOINT_PATH,
    }[operation]
    return urlunsplit((parsed.scheme, parsed.netloc, path + endpoint, "", ""))


def read_connection(context: ToolContext, profile_name: str) -> tuple[str, str]:
    """Capture connection strings under the existing Profile Store lock."""
    store = context.app.get_system(ILLMProfileStore)
    try:
        with store.locked():
            profile = store.get_profile(profile_name)
            base_url = profile.base_url
            api_key = profile.api_key
    except ProfileNotFoundError as error:
        raise ValueError(str(error)) from error
    require_string(base_url, "Profile base_url", nonblank=True)
    require_string(api_key, "Profile api_key", nonblank=True)
    return base_url, api_key


@asynccontextmanager
async def request_client(
    context: ToolContext, profile_name: str, operation: DeepSeekOperation,
    *, total_timeout: float = DEEPSEEK_HTTP_TIMEOUT_SECONDS,
) -> AsyncIterator[tuple[httpx.AsyncClient, str]]:
    """Own one cancellable request without redirects, environment proxies or retries."""
    base_url, api_key = read_connection(context, profile_name)
    endpoint = build_endpoint(base_url, operation)
    async with asyncio.timeout(total_timeout):
        async with httpx.AsyncClient(
            headers={"Authorization": f"Bearer {api_key}"},
            follow_redirects=False,
            trust_env=False,
            timeout=DEEPSEEK_HTTP_TIMEOUT_SECONDS,
        ) as client:
            yield client, endpoint


async def post_json(
    context: ToolContext, profile_name: str, operation: DeepSeekOperation,
    payload: dict[str, Any],
) -> Any:
    """Send JSON; each caller validates its own response contract."""
    async with request_client(context, profile_name, operation) as (client, endpoint):
        response = await client.post(endpoint, json=payload)
        response.raise_for_status()
        return response.json()
