"""Main-Agent-only tools for session TODOs and goal mode."""

from __future__ import annotations

from typing import Any, TypeVar

from pydantic import BaseModel

from abstract.tools.tool import TypedTool, BaseToolSet, TypedToolExecution, ToolHandlerResult, ToolPostprocessEffect
from entity.constant import TOOL_INTERNAL_ARG_KEYS
from entity.error import SessionGoalsRequestError
from entity.puretype import GoalMutationToolState, ToolAvailability, ToolDangerLevel
from entity.puretype.session_goals import (
    GoalCloseRequest, GoalLogRequest, GoalStartRequest, GoalUpdateRequest,
    ReadGoalRequest, ReadTodosRequest, TodoMutationRequest,
)
from interface.session_manager import ISessionManager
from system.session_goals.validation import validate_mutation_request
from util.tool_results import error_output, output_from_data


S = TypeVar("S", bound=BaseModel | None)


class _SessionGoalTool(TypedTool[S]):
    """Share invocation-independent declarations; all mutable materials belong to execution."""

    def __init__(self, name: str, request_type: type[BaseModel], description: str,
                 danger: ToolDangerLevel, *, state_type: type[S], boundary: bool = False) -> None:
        super().__init__(state_type=state_type, name=name, toolset="core", is_async=True, danger_level=danger,
                         availability=ToolAvailability.MAIN | ToolAvailability.MULTI_AGENT,
                         main_agent_only=True, accepts_following_calls=not boundary,
                         schema={"description": description, "parameters": request_type.model_json_schema()})
        self._request_type = request_type

    def ensure_arguments(self, arguments: dict[str, Any]) -> dict[str, Any]:
        public = {key: value for key, value in arguments.items() if key not in TOOL_INTERNAL_ARG_KEYS}
        self._request_type.model_validate(public)
        return dict(arguments)


class _SessionGoalReadTool(_SessionGoalTool[None]):
    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        context = execution.context
        if not context.loop.is_primary_agent(context.character_name):
            return ToolHandlerResult[None](output=error_output("Only the main Agent can manage goals", code="goal_actor_forbidden"))
        arguments = {key: value for key, value in execution.arguments.items() if key not in TOOL_INTERNAL_ARG_KEYS}
        request = self._request_type.model_validate(arguments)
        service = context.app.get_system(ISessionManager).goals
        sid = context.session_id
        try:
            if isinstance(request, ReadTodosRequest):
                result = service.read_todos(sid, offset=request.offset, limit=request.limit)
                return ToolHandlerResult[None](output=output_from_data(result.model_dump(mode="json")))
            if isinstance(request, ReadGoalRequest):
                if request.section == "history":
                    result = service.read_goals(sid, before_sequence=request.before_sequence, limit=request.limit)
                elif request.section == "journal":
                    result = service.read_journal(sid, goal_id=request.goal_id, before_sequence=request.before_sequence,
                                                  after_sequence=request.after_sequence, through_sequence=request.through_sequence,
                                                  limit=request.limit)
                else:
                    identity = request.goal_id
                    if identity is None:
                        summary = service.summary(sid)
                        if summary.active_goal is None:
                            return ToolHandlerResult[None](output=output_from_data({"session_id": sid, "revision": summary.revision, "active_goal": None}))
                        identity = summary.active_goal.id
                    if request.section == "todos":
                        result = service.read_goal_todos(sid, identity, offset=request.offset, limit=request.limit)
                    else:
                        result = service.read_goal(sid, identity)
                return ToolHandlerResult[None](output=output_from_data(result.model_dump(mode="json")))
            raise TypeError("Unsupported goal read request")
        except SessionGoalsRequestError as error:
            return ToolHandlerResult[None](output=error_output(
                str(error), code=error.code, current_revision=error.current_revision,
            ))


class _SessionGoalMutationTool(_SessionGoalTool[GoalMutationToolState]):
    async def handle(self, execution: TypedToolExecution[GoalMutationToolState]) -> ToolHandlerResult[GoalMutationToolState]:
        context = execution.context
        if not context.loop.is_primary_agent(context.character_name):
            return ToolHandlerResult[GoalMutationToolState](output=error_output(
                "Only the main Agent can manage goals", code="goal_actor_forbidden",
            ))
        arguments = {key: value for key, value in execution.arguments.items() if key not in TOOL_INTERNAL_ARG_KEYS}
        request = self._request_type.model_validate(arguments)
        try:
            if not isinstance(request, (TodoMutationRequest, GoalStartRequest, GoalUpdateRequest, GoalLogRequest, GoalCloseRequest)):
                raise TypeError("Unsupported goal tool request")
            validate_mutation_request(request)
            if context.goal_guard is None:
                raise SessionGoalsRequestError("Goal operation has no reply guard", code="goal_stale_operation")
            return ToolHandlerResult[GoalMutationToolState](
                output=output_from_data({"prepared": True, "committed": False}),
                state=GoalMutationToolState(request=request),
            )
        except SessionGoalsRequestError as error:
            return ToolHandlerResult[GoalMutationToolState](output=error_output(
                str(error), code=error.code, current_revision=error.current_revision,
            ))

    async def after_handle(self, execution: TypedToolExecution[GoalMutationToolState]) -> ToolPostprocessEffect:
        state = execution.state
        if state is None:
            return ToolPostprocessEffect()
        request = state.request
        context = execution.context
        if execution.cancel_requested or context.is_interrupted:
            return ToolPostprocessEffect(replacement_result=error_output("Goal operation cancelled before commit"))
        guard = context.goal_guard
        if guard is None:
            raise RuntimeError("Goal mutation guard is missing")
        service = context.app.get_system(ISessionManager).goals
        actor = context.character_name
        try:
            if isinstance(request, TodoMutationRequest):
                receipt = service.update_todos(guard, request, actor)
            elif isinstance(request, GoalStartRequest):
                receipt = service.start_goal(guard, request, actor)
            elif isinstance(request, GoalUpdateRequest):
                receipt = service.update_goal(guard, request, actor)
            elif isinstance(request, GoalLogRequest):
                receipt = service.append_log(guard, request, actor)
            elif isinstance(request, GoalCloseRequest):
                receipt = service.close_goal(guard, request, actor)
            else:
                raise TypeError("Unexpected goal invocation state")
        except SessionGoalsRequestError as error:
            return ToolPostprocessEffect(replacement_result=error_output(
                str(error), code=error.code, current_revision=error.current_revision,
            ))
        if isinstance(request, GoalStartRequest):
            await service.publish_approval_mode(context.session_id)
        return ToolPostprocessEffect(
            replacement_result=output_from_data(receipt.model_dump(mode="json")),
            stop_current_round=isinstance(request, GoalCloseRequest),
            completion_message=request.report if isinstance(request, GoalCloseRequest) else None,
        )


