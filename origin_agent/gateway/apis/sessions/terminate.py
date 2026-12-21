"""Manual session termination without rotation."""

import logging
from functools import partial
from fastapi import APIRouter
from entity.constant import GatewayErrorCode
from entity.error import ApplicationStoppingError, SessionAccessError, SessionOperationError
from entity.puretype import SessionTerminationResult
from gateway.api_support.sessions import raise_session_operation_http
from gateway.http_boundary import business_http_error
from gateway.session_lifecycle import terminate_main_session
from interface.api_component import APIComponent

logger = logging.getLogger(__name__)


class TerminateSessionAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route("/api/sessions/{session_id}/terminate", self.handler, methods=["POST"], name="terminate_session_endpoint")

    async def handler(self, session_id: str) -> SessionTerminationResult:
        """Archive and summarize a session without rotation; fixed built-in sessions are excluded."""
        logger.info("Terminate session | session=%s", session_id)
        try:
            result = await self.gateway.task_owner.run_request(
                partial(terminate_main_session, self.gateway, session_id), name="http-terminate-session",
                admission=self.gateway.admission.admit_business,
            )
            logger.info("Terminate session complete | session=%s warnings=%d", session_id, len(result.metadata_warnings))
            return result
        except (SessionOperationError, SessionAccessError) as error:
            raise_session_operation_http(error)
        except ApplicationStoppingError as error:
            raise business_http_error(503, GatewayErrorCode.APPLICATION_STOPPING, "Application is shutting down") from error


api = TerminateSessionAPI()
