"""Obtain the main Agent's communication endpoint."""

from mcp.types import ToolAnnotations

from entity.constant import INTERAGENT_ENSURE_ENDPOINT_TOOL
from entity.puretype import EnsureEndpointResult, SessionReferenceRequest
from gateway.interagent.context import InteragentToolContext
from gateway.interagent.tool import InteragentTool


class EnsureCommunicationEndpoint(InteragentTool[SessionReferenceRequest, EnsureEndpointResult]):
    name = INTERAGENT_ENSURE_ENDPOINT_TOOL
    description = (
        "Get or create the communication endpoint for an active main session's current main Agent. "
        "POST message or content to the returned absolute_url as given. As the sending Agent, supply "
        "sender_character_name, your own sender_session_id and sender_port (your gateway's listening "
        "port). The receiving gateway supplies the direct peer IP. HTTP 202 confirms queue acceptance."
    )
    input_model = SessionReferenceRequest
    output_model = EnsureEndpointResult
    annotations = ToolAnnotations(
        readOnlyHint=False, idempotentHint=True, destructiveHint=False, openWorldHint=False,
    )

    async def handle(self, context: InteragentToolContext, request: SessionReferenceRequest) -> EnsureEndpointResult:
        info, created = context.dynamic_endpoints.ensure_main_endpoint(request.session_id)
        return EnsureEndpointResult(
            session_id=request.session_id, endpoint=context.project_endpoint(info), created=created,
        )


tool = EnsureCommunicationEndpoint()
