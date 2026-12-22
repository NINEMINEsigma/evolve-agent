"""Cancel the specified goal without accidentally cancelling a later one."""

from entity.constant.session_goals import GOAL_USER_CANCEL_REASON
from entity.puretype import GoalCancelRequest, GoalCancelResponse
from gateway.api_support.session_goals import goal_http_errors
from interface.api_component import APIComponent
from interface.session_manager import ISessionManager
from fastapi import APIRouter


class SessionGoalCancelAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route("/api/sessions/{session_id}/goals/{goal_id}/cancel", self.handler,
                             methods=["POST"], response_model=GoalCancelResponse)

    async def handler(self, session_id: str, goal_id: str, request: GoalCancelRequest | None = None) -> GoalCancelResponse:
        with goal_http_errors():
            manager = self.get_system(ISessionManager)
            loop = manager.get_loop(session_id)
            # Capture before the goal close, so a later reply cannot be interrupted accidentally.
            task = loop.active_round_task() if loop is not None else None
            receipt = manager.goals.cancel_goal(
                session_id, goal_id, reason=request.reason if request and request.reason else GOAL_USER_CANCEL_REASON,
            )
            interrupt = None
            if receipt.changed and loop is not None and task is not None:
                from entity.puretype_after import InterruptInput
                interrupt = await loop.loop.input_terminal.dispatch(InterruptInput(
                    reason="goal_cancel", expected_round_task=task, match_expected_round=True,
                ))
            return GoalCancelResponse(
                session_id=session_id, goal_id=goal_id, revision=receipt.revision,
                changed=receipt.changed, status=receipt.status or manager.goals.read_goal(session_id, goal_id).goal.status,
                interrupt=interrupt,
            )


api = SessionGoalCancelAPI()
