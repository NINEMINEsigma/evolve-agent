"""Archived-session merge and single-source continuation."""

import logging
from functools import partial
from fastapi import APIRouter
from entity.constant import GatewayErrorCode
from entity.error import ApplicationStoppingError, SessionAccessError, SessionOperationError
from entity.puretype import SessionMergeRequest, SessionMergeResult
from gateway.api_support.sessions import raise_session_operation_http
from gateway.http_boundary import business_http_error
from gateway.session_lifecycle import merge_main_sessions
from interface.api_component import APIComponent

logger = logging.getLogger(__name__)


class MergeSessionsAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route("/api/sessions/merge", self.handler, methods=["POST"], name="merge_sessions_endpoint")

    async def handler(self, payload: SessionMergeRequest) -> SessionMergeResult:
        """Merge archived source sessions, including a single-source branch."""
        sources = payload.sources
        logger.info("Merge sessions | sources=%s", sources)
        try:
            result = await self.gateway.task_owner.run_request(
                partial(merge_main_sessions, self.gateway, sources), name="http-merge-sessions",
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


api = MergeSessionsAPI()
