"""Read the ordered session TODO page."""

from typing import Annotated
from fastapi import APIRouter, Query
from entity.constant.session_goals import GOAL_PAGE_DEFAULT_LIMIT, GOAL_PAGE_MAX_LIMIT
from entity.puretype import SessionTodosPage
from gateway.api_support.session_goals import goal_http_errors
from interface.api_component import APIComponent
from interface.session_manager import ISessionManager


class SessionTodosAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route("/api/sessions/{session_id}/todos", self.handler,
                             methods=["GET"], response_model=SessionTodosPage)

    async def handler(self, session_id: str, offset: Annotated[int, Query(ge=0)] = 0,
                      limit: Annotated[int, Query(ge=1, le=GOAL_PAGE_MAX_LIMIT)] = GOAL_PAGE_DEFAULT_LIMIT,
                      expected_revision: Annotated[int | None, Query(ge=0)] = None) -> SessionTodosPage:
        with goal_http_errors():
            return self.get_system(ISessionManager).goals.read_todos(
                session_id, offset=offset, limit=limit, expected_revision=expected_revision,
            )


api = SessionTodosAPI()
