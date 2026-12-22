"""Local main-session communication without MCP transport or endpoint registration."""

from __future__ import annotations

import json
from abc import abstractmethod
from typing import Any, Generic, TypeVar

from pydantic import BaseModel

from abstract.tools.tool import BaseToolSet, ToolHandlerResult, TypedTool, TypedToolExecution
from entity.constant import (
    GatewayErrorCode, InteragentErrorCode, INTERAGENT_TOOLSET_NAME, INTERAGENT_MESSAGE_SOURCE,
    INTERAGENT_SEND_MESSAGE_TOOL, INTERAGENT_CREATE_SESSION_TOOL, INTERAGENT_TERMINATE_SESSION_TOOL,
    INTERAGENT_SESSION_USAGE_TOOL, INTERAGENT_LIST_LLM_PROFILES_TOOL, INTERAGENT_READ_CONVERSATION_TOOL,
    TOOL_INTERNAL_ARG_KEYS,
)
from entity.error import SessionAccessError, SessionOperationError
from entity.puretype import (
    CreateSessionRequest, LocalCreateSessionResult, SendSessionMessageRequest, SendSessionMessageResult,
    ListLLMProfilesRequest, ListLLMProfilesResult, SessionReferenceRequest, SessionTerminationResult,
    SessionUsageResult, SessionConversationRequest, SessionConversationPage, ToolDangerLevel,
)
from entry.input_terminal import publish_directed_input
from entry.session_conversation import read_session_conversation
from gateway.session_lifecycle import create_main_session, terminate_main_session
from gateway.session_queries import get_session_usage, list_llm_profiles
from interface.gateway_system import IGatewaySystem
from interface.llm_profile_store import ILLMProfileStore
from interface.session_manager import ISessionManager
from util.tool_results import error_output, output_from_data


RequestT = TypeVar("RequestT", bound=BaseModel)


class _LocalInteragentTool(TypedTool[None], Generic[RequestT]):
    def __init__(
        self, *, name: str, request_type: type[RequestT], description: str,
        danger_level: ToolDangerLevel = ToolDangerLevel.safe,
        main_agent_only: bool = False, no_timeout: bool = False,
    ) -> None:
        self._request_type = request_type
        parameters = request_type.model_json_schema()
        if main_agent_only:
            parameters["properties"]["reason"] = {
                "type": "string", "description": "Why this operation is needed, for approval.",
            }
        super().__init__(
            state_type=type(None), name=name, toolset=INTERAGENT_TOOLSET_NAME,
            is_async=True, danger_level=danger_level, main_agent_only=main_agent_only,
            no_timeout=no_timeout,
            schema={"description": description, "parameters": parameters},
        )

    def _parse(self, arguments: dict[str, Any]) -> RequestT:
        if "reason" in arguments and not isinstance(arguments["reason"], str):
            raise ValueError("'reason' must be a string")
        return self._request_type.model_validate({
            key: value for key, value in arguments.items()
            if key not in TOOL_INTERNAL_ARG_KEYS and key != "reason"
        })

    def ensure_arguments(self, arguments: dict[str, Any]) -> dict[str, Any]:
        self._parse(arguments)
        return dict(arguments)

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        request = self._parse(execution.arguments)
        context = execution.context
        if self.main_agent_only and (
            not context.loop.is_primary_agent(context.character_name)
            or context.loop.session_id != context.session_id
            or not context.loop.is_current_session_loop()
        ):
            return ToolHandlerResult[None](output=error_output(
                "Only the current main Agent of a registered main session can perform this operation",
            ))
        if execution.cancel_requested or context.is_interrupted:
            return ToolHandlerResult[None](output=error_output("Operation cancelled before execution"))
        try:
            result = await self.run_operation(execution, request)
        except (SessionAccessError, SessionOperationError) as error:
            code = error.code.value if isinstance(error.code, (GatewayErrorCode, InteragentErrorCode)) else error.code
            details: dict[str, Any] = {"code": code, "session_id": error.session_id}
            if isinstance(error, SessionOperationError):
                if error.sources is not None:
                    details["sources"] = error.sources
                if error.profile_name is not None:
                    details["profile_name"] = error.profile_name
            return ToolHandlerResult[None](output=error_output(str(error), **details))
        return ToolHandlerResult[None](output=output_from_data(result.model_dump(mode="json")))

    @abstractmethod
    async def run_operation(self, execution: TypedToolExecution[None], request: RequestT) -> BaseModel:
        ...


