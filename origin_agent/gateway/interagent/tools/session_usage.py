"""Report stored usage and query-time context limits."""

from entity.constant import INTERAGENT_SESSION_USAGE_TOOL
from entity.puretype import CurrentAgentContext, SessionReferenceRequest, SessionUsageResult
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
        loop = context.session_manager.ensure_session_loop(request.session_id)
        usage = loop.get_usage_snapshot()
        contexts: dict[str, CurrentAgentContext] = {}
        for name, limit in loop.get_context_limits().items():
            measured = usage.agents.get(name)
            contexts[name] = CurrentAgentContext(
                prompt_tokens=measured.prompt_tokens if measured is not None else None,
                max_context_tokens=limit.max_context_tokens,
                model=limit.model,
            )
        return SessionUsageResult(session_id=request.session_id, usage=usage, contexts=contexts)


tool = GetSessionUsage()
