"""Pass an explicit FastAPI route's ASGI channels to the MCP transport."""

from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from gateway.interagent.service import InteragentMCPService
from interface.gateway_system import IGatewaySystem


class InteragentMCPResponse(Response):
    def __init__(self, service: InteragentMCPService, gateway: IGatewaySystem) -> None:
        super().__init__()
        self._service = service
        self._gateway = gateway

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await self._service.handle_http(scope, receive, send)
        except Exception as error:
            self._gateway.runtime.record_failure(error)
            raise