class SendSessionMessageTool(_LocalInteragentTool[SendSessionMessageRequest]):
    def __init__(self) -> None:
        super().__init__(
            name=INTERAGENT_SEND_MESSAGE_TOOL, request_type=SendSessionMessageRequest,
            danger_level=ToolDangerLevel.dangerous, main_agent_only=True,
            description=(
                "Send non-blank text to the current main Agent of another active main session in this "
                "instance. Use ListSessions to obtain its session_id. No MCP connection or dynamic "
                "endpoint is needed. The sender identity and session ID come from your actual tool context. "
                "The message is visible to the receiving main Agent only and may start a reply or be "
                "consumed during an existing reply. It can trigger actions under the receiving session's "
                "own approval mode. The result acknowledges queue acceptance only, not consumption or a "
                "reply. Use ReadSessionConversation to inspect the target or ask it to send a reply "
                "using this same tool. Do not automatically resend after an uncertain result."
            ),
        )

    async def run_operation(
        self, execution: TypedToolExecution[None], request: SendSessionMessageRequest,
    ) -> SendSessionMessageResult:
        context = execution.context
        if request.session_id == context.session_id or not request.message.strip():
            raise SessionOperationError(
                InteragentErrorCode.INVALID_ARGUMENT,
                "A different target session and a non-blank message are required",
                session_id=request.session_id,
            )
        manager = context.app.get_system(ISessionManager)
        target_loop = manager.ensure_session_loop(request.session_id, writable=True)
        target = target_loop.main_agent_identity.character_name
        # 来源取自真实工具上下文，不接受模型提供的身份字段。
        source = json.dumps({
            "sender_character_name": context.character_name,
            "sender_session_id": context.session_id,
            "transport": "local",
        }, ensure_ascii=False)
        content = f"[{INTERAGENT_MESSAGE_SOURCE}]\nSource: {source}\n{request.message}"
        if execution.cancel_requested or context.is_interrupted:
            raise SessionOperationError(
                InteragentErrorCode.INVALID_ARGUMENT, "Message cancelled before queue acceptance",
                session_id=request.session_id,
            )
        sequence = publish_directed_input(
            target_loop, content,
            character_name=f"{context.character_name}@local:{context.session_id}",
            source=INTERAGENT_MESSAGE_SOURCE, target=target,
        )
        if sequence is None:
            raise SessionAccessError(
                GatewayErrorCode.SESSION_NOT_READY, request.session_id,
                "The receiving main Agent is unavailable",
            )
        return SendSessionMessageResult(session_id=request.session_id, agent_name=target, queued=True)


class CreateSessionTool(_LocalInteragentTool[CreateSessionRequest]):
    def __init__(self) -> None:
        super().__init__(
            name=INTERAGENT_CREATE_SESSION_TOOL, request_type=CreateSessionRequest,
            danger_level=ToolDangerLevel.critical, main_agent_only=True, no_timeout=True,
            description=(
                "Create a new ordinary main session in this instance with YOLO approval. Only the main "
                "Agent may call this critical operation. Optionally specify an exact llm_profile_name "
                "from ListLLMProfiles or unique archived source session IDs. An omitted or null Profile "
                "name uses the global most recent selection, including when inheriting sources. An "
                "unavailable default Profile permits creation but subsequent replies may fail. No message "
                "is sent and no communication endpoint is registered. SendSessionMessage can start the "
                "first reply. Every call creates a new session; query ListSessions before retrying after "
                "an uncertain outcome."
            ),
        )

    async def run_operation(
        self, execution: TypedToolExecution[None], request: CreateSessionRequest,
    ) -> LocalCreateSessionResult:
        created = await create_main_session(
            execution.context.app.get_system(IGatewaySystem),
            llm_profile_name=request.llm_profile_name, sources=request.sources,
        )
        return LocalCreateSessionResult(
            session_id=created.session_id, llm_profile_name=created.llm_profile_name,
            approval_mode="yolo", parents=created.parents,
        )


