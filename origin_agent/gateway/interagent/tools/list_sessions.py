"""List indexed main sessions without loading their Loops."""

from entity.constant import INTERAGENT_LIST_SESSIONS_TOOL
from entity.puretype import SessionQueryPage, SessionQueryRequest
from gateway.interagent.context import InteragentToolContext
from gateway.interagent.tool import InteragentTool


class ListSessions(InteragentTool[SessionQueryRequest, SessionQueryPage]):
    name = INTERAGENT_LIST_SESSIONS_TOOL
    description = (
        "List indexed main sessions. All main sessions use the unified Agent Loop with explicit session policy fields. "
        "Returns title, status, parent and continuation IDs and existing Loop state. "
        "Use status to filter active or archived sessions. Listing never loads a Loop."
    )
    input_model = SessionQueryRequest
    output_model = SessionQueryPage

    async def handle(self, context: InteragentToolContext, request: SessionQueryRequest) -> SessionQueryPage:
        return context.session_manager.query_sessions(request)


tool = ListSessions()
