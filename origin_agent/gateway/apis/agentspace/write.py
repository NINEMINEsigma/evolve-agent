"""Version-checked Agentspace file write."""

import asyncio
import uuid

from fastapi import APIRouter, Response

from entity.error import AgentspaceError
from entity.puretype import AgentspaceWriteRequest, AgentspaceWriteResponse
from gateway.api_support.domain_errors import raise_agentspace_http
from interface.api_component import APIComponent
from interface.agentspace_service import IAgentspaceService


class AgentspaceWriteAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route(
            "/api/agentspace/write", self.handler, methods=["POST"],
            name="agentspace_write", response_model=AgentspaceWriteResponse,
        )

    async def handler(self, payload: AgentspaceWriteRequest, response: Response) -> AgentspaceWriteResponse:
        operation_id = payload.operation_id or uuid.uuid4().hex
        try:
            snapshot = await asyncio.to_thread(
                self.get_system(IAgentspaceService).write_file,
                payload.path, payload.content, payload.expected_version, operation_id,
            )
            response.headers["Cache-Control"] = "no-store"
            return AgentspaceWriteResponse(
                path=snapshot.path,
                content=snapshot.content,
                version=snapshot.version,
                size=snapshot.size,
                modified_ns=snapshot.modified_ns,
                operation_id=operation_id,
            )
        except AgentspaceError as exc:
            raise_agentspace_http(exc)


api = AgentspaceWriteAPI()
