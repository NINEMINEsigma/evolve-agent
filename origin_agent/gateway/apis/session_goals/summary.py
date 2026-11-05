"""Session goal summary endpoint."""

from fastapi import APIRouter
from entity.constant.session_goals import GOAL_SUMMARY_API_PRIORITY
from entity.puretype import SessionGoalsSummary
from gateway.api_support.session_goals import goal_http_errors
from interface.api_component import APIComponent
from interface.session_manager import ISessionManager


class SessionGoalsSummaryAPI(APIComponent):
    priority = GOAL_SUMMARY_API_PRIORITY

    def display(self, router: APIRouter) -> None:
        router.add_api_route("/api/sessions/{session_id}/goals/summary", self.handler,
                             methods=["GET"], response_model=SessionGoalsSummary)

    async def handler(self, session_id: str) -> SessionGoalsSummary:
        with goal_http_errors():
            return self.get_system(ISessionManager).goals.summary(session_id)


api = SessionGoalsSummaryAPI()
