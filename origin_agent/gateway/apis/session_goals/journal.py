"""Read append-only goal journal in either stable cursor direction."""

from typing import Annotated
from fastapi import APIRouter, Query
from entity.constant.session_goals import GOAL_PAGE_DEFAULT_LIMIT, GOAL_PAGE_MAX_LIMIT
from entity.puretype import GoalJournalPage
from gateway.api_support.session_goals import goal_http_errors
from interface.api_component import APIComponent
from interface.session_manager import ISessionManager


class SessionGoalJournalAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route("/api/sessions/{session_id}/goal-journal", self.handler,
                             methods=["GET"], response_model=GoalJournalPage)

    async def handler(self, session_id: str, goal_id: str | None = None,
                      before_sequence: Annotated[int | None, Query(ge=1)] = None,
                      after_sequence: Annotated[int | None, Query(ge=0)] = None,
                      through_sequence: Annotated[int | None, Query(ge=0)] = None,
                      limit: Annotated[int, Query(ge=1, le=GOAL_PAGE_MAX_LIMIT)] = GOAL_PAGE_DEFAULT_LIMIT) -> GoalJournalPage:
        with goal_http_errors():
            return self.get_system(ISessionManager).goals.read_journal(
                session_id, goal_id=goal_id, before_sequence=before_sequence,
                after_sequence=after_sequence, through_sequence=through_sequence, limit=limit,
            )


api = SessionGoalJournalAPI()
