"""Session list endpoint."""

from fastapi import APIRouter
from entity.puretype import SessionListResponse
from interface.api_component import APIComponent
from interface.session_manager import ISessionManager


class ListSessionsAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route(
            "/api/sessions", self.handler, methods=["GET"], name="list_sessions",
            response_model=SessionListResponse,
        )

    async def handler(self) -> SessionListResponse:
        """Return visible sessions with their complete derived relations."""
        return SessionListResponse(sessions=self.get_system(ISessionManager).get_session_views())


api = ListSessionsAPI()