class TerminateSessionTool(_LocalInteragentTool[SessionReferenceRequest]):
    def __init__(self) -> None:
        super().__init__(
            name=INTERAGENT_TERMINATE_SESSION_TOOL, request_type=SessionReferenceRequest,
            danger_level=ToolDangerLevel.critical, main_agent_only=True, no_timeout=True,
            description=(
                "Stop and archive another main session in this instance, including its running reply, "
                "sub-Agents and Shell sessions. The current calling session and fixed built-in sessions "
                "cannot be terminated. History remains readable. Already archived sessions are acknowledged. "
                "Metadata warnings can accompany success; concurrent changes can reject archival after "
                "a summary was saved. An uncertain result does not prove that no operation committed."
            ),
        )

    async def run_operation(
        self, execution: TypedToolExecution[None], request: SessionReferenceRequest,
    ) -> SessionTerminationResult:
        context = execution.context
        if request.session_id == context.session_id:
            raise SessionOperationError(
                InteragentErrorCode.INVALID_ARGUMENT,
                "The current calling session cannot terminate itself through this tool",
                session_id=request.session_id,
            )
        return await terminate_main_session(context.app.get_system(IGatewaySystem), request.session_id)


class GetSessionUsageTool(_LocalInteragentTool[SessionReferenceRequest]):
    def __init__(self) -> None:
        super().__init__(
            name=INTERAGENT_SESSION_USAGE_TOOL, request_type=SessionReferenceRequest,
            description=(
                "Read the target main session's total token usage and latest per-Agent request measurements, "
                "plus current participants' context limits and models. Null means unknown; a measured zero "
                "is distinct. Supports archived sessions and may load an existing session Loop."
            ),
        )

    async def run_operation(
        self, execution: TypedToolExecution[None], request: SessionReferenceRequest,
    ) -> SessionUsageResult:
        return get_session_usage(execution.context.app.get_system(ISessionManager), request.session_id)


class ListLLMProfilesTool(_LocalInteragentTool[ListLLMProfilesRequest]):
    def __init__(self) -> None:
        super().__init__(
            name=INTERAGENT_LIST_LLM_PROFILES_TOOL, request_type=ListLLMProfilesRequest,
            description=(
                "List registered local LLM Profile names in ascending order, including incomplete "
                "configurations. Does not probe connectivity or expose credentials."
            ),
        )

    async def run_operation(
        self, execution: TypedToolExecution[None], request: ListLLMProfilesRequest,
    ) -> ListLLMProfilesResult:
        return list_llm_profiles(execution.context.app.get_system(ILLMProfileStore))


class ReadSessionConversationTool(_LocalInteragentTool[SessionConversationRequest]):
    def __init__(self) -> None:
        super().__init__(
            name=INTERAGENT_READ_CONVERSATION_TOOL, request_type=SessionConversationRequest,
            description=(
                "Read an active or archived main session's conversation bodies, including embedded "
                "user inputs and saved system status/error messages. Context extensions (including mods) "
                "are excluded. Empty or whitespace-only bodies, including tool-only assistant replies, "
                "are skipped before counting and pagination. This uses the interagent MCP ReadSession "
                "pagination: index starts at 0, length defaults to 10, and next_index is the next page "
                "position or null. Restart at index=0 after upgrading from the previous counting rule. "
                "Do not reuse indices from the core ReadSession tool. Excludes tool bodies, call arguments, "
                "reasoning and model system prompts; media is represented as text placeholders. Each call "
                "reads current History and may load an existing session Loop."
            ),
        )

    async def run_operation(
        self, execution: TypedToolExecution[None], request: SessionConversationRequest,
    ) -> SessionConversationPage:
        loop = execution.context.app.get_system(ISessionManager).ensure_session_loop(request.session_id)
        return read_session_conversation(loop, request)


TOOLSET = BaseToolSet(name=INTERAGENT_TOOLSET_NAME, tools=(
    SendSessionMessageTool(), CreateSessionTool(), TerminateSessionTool(),
    GetSessionUsageTool(), ListLLMProfilesTool(), ReadSessionConversationTool(),
))
