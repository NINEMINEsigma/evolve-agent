"""Create an ordinary main session with fixed YOLO approval."""

from mcp.types import ToolAnnotations

from entity.constant import INTERAGENT_CREATE_SESSION_TOOL
from entity.puretype import CreateSessionRequest, CreateSessionResult
from gateway.interagent.context import InteragentToolContext
from gateway.interagent.tool import InteragentTool
from gateway.session_lifecycle import create_main_session


class CreateSession(InteragentTool[CreateSessionRequest, CreateSessionResult]):
    name = INTERAGENT_CREATE_SESSION_TOOL
    description = (
        "Create an ordinary main session with YOLO approval and return its ID and communication endpoint. "
        "Optionally select an exact llm_profile_name and archived source session IDs. Omitted or null "
        "llm_profile_name uses the globally most recently used Profile, even when inheriting sources. "
        "Missing or unavailable default configuration permits creation but subsequent replies can fail; "
        "read saved system errors with ReadSession. Inheritance reuses manual merge behavior. "
        "No first message is sent: POST separately to endpoint.absolute_url; HTTP 202 confirms queue "
        "acceptance only. Each call creates a new session. Failure or timeout can follow a partial "
        "commit; query ListSessions before retrying and reuse EnsureCommunicationEndpoint for a known ID."
    )
    input_model = CreateSessionRequest
    output_model = CreateSessionResult
    annotations = ToolAnnotations(
        readOnlyHint=False, idempotentHint=False, destructiveHint=False, openWorldHint=False,
    )

    async def handle(self, context: InteragentToolContext, request: CreateSessionRequest) -> CreateSessionResult:
        created = await create_main_session(
            context.gateway, llm_profile_name=request.llm_profile_name, sources=request.sources,
        )
        endpoint, _ = context.dynamic_endpoints.ensure_main_endpoint(created.session_id)
        return CreateSessionResult(
            session_id=created.session_id, llm_profile_name=created.llm_profile_name,
            approval_mode="yolo", parents=created.parents, endpoint=context.project_endpoint(endpoint),
        )


tool = CreateSession()
