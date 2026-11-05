"""Read goal objective and report without duplicating TODO snapshots."""

from fastapi import APIRouter
from entity.puretype import GoalDetailResponse
from gateway.api_support.session_goals import goal_http_errors
from interface.api_component import APIComponent
from interface.session_manager import ISessionManager


class SessionGoalDetailAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route("/api/sessions/{session_id}/goals/{goal_id}", self.handler,
                             methods=["GET"], response_model=GoalDetailResponse)

    async def handler(self, session_id: str, goal_id: str) -> GoalDetailResponse:
        with goal_http_errors():
            return self.get_system(ISessionManager).goals.read_goal(session_id, goal_id)


api = SessionGoalDetailAPI()
