"""Complete History resource index."""

from fastapi import APIRouter

from entity.puretype import SessionHistoryResourcesResponse
from gateway.api_support.sessions import require_session_loop
from interface.api_component import APIComponent
from interface.session_manager import ISessionManager


class HistoryResourcesAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route(
            "/api/sessions/{session_id}/history/resources", self.handler, methods=["GET"],
            name="get_session_history_resources", response_model=SessionHistoryResourcesResponse,
        )

    async def handler(self, session_id: str) -> SessionHistoryResourcesResponse:
        """Return image and download resources from the complete in-memory History."""
        loop = require_session_loop(self.get_system(ISessionManager), session_id, load_if_needed=True)
        return loop.loop.get_session_history_resources()


api = HistoryResourcesAPI()
