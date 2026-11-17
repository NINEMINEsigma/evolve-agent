"""Persist a main-session context-limit setting at its expected revision."""

from fastapi import APIRouter, Response

from entity.error import SessionAccessError
from entity.puretype import SessionContextLimitState, SessionContextLimitUpdateRequest
from gateway.api_support.sessions import raise_session_operation_http
from gateway.http_boundary import require_business_http
from interface.api_component import APIComponent
from interface.session_manager import ISessionManager


class UpdateSessionContextLimitAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route(
            "/api/sessions/{session_id}/context-limit", self.handler,
            methods=["PUT"], name="put_session_context_limit",
            response_model=SessionContextLimitState,
        )

    async def handler(
        self,
        session_id: str,
        payload: SessionContextLimitUpdateRequest,
        response: Response,
    ) -> SessionContextLimitState:
        require_business_http(self.gateway.admission)
        response.headers["Cache-Control"] = "no-store"
        try:
            return self.get_system(ISessionManager).set_context_limit_mode(
                session_id, payload.mode, expected_revision=payload.expected_revision,
            )
        except SessionAccessError as error:
            raise_session_operation_http(error)


api = UpdateSessionContextLimitAPI()