class ReadTodosTool(_SessionGoalReadTool):
    def __init__(self) -> None:
        super().__init__("ReadTodos", ReadTodosRequest,
                         "Read the current session TODO list and revision, without starting goal mode. Results are paginated.",
                         ToolDangerLevel.safe, state_type=type(None))


class UpdateTodosTool(_SessionGoalMutationTool):
    def __init__(self) -> None:
        super().__init__("UpdateTodos", TodoMutationRequest,
                         "Atomically create, update, delete or reorder session TODOs. Read the revision first and provide a progress note. "
                         "Creation returns client_key to ID mappings. Cancelled items require reasons. "
                         "A goal-associated item must be completed or cancelled and detached with UpdateGoal before deletion.",
                         ToolDangerLevel.write, state_type=GoalMutationToolState)


class StartGoalTool(_SessionGoalMutationTool):
    def __init__(self) -> None:
        super().__init__("StartGoal", GoalStartRequest,
                         "Start one session goal with a non-empty objective and associated TODOs, creating TODOs if needed. "
                         "You may propose goal mode for work that benefits from persistent execution. This critical call requires user approval except in YOLO. "
                         "Successful startup changes manual approval to handsfree; non-YOLO requires an approval Profile. "
                         "Goal mode ignores the main-session tool turn limit and continues after ordinary replies until explicitly closed, cancelled or failed. "
                         "Maintain TODOs and append progress explanations. Finish by calling CloseGoal with a report. "
                         "Only one goal may remain open; there is no total time, token or no-progress budget. "
                         "Application exit interrupts the goal; it does not resume after restart. Subsequent calls in this batch are discarded.",
                         ToolDangerLevel.critical, state_type=GoalMutationToolState, boundary=True)


class UpdateGoalTool(_SessionGoalMutationTool):
    def __init__(self) -> None:
        super().__init__("UpdateGoal", GoalUpdateRequest,
                         "Update the running goal's title, objective or TODO associations with an explanation. "
                         "Only completed or cancelled items can be detached; at least one association must remain.",
                         ToolDangerLevel.write, state_type=GoalMutationToolState)


class AppendGoalLogTool(_SessionGoalMutationTool):
    def __init__(self) -> None:
        super().__init__("AppendGoalLog", GoalLogRequest,
                         "Append an immutable progress explanation to the running goal. Do not include credentials or private reasoning.",
                         ToolDangerLevel.write, state_type=GoalMutationToolState)


class CloseGoalTool(_SessionGoalMutationTool):
    def __init__(self) -> None:
        super().__init__("CloseGoal", GoalCloseRequest,
                         "Explicitly close the running goal with a non-empty summary report. Success requires all associated TODOs completed "
                         "or cancelled with reasons. If the objective cannot be accomplished, close as failed and explain the outcome; "
                         "unfinished TODOs retain their real state. Closing does not restore approval mode or stop unrelated background resources. "
                         "This ends the current reply/cascade; subsequent calls in this batch are discarded.",
                         ToolDangerLevel.write, state_type=GoalMutationToolState, boundary=True)


class ReadGoalTool(_SessionGoalReadTool):
    def __init__(self) -> None:
        super().__init__("ReadGoal", ReadGoalRequest,
                         "Read the current or a historical goal, its report, associated TODO page, goal history, or append-only journal. "
                         "Use section=todos for associated items. Journal before_sequence pages backwards; after_sequence with through_sequence "
                         "reads a fixed ascending interval. Omitted goal_id in journal reads all session events.",
                         ToolDangerLevel.safe, state_type=type(None))


TOOLSET = BaseToolSet(name="core", tools=(ReadTodosTool(), UpdateTodosTool(), StartGoalTool(), UpdateGoalTool(),
                                          AppendGoalLogTool(), CloseGoalTool(), ReadGoalTool()))
