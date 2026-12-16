"""Versioned Agentspace file snapshot."""

import asyncio

from fastapi import APIRouter, Response

from entity.error import AgentspaceError
from entity.puretype import AgentspaceFileSnapshot
from gateway.api_support.domain_errors import raise_agentspace_http
from interface.api_component import APIComponent
from interface.agentspace_service import IAgentspaceService


class AgentspaceReadAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route(
            "/api/agentspace/read", self.handler, methods=["GET"],
            name="agentspace_read", response_model=AgentspaceFileSnapshot,
        )

    async def handler(self, response: Response, path: str = "") -> AgentspaceFileSnapshot:
        try:
            snapshot = await asyncio.to_thread(self.get_system(IAgentspaceService).read_file, path)
            response.headers["Cache-Control"] = "no-store"
            return snapshot
        except AgentspaceError as exc:
            raise_agentspace_http(exc)


api = AgentspaceReadAPI()
