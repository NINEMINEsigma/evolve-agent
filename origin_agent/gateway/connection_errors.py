"""Explicit peer-disconnection boundaries shared by Gateway transports."""

from __future__ import annotations

import logging

import anyio
from starlette.requests import ClientDisconnect
from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState

from system.expected_errors import is_connection_loss, split_expected_errors

logger = logging.getLogger(__name__)


def is_peer_disconnection(error: BaseException) -> bool:
    return is_connection_loss(error) or isinstance(error, (
        WebSocketDisconnect, ClientDisconnect,
        anyio.EndOfStream, anyio.BrokenResourceError, anyio.ClosedResourceError,
    ))


async def close_optional_websocket(ws: WebSocket, *, code: int, reason: str) -> None:
    """Close one connection; peer departure cannot fail a background owner."""
    if ws.application_state is WebSocketState.DISCONNECTED:
        return
    try:
        await ws.close(code=code, reason=reason)
    except BaseException as error:
        expected, unexpected = split_expected_errors(error, is_peer_disconnection)
        if expected is not None:
            logger.info("WebSocket peer disconnected during close")
        if unexpected is not None:
            raise unexpected
