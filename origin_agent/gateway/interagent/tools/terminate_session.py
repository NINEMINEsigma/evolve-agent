"""Stop and archive a main session through the shared termination flow."""

from mcp.types import ToolAnnotations

from entity.constant import INTERAGENT_TERMINATE_SESSION_TOOL
from entity.puretype import SessionReferenceRequest, SessionTerminationResult
from gateway.interagent.context import InteragentToolContext
from gateway.interagent.tool import InteragentTool
from gateway.session_lifecycle import terminate_main_session


class TerminateSession(InteragentTool[SessionReferenceRequest, SessionTerminationResult]):
    name = INTERAGENT_TERMINATE_SESSION_TOOL
    description = (
        "Terminate an indexed main session: stop its current reply and sub-Agents, prepare summary "
        "and tags, archive it and stop its Shell sessions. History remains readable. "
        "Fixed built-in sessions (fixed_builtin) cannot be terminated. Metadata warnings can accompany successful archival. "
        "Concurrent session changes reject archival; a summary may already have been saved. "
        "If a current summary is needed, explicitly regenerate it through the existing summary "
        "regeneration interface before retrying. A timeout does not prove that nothing committed."
    )
    input_model = SessionReferenceRequest
    output_model = SessionTerminationResult
    annotations = ToolAnnotations(
        readOnlyHint=False, idempotentHint=False, destructiveHint=True, openWorldHint=False,
    )

    async def handle(self, context: InteragentToolContext, request: SessionReferenceRequest) -> SessionTerminationResult:
        return await terminate_main_session(context.gateway, request.session_id)


tool = TerminateSession()
