"""Read the main-session context-limit setting."""

from fastapi import APIRouter, Response

from entity.error import SessionAccessError
from entity.puretype import SessionContextLimitState
from gateway.api_support.sessions import raise_session_operation_http
from interface.api_component import APIComponent
from interface.session_manager import ISessionManager


class GetSessionContextLimitAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route(
            "/api/sessions/{session_id}/context-limit", self.handler,
            methods=["GET"], name="get_session_context_limit",
            response_model=SessionContextLimitState,
        )

    async def handler(self, session_id: str, response: Response) -> SessionContextLimitState:
        response.headers["Cache-Control"] = "no-store"
        try:
            return self.get_system(ISessionManager).get_context_limit_state(session_id)
        except SessionAccessError as error:
            raise_session_operation_http(error)


api = GetSessionContextLimitAPI()
