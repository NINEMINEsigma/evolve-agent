"""Expose the Gateway-owned Streamable HTTP transport."""

from fastapi import APIRouter, Request
from starlette.responses import Response

from entity.constant import INTERAGENT_MCP_PATH
from gateway.interagent.transport import InteragentMCPResponse
from interface.api_component import APIComponent


class InteragentMCPAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route(
            INTERAGENT_MCP_PATH, self.handler,
            methods=["GET", "POST", "DELETE"], name="interagent_mcp",
        )

    async def handler(self, request: Request) -> Response:
        return InteragentMCPResponse(self.gateway.interagent_mcp, self.gateway)


api = InteragentMCPAPI()
