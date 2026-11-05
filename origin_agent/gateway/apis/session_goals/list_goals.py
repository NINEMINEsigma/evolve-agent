"""Read session goal history with a stable creation cursor."""

from typing import Annotated
from fastapi import APIRouter, Query
from entity.constant.session_goals import GOAL_PAGE_DEFAULT_LIMIT, GOAL_PAGE_MAX_LIMIT
from entity.puretype import SessionGoalsPage
from gateway.api_support.session_goals import goal_http_errors
from interface.api_component import APIComponent
from interface.session_manager import ISessionManager


class SessionGoalsListAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route("/api/sessions/{session_id}/goals", self.handler,
                             methods=["GET"], response_model=SessionGoalsPage)

    async def handler(self, session_id: str,
                      before_sequence: Annotated[int | None, Query(ge=1)] = None,
                      limit: Annotated[int, Query(ge=1, le=GOAL_PAGE_MAX_LIMIT)] = GOAL_PAGE_DEFAULT_LIMIT) -> SessionGoalsPage:
        with goal_http_errors():
            return self.get_system(ISessionManager).goals.read_goals(
                session_id, before_sequence=before_sequence, limit=limit,
            )


api = SessionGoalsListAPI()
