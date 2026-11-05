"""Read one goal's current or frozen associated TODO page."""

from typing import Annotated
from fastapi import APIRouter, Query
from entity.constant.session_goals import GOAL_PAGE_DEFAULT_LIMIT, GOAL_PAGE_MAX_LIMIT
from entity.puretype import GoalTodosPage
from gateway.api_support.session_goals import goal_http_errors
from interface.api_component import APIComponent
from interface.session_manager import ISessionManager


class SessionGoalTodosAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route("/api/sessions/{session_id}/goals/{goal_id}/todos", self.handler,
                             methods=["GET"], response_model=GoalTodosPage)

    async def handler(self, session_id: str, goal_id: str,
                      offset: Annotated[int, Query(ge=0)] = 0,
                      limit: Annotated[int, Query(ge=1, le=GOAL_PAGE_MAX_LIMIT)] = GOAL_PAGE_DEFAULT_LIMIT,
                      expected_revision: Annotated[int | None, Query(ge=0)] = None) -> GoalTodosPage:
        with goal_http_errors():
            return self.get_system(ISessionManager).goals.read_goal_todos(
                session_id, goal_id, offset=offset, limit=limit, expected_revision=expected_revision,
            )


api = SessionGoalTodosAPI()
