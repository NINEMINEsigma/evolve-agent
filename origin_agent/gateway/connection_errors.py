"""Explicit peer-disconnection boundaries shared by Gateway transports."""

from __future__ import annotations

import logging
from typing import Literal

import anyio
from starlette.requests import ClientDisconnect
from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState

from entity.error import LifecycleFailure
from system.expected_errors import is_connection_loss, split_expected_errors

logger = logging.getLogger(__name__)


def is_peer_disconnection(error: BaseException) -> bool:
    return is_connection_loss(error) or isinstance(error, (
        WebSocketDisconnect, ClientDisconnect,
        anyio.EndOfStream, anyio.BrokenResourceError, anyio.ClosedResourceError,
    ))


def websocket_disconnected(ws: WebSocket) -> bool:
    """Return whether either side has already observed the disconnection."""
    return (
        ws.application_state is WebSocketState.DISCONNECTED
        or ws.client_state is WebSocketState.DISCONNECTED
    )


def is_websocket_after_close(
    error: BaseException, *, operation: Literal["send", "close"],
) -> bool:
    """Recognize known framework errors raised when writing after close."""
    if not isinstance(error, RuntimeError) or isinstance(error, LifecycleFailure):
        return False
    traceback = error.__traceback__
    if traceback is None:
        return False
    while traceback.tb_next is not None:
        traceback = traceback.tb_next

    # 两个框架可能仅以 RuntimeError 表达此状态，核对实际抛出位置和完整文案。
    frame = traceback.tb_frame
    module = frame.f_globals.get("__name__")
    method = frame.f_code.co_qualname
    if module == "uvicorn.protocols.websockets.websockets_sansio_impl" and method == "WebSocketsSansIOProtocol.send":
        return error.args == (
            f"Unexpected ASGI message 'websocket.{operation}', after sending 'websocket.close'.",
        )
    if module == "starlette.websockets" and method == "WebSocket.send":
        return error.args == ('Cannot call "send" once a close message has been sent.',)
    return False


async def close_optional_websocket(ws: WebSocket, *, code: int, reason: str) -> None:
    """Close one connection; peer departure cannot fail a background owner."""
    if websocket_disconnected(ws):
        return
    try:
        await ws.close(code=code, reason=reason)
    except BaseException as error:
        expected, unexpected = split_expected_errors(
            error, lambda item: is_peer_disconnection(item)
            or is_websocket_after_close(item, operation="close"),
        )
        if expected is not None:
            logger.info("WebSocket peer disconnected during close")
        if unexpected is not None:
            raise unexpected
