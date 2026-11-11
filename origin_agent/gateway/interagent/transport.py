"""Pass an explicit FastAPI route's ASGI channels to the MCP transport."""

import logging

from starlette.requests import ClientDisconnect
from starlette.responses import Response
from starlette.types import Message, Receive, Scope, Send

from gateway.connection_errors import is_peer_disconnection
from gateway.interagent.service import InteragentMCPService
from interface.gateway_system import IGatewaySystem
from system.expected_errors import split_expected_errors

logger = logging.getLogger(__name__)


class InteragentMCPResponse(Response):
    def __init__(self, service: InteragentMCPService, gateway: IGatewaySystem) -> None:
        super().__init__()
        self._service = service
        self._gateway = gateway

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        disconnected = False

        async def receive_from_peer() -> Message:
            nonlocal disconnected
            try:
                message = await receive()
            except Exception as error:
                if is_peer_disconnection(error):
                    disconnected = True
                raise
            if message["type"] == "http.disconnect":
                disconnected = True
            return message

        async def send_to_peer(message: Message) -> None:
            nonlocal disconnected
            try:
                await send(message)
            except Exception as error:
                if is_peer_disconnection(error):
                    disconnected = True
                raise

        try:
            await self._service.handle_http(scope, receive_from_peer, send_to_peer)
        except Exception as error:
            # SDK内部内存流故障不是客户端断线证据；只有明确ClientDisconnect
            # 或实际ASGI通道观察到断线后，才处理其连接类异常。
            expected, unexpected = split_expected_errors(
                error, lambda item: isinstance(item, ClientDisconnect) or (
                    disconnected and is_peer_disconnection(item)
                ),
            )
            if expected is not None:
                logger.info("Interagent MCP HTTP peer disconnected")
            if unexpected is not None:
                self._gateway.runtime.record_failure(unexpected)
                raise unexpected
