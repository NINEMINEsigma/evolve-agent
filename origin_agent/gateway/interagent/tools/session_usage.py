"""Report stored usage and query-time context limits."""

from entity.constant import INTERAGENT_SESSION_USAGE_TOOL
from entity.puretype import SessionReferenceRequest, SessionUsageResult
from gateway.session_queries import get_session_usage
from gateway.interagent.context import InteragentToolContext
from gateway.interagent.tool import InteragentTool


class GetSessionUsage(InteragentTool[SessionReferenceRequest, SessionUsageResult]):
    name = INTERAGENT_SESSION_USAGE_TOOL
    description = (
        "Read a main session's complete usage snapshot, including total tokens and each Agent's latest "
        "request measurement. Also returns current participants' query-time context limits and models. "
        "A null prompt count means unmeasured; zero is a measured value."
    )
    input_model = SessionReferenceRequest
    output_model = SessionUsageResult

    async def handle(self, context: InteragentToolContext, request: SessionReferenceRequest) -> SessionUsageResult:
        return get_session_usage(context.session_manager, request.session_id)


tool = GetSessionUsage()
