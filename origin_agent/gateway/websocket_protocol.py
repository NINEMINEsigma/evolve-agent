"""Serialize write-buffer waits for the Gateway's legacy WebSocket protocol."""

import asyncio
from typing import Any

from uvicorn import Config
from uvicorn.protocols.websockets.websockets_impl import WebSocketProtocol
from uvicorn.server import ServerState


class SerializedDrainWebSocketProtocol(WebSocketProtocol):
    def __init__(
        self,
        config: Config,
        server_state: ServerState,
        app_state: dict[str, Any],
        _loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        super().__init__(config, server_state, app_state, _loop)
        self._write_drain_lock = asyncio.Lock()

    async def drain(self) -> None:
        # 锁住真正等待写缓冲区的边界，覆盖应用发送及协议内部的控制帧。
        # 快速帧仍按底层同步写入的顺序入缓冲；只串行化排空等待。
        async with self._write_drain_lock:
            await super().drain()
