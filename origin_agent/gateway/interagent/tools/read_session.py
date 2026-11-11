"""Read the current main-session dialogue without serializing raw History."""

from entity.constant import INTERAGENT_READ_SESSION_TOOL
from entity.puretype import SessionConversationPage, SessionConversationRequest
from entry.session_conversation import read_session_conversation
from gateway.interagent.context import InteragentToolContext
from gateway.interagent.tool import InteragentTool


class ReadSession(InteragentTool[SessionConversationRequest, SessionConversationPage]):
    name = INTERAGENT_READ_SESSION_TOOL
    description = (
        "Read a page of an active or archived main session's dialogue. The zero-based index counts "
        "top-level user and assistant messages and each embedded user input in History order, "
        "so it can differ from the built-in ReadSession index. Tool bodies, call arguments and "
        "reasoning are excluded; media is represented as text placeholders. "
        "Use next_index to continue; each call reads the current History."
    )
    input_model = SessionConversationRequest
    output_model = SessionConversationPage

    async def handle(self, context: InteragentToolContext, request: SessionConversationRequest) -> SessionConversationPage:
        loop = context.session_manager.ensure_session_loop(request.session_id)
        return read_session_conversation(loop, request)


tool = ReadSession()
