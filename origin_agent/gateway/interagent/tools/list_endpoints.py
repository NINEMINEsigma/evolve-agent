"""List existing dynamic endpoints for one main session."""

from entity.constant import GatewayErrorCode, INTERAGENT_LIST_ENDPOINTS_TOOL
from entity.error import SessionAccessError
from entity.puretype import SessionEndpointsRequest, SessionEndpointsResult
from gateway.interagent.context import InteragentToolContext
from gateway.interagent.tool import InteragentTool


class ListDynamicEndpoints(InteragentTool[SessionEndpointsRequest, SessionEndpointsResult]):
    name = INTERAGENT_LIST_ENDPOINTS_TOOL
    description = (
        "List a main session's registered dynamic endpoints and their POST addresses. "
        "Optionally filter by the receiving Agent name. An archived session has no endpoints."
    )
    input_model = SessionEndpointsRequest
    output_model = SessionEndpointsResult

    async def handle(self, context: InteragentToolContext, request: SessionEndpointsRequest) -> SessionEndpointsResult:
        manager = context.session_manager
        sid = request.session_id
        if manager.get(sid) is None or manager.is_session_deleting(sid):
            raise SessionAccessError(GatewayErrorCode.SESSION_NOT_FOUND, sid, "Session not found")
        records = context.dynamic_endpoints.list_session_endpoint_records(sid, request.agent_name)
        return SessionEndpointsResult(
            session_id=sid, endpoints=[context.project_endpoint(record) for record in records],
        )


tool = ListDynamicEndpoints()
