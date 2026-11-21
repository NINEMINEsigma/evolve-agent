"""Invocation-owned transport for MiMo's OpenAI-compatible speech API."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

from abstract.tools.tool import TypedToolExecution
from entity.error import ProfileNotFoundError
from interface.llm_profile_store import ILLMProfileStore
from interface.runtime_system import IRuntimeSystem


_BASE_PATH = "/v1"
_COMPLETIONS_PATH = "/chat/completions"
_TIMEOUT_SECONDS = 300
_CONNECT_TIMEOUT_SECONDS = 10
_RESPONSE_CHUNK_BYTES = 64 * 1024
_MAX_RESPONSE_BYTES = 48 * 1024 * 1024


def check_active(execution: TypedToolExecution[None]) -> None:
    if execution.cancel_requested or execution.context.is_interrupted:
        raise asyncio.CancelledError
    execution.context.app.get_system(IRuntimeSystem).require_running()


def _connection(execution: TypedToolExecution[None]) -> tuple[str, str]:
    profile_name = execution.arguments["profile_name"]
    store = execution.context.app.get_system(ILLMProfileStore)
    try:
        with store.locked():
            profile = store.get_profile(profile_name)
            base_url = profile.base_url
            api_key = profile.api_key
    except ProfileNotFoundError as error:
        raise ValueError(str(error)) from error

    if any(char.isspace() or not char.isprintable() for char in base_url) or any(
        char in base_url for char in "?#\\"
    ):
        raise ValueError("MiMo Profile base_url must be a clean OpenAI-compatible base URL")
    parsed = urlsplit(base_url)
    if (
        parsed.scheme not in ("http", "https") or not parsed.hostname
        or parsed.username is not None or parsed.password is not None
    ):
        raise ValueError("MiMo Profile base_url must be an HTTP(S) URL without credentials")
    _ = parsed.port  # Reject an invalid explicit port before creating a request.
    if not api_key or any(not 33 <= ord(char) <= 126 for char in api_key):
        raise ValueError("MiMo Profile api_key must be a non-empty API key without whitespace")

    path = parsed.path.rstrip("/")
    if path.endswith(("/anthropic", _COMPLETIONS_PATH)):
        raise ValueError("Use the MiMo OpenAI-compatible base URL, ending in /v1")
    if not path.endswith(_BASE_PATH):
        path += _BASE_PATH
    endpoint = urlunsplit((parsed.scheme, parsed.netloc, path + _COMPLETIONS_PATH, "", ""))
    return endpoint, api_key


async def complete(
    execution: TypedToolExecution[None], payload: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Return the response, first assistant message and its finish reason."""
    check_active(execution)
    endpoint, api_key = _connection(execution)
    body = bytearray()
    async with asyncio.timeout(_TIMEOUT_SECONDS):
        async with httpx.AsyncClient(
            headers={"Authorization": f"Bearer {api_key}", "Accept-Encoding": "identity"},
            follow_redirects=False,
            trust_env=False,
            timeout=httpx.Timeout(_TIMEOUT_SECONDS, connect=_CONNECT_TIMEOUT_SECONDS),
        ) as client:
            async with client.stream("POST", endpoint, json=payload) as response:
                response.raise_for_status()
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise ValueError("MiMo returned an unsupported response encoding")
                async for chunk in response.aiter_raw(chunk_size=_RESPONSE_CHUNK_BYTES):
                    check_active(execution)
                    if len(body) + len(chunk) > _MAX_RESPONSE_BYTES:
                        raise ValueError("MiMo response exceeds the local 48 MiB limit")
                    body.extend(chunk)
    check_active(execution)

    try:
        result = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("MiMo returned an invalid JSON response") from None
    if not isinstance(result, dict):
        raise ValueError("MiMo response must be a JSON object")
    if "error" in result:
        raise ValueError("MiMo returned an API error in its response")
    choices = result.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError("MiMo response has no completion choice")
    choice = choices[0]
    reason = choice.get("finish_reason")
    if reason not in ("stop", "length"):
        raise ValueError("MiMo did not complete the request successfully")
    message = choice.get("message")
    if not isinstance(message, dict):
        raise ValueError("MiMo response has no completion message")
    return result, message, reason


def completion_metadata(result: dict[str, Any], reason: str) -> dict[str, Any]:
    metadata: dict[str, Any] = {"finish_reason": reason}
    request_id = result.get("id")
    if isinstance(request_id, str):
        metadata["request_id"] = request_id
    usage = result.get("usage")
    if isinstance(usage, dict):
        metadata["usage"] = usage
    return metadata
