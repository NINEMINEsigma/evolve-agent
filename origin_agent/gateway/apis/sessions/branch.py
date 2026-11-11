"""Single-source archived-session continuation."""

import logging
from functools import partial
from fastapi import APIRouter
from entity.constant import GatewayErrorCode
from entity.error import ApplicationStoppingError, SessionAccessError, SessionOperationError
from entity.puretype import SessionMergeResult
from gateway.api_support.sessions import raise_session_operation_http
from gateway.http_boundary import business_http_error
from gateway.session_lifecycle import merge_main_sessions
from interface.api_component import APIComponent

logger = logging.getLogger(__name__)


class BranchSessionAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route("/api/sessions/{session_id}/branch", self.handler, methods=["POST"], name="branch_session_endpoint")

    async def handler(self, session_id: str) -> SessionMergeResult:
        """Create a continuation from an archived source using single-source merge."""
        logger.info("Branch session | source=%s", session_id)
        sources = [session_id]
        try:
            result = await self.gateway.task_owner.run_request(
                partial(merge_main_sessions, self.gateway, sources), name="http-branch-session",
                admission=self.gateway.admission.admit_business,
            )
            if not result.merged:
                raise SessionOperationError(
                    GatewayErrorCode.SESSION_MERGE_REJECTED, result.error or "Session merge rejected", sources=sources,
                )
            return result
        except (SessionOperationError, SessionAccessError) as error:
            raise_session_operation_http(error)
        except ApplicationStoppingError as error:
            raise business_http_error(503, GatewayErrorCode.APPLICATION_STOPPING, "Application is shutting down") from error


api = BranchSessionAPI()
