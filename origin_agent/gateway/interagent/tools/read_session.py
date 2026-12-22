"""Read the current main-session dialogue without serializing raw History."""

from entity.constant import INTERAGENT_READ_SESSION_TOOL
from entity.puretype import SessionConversationPage, SessionConversationRequest
from entry.session_conversation import read_session_conversation
from gateway.interagent.context import InteragentToolContext
from gateway.interagent.tool import InteragentTool


class ReadSession(InteragentTool[SessionConversationRequest, SessionConversationPage]):
    name = INTERAGENT_READ_SESSION_TOOL
    description = (
        "Read a page of an active or archived main session's dialogue bodies, saved system status/error "
        "messages and embedded user inputs in History order. System status has role=system and "
        "character_name=null. Context extensions, including mods, tool bodies, call arguments, reasoning "
        "and model system prompts are excluded; media is represented as text placeholders. Empty or "
        "whitespace-only bodies, including tool-only assistant replies, are skipped before zero-based "
        "index assignment, counting and pagination. Restart at index=0 after upgrading from the previous "
        "counting rule. Do not reuse indices from the built-in core ReadSession. "
        "Use next_index to continue; each call reads the current History."
    )
    input_model = SessionConversationRequest
    output_model = SessionConversationPage

    async def handle(self, context: InteragentToolContext, request: SessionConversationRequest) -> SessionConversationPage:
        loop = context.session_manager.ensure_session_loop(request.session_id)
        return read_session_conversation(loop, request)


tool = ReadSession()
