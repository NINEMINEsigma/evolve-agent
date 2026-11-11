"""Read-only discovery of indexed main sessions and their loaded Loop state."""

from typing import Any

from abstract.tools.tool import TypedTool, BaseToolSet, TypedToolExecution, ToolHandlerResult
from util.tool_results import output_from_data
from entity.constant import SESSION_QUERY_DEFAULT_LIMIT, SESSION_QUERY_MAX_LIMIT, TOOL_INTERNAL_ARG_KEYS
from entity.puretype import SessionQueryRequest, ToolAvailability, ToolDangerLevel
from interface.session_manager import ISessionManager
from util.time_format import format_unix_timestamp


def _parse_list_sessions_arguments(arguments: dict[str, Any]) -> SessionQueryRequest:
    public = {
        key: value for key, value in arguments.items()
        if key not in TOOL_INTERNAL_ARG_KEYS and key != "reason"
    }
    return SessionQueryRequest.model_validate(public)


class ListSessionsTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None),
            name="ListSessions",
            toolset="core",
            is_async=True,
            danger_level=ToolDangerLevel.safe,
            availability=ToolAvailability.MAIN | ToolAvailability.MULTI_AGENT,
            schema={
                "description": (
                    "List main sessions accessible from the navigation sidebar, including "
                    "ordinary, multi-Agent, and built-in Colloquy sessions. Does not list "
                    "sub-agents, temporary Agents, individual multi-Agent participants, or retired Loops.\n\n"
                    "Set loaded_only=true to list only sessions with an existing registered main-session "
                    "Loop, including idle Loops. Loaded, unarchived, processing, and browser-connected "
                    "are different states. This read-only query never creates or loads a Loop and "
                    "does not read conversation histories.\n\n"
                    "Parameters: status omitted or null includes both unarchived and archived sessions; "
                    "use active for unarchived or archived for archived sessions. loaded_only defaults "
                    "to false. offset is a non-negative integer and defaults to 0. "
                    f"limit defaults to {SESSION_QUERY_DEFAULT_LIMIT} and must be an integer from 1 to "
                    f"{SESSION_QUERY_MAX_LIMIT}. Unknown fields and invalid types or bounds are rejected, "
                    "not silently converted or clipped.\n\n"
                    "Results are ordered by the original numeric last_activity_at descending, then "
                    "session ID ascending for equal timestamps; pinned state does not affect the order. "
                    "last_activity_at reflects the existing user-message handling path, not "
                    "the time of the most recent model output, tool call, or background activity. "
                    "It is returned as host-local time with an explicit UTC offset "
                    "(YYYY-MM-DD HH:MM:SS +HH:MM), or null when the original timestamp is zero. "
                    "Zero still sorts as zero and never falls back to creation time.\n\n"
                    "Returns sessions, total after filtering, offset, limit, and next_offset. Each "
                    "session has id, title, parents, continuations, last_activity_at, status, "
                    "loop_type, loaded, processing, and phase. parents and continuations are "
                    "lists of related session IDs. For loaded sessions, loop_type is the actual runtime type; otherwise "
                    "it is the indexed type. processing includes registered activity such as queued "
                    "work, and phase is the current activity phase or null when no snapshot exists. "
                    "Unloaded sessions have processing=false and phase=null. Archived sessions may "
                    "still have loaded Loops. The calling session is included.\n\n"
                    "Use next_offset with the same filters to request the next page; null means "
                    "there is no next page. Zero matches or an out-of-range offset produce an empty "
                    "sessions array with the actual total and requested offset and limit. Each call "
                    "reads current state: activity, archival, deletion, or Loop changes between calls "
                    "can cause repeated or missed entries across pages. There is no fixed cross-page "
                    "snapshot. Pagination bounds returned entries, not the full-index metadata "
                    "projection and sorting work. Use ReadSession with an entry's id as session_id "
                    "to read conversation content."
                ),
                "parameters": SessionQueryRequest.model_json_schema(),
            },
        )

    def ensure_arguments(self, arguments: dict[str, Any]) -> dict[str, Any]:
        _parse_list_sessions_arguments(arguments)
        return dict(arguments)

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        request = _parse_list_sessions_arguments(execution.arguments)
        page = execution.context.app.get_system(ISessionManager).query_sessions(request)
        sessions: list[dict[str, Any]] = []
        for item in page.sessions:
            result = item.model_dump(mode="json")
            result["last_activity_at"] = (
                None if item.last_activity_at == 0 else format_unix_timestamp(item.last_activity_at)
            )
            sessions.append(result)
        payload = page.model_dump(mode="json")
        payload["sessions"] = sessions
        return ToolHandlerResult[None](output=output_from_data(payload))


TOOLSET = BaseToolSet(name="core", tools=(ListSessionsTool(),))
