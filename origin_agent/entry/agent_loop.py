"""Unified Agent Loop — one concrete execution unit for all session kinds.

Main sessions load all available Agents and execute the shared-History serial
cascade. Ordinary sub-sessions and temporary sub-Agents reuse the same class
with a single-Agent roster, independent History/Inbox and explicit behavior
fields (danger-level cap, prompt mode, input wait, persistence, approval).

Lifecycle differences are expressed by injected collaborators (SessionManager,
LoopSessionManager, SubAgentOrchestrator) and explicit configuration fields,
never by Loop subclasses or ``Loop`` mode enums.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time as _time_module
import uuid
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Iterator, Literal, TYPE_CHECKING

from abstract.tools.tool import BaseTool, ToolExecution
from entity.constant import (
    ALL_AGENTS_CHARACTER_REF_NAME,
    ApplicationState,
    CONTEXT_USAGE_REMINDER_SOURCE,
    CONTEXT_LIMIT_METADATA_FAILURE_STATUS,
    CONTEXT_LIMIT_ROTATION_FINISHED_STATUS,
    CONTEXT_LIMIT_ROTATION_STARTED_STATUS,
    DEFAULT_MAIN_AGENT_CHARACTER_NAME,
    DYNAMIC_ENDPOINT_TARGET_UNAVAILABLE_STATUS,
    DYNAMIC_SANDBOX_MANAGEMENT_TOOL_NAMES,
    INPUT_TARGETS_EMPTY_STATUS,
    INPUT_TARGETS_UNAVAILABLE_STATUS,
    LOG_PREVIEW_CHARS,
    DREAM_MEMORY_REVIEW_TOOL_NAMES,
    MULTI_AGENT_MAX_CASCADE_DEPTH,
    USER_CHARACTER_NAME,
)
from entity.constant.tools import DEFAULT_LOADED_TOOLSET_NAME
from entity.error import (
    ApplicationStoppingError,
    HistoryMediaConflictError,
    HistoryMediaNotFoundError,
    HistoryPersistenceError,
    IncompatibleHistoryError,
    LifecycleFailure,
    MainAgentIdentityConflictError,
    MetadataGenerationError,
    ModalityForwardUnavailableError,
    RegenerationFailedError,
    RegenerationInterruptedError,
    SubAgentPresentationError,
    TokenUsageStorageError,
)
from entity.gentype import RefWrapper
from entity.history_type import (
    HISTORY_KEY,
    AssistantReplyMessage,
    ContextExtensionBlock,
    EmbeddedUserMessage,
    FormalBlock,
    History,
    HistoryMessage,
    ReplyBodyPart,
    ReplyPart,
    StructuredDataBlock,
    ToolResultMessage,
    UserMessage as HistoryUserMessage,
    index_tool_pairs,
)
from entity.puretype import (
    AgentContextLimit,
    AgentContextUsage,
    AgentOutputEvent,
    AgentProfile,
    AgentRequestSnapshot,
    AgentResponse,
    ApprovalDecisionOutput,
    ApprovalResult,
    AssistantMessageOutput,
    ContextLimitAction,
    ContextLimitMode,
    GoalMutationGuard,
    HistoryRowLink,
    HistoryUpdatedOutput,
    InputDelivery,
    LLMProfile,
    LoopContinuationState,
    MainAgentIdentity,
    MainAgentRequestSnapshot,
    MainSessionActivityPhase,
    MainSessionActivitySnapshot,
    MainSessionActivitySource,
    MainSessionInterruptResult,
    MediaPolicy,
    MessageContent,
    MessageHookDefinition,
    MessageMetrics,
    QueuedMessage,
    Role,
    SessionHistoryPageResponse,
    SessionHistoryResourcesResponse,
    SessionHistoryRowKind,
    SessionHistorySkeletonResponse,
    SessionMediaListResponse,
    SessionMediaUpdateResponse,
    SessionMessageDeletionResult,
    SessionMessageEditResult,
    SessionMessageEntry,
    SessionRegenerateResult,
    SessionStatus,
    SessionTerminationResult,
    SessionToolResources,
    ShutdownInputReport,
    StreamDeltaOutput,
    StreamDoneOutput,
    SubAgentApprovalDecisionResult,
    SubAgentFeedback,
    SubAgentFeedbackDelivery,
    SubAgentPendingApproval,
    SubAgentReplyWait,
    SubAgentStateOutput,
    SubRuntimeContext,
    SystemMessageOutput,
    ToolCallOutput,
    ToolCallRequest,
    ToolDangerLevel,
    TOOL_DANGER_LEVEL_ORDER as _TOOL_DANGER_LEVEL_ORDER,
    TokenUsageRecord,
    Usage,
    UsageUpdateOutput,
    UserMessageOutput,
)
from entity.puretype_after import (
    CancelInput,
    ContinuationInput,
    ControlInputEvent,
    DisgustInput,
    InboxMessageInput,
    InterruptInput,
    LLMResponse,
    QueuedMessageInput,
    RegenerateInput,
    ReservedToolInputs,
    ResumeInput,
    WorkerResult,
)
from interface.agent_input import IAgentInputTerminal
from interface.agent_interaction import IAgentInteraction
from interface.agent_output import IAgentOutputTerminal
from interface.agentspace_service import IAgentspaceService
from interface.filesystem import IFileSystem
from interface.history_persistence import IHistoryPersistenceSystem
from interface.llm_profile_store import ILLMProfileStore
from interface.runtime_system import IRuntimeSystem
from interface.sandbox import ISandbox
from interface.session_manager import ISessionManager
from interface.shell_manager import IShellManager
from interface.tool_registry import IToolRegistry
from entry.agent_support.messages import (
    collect_all_hooks_context,
    collect_hook_system_prompts,
    extend_summary_message_context,
    load_message_hooks,
)
from entry.agent_support.multimodal import (
    blocks_from_dicts,
    content_to_text,
    message_body_text,
    project_message_display_content,
    summarize_message_for_log,
)
from entry.base_agent_loop import (
    Inbox,
    IMainSessionLoop,
    ToolContext,
    _serialize_message_entry,
)
from entry.input_terminal import AgentInputTerminal
from entry.output_terminal import AgentOutputTerminal
from entry.context_budget import is_session_context_over_limit
from entry.context_compression import compress_main_session_history
from entry.context_usage_reminder import ContextUsageReminderListener
from entry.dream_memory import (
    is_dream_memory_response_complete,
    observe_dream_memory_round,
    observe_incomplete_round,
    observe_user_replacement,
    review_dream_memory,
)
from entry.history_media import (
    build_media_history_candidate,
    count_history_media,
    ensure_history_media_identity,
    find_history_media,
    project_history_media,
    project_media_item,
    reuse_unchanged_media_blocks,
)
from entry.history_projection import (
    has_visible_history_message_row,
    history_row_id,
)
from entry.input_routing import directed_input_target, parse_routing_tags, routing_text_from_content
from entry.stream_consumer import StreamConsumer, report_stream_failure
from entry.stream_history_link import emit_history_links, emit_stream_history_link, tool_card_live_id
from entry.tool_executor import ToolExecutor, cancel_tool_wait
from entry.tool_pairing import interrupted_tool_result
from entry.tool_post_dispatch import PreparedToolResult, ToolPostprocessor, prepare_tool_result
from entry.session_message_queue import SessionMessageQueue, activity_source_for_items
from llm_clients.context import AgentHistoryContext
from llm_clients.message_view import message_suffixes
from subagent.feedback_projection import project_subagent_user_feedback
from system.lifecycle import requires_lifecycle_propagation
from system.llm_clients import LLMClientScope
from system.session_store import SessionStore
from system.templates import read_template
from util.assistant_content import build_reply_parts, reply_display_parts, reply_reasoning_text
from util.message_content import (
    content_blocks_to_plain_text,
    message_body,
    message_to_plain_text,
    parse_content_blocks,
    single_text_block_text,
    text_content_blocks,
)
from util.time_format import format_unix_milliseconds
from util.tool_results import error_output, make_tool_result_message, output_from_data

if TYPE_CHECKING:
    from entity.puretype_after import SessionExportHistorySource
    from entry.tool_post_dispatch import ToolInputInjector
    from system.application import Application as ApplicationType
    from system.context import RuntimeContext

logger = logging.getLogger(__name__)

SUB_MESSAGE_SEPARATOR = "[Sub Session Message]"


def _user_message_template(
    user_name: str,
    message_type: str,
    co_recipients: list[str] | None,
) -> str:
    template_map = {
        "direct": "subagent/user_message_direct.txt",
        "overheard": "subagent/user_message_overheard.txt",
        "user_direct": "subagent/user_message_user_direct.txt",
    }
    template_name = template_map.get(message_type)
    if template_name is None:
        raise ValueError(f"Unknown message_type: {message_type}")
    template = read_template(template_name)
    co_str = (
        f"\n\n(This message is also shared with: {', '.join(co_recipients)}.)"
        if co_recipients else ""
    )
    return template.replace("{{user_name}}", user_name).replace("{{co_recipients_suffix}}", co_str)


def format_user_message(
    user_name: str,
    message_type: str,
    content: str,
    co_recipients: list[str] | None = None,
) -> str:
    """Render sender context for a plain-text message."""
    return _user_message_template(user_name, message_type, co_recipients).replace("{{content}}", content)


def format_user_message_blocks(
    user_name: str,
    message_type: str,
    content: list[FormalBlock],
    co_recipients: list[str] | None = None,
) -> list[FormalBlock]:
    """Wrap formal content without flattening it or sharing blocks across recipients."""
    text = single_text_block_text(content)
    if text is not None or not content:
        return text_content_blocks(format_user_message(user_name, message_type, text or "", co_recipients))
    template = _user_message_template(user_name, message_type, co_recipients)
    prefix, marker, suffix = template.partition("{{content}}")
    if not marker or marker in suffix:
        raise ValueError("Sub-agent message template requires exactly one content placeholder")
    return [
        *text_content_blocks(prefix),
        *(block.model_copy(deep=True) for block in content),
        *text_content_blocks(suffix),
    ]


class PendingToolCall:
    """挂起的工具调用条目。"""

    def __init__(self, tool_call: ToolCallRequest) -> None:
        self.tool_call_id: str = tool_call.id
        self.name: str = tool_call.name
        self.arguments: dict[str, Any] = dict(tool_call.arguments) if tool_call.arguments else {}
        self.result: asyncio.Future = asyncio.get_running_loop().create_future()


class AgentLoop(IMainSessionLoop):
    """Single concrete Loop implementation for every session shape."""

    def __init__(
        self,
        app: "ApplicationType",
        session_id: str,
        *,
        interaction: IAgentInteraction | None = None,
        participants: dict[str, AgentProfile] | None = None,
        main_agent_name: str | None = None,
        main_profile: LLMProfile | None = None,
        main_identity: MainAgentIdentity | None = None,
        history: History | None = None,
        history_store_dir: Path | None = None,
        session_manager: ISessionManager | None = None,
        fixed_builtin: bool = False,
        loaded_toolsets_locked: bool = False,
        loaded_toolsets: list[str] | None = None,
        # Sub-session configuration (main sessions leave these at defaults)
        subagent_context: SubRuntimeContext | None = None,
        name: str = "",
        parent_session_id: str = "",
        parent_character_agent: str = "",
        prompt_mode: Literal["child", "task"] = "child",
        max_tool_danger_level: ToolDangerLevel | None = None,
        wait_for_input: bool = True,
        persist_history_on_stop: bool = True,
        interactive: bool = True,
        approval_required: bool = True,
    ) -> None:
        self.session_id: str = session_id
        self.app = app
        runtime = app.get_system(IRuntimeSystem)
        self._inbox: Inbox = Inbox(runtime)
        self._output_terminal: AgentOutputTerminal = AgentOutputTerminal()
        self._interaction: IAgentInteraction | None = interaction
        self._cancel_event: asyncio.Event = asyncio.Event()
        self._disgust_event: asyncio.Event = asyncio.Event()
        self._message_hooks_cache: list[MessageHookDefinition] | None = None
        self._history: History = history if history is not None else History()
        self._session_export_instance_id = uuid.uuid4().hex
        self._session_export_epoch = 0
        self._session_store: SessionStore | None = None
        self._token_record: TokenUsageRecord = TokenUsageRecord()
        self._token_record_loaded = False
        self._context_usage_reminder = ContextUsageReminderListener()
        self._session_manager: ISessionManager | None = session_manager
        self._active_llm_profile: LLMProfile | None = main_profile
        self._processing: bool = False
        self._main_session_activity: MainSessionActivitySnapshot | None = None
        self._main_session_activity_revision: int = 0
        self._process_lock: asyncio.Lock = asyncio.Lock()
        self._message_queue: SessionMessageQueue | None = None
        self._on_round_done: Callable[[IMainSessionLoop], Awaitable[None]] | None = None
        self._agentspace_round_ids: dict[str, str] = {}
        self._loaded_toolsets: set[str] = set(loaded_toolsets or [DEFAULT_LOADED_TOOLSET_NAME])
        self._loaded_toolsets_locked: bool = bool(loaded_toolsets_locked)
        self._fixed_builtin: bool = bool(fixed_builtin)
        self._session_rotated_notify: dict[str, str] = {}
        self._lifecycle = None

        # Main-session roster and identity
        self._main_agent_name: str | None = main_agent_name
        self._participants: dict[str, AgentProfile] = dict(participants or {})
        if self._main_agent_name is not None:
            if self._main_agent_name not in self._participants:
                raise LifecycleFailure("Main Agent is absent from the participant roster")
            self._agent_names: list[str] = list(self._participants)
            self._init_round_registry()
            self._session_store = SessionStore(history_store_dir) if history_store_dir else None
            if self._active_llm_profile is None and self._session_store is not None:
                from system.session_profile_selection import resolve_saved_session_profile
                self._active_llm_profile = resolve_saved_session_profile(
                    self._session_store, session_id, app.get_system(ILLMProfileStore),
                )
            self._init_main_agent_identity(self._active_llm_profile, identity=main_identity)
            from entry.session_manager import LoopSessionManager
            self._lifecycle = LoopSessionManager(self, history_store_dir=history_store_dir)
            if history is None:
                self._lifecycle.initialize()
            self._register_history_persistence()
            self._message_queue = SessionMessageQueue(self)
        else:
            self._agent_names = [name] if name else []
            self._init_round_registry()

        # Sub-session collaborators and explicit behavior fields
        self._ctx: SubRuntimeContext | None = subagent_context
        self._name: str = name
        self._parent_session_id: str = parent_session_id
        self._parent_character_agent: str = parent_character_agent
        self._prompt_mode: Literal["child", "task"] = prompt_mode
        self._max_tool_danger_level: ToolDangerLevel | None = max_tool_danger_level
        self._wait_for_input: bool = wait_for_input
        self._persist_history_on_stop: bool = persist_history_on_stop
        self._interactive: bool = interactive
        self._approval_required: bool = approval_required
        self._cancel_cleanup_tasks: set[asyncio.Future[Any]] = set()
        self._pending_approvals: list[PendingToolCall] = []
        self._feedback_records: list[SubAgentFeedbackDelivery] = []
        self._outbox_event: asyncio.Event = asyncio.Event()
        self._last_message_from_parent: bool = True
        self._completed: bool = False
        self._terminated: bool = False
        self._round_active: bool = False
        self._reply_wait: SubAgentReplyWait = SubAgentReplyWait(waiting=False, revision=0)
        self._tool_postprocessor: ToolPostprocessor | None = None
        if self._main_agent_name is None:
            self._tool_postprocessor = ToolPostprocessor(self)
        if self._main_agent_name is not None:
            self._input_terminal: IAgentInputTerminal = AgentInputTerminal(
                self, queue=self._message_queue,
            )
        else:
            self._input_terminal = AgentInputTerminal(self, inbox=self._inbox)

    # ------------------------------------------------------------------
    # Main-session construction (all available Agents)
    # ------------------------------------------------------------------

    @classmethod
    def create_main_session(
        cls,
        app: "ApplicationType",
        session_id: str,
        *,
        history_store_dir: Path | None,
        fixed_builtin: bool = False,
        loaded_toolsets_locked: bool = False,
        loaded_toolsets: list[str] | None = None,
        session_manager: ISessionManager | None = None,
    ) -> "AgentLoop":
        from buildin_tools.multiagenttools.profile_builder import build_agent_profiles
        from subagent.profile import CharacterProfileResolver
        from system.paths import get_templates_dir
        from system.session_profile_selection import resolve_saved_session_profile
        from system.soul import read_main_agent_identity

        profile_store = app.get_system(ILLMProfileStore)
        main_profile: LLMProfile | None = None
        if history_store_dir is not None:
            main_profile = resolve_saved_session_profile(
                SessionStore(history_store_dir), session_id, profile_store,
            )
        runtime_context = app.get_system(IRuntimeSystem).context
        source_identity = read_main_agent_identity(
            runtime_context.agentspace, main_profile, owner_id=session_id, revision=0,
        )
        main_name = source_identity.character_name

        resolver = CharacterProfileResolver(app.get_system(ISandbox), profile_store)
        profiles: dict[str, Any] = {}
        profile_names: list[str] = []
        for character_profile in resolver.discover():
            if character_profile.error is not None:
                logger.warning(
                    "Skipping unavailable character profile '%s': %s",
                    character_profile.name, character_profile.error,
                )
                continue
            if character_profile.llm_profile is None:
                logger.warning(
                    "Skipping character profile '%s' without an LLM Profile", character_profile.name,
                )
                continue
            if character_profile.name in profiles:
                logger.warning(
                    "Skipping duplicate character name '%s' while loading main-session Agents",
                    character_profile.name,
                )
                continue
            if character_profile.name == main_name:
                logger.warning(
                    "Skipping character profile '%s' because its name conflicts with the main Agent",
                    character_profile.name,
                )
                continue
            profiles[character_profile.name] = character_profile
            profile_names.append(character_profile.name)

        with app.get_system(IFileSystem).open_text(
            get_templates_dir() / "multiagent" / "multi_agent_system_prompt.txt",
            "r", encoding="utf-8",
        ) as source:
            system_prompt_template = source.read()
        agent_profiles = build_agent_profiles(
            agents=[main_name, *profile_names],
            main_agent_name=main_name,
            system_prompt_template=system_prompt_template,
            profiles=profiles,
            profile_store=profile_store,
            session_id=session_id,
            skip_missing_subagent=True,
            routing_enabled=bool(profile_names),
        )
        if main_name not in agent_profiles:
            raise LifecycleFailure("Main-session roster construction lost the main Agent")
        return cls(
            app, session_id,
            participants=agent_profiles,
            main_agent_name=main_name,
            main_profile=main_profile,
            main_identity=source_identity,
            history_store_dir=history_store_dir,
            session_manager=session_manager,
            fixed_builtin=fixed_builtin,
            loaded_toolsets_locked=loaded_toolsets_locked,
            loaded_toolsets=loaded_toolsets,
        )

    # ------------------------------------------------------------------
    # Identity and participants
    # ------------------------------------------------------------------

    @property
    def is_main_session(self) -> bool:
        return self._main_agent_name is not None

    @property
    def fixed_builtin(self) -> bool:
        return self._fixed_builtin

    @property
    def loaded_toolsets_locked(self) -> bool:
        return self._loaded_toolsets_locked

    def get_agents(self) -> dict[str, AgentProfile]:
        """Read-only runtime projection of loaded Agents (never persisted)."""
        return dict(self._participants)

    def _get_main_identity_agents(self) -> list[str] | None:
        return list(self._agent_names) if self._main_agent_name is not None else None

    def _on_main_agent_identity_changing(
        self, previous: MainAgentIdentity, candidate: MainAgentIdentity,
    ) -> None:
        if self._main_agent_name is None:
            return
        name = candidate.character_name
        if name == previous.character_name:
            return
        if name in self._participants and name != self._main_agent_name:
            raise MainAgentIdentityConflictError(f"Another participant already uses {name!r}")
        from system.paths import get_templates_dir
        from util.templates import render_multi_agent_prompt

        with self.app.get_system(IFileSystem).open_text(
            get_templates_dir() / "multiagent" / "multi_agent_system_prompt.txt",
            "r", encoding="utf-8",
        ) as source:
            common = render_multi_agent_prompt(
                source.read(), name, routing_enabled=len(self._participants) > 1,
            )
        old_name = self._main_agent_name
        updated: dict[str, AgentProfile] = {}
        for key, profile in self._participants.items():
            if key == old_name:
                updated[name] = profile.model_copy(update={
                    "character_name": name, "system_prompts": [common],
                })
            else:
                updated[key] = profile
        self._participants = updated
        self._agent_names = list(updated)
        self._main_agent_name = name
        observe_incomplete_round(self.session_id)

    @property
    def main_agent_name(self) -> str | None:
        return self._main_agent_name

    @property
    def primary_agent_name(self) -> str:
        if self._main_agent_name is not None:
            return self._main_agent_name
        return self.current_character_agent

    def is_primary_agent(self, character_name: str) -> bool:
        return self._main_agent_name is not None and character_name == self._main_agent_name

    @property
    def current_character_agent(self) -> str:
        if self._main_agent_name is not None:
            return self._main_agent_name
        return self._name

    @property
    def user_character_name(self) -> str:
        if self._main_agent_name is not None:
            return USER_CHARACTER_NAME
        return self._parent_character_agent

    def get_resource_session_id(self) -> str:
        if self._main_agent_name is not None:
            return self.session_id
        return self._parent_session_id

    @property
    def parent_character_agent(self) -> str:
        return self._parent_character_agent

    def get_mod_context_characters(self) -> tuple[str, ...]:
        if self._main_agent_name is not None:
            return tuple(self._agent_names)
        return (self.current_character_agent,)

    @property
    def input_terminal(self) -> IAgentInputTerminal:
        return self._input_terminal

    @property
    def output_terminal(self) -> IAgentOutputTerminal:
        return self._output_terminal

    def set_interaction(self, interaction: IAgentInteraction) -> None:
        if self._interaction is not None:
            raise LifecycleFailure("AgentLoop interaction backend is already set")
        self._interaction = interaction

    def get_interaction(self) -> IAgentInteraction:
        if self._interaction is None:
            raise LifecycleFailure("AgentLoop has no interaction backend")
        return self._interaction

    @property
    def interaction(self) -> IAgentInteraction:
        return self.get_interaction()

    async def publish_output(self, event: AgentOutputEvent) -> None:
        await self._output_terminal.publish(event)

    # ------------------------------------------------------------------
    # Shared non-persistent loop state
    # ------------------------------------------------------------------

    def begin_agentspace_round(self, character_name: str) -> str:
        if character_name in self._agentspace_round_ids:
            raise RuntimeError(f"Agentspace round already active for {character_name!r}")
        round_id = uuid.uuid4().hex
        self._agentspace_round_ids[character_name] = round_id
        return round_id

    def current_agentspace_round(self, character_name: str) -> str:
        try:
            return self._agentspace_round_ids[character_name]
        except KeyError as exc:
            raise RuntimeError(f"No active Agentspace round for {character_name!r}") from exc

    def end_agentspace_round(self, character_name: str, round_id: str) -> None:
        current = self._agentspace_round_ids.get(character_name)
        if current is None:
            return
        if current != round_id:
            logger.warning(
                "Ignored mismatched Agentspace round release | character=%s current=%s requested=%s",
                character_name, current, round_id,
            )
            return
        try:
            self.app.get_system(IAgentspaceService).release_agent_access(round_id)
        finally:
            if self._agentspace_round_ids.get(character_name) == round_id:
                self._agentspace_round_ids.pop(character_name, None)

    def set_on_round_done(self, cb: Callable[[IMainSessionLoop], Awaitable[None]] | None) -> None:
        self._on_round_done = cb

    def get_on_round_done(self) -> Callable[[IMainSessionLoop], Awaitable[None]] | None:
        return self._on_round_done

    @property
    def history_store_dir(self) -> Path | None:
        return self._session_store.base_dir if self._session_store else None

    @property
    def session_store(self) -> SessionStore | None:
        return self._session_store

    @property
    def max_tool_turns(self) -> int:
        return self.app.get_system(IRuntimeSystem).max_tool_turns

    def set_profile(self, profile: LLMProfile | None) -> None:
        store = self.app.get_system(ILLMProfileStore)
        with store.locked():
            if profile is not None and store.get_profile(profile.name) is not profile:
                raise ValueError("Selected Profile does not belong to the current root")
            if self._session_store is not None:
                self._session_store.write_active_profile_name(
                    self.session_id, profile.name if profile is not None else "",
                )
            self._active_llm_profile = profile

    def capture_active_llm_profile(self) -> LLMProfile | None:
        store = self.app.get_system(ILLMProfileStore)
        with store.locked():
            profile = self._active_llm_profile
            return None if profile is None else store.snapshot_profile(profile)

    @property
    def active_llm_profile(self) -> LLMProfile | None:
        return self._active_llm_profile

    def set_session_manager(self, manager: ISessionManager) -> None:
        self._session_manager = manager

    @property
    def session_manager(self) -> ISessionManager | None:
        return self._session_manager

    @property
    def inbox(self) -> Inbox:
        return self._inbox

    def schedule_inbox_processing(self) -> None:
        pass

    def _flush_inbox(self) -> list[InboxMessageInput]:
        return [delivery.payload for delivery in self._inbox.pending_deliveries()]

    def _signal_cancel(self, reason: str) -> None:
        logger.info("Interrupt requested | session=%s reason=%s", self.session_id, reason)
        if self._message_queue is not None:
            self._message_queue.cancel_loop_continuations()
        self._cancel_event.set()
        if self._main_agent_name is None:
            self._inbox.wake()

    def _signal_disgust(self) -> None:
        logger.info("Disgust requested | session=%s", self.session_id)
        self._disgust_event.set()

    def consume_signal_input(self, event: CancelInput | DisgustInput) -> None:
        if isinstance(event, CancelInput):
            self._signal_cancel(event.reason)
            return
        if isinstance(event, DisgustInput):
            self._signal_disgust()
            return
        raise LifecycleFailure("Signal input requires CancelInput or DisgustInput")

    async def consume_control_input(self, event: ControlInputEvent) -> str | MainSessionInterruptResult | None:
        if isinstance(event, ResumeInput):
            if self._main_agent_name is None:
                raise LifecycleFailure("Sub-session Loops do not accept ResumeInput")
            return await self._resume_from_history()
        if isinstance(event, RegenerateInput):
            if self._main_agent_name is None:
                raise LifecycleFailure("Sub-session Loops do not accept RegenerateInput")
            return await self._process_message(
                event.content, skip_append=True,
                visible_characters=event.visible_characters,
                response_characters=event.response_characters,
                activity_source=MainSessionActivitySource.regenerate,
                activity_id=event.activity_id,
                require_tool_call=event.require_tool_call,
            )
        if isinstance(event, InterruptInput):
            return await self._execute_interrupt(event)
        if isinstance(event, ContinuationInput):
            if self._main_agent_name is None:
                raise LifecycleFailure("Sub-session Loops do not accept ContinuationInput")
            await self._resume_from_history(continuation=event.state)
            return None
        if isinstance(event, CancelInput):
            self._signal_cancel(event.reason)
            return None
        if isinstance(event, DisgustInput):
            self._signal_disgust()
            return None
        raise LifecycleFailure("Unsupported input control event")

    @property
    def cancel_event(self) -> asyncio.Event:
        return self._cancel_event

    def is_interrupted(self) -> bool:
        return self._cancel_event.is_set()

    def is_disgusted(self) -> bool:
        return self._disgust_event.is_set()

    async def _check_cancel(self) -> bool:
        return self._cancel_event.is_set()

    # ------------------------------------------------------------------
    # Toolset loading and visibility
    # ------------------------------------------------------------------

    def get_loaded_toolsets(self) -> set[str]:
        return set(self._loaded_toolsets)

    def is_toolset_loaded(self, toolset_name: str) -> bool:
        return toolset_name in self._loaded_toolsets

    def load_toolsets(self, toolset_names: list[str]) -> list[str]:
        if self._loaded_toolsets_locked:
            raise LifecycleFailure("Loaded toolsets are locked for this session")
        newly_loaded: list[str] = []
        for name in toolset_names:
            if name not in self._loaded_toolsets:
                self._loaded_toolsets.add(name)
                newly_loaded.append(name)
        if newly_loaded:
            self._persist_loaded_toolsets()
        return newly_loaded

    def _persist_loaded_toolsets(self) -> None:
        if self._main_agent_name is not None and self._session_manager is not None:
            self._session_manager.update_loaded_toolsets(
                self.session_id, sorted(self._loaded_toolsets),
            )

    def _danger_allowed(self, danger: ToolDangerLevel) -> bool:
        if self._max_tool_danger_level is None:
            return True
        allowed = _TOOL_DANGER_LEVEL_ORDER.index(self._max_tool_danger_level)
        return _TOOL_DANGER_LEVEL_ORDER.index(danger) <= allowed

    def _tool_allowed_for_actor(self, entry: BaseTool, character_name: str) -> bool:
        if not self._danger_allowed(entry.danger_level):
            return False
        if entry.main_agent_only and not self.is_primary_agent(character_name):
            return False
        if (not self.is_primary_agent(character_name)
                and entry.name in DYNAMIC_SANDBOX_MANAGEMENT_TOOL_NAMES):
            return False
        return True

    def is_dream_memory_reviewing(self) -> bool:
        activity = self.get_main_session_activity()
        return activity is not None and activity.phase is MainSessionActivityPhase.reviewing_memory

    def _get_effective_tool_definitions(self, character_name: str | None = None) -> list[dict]:
        actor = character_name or self.current_character_agent
        registry = self.app.get_system(IToolRegistry)
        if self.is_dream_memory_reviewing():
            definitions = registry.get_definitions(DREAM_MEMORY_REVIEW_TOOL_NAMES, character_name=actor)
        else:
            definitions = registry.get_definitions_for_loaded_toolsets(self._loaded_toolsets, character_name=actor)
        result: list[dict] = []
        for definition in definitions:
            name = (definition.get("function") or {}).get("name", "")
            entry = registry.get_tool_for_actor(name, actor)
            if entry is None or not self._tool_allowed_for_actor(entry, actor):
                continue
            result.append(definition)
        return result

    def get_effective_tool_definitions(self, character_name: str | None = None) -> list[dict]:
        return self._get_effective_tool_definitions(character_name)

    # Backward-compatible name used by external helpers.
    def _get_tool_definitions(self) -> list[dict]:
        return self._get_effective_tool_definitions(self.current_character_agent)

    def get_effective_visible_tool_names(self, character_name: str | None = None) -> set[str]:
        return {
            (definition.get("function") or {}).get("name", "")
            for definition in self._get_effective_tool_definitions(character_name)
        } - {""}

    def filter_tools_for_actor(self, definitions: list[dict], character_name: str) -> list[dict]:
        registry = self.app.get_system(IToolRegistry)
        result: list[dict] = []
        for definition in definitions:
            name = (definition.get("function") or {}).get("name", "")
            entry = registry.get_tool_for_actor(name, character_name)
            if entry is not None and self._tool_allowed_for_actor(entry, character_name):
                result.append(definition)
        return result

    def _is_tool_authorized(self, name: str, character_name: str) -> bool:
        registry = self.app.get_system(IToolRegistry)
        entry = registry.get_tool_for_actor(name, character_name)
        if entry is None:
            return False
        if entry.toolset not in self._loaded_toolsets:
            return False
        if not self._tool_allowed_for_actor(entry, character_name):
            return False
        return registry.is_tool_available(entry.name)

    def is_tool_turn_limit_reached(self, turn_count: int) -> bool:
        if self._main_agent_name is not None:
            if self.app.get_system(ISessionManager).goals.is_running(self.session_id):
                return False
        return turn_count >= self.max_tool_turns

    def prepare_goal_inputs(self, items: list[InputDelivery[QueuedMessageInput]]) -> bool:
        from entity.constant.session_goals import GOAL_STALE_INPUT_MESSAGE
        valid = True
        for delivery in items:
            queued = delivery.payload.message
            ticket = queued.goal_ticket
            if ticket is not None:
                if len(items) != 1:
                    raise LifecycleFailure("Goal inputs require an isolated batch")
                if not self.app.get_system(ISessionManager).goals.accepts_ticket(self.session_id, ticket):
                    queued.content = GOAL_STALE_INPUT_MESSAGE
                    valid = False
        return valid

    def fail_active_goal(self, reason: str) -> None:
        if self._main_agent_name is not None:
            from entity.constant.session_goals import GOAL_NOTE_MAX_CHARS
            self.app.get_system(ISessionManager).goals.end_for_loop_failure(
                self.session_id, self.get_session_export_guard()[0], reason=reason[:GOAL_NOTE_MAX_CHARS],
            )

    # ------------------------------------------------------------------
    # Token usage
    # ------------------------------------------------------------------

    def _ensure_token_record_loaded(self) -> None:
        if self._token_record_loaded:
            return
        if self._session_store is not None:
            self._token_record = self._session_store.read_token_usage(self.session_id)
        self._token_record_loaded = True

    def _get_usage_character_names(self) -> tuple[str, ...]:
        if self._main_agent_name is not None:
            return tuple(self._agent_names)
        return (self.current_character_agent,)

    def get_usage_snapshot(self) -> TokenUsageRecord:
        self._ensure_token_record_loaded()
        snapshot = self._token_record.model_copy(deep=True)
        for name in self._get_usage_character_names():
            snapshot.agents.setdefault(name, None)
        return snapshot

    def get_token_usage(self) -> int:
        self._ensure_token_record_loaded()
        return self._token_record.token_usage

    def get_context_tokens(self, character_name: str | None = None) -> int:
        self._ensure_token_record_loaded()
        name = character_name if character_name is not None else (
            self.primary_agent_name if self._main_agent_name is not None
            else self.current_character_agent
        )
        context = self._token_record.agents.get(name)
        return context.prompt_tokens if context is not None else 0

    def iter_context_profiles(self) -> Iterator[tuple[str, LLMProfile | None]]:
        if self._main_agent_name is None:
            yield self.current_character_agent, self._ctx.llm_profile if self._ctx else self.capture_active_llm_profile()
            return
        yield self.primary_agent_name, self.capture_active_llm_profile()
        for name in self._agent_names:
            if name == self.primary_agent_name:
                continue
            agent = self._participants.get(name)
            if agent is not None:
                yield name, agent.llm_profile

    def collect_tool_result_reminders(
        self,
        *,
        session_id: str,
        character_name: str,
        llm_profile: LLMProfile | None,
        tool_name: str,
        tool_call_id: str,
    ) -> tuple[EmbeddedUserMessage, ...]:
        if self.is_interrupted():
            return ()
        return tuple(self._context_usage_reminder.observe_tool_result(
            session_id=session_id,
            character_name=character_name,
            prompt_tokens=self.get_context_tokens(character_name),
            llm_profile=llm_profile,
            tool_name=tool_name,
            tool_call_id=tool_call_id,
        ))

    def record_request_usage(
        self, *, session_id: str, character_name: str, usage: Usage, profile: LLMProfile,
    ) -> None:
        self._ensure_token_record_loaded()
        if session_id != self.session_id:
            raise LifecycleFailure("Request usage belongs to a different session")
        try:
            agents = self.get_usage_snapshot().agents
            agents[character_name] = AgentContextUsage(
                prompt_tokens=usage.prompt_tokens,
                max_context_tokens=profile.max_context_tokens,
                model=profile.model,
            )
            candidate = TokenUsageRecord(
                revision=self._token_record.revision + 1,
                token_usage=self._token_record.token_usage + usage.total_tokens,
                agents=agents,
            )
        except Exception as exc:
            raise TokenUsageStorageError(session_id, "write", exc) from exc
        if self._session_store is not None:
            self._session_store.write_token_usage(session_id, candidate)
        self._token_record = candidate

    def reset_context_tokens(self) -> None:
        self._ensure_token_record_loaded()
        try:
            candidate = TokenUsageRecord(
                revision=self._token_record.revision + 1,
                token_usage=self._token_record.token_usage,
                agents=dict.fromkeys(self.get_usage_snapshot().agents),
            )
        except Exception as exc:
            raise TokenUsageStorageError(self.session_id, "write", exc) from exc
        if self._session_store is not None:
            self._session_store.write_token_usage(self.session_id, candidate)
        self._token_record = candidate
        self._context_usage_reminder.clear()

    def adopt_token_usage(self, record: TokenUsageRecord) -> None:
        self._token_record = TokenUsageRecord.model_validate(record).model_copy(deep=True)
        self._token_record_loaded = True
        self._context_usage_reminder.clear()

    def handoff_token_usage(self, old_sid: str, new_sid: str) -> None:
        if old_sid == new_sid:
            raise ValueError("Token usage handoff requires two distinct sessions")
        self._persist_token_usage(old_sid)
        candidate = TokenUsageRecord()
        if self._session_store is not None:
            self._session_store.write_token_usage(new_sid, candidate)
        self._token_record = candidate
        self._token_record_loaded = True
        self._context_usage_reminder.clear()

    async def _push_usage_update(self, session_id: str) -> None:
        snapshot = self.get_usage_snapshot()
        await self.publish_output(UsageUpdateOutput(session_id=session_id, usage=snapshot))

    def _persist_token_usage(self, session_id: str) -> None:
        self._ensure_token_record_loaded()
        if self._session_store is None:
            return
        self._session_store.write_token_usage(session_id, self._token_record)

    # ------------------------------------------------------------------
    # History and persistence
    # ------------------------------------------------------------------

    @property
    def history(self) -> History:
        return self._history

    async def prepare_mod_context(self) -> tuple[int, ...]:
        from abstract.mods.loader import discover_mods
        from entry.mod_context import prepare_mod_replacements
        from system.mods import build_mod_render_context, get_mods_root

        snapshot = tuple(self._history.iter_messages())
        if not any(isinstance(message, HistoryUserMessage) and not message.mod_keywords_processed for message in snapshot):
            return ()
        runtime = self.app.get_system(IRuntimeSystem)
        runtime.require_running()
        if self.is_interrupted():
            raise asyncio.CancelledError
        original_history = self._history
        root = get_mods_root()
        replacements, mod_load = prepare_mod_replacements(
            snapshot, root=root, catalog=discover_mods(root),
            render_context=build_mod_render_context(runtime.context, self.get_resource_session_id()),
            characters=self.get_mod_context_characters(), mod_load=self._history.mod_load,
        )
        current_messages = tuple(self._history.iter_messages())
        if (self._history is not original_history or len(current_messages) != len(snapshot)
                or any(current is not previous for current, previous in zip(current_messages, snapshot))):
            raise RuntimeError("History changed during mod preparation")
        for item in replacements:
            if self._history.get_message(item.index) is not item.original:
                raise RuntimeError("Mod preparation message identity changed")
        changed = bool(replacements) or self._history.mod_load != mod_load
        for item in replacements:
            self._history.set_message(item.index, item.replacement)
            observe_user_replacement(self.session_id, item.original, item.replacement)
        self._history.mod_load = mod_load
        if changed:
            self.mark_history_dirty()
        if any(len(item.replacement.context_extensions) > len(item.original.context_extensions) for item in replacements):
            await self.publish_output(HistoryUpdatedOutput(session_id=self.session_id))
        return tuple(item.index for item in replacements)

    def set_session_id(self, session_id: str) -> None:
        if self.session_id != session_id:
            self._session_export_epoch += 1
            self._context_usage_reminder.clear()
        self.session_id = session_id
        if self._main_agent_name is not None and self._session_store is not None:
            self.app.get_system(IHistoryPersistenceSystem).rebind_history(
                owner=self, history=self._history, session_id=self.session_id,
                store=self._session_store, write=self._write_history_to_store,
            )

    def _register_history_persistence(self) -> None:
        if self._main_agent_name is None or self._session_store is None:
            return
        self.app.get_system(IHistoryPersistenceSystem).register_history(
            owner=self, history=self._history, session_id=self.session_id,
            store=self._session_store, write=self._write_history_to_store,
        )

    def _write_history_to_store(self, session_id: str, history: History) -> None:
        if self._session_store is None:
            raise LifecycleFailure("History persistence requires a session store")
        if ensure_history_media_identity(history):
            self._session_export_epoch += 1
        self._session_store.write_history(session_id, history)

    def release_history_persistence(self) -> None:
        """Unregister this Loop's History when it truly retires."""
        if self._main_agent_name is None or self._session_store is None:
            return
        self.app.get_system(IHistoryPersistenceSystem).unregister_history(
            owner=self, history=self._history,
        )

    def mark_history_dirty(self) -> None:
        """Record an in-memory History modification for lazy persistence."""
        self._session_export_epoch += 1
        if self._main_agent_name is not None and self._session_store is not None:
            self.app.get_system(IHistoryPersistenceSystem).mark_history_dirty(self._history)

    async def flush_history_now(self) -> None:
        """Immediately persist this Loop's History at a required boundary."""
        if self._main_agent_name is None or self._session_store is None:
            return
        await self.app.get_system(IHistoryPersistenceSystem).flush_history(self._history)

    async def flush_history_candidate(self, candidate: History) -> None:
        """Persist a validated History candidate before publishing it in memory."""
        if self._main_agent_name is None or self._session_store is None:
            raise LifecycleFailure("History candidate persistence requires a main session store")
        await self.app.get_system(IHistoryPersistenceSystem).flush_history_snapshot(
            self._history, candidate,
        )

    async def _wait_persistence(self) -> None:
        await self.app.get_system(IHistoryPersistenceSystem).wait_if_paused()

    async def commit_prefix_compression(self, session_id: str, candidate: History, *, cutoff: int) -> None:
        from entry.agent_support.history_compression import remap_prefix_message_metrics

        if session_id != self.session_id or self._session_store is None:
            raise LifecycleFailure("Prefix compression requires the current session and its store")
        message_count = self._history.count
        if type(cutoff) is not int or not 2 <= cutoff < message_count:
            raise ValueError("Prefix compression requires a safe, reducing cutoff")
        if candidate.count != message_count - cutoff + 1:
            raise ValueError("Prefix compression candidate does not match the selected cutoff")
        remapped_metrics = self._session_store.read_message_metrics(session_id)
        remapped = remap_prefix_message_metrics(remapped_metrics, cutoff=cutoff, message_count=message_count)
        await self.flush_history_candidate(candidate)
        self._history.replace_range(0, message_count, list(candidate.iter_messages()))
        self._session_export_epoch += 1
        try:
            self._session_store.write_message_metrics(session_id, remapped)
        except Exception as error:
            raise LifecycleFailure("Failed to remap compressed History message metrics") from error
        self.reset_context_tokens()

    def get_session_export_guard(self) -> tuple[str, int]:
        return self._session_export_instance_id, self._session_export_epoch

    async def capture_session_export_source(self) -> "SessionExportHistorySource":
        from entity.constant import SESSION_EXPORT_MAX_MESSAGES
        from entity.puretype_after import SessionExportHistorySource
        from entity.error import (
            SessionExportBusyError,
            SessionExportChangedError,
            SessionExportLimitError,
        )
        from entry.session_export import capture_export_messages

        guard = self.get_session_export_guard()
        session_id = self.session_id
        history = self._history

        def assert_unchanged() -> None:
            self.app.get_system(IRuntimeSystem).require_running()
            if (self.get_session_export_guard() != guard or self.session_id != session_id
                    or self._history is not history):
                raise SessionExportChangedError()
            if self.is_active() or (
                self._message_queue is not None and self._message_queue.pending_deliveries()
            ):
                raise SessionExportBusyError()

        assert_unchanged()
        if history.count > SESSION_EXPORT_MAX_MESSAGES:
            raise SessionExportLimitError("History message limit exceeded")
        messages = await capture_export_messages(tuple(history.iter_messages()), assert_unchanged)
        return SessionExportHistorySource(
            loop_instance_id=guard[0], export_epoch=guard[1],
            history_count=len(messages), fallback_character=self.current_character_agent,
            messages=messages,
        )

    def ensure_media_identity(self) -> None:
        if ensure_history_media_identity(self._history):
            self.mark_history_dirty()

    def get_session_media_count(self) -> int:
        return count_history_media(self._history)

    def get_session_media(
        self, *, offset: int, limit: int, editable: bool,
    ) -> SessionMediaListResponse:
        self.ensure_media_identity()
        return project_history_media(
            self._history, self.session_id, offset=offset, limit=limit, editable=editable,
        )

    def get_session_media_block(self, media_id: str):
        self.ensure_media_identity()
        return find_history_media(self._history, media_id).block.model_copy()

    def set_session_media_policy(
        self, media_id: str, media_policy: MediaPolicy, expected_media_policy: MediaPolicy,
    ) -> SessionMediaUpdateResponse:
        self.ensure_media_identity()
        occurrence = find_history_media(self._history, media_id)
        block = occurrence.block
        if block.media_policy != expected_media_policy:
            raise HistoryMediaConflictError("Media policy changed; refresh before retrying")
        if block.media_policy != media_policy:
            block.media_policy = media_policy
            self.mark_history_dirty()
        return SessionMediaUpdateResponse(
            session_id=self.session_id, item=project_media_item(occurrence),
        )

    def commit_media_description(
        self, expected_session_id: str, expected_history: History,
        media_id: str, description: str,
    ) -> bool:
        if not description.strip():
            raise ValueError("A verified media description must not be empty")
        if self.session_id != expected_session_id or self._history is not expected_history:
            return False
        self.ensure_media_identity()
        try:
            occurrence = find_history_media(self._history, media_id)
        except HistoryMediaNotFoundError:
            return False
        block = occurrence.block
        if block.forward_result_verified and block.forward_result_content and block.forward_result_content.strip():
            return False
        block.forward_result_content = description
        block.forward_result_verified = True
        self.mark_history_dirty()
        return True

    def store_tool_result(self, prepared: PreparedToolResult) -> int:
        if self._main_agent_name is None:
            index = self._history.add_message(prepared.message)
            if index < 0:
                prepared.abort()
                raise ValueError("Tool result has no matching call in the current History batch")
            prepared.mark_appended(index)
            for name in prepared.loaded_mod_names:
                self._history.record_mod_load(prepared.message.character_name, name)
            ensure_history_media_identity(self._history)
            self.mark_history_dirty()
            prepared.mark_persisted()
            if prepared.execution is not None:
                prepared.execution.history_index = index
                prepared.execution.result_message = prepared.message
            return index
        if self._session_store is None:
            prepared.abort()
            raise LifecycleFailure("Main session tool result requires a History store")
        try:
            index = self._history.add_message(prepared.message)
            if index < 0:
                raise ValueError("Tool result has no matching call in the current History batch")
            prepared.mark_appended(index)
            for name in prepared.loaded_mod_names:
                self._history.record_mod_load(prepared.message.character_name, name)
            ensure_history_media_identity(self._history)
            self.mark_history_dirty()
            prepared.mark_persisted()
        except BaseException:
            prepared.abort()
            raise
        if prepared.execution is not None:
            prepared.execution.history_index = index
            prepared.execution.result_message = prepared.message
        return index

    def complete_unexecuted_tool_calls(
        self,
        accepted_tool_calls: list[ToolCallRequest],
        executed_tool_call_ids: set[str],
        character_name: str,
        phase: str,
    ) -> list[ToolResultMessage]:
        from entry.tool_pairing import collect_unexecuted_tool_results

        messages = collect_unexecuted_tool_results(
            self.history, accepted_tool_calls, executed_tool_call_ids, character_name, phase,
        )
        for message in messages:
            self.store_tool_result(PreparedToolResult(message=message))
        return messages

    def _remove_last_user_message(self, session_id: str) -> None:
        del session_id
        if self._history.count > 0:
            last_msg = self._history.get_message(self._history.count - 1)
            if last_msg.role == Role.USER:
                self._history.remove_last_message()
                self.mark_history_dirty()

    def append_assistant_text(self, text: str, *, session_id: str | None = None) -> int:
        del session_id
        message = AssistantReplyMessage(
            character_name=self.current_character_agent,
            parts=build_reply_parts(text, None),
        )
        index = self._history.add_message(message)
        self.mark_history_dirty()
        return index

    def append_system_status(self, text: str, *, session_id: str | None = None) -> int:
        from entity.messages import SystemStatusMessage
        del session_id
        message = SystemStatusMessage(content=text_content_blocks(text))
        index = self._history.add_message(message)
        self.mark_history_dirty()
        return index

    async def report_context_limit_rotation_blocked(self, session_id: str, error: Exception) -> None:
        self.fail_active_goal(f"Context continuation failed: {error}")
        from entity.constant import CONTEXT_LIMIT_METADATA_FAILURE_STATUS as _STATUS
        logger.error(
            "Context-limit rotation blocked by metadata failure | session=%s error=%s",
            session_id, error, exc_info=(type(error), error, error.__traceback__),
        )
        status_text = _STATUS
        from entity.error import SessionVariableError
        if isinstance(error, MetadataGenerationError) and isinstance(error.__cause__, SessionVariableError):
            status_text = f"{status_text}\n{error}"
        self.append_system_status(status_text, session_id=session_id)
        await self.publish_output(SystemMessageOutput(session_id=session_id, content=status_text))

    def clear_session(self) -> None:
        logger.info("Clearing session | session=%s", self.session_id)
        self._context_usage_reminder.clear()
        if self._session_store is None:
            return
        session_path = self._session_store.session_dir(self.session_id)
        filesystem = self.app.get_system(IFileSystem)
        if filesystem.exists(session_path):
            filesystem.rmtree(str(session_path), ignore_errors=True)

    def freeze_inputs(self) -> None:
        if self._main_agent_name is not None:
            if self._message_queue is not None:
                self._message_queue.freeze_inputs()
        else:
            self._inbox.freeze()

    # ------------------------------------------------------------------
    # Main-session input queue and history views
    # ------------------------------------------------------------------

    def _expand_routing_names(self, names: list[str]) -> list[str]:
        expanded: list[str] = []
        for name in names:
            if name == ALL_AGENTS_CHARACTER_REF_NAME:
                candidates = list(self._agent_names) if self._main_agent_name is not None else [self.current_character_agent]
            else:
                candidates = [name]
            for candidate in candidates:
                if candidate not in expanded:
                    expanded.append(candidate)
        return expanded

    @staticmethod
    def _message_routing_text(content: MessageContent) -> str:
        return routing_text_from_content(content)

    def _resolve_user_routing(
        self,
        content: MessageContent,
        visible_characters: list[str] | None,
        response_characters: list[str] | None,
    ) -> tuple[list[str], list[str]]:
        parsed = parse_routing_tags(self._message_routing_text(content))
        if visible_characters is not None:
            visible = list(visible_characters)
        elif parsed.visible_tagged:
            visible = list(parsed.visible_characters)
        else:
            visible = list(self._agent_names)
        if response_characters is not None:
            response = list(response_characters)
        elif parsed.response_tagged:
            response = list(parsed.response_characters)
        else:
            response = [self.primary_agent_name]
        return self._expand_routing_names(visible), self._expand_routing_names(response)

    def build_queued_message(self, item: QueuedMessage) -> HistoryUserMessage:
        content = (
            blocks_from_dicts(item.content) if isinstance(item.content, list)
            else text_content_blocks(item.content)
        )
        target = directed_input_target(item)
        if target is not None:
            visible, response = [target], [target]
        else:
            visible, response = self._resolve_user_routing(
                item.content, item.visible_characters, item.response_characters,
            )
        return HistoryUserMessage(
            character_name=item.character_name,
            content=content,
            visible_characters=visible,
            response_characters=response,
            context_extensions=self._collect_hooks_context() if item.source == "ws" else [],
        )

    def _commit_input_deliveries_to_history(
        self,
        items: list[InputDelivery[QueuedMessageInput]],
    ) -> list[tuple[InputDelivery[QueuedMessageInput], HistoryUserMessage, int]]:
        queue = self._message_queue
        if queue is None or self._session_store is None:
            raise LifecycleFailure("Main session input requires a queue and History store")
        committed: list[tuple[InputDelivery[QueuedMessageInput], HistoryUserMessage, int]] = []
        for delivery in sorted(items, key=lambda item: item.sequence):
            if delivery.state.value == "persisted":
                continue
            if delivery.state.value == "appended":
                raise LifecycleFailure("Unconfirmed History append cannot be replayed")
            message = self.build_queued_message(delivery.payload.message)
            index = self._history.add_message(message)
            queue.mark_appended(delivery, index)
            self.mark_history_dirty()
            queue.mark_persisted([delivery])
            committed.append((delivery, message, index))
        return committed

    async def _emit_committed_input_deliveries(
        self,
        committed: list[tuple[InputDelivery[QueuedMessageInput], HistoryUserMessage, int]],
    ) -> None:
        for delivery, message, index in committed:
            queued = delivery.payload.message
            fixed, dynamic = message_suffixes(message)
            await self.publish_output(UserMessageOutput(
                session_id=self.session_id,
                content=queued.content,
                character_name=message.character_name or USER_CHARACTER_NAME,
                message_index=index,
                visible_characters=message.visible_characters,
                response_characters=message.response_characters,
                client_message_id=queued.client_message_id,
                message_suffix=fixed or None,
                dynamic_message_suffix=dynamic or None,
            ))

    async def _commit_input_deliveries(
        self, items: list[InputDelivery[QueuedMessageInput]],
    ) -> list[tuple[InputDelivery[QueuedMessageInput], HistoryUserMessage, int]]:
        committed = self._commit_input_deliveries_to_history(items)
        await self._emit_committed_input_deliveries(committed)
        return committed

    async def flush_shutdown_inputs(
        self, items: list[InputDelivery[QueuedMessageInput]],
    ) -> ShutdownInputReport:
        async with self._process_lock:
            await self._commit_input_deliveries(items)
        queue = self._message_queue
        if queue is None:
            raise LifecycleFailure("Main session input queue is missing")
        return queue.shutdown_report()

    async def flush_pending_inputs(self) -> ShutdownInputReport:
        queue = self._message_queue
        if queue is None:
            return ShutdownInputReport()
        self.freeze_inputs()
        items = queue.reserve_shutdown()
        try:
            return await self.flush_shutdown_inputs(items)
        finally:
            queue.release_shutdown(items)

    @property
    def message_queue(self) -> SessionMessageQueue | None:
        return self._message_queue

    def stop_message_queue(self) -> None:
        if self._message_queue is not None:
            self._message_queue.stop()

    def mark_queue_stopped(self) -> None:
        if self._message_queue is not None:
            self._message_queue.mark_stopped()

    def get_session_messages(self) -> list[SessionMessageEntry]:
        fallback = self.current_character_agent
        metrics_map: dict[str, dict[str, Any]] = {}
        if self._session_store is not None:
            try:
                metrics_map = self._session_store.read_message_metrics(self.session_id)
            except Exception:
                logger.warning("Failed to read message metrics for session=%s", self.session_id, exc_info=True)
        result = []
        for index, msg in enumerate(self._history.iter_messages()):
            m_data = metrics_map.get(str(index))
            m = MessageMetrics.model_validate(m_data) if m_data else None
            result.append(_serialize_message_entry(msg, index, fallback_character=fallback, metrics=m))
        return result

    def get_session_history_skeleton(self, start_index: int = 0) -> SessionHistorySkeletonResponse:
        from entry.history_projection import project_history_skeleton, project_skeleton_links

        messages = list(self._history.iter_messages())
        history_count = len(messages)
        if start_index < 0 or start_index > history_count:
            raise ValueError("start_index out of range")
        rows = project_history_skeleton(messages, self.current_character_agent, start_index=start_index)
        return SessionHistorySkeletonResponse(
            session_id=self.session_id, start_index=start_index, history_count=history_count,
            row_count=len(rows), rows=rows,
            live_history_links=project_skeleton_links(messages, rows),
        )

    def get_session_history_page(self, start_index: int, limit: int) -> SessionHistoryPageResponse:
        from entry.history_projection import project_history_content_rows

        messages = list(self._history.iter_messages())
        history_count = len(messages)
        if start_index < 0:
            raise ValueError("start_index must be >= 0")
        if limit < 1:
            raise ValueError("limit must be >= 1")
        if start_index >= history_count:
            return SessionHistoryPageResponse(
                session_id=self.session_id, start_index=start_index, end_index=start_index,
                history_count=history_count, rows=[],
            )
        end_index = min(history_count, start_index + limit)
        metrics_map: dict[int, MessageMetrics] = {}
        if self._session_store is not None:
            try:
                raw_metrics_map = self._session_store.read_message_metrics(self.session_id)
                for raw_index, raw_metrics in raw_metrics_map.items():
                    try:
                        metrics_map[int(raw_index)] = MessageMetrics.model_validate(raw_metrics)
                    except (TypeError, ValueError):
                        logger.warning("Invalid message metrics index=%s for session=%s", raw_index, self.session_id)
            except Exception:
                logger.warning("Failed to read message metrics for session=%s", self.session_id, exc_info=True)
        rows = project_history_content_rows(messages, start_index, end_index, self.current_character_agent, metrics_map)
        return SessionHistoryPageResponse(
            session_id=self.session_id, start_index=start_index, end_index=end_index,
            history_count=history_count, rows=rows,
        )

    def get_session_history_resources(self) -> SessionHistoryResourcesResponse:
        from entry.history_projection import project_history_resources

        return project_history_resources(list(self._history.iter_messages()), self.session_id)

    def edit_session_message(
        self, index: int, content: str | list[dict[str, Any]] | None = None,
        visible_characters: list[str] | None = None,
    ) -> SessionMessageEditResult:
        from entity.history_type import CharacterConversationMessage, ExtensionMode
        logger.info("Edit message | session=%s index=%d", self.session_id, index)
        if index < 0 or index >= self._history.count:
            return SessionMessageEditResult(updated=False, session_id=self.session_id, error="message index out of range")
        msg = self._history.get_message(index)
        if not isinstance(msg, CharacterConversationMessage):
            return SessionMessageEditResult(updated=False, session_id=self.session_id, error="message type not editable")
        updates: dict[str, Any] = {}
        if content is not None:
            old_body = message_body(msg)
            replacement_blocks = blocks_from_dicts(content) if isinstance(content, list) else text_content_blocks(content)
            if isinstance(old_body, list):
                replacement_blocks = reuse_unchanged_media_blocks(old_body, replacement_blocks)
            if isinstance(msg, AssistantReplyMessage):
                parts = build_reply_parts("", reply_reasoning_text(msg.parts))
                if replacement_blocks:
                    parts.append(ReplyBodyPart(blocks=replacement_blocks))
                parts.extend(msg.get_tool_calls())
                updates.update(parts=parts, source=None, presentation=None)
            else:
                updates["content"] = replacement_blocks
        if visible_characters is not None:
            updates["visible_characters"] = visible_characters
        if isinstance(msg, HistoryUserMessage):
            updates["mod_keywords_processed"] = False
            if visible_characters is not None:
                before = msg.visible_characters
                was_global = (before is None and msg.character_name is None) or ALL_AGENTS_CHARACTER_REF_NAME in (before or ())
                expanded = not was_global and (
                    ALL_AGENTS_CHARACTER_REF_NAME in visible_characters
                    or any(not msg.is_visible_to(name) for name in visible_characters)
                )
                if expanded:
                    updates["context_extensions"] = [
                        extension for extension in msg.context_extensions if extension.mode is not ExtensionMode.Mod
                    ]
        updated_msg = msg.model_copy(update=updates)
        candidate_messages = list(self._history.iter_messages())
        candidate_messages[index] = updated_msg
        candidate = self._history.model_copy(update={"messages": candidate_messages})
        ensure_history_media_identity(candidate)
        self._history.replace_range(0, self._history.count, list(candidate.iter_messages()))
        self.mark_history_dirty()
        self.reset_context_tokens()
        return SessionMessageEditResult(
            updated=True, session_id=self.session_id, index=index, role=msg.role.value,
            content=project_message_display_content(candidate.get_message(index)),
            visible_characters=visible_characters,
        )

    def delete_session_messages(self, count: int = 1) -> SessionMessageDeletionResult:
        if count < 1:
            return SessionMessageDeletionResult(deleted=False, session_id=self.session_id, error="count must be >= 1")
        remove_from = self._history.find_last_user_message_index(count=count)
        if remove_from is None:
            return SessionMessageDeletionResult(deleted=False, session_id=self.session_id, error="no user messages to delete")
        self._history.truncate_to(remove_from)
        self.mark_history_dirty()
        self.reset_context_tokens()
        return SessionMessageDeletionResult(deleted=True, session_id=self.session_id, remaining_count=self._history.count)

    def delete_single_message(self, index: int) -> SessionMessageDeletionResult:
        last_user_idx = self._history.find_last_user_message_index(count=1)
        if last_user_idx is None:
            return SessionMessageDeletionResult(deleted=False, session_id=self.session_id, error="no user message found")
        if index <= last_user_idx:
            return SessionMessageDeletionResult(
                deleted=False, session_id=self.session_id,
                error="can only delete messages after the last user message",
            )
        result = self._history.remove_message_with_pairing(index).model_copy(
            update={"session_id": self.session_id}
        )
        if not result.deleted:
            return result
        self.mark_history_dirty()
        self.reset_context_tokens()
        return result

    def regenerate_response(self, message_index: int | None = None) -> SessionRegenerateResult:
        logger.info("Regenerate response | session=%s message_index=%s", self.session_id, message_index)
        if message_index is not None:
            if message_index < 0 or message_index >= self._history.count:
                return SessionRegenerateResult(regenerate=False, session_id=self.session_id, error="message index out of range")
            last_user_idx = message_index
        else:
            last_user_idx = self._history.find_last_user_message_index(count=1)
            if last_user_idx is None:
                return SessionRegenerateResult(regenerate=False, session_id=self.session_id, error="no user message found")
        last_user_msg = self._history.get_message(last_user_idx)
        if not isinstance(last_user_msg, HistoryUserMessage):
            return SessionRegenerateResult(regenerate=False, session_id=self.session_id, error="target message is not a user message")
        last_user_content = content_to_text(last_user_msg.content)
        updated = last_user_msg.model_copy(update={
            "mod_keywords_processed": False,
            "context_extensions": self._collect_hooks_context(),
        })
        candidate = self._history.model_copy(update={"messages": [*tuple(self._history.iter_messages())[:last_user_idx], updated]})
        self._history.truncate_to(last_user_idx + 1)
        self._history.set_message(last_user_idx, updated)
        self.mark_history_dirty()
        self.reset_context_tokens()
        fixed, dynamic = message_suffixes(updated)
        return SessionRegenerateResult(
            regenerate=True, session_id=self.session_id, last_user_content=last_user_content,
            remaining_count=self._history.count, message_index=last_user_idx,
            message_suffix=fixed or None, dynamic_message_suffix=dynamic or None,
            visible_characters=updated.visible_characters,
            response_characters=updated.response_characters,
        )

    def get_tool_resources(self) -> SessionToolResources:
        if self._session_store is None:
            return SessionToolResources(session_id=self.session_id)
        resources = self._session_store.read_tool_resources(self.session_id)
        return SessionToolResources(
            session_id=self.session_id, task_progress=resources.get("task_progress", {}),
        )

    # -- Main-session activity snapshot ---------------------------------

    def ensure_main_session_activity(
        self, source: MainSessionActivitySource, *, character_name: str | None = None,
    ) -> str:
        current = self._main_session_activity
        if current is not None:
            updates: dict[str, Any] = {}
            if (current.phase == MainSessionActivityPhase.queued
                    and current.source != source
                    and current.source != MainSessionActivitySource.mixed):
                updates["source"] = MainSessionActivitySource.mixed
            if character_name and current.character_name != character_name:
                updates["character_name"] = character_name
            if updates:
                self._main_session_activity_revision += 1
                updates["revision"] = self._main_session_activity_revision
                self._main_session_activity = current.model_copy(update=updates)
            return current.activity_id
        self._session_export_epoch += 1
        self._main_session_activity_revision = 1
        activity_id = uuid.uuid4().hex
        self._main_session_activity = MainSessionActivitySnapshot(
            activity_id=activity_id, revision=self._main_session_activity_revision,
            source=source, phase=MainSessionActivityPhase.queued,
            character_name=character_name,
        )
        return activity_id

    def set_main_session_activity_phase(
        self, activity_id: str, phase: MainSessionActivityPhase, *,
        stream_id: str | None = None, character_name: str | None = None,
    ) -> None:
        current = self._main_session_activity
        if current is None or current.activity_id != activity_id:
            return
        next_character = character_name if character_name is not None else current.character_name
        if (current.phase == phase and current.stream_id == stream_id
                and current.character_name == next_character):
            return
        self._main_session_activity_revision += 1
        self._main_session_activity = current.model_copy(update={
            "revision": self._main_session_activity_revision,
            "phase": phase, "stream_id": stream_id, "character_name": next_character,
        })

    def get_main_session_activity(self) -> MainSessionActivitySnapshot | None:
        current = self._main_session_activity
        return current.model_copy(deep=True) if current is not None else None

    def finish_main_session_activity(self, activity_id: str) -> None:
        current = self._main_session_activity
        if current is None or current.activity_id != activity_id:
            return
        self._main_session_activity = None

    def is_active(self) -> bool:
        return (
            self._main_session_activity is not None or self._processing
            or (self._message_queue is not None and self._message_queue.has_loop_continuation())
        )

    def pop_session_rotated(self) -> str | None:
        if not self._session_rotated_notify:
            return None
        old_sid = next(iter(self._session_rotated_notify))
        return self._session_rotated_notify.pop(old_sid)

    def is_processing(self) -> bool:
        return self._processing

    async def terminate_session(self) -> SessionTerminationResult:
        if self._fixed_builtin:
            return SessionTerminationResult(
                terminated=False, session_id=self.session_id,
                error="Built-in fixed session cannot be terminated",
            )
        if self._lifecycle is None:
            return SessionTerminationResult(
                terminated=False, session_id=self.session_id, error="session manager not available",
            )
        return await self._lifecycle.terminate_session()

    # -- Hooks ----------------------------------------------------------

    def _load_message_hooks(self) -> list[MessageHookDefinition]:
        if self._message_hooks_cache is not None:
            return self._message_hooks_cache
        from entity.constant import Namespace
        hooks_dir: Path = self.app.get_system(ISandbox).get_base(Namespace.CUSTOM_HOOKS)
        hooks = load_message_hooks(hooks_dir, logger)
        self._message_hooks_cache = hooks
        return hooks

    def _get_workspace(self) -> str:
        return str(self.app.get_system(IRuntimeSystem).context.workspace)

    def collect_system_prompt_extensions(self) -> list[str]:
        return collect_hook_system_prompts(
            hooks=self._load_message_hooks(), session_id=self.session_id,
            workspace=self._get_workspace(),
            runtime_ctx=self.app.get_system(IRuntimeSystem).context,
        )

    def _collect_hooks_context(self, session_id: str | None = None) -> list[ContextExtensionBlock]:
        sid = session_id or self.session_id
        return collect_all_hooks_context(
            hooks=self._load_message_hooks(), session_id=sid,
            workspace=self._get_workspace(),
            runtime_ctx=self.app.get_system(IRuntimeSystem).context,
        )

    def extend_summary_message_context(self, message: HistoryUserMessage, session_id: str) -> HistoryUserMessage:
        return extend_summary_message_context(
            message, hooks=self._load_message_hooks(), session_id=session_id,
            workspace=self._get_workspace(),
            runtime_ctx=self.app.get_system(IRuntimeSystem).context,
        )

    def build_compression_summary_message(self, summary: str, *, session_id: str) -> HistoryUserMessage:
        visible = (
            [ALL_AGENTS_CHARACTER_REF_NAME]
            if self._main_agent_name is not None
            else [self.current_character_agent]
        )
        message = HistoryUserMessage(
            character_name="system",
            content=text_content_blocks(summary),
            visible_characters=visible,
        )
        return self.extend_summary_message_context(message, session_id)

    # ------------------------------------------------------------------
    # Parent-compatible public helpers
    # ------------------------------------------------------------------

    @property
    def active_max_context_tokens(self) -> int:
        profile = self.capture_active_llm_profile()
        return (profile.max_context_tokens if profile else 0) or LLMProfile().max_context_tokens

    @property
    def active_max_output_tokens(self) -> int:
        profile = self.capture_active_llm_profile()
        return (profile.max_output_tokens if profile else 0) or LLMProfile().max_output_tokens

    @property
    def last_prompt_tokens(self) -> int:
        return self.get_context_tokens(self.primary_agent_name)

    def append_history(self, session_id: str, role: Role, content: MessageContent, **kwargs: Any) -> int:
        blocks = text_content_blocks(content) if isinstance(content, str) else blocks_from_dicts(content)
        if role == Role.USER:
            message: HistoryMessage = HistoryUserMessage(
                character_name=kwargs.get("character_name") or USER_CHARACTER_NAME,
                content=blocks,
                visible_characters=kwargs.get("visible_characters") or [self.current_character_agent],
                context_extensions=kwargs.get("context_extensions") or [],
            )
        elif role == Role.ASSISTANT:
            parts = kwargs.get("reply_parts")
            if parts is None:
                parts = build_reply_parts("", kwargs.get("reasoning_content"))
                if blocks:
                    parts.append(ReplyBodyPart(blocks=blocks))
            message = AssistantReplyMessage(
                character_name=kwargs.get("character_name") or self.current_character_agent,
                parts=parts, source=kwargs.get("reply_source"),
            )
        else:
            raise ValueError("Unsupported conversation message role")
        index = self._history.add_message(message)
        self.mark_history_dirty()
        return index

    def remove_last_user_message(self, session_id: str) -> None:
        self._remove_last_user_message(session_id)

    def build_inherited_context(self, old_sid: str, summary: str) -> str:
        return read_template("session_inherit.txt").replace("{{old_sid}}", old_sid).replace("{{summary}}", summary)

    def reset_history(self, session_id: str | None = None) -> None:
        if session_id is not None and session_id != self.session_id:
            raise ValueError("History reset requires the current session")
        if self._main_agent_name is not None and self._session_store is not None:
            self.app.get_system(IHistoryPersistenceSystem).unregister_history(
                owner=self, history=self._history,
            )
        self._history = History()
        self._session_export_epoch += 1
        if self._main_agent_name is not None and self._session_store is not None:
            self._register_history_persistence()
        self.mark_history_dirty()
        self.reset_context_tokens()

    def load_history(self, history: History, *, session_id: str | None = None) -> None:
        target_session_id = session_id or self.session_id
        if self._main_agent_name is not None and self._session_store is not None:
            persistence = self.app.get_system(IHistoryPersistenceSystem)
            persistence.unregister_history(owner=self, history=self._history)
        self._history = history
        self._session_export_epoch += 1
        if self._main_agent_name is not None and self._session_store is not None:
            self.app.get_system(IHistoryPersistenceSystem).register_history(
                owner=self, history=history, session_id=target_session_id,
                store=self._session_store, write=self._write_history_to_store,
            )

    def _load_history_from_disk(self, session_id: str) -> History:
        if self._session_store is None:
            return History()
        try:
            history = self._session_store.read_history(session_id)
            return history if history is not None else History()
        except Exception:
            logger.exception("Failed to load history for session %s", session_id)
            return History()

    async def _emit_persisted_system_status(self, session_id: str, text: str) -> int:
        self.fail_active_goal(text)
        index = self.append_system_status(text, session_id=session_id)
        await self.publish_output(SystemMessageOutput(
            session_id=session_id, content=text,
            history_index=index, is_system_status=True,
        ))
        return index

    def get_all_tool_stats(self) -> dict[str, dict[str, int]]:
        return {}

    # ------------------------------------------------------------------
    # Main-session routing and cascade
    # ------------------------------------------------------------------

    async def _append_user_message(
        self,
        content: MessageContent,
        *,
        display_content: MessageContent | None = None,
        character_name: str = USER_CHARACTER_NAME,
        visible_characters: list[str] | None = None,
        response_characters: list[str] | None = None,
        client_message_id: str | None = None,
        **kwargs: Any,
    ) -> int:
        if self._main_agent_name is None:
            index = self._append_user_blocks(parse_content_blocks(content), USER_CHARACTER_NAME)
            await self._emit_user_feedback(index)
            return index
        raw_content = content if isinstance(content, (str, list)) else str(content)
        visible, response = self._resolve_user_routing(
            raw_content, visible_characters, response_characters,
        )
        blocks = blocks_from_dicts(raw_content) if isinstance(raw_content, list) else text_content_blocks(raw_content)
        msg = HistoryUserMessage(
            character_name=character_name,
            content=blocks,
            visible_characters=visible,
            response_characters=response,
            context_extensions=self._collect_hooks_context(),
        )
        fixed, dynamic = message_suffixes(msg)
        idx = self._history.add_message(msg)
        self.mark_history_dirty()
        await self.publish_output(UserMessageOutput(
            session_id=self.session_id,
            content=display_content if display_content is not None else (
                raw_content if isinstance(raw_content, str) else content
            ),
            character_name=character_name,
            message_index=idx,
            visible_characters=visible,
            response_characters=response,
            client_message_id=client_message_id,
            message_suffix=fixed or None,
            dynamic_message_suffix=dynamic or None,
        ))
        return idx

    def can_respond_as(self, character_name: str) -> bool:
        if self._main_agent_name is None:
            return False
        if character_name not in self._participants:
            return False
        return character_name == self._main_agent_name or bool(
            self._get_available_subagents([character_name])
        )

    def get_tool_input_injector(self, *, character_name: str) -> "ToolInputInjector | None":
        if self._message_queue is None:
            return None
        return self._message_queue.new_tool_reservation(character_name=character_name)

    async def _handle_context_limit(self) -> ContextLimitAction:
        await self._wait_persistence()
        self.app.get_system(IRuntimeSystem).require_running()
        if self.is_interrupted() or not self.is_current_session_loop():
            return ContextLimitAction.STOP
        mode = self.app.get_system(ISessionManager).get_context_limit_state(self.session_id).mode
        if mode is ContextLimitMode.ROTATE:
            return ContextLimitAction.ROTATE
        compressed = await compress_main_session_history(self, session_id=self.session_id)
        return ContextLimitAction.CONTINUE if compressed else ContextLimitAction.STOP

    async def _check_worker_context_limit(
        self, character_name: str, profile: LLMProfile,
    ) -> ContextLimitAction:
        self.app.get_system(IRuntimeSystem).require_running()
        if self.is_interrupted() or not self.is_current_session_loop():
            return ContextLimitAction.STOP
        if not is_session_context_over_limit(self, request=(character_name, profile)):
            return ContextLimitAction.CONTINUE
        return await self._handle_context_limit()

    async def _rotate_session_for_context_limit(self) -> str:
        old_sid = self.session_id
        if self._lifecycle is None:
            raise LifecycleFailure("Context-limit rotation requires a session lifecycle manager")
        return await self._lifecycle.rotate_session_for_continuation(old_sid)

    async def _try_rotate_session_for_context_limit(self) -> bool:
        try:
            await self._rotate_session_for_context_limit()
            return True
        except Exception as exc:
            from entity.error import SessionMetadataError
            if not isinstance(exc, SessionMetadataError):
                raise
            await self.report_context_limit_rotation_blocked(self.session_id, exc)
            return False

    async def _process_message(
        self,
        user_message: MessageContent,
        *,
        skip_append: bool = False,
        character_name: str = USER_CHARACTER_NAME,
        visible_characters: list[str] | None = None,
        response_characters: list[str] | None = None,
        activity_source: MainSessionActivitySource = MainSessionActivitySource.other,
        activity_id: str | None = None,
        require_tool_call: bool = False,
        **kwargs: Any,
    ) -> str:
        if self._main_agent_name is None:
            raise NotImplementedError("Sub-session input uses Inbox and run()")
        self._cancel_event.clear()
        self._disgust_event.clear()
        owns_activity = activity_id is None
        active_id = activity_id or self.ensure_main_session_activity(
            activity_source, character_name=self.current_character_agent,
        )
        regenerating = activity_source is MainSessionActivitySource.regenerate
        try:
            async with self.reply_scope():
                await self._wait_persistence()
                current_task = asyncio.current_task()
                self.register_round_task(current_task)
                self._processing = True
                self.set_main_session_activity_phase(
                    active_id, MainSessionActivityPhase.preparing,
                    stream_id=None, character_name=self.current_character_agent,
                )
                try:
                    self._history.remove_unpaired_tool_calls()
                    if self._history.count:
                        self.mark_history_dirty()
                    if self.is_interrupted():
                        if regenerating:
                            raise RegenerationInterruptedError("Regeneration interrupted")
                        return ""
                    initial_main_request = self.prepare_main_agent_request()
                    await self.publish_main_agent_identity()
                    visible, response = self._resolve_user_routing(
                        user_message, visible_characters, response_characters,
                    )
                    if not skip_append:
                        await self._append_user_message(
                            user_message, character_name=character_name,
                            visible_characters=visible, response_characters=response,
                        )
                    action = await self._cascade(
                        response, activity_id=active_id,
                        require_tool_call=require_tool_call,
                        initial_main_request=initial_main_request,
                        regenerating=regenerating,
                    )
                    if regenerating:
                        if self.is_interrupted():
                            raise RegenerationInterruptedError("Regeneration interrupted")
                        if action is ContextLimitAction.STOP and self.is_current_session_loop():
                            if self.app.get_system(IRuntimeSystem).state is not ApplicationState.RUNNING:
                                raise ApplicationStoppingError("Application is shutting down")
                            raise RegenerationFailedError("Regeneration stopped before completion")
                    if not self.is_current_session_loop() or action is ContextLimitAction.STOP:
                        return ""
                    if action is ContextLimitAction.ROTATE:
                        if not await self._try_rotate_session_for_context_limit():
                            if regenerating:
                                raise RegenerationFailedError(
                                    "Could not continue regeneration after reaching the context limit"
                                )
                            return ""
                    return ""
                except asyncio.CancelledError as exc:
                    if regenerating and self.is_interrupted():
                        raise RegenerationInterruptedError("Regeneration interrupted") from exc
                    raise
                finally:
                    self._processing = False
                    self._cancel_event.clear()
                    self.unregister_round_task(current_task)
        finally:
            if owns_activity:
                self.finish_main_session_activity(active_id)

    async def consume_pending_round(self, *, reservation_id: str) -> bool:
        activity_id: str | None = None
        current_task = asyncio.current_task()
        registered = False
        try:
            async with self.reply_scope():
                await self._wait_persistence()
                items = self._message_queue.reserve_round_inputs(reservation_id=reservation_id)
                if not items:
                    return False
                require_tool_call = any(item.payload.message.require_tool_call for item in items)
                if require_tool_call and len(items) != 1:
                    raise LifecycleFailure("An input with an explicit tool mode must occupy a single-message batch")
                target = directed_input_target(items[0].payload.message)
                input_source = activity_source_for_items([item.payload for item in items])
                activity_id = self.ensure_main_session_activity(input_source)
                self.register_round_task(current_task)
                registered = True
                self._processing = True
                self.set_main_session_activity_phase(
                    activity_id, MainSessionActivityPhase.preparing,
                    stream_id=None,
                )
                try:
                    if self.app.get_system(IRuntimeSystem).state is not ApplicationState.RUNNING:
                        return True
                    sid = self.session_id
                    queue = self._message_queue
                    rotated: bool = queue.last_known_sid != sid
                    interrupted: bool = self._cancel_event.is_set()
                    self._cancel_event.clear()
                    self._disgust_event.clear()
                    self._history.remove_unpaired_tool_calls()
                    if self._history.count:
                        self.mark_history_dirty()
                    goal_input_valid = self.prepare_goal_inputs(items)
                    should_run = (
                        goal_input_valid and not rotated and not interrupted
                        and self.app.get_system(IRuntimeSystem).state is ApplicationState.RUNNING
                    )
                    selected_name = next(
                        (item.payload.message.llm_profile_name for item in reversed(items)
                         if item.payload.message.llm_profile_name is not None),
                        None,
                    )
                    selection_error: str | None = None
                    if should_run and selected_name is not None:
                        try:
                            selected = self.app.get_system(ILLMProfileStore).resolve_profile_name(selected_name)
                            self.set_profile(selected)
                        except (LookupError, ValueError) as exc:
                            logger.warning(
                                "Queued main Profile selection failed | session=%s name=%r error=%s",
                                sid, selected_name, exc,
                            )
                            selection_error = f"LLM Profile selection failed: {exc}"
                            should_run = False
                    initial_main_request: MainAgentRequestSnapshot | None = None
                    if should_run:
                        try:
                            initial_main_request = self.prepare_main_agent_request()
                        except MainAgentIdentityConflictError as error:
                            selection_error = str(error)
                            should_run = False
                    committed = await self._commit_input_deliveries(items)
                    if selection_error is not None:
                        self.fail_active_goal(selection_error)
                        await self._emit_persisted_system_status(sid, selection_error)
                    if target is not None and not self.can_respond_as(target):
                        await self.report_unavailable_directed_target(target)
                        should_run = False
                    if should_run:
                        await self.publish_main_agent_identity()
                        last_payload = items[-1].payload.message
                        if target is not None:
                            cascade_chars = [target]
                        else:
                            _, cascade_chars = self._resolve_user_routing(
                                last_payload.content,
                                last_payload.visible_characters,
                                last_payload.response_characters,
                            )
                        with observe_dream_memory_round(
                            sid,
                            enabled=(
                                self.is_main_session and input_source is MainSessionActivitySource.user_message
                                and self.app.get_system(IRuntimeSystem).context.mode == "fast"
                                and bool(committed) and len(committed) == len(items)
                                and all(
                                    delivery is item and delivery.sequence == item.sequence
                                    for (delivery, _, _), item in zip(committed, sorted(items, key=lambda item: item.sequence))
                                )
                            ),
                            initial_users=tuple(message for _, message, _ in committed),
                            primary_character=self.primary_agent_name,
                            participant_names=frozenset(self.get_agents()),
                        ) as review:
                            action = await self._cascade(
                                cascade_chars, activity_id=activity_id,
                                require_tool_call=require_tool_call,
                                required_initial_character=target,
                                initial_main_request=initial_main_request,
                                report_unavailable_initial=(target is None and last_payload.source == "ws"),
                            )
                            if action is ContextLimitAction.CONTINUE and review is not None and review.can_review():
                                await review_dream_memory(self, review, activity_id)
                        if action is ContextLimitAction.ROTATE and self.is_current_session_loop():
                            await self._try_rotate_session_for_context_limit()
                    queue.last_known_sid = self.session_id
                finally:
                    self._processing = False
                    self._cancel_event.clear()

            if (self.is_current_session_loop()
                    and self.app.get_system(IRuntimeSystem).state is ApplicationState.RUNNING):
                await self.notify_round_done()
            return True
        finally:
            if activity_id is not None:
                self.finish_main_session_activity(activity_id)
            if registered:
                self.unregister_round_task(current_task)

    async def _resume_from_history(self, *, continuation: LoopContinuationState | None = None) -> str:
        if continuation is not None and continuation.phase == "cancelled":
            return ""
        if continuation is None:
            self._cancel_event.clear()
            self._disgust_event.clear()
        activity_id = (
            continuation.activity_id if continuation is not None
            else self.ensure_main_session_activity(MainSessionActivitySource.resume)
        )
        try:
            async with self.reply_scope():
                await self._wait_persistence()
                if continuation is not None:
                    manager = self.app.get_system(ISessionManager)
                    info = manager.get(self.session_id)
                    if (continuation.phase == "cancelled" or not self.is_current_session_loop()
                            or info is None or info.status is SessionStatus.archived
                            or manager.is_session_deleting(self.session_id)):
                        return ""
                current_task = asyncio.current_task()
                self.register_round_task(current_task)
                try:
                    if continuation is not None:
                        if not self._message_queue.claim_loop_continuation(continuation):
                            return ""
                        self._cancel_event.clear()
                        self._disgust_event.clear()
                    self._processing = True
                    self.set_main_session_activity_phase(
                        activity_id, MainSessionActivityPhase.preparing, stream_id=None,
                    )
                    if continuation is not None and self.active_llm_profile is None:
                        error_text = "No LLM Profile is selected."
                        self.fail_active_goal(error_text)
                        await self._emit_persisted_system_status(self.session_id, error_text)
                        return ""
                    self._history.remove_unpaired_tool_calls()
                    if self._history.count:
                        self.mark_history_dirty()
                    try:
                        initial_main_request = self.prepare_main_agent_request()
                    except MainAgentIdentityConflictError as error:
                        if continuation is None:
                            raise
                        error_text = str(error)
                        self.fail_active_goal(error_text)
                        await self._emit_persisted_system_status(self.session_id, error_text)
                        return ""
                    await self.publish_main_agent_identity()
                    action = await self._cascade(
                        [self.primary_agent_name] if continuation is not None else list(self._agent_names),
                        activity_id=activity_id,
                        initial_main_request=initial_main_request,
                    )
                    if not self.is_current_session_loop() or action is ContextLimitAction.STOP:
                        return ""
                    if action is ContextLimitAction.ROTATE:
                        await self._try_rotate_session_for_context_limit()
                    return ""
                finally:
                    self._processing = False
                    self._cancel_event.clear()
                    self.unregister_round_task(current_task)
        finally:
            if continuation is None:
                self.finish_main_session_activity(activity_id)

    async def _consume_character_inputs(self, character_name: str) -> bool:
        reservation_id = uuid.uuid4().hex
        queue = self._message_queue
        items = queue.reserve_character_inputs(character_name, reservation_id=reservation_id)
        try:
            if not items:
                return False
            observe_incomplete_round(self.session_id)
            await self._commit_input_deliveries(items)
            return True
        finally:
            queue.release_input_reservation(reservation_id)

    def _get_available_subagents(self, characters: list[str]) -> list[str]:
        from subagent.profile import CharacterProfileResolver

        resolver = CharacterProfileResolver(
            self.app.get_system(ISandbox), self.app.get_system(ILLMProfileStore),
        )
        available_names = {
            profile.name
            for profile in resolver.discover()
            if profile.error is None and profile.llm_profile is not None
        }
        # 主 Agent 单独由 _cascade 追加；同名角色档案不得混入，名单也必须去重。
        if self._main_agent_name is not None:
            available_names.discard(self._main_agent_name)
        available = list(dict.fromkeys(c for c in characters if c in available_names))
        dropped = set(characters) - set(available)
        if self._main_agent_name is not None:
            dropped.discard(self._main_agent_name)
        if dropped:
            logger.warning(
                "Subagent profiles dropped: %s; removing from response_characters (session=%s)",
                dropped, self.session_id,
            )
        return available

    async def _cascade(
        self,
        response_characters: list[str],
        *,
        activity_id: str,
        require_tool_call: bool = False,
        required_initial_character: str | None = None,
        initial_main_request: MainAgentRequestSnapshot | None = None,
        report_unavailable_initial: bool = False,
        regenerating: bool = False,
    ) -> ContextLimitAction:
        is_contains_main_agent = self._main_agent_name in response_characters
        filtered = self._get_available_subagents(response_characters)
        if is_contains_main_agent and self._main_agent_name is not None:
            filtered.append(self._main_agent_name)
        valid_chars = list(dict.fromkeys(c for c in filtered if c in self._participants))
        invalid_chars = set(filtered) - set(valid_chars)
        if invalid_chars:
            logger.warning("Ignoring unknown response_characters: %s", invalid_chars)
        if not valid_chars or any(name not in valid_chars for name in response_characters):
            observe_incomplete_round(self.session_id)

        if report_unavailable_initial:
            unavailable = [name for name in dict.fromkeys(response_characters) if name not in valid_chars]
            if unavailable:
                text = (
                    INPUT_TARGETS_UNAVAILABLE_STATUS.format(characters=", ".join(unavailable))
                    if valid_chars else INPUT_TARGETS_EMPTY_STATUS
                )
                self.append_system_status(text, session_id=self.session_id)
                await self.publish_output(SystemMessageOutput(
                    session_id=self.session_id, content=text,
                ))
        if required_initial_character is not None and required_initial_character not in valid_chars:
            await self.report_unavailable_directed_target(required_initial_character)
            return ContextLimitAction.STOP
        if not valid_chars:
            return ContextLimitAction.CONTINUE
        try:
            await self._wait_persistence()
        except ApplicationStoppingError:
            return ContextLimitAction.STOP
        if (self.is_interrupted() or not self.is_current_session_loop()
                or self.app.get_system(IRuntimeSystem).state is not ApplicationState.RUNNING):
            return ContextLimitAction.STOP
        if is_session_context_over_limit(self):
            action = await self._handle_context_limit()
            if action is not ContextLimitAction.CONTINUE:
                return action

        queue: deque[str] = deque(valid_chars)
        pending_required_characters = set(valid_chars) if require_tool_call else set()
        step: int = 0
        max_steps: int = len(self._participants) * MULTI_AGENT_MAX_CASCADE_DEPTH
        pending_map: dict[str, set[str]] = {}
        callback_count: dict[str, int] = {}
        logger.info(
            "Cascade start (serial) | session=%s queue=%s max_steps=%d",
            self.session_id, list(queue), max_steps,
        )

        while queue and step < max_steps:
            try:
                await self._wait_persistence()
            except ApplicationStoppingError:
                return ContextLimitAction.STOP
            if self.app.get_system(IRuntimeSystem).state is not ApplicationState.RUNNING:
                return ContextLimitAction.STOP
            char = queue.popleft()
            if self.is_interrupted():
                logger.info(
                    "Cascade interrupted by user | session=%s step=%d character=%s",
                    self.session_id, step, char,
                )
                return ContextLimitAction.STOP
            if char not in self._participants:
                observe_incomplete_round(self.session_id)
                continue
            is_final = (max_steps - step) <= 3
            logger.info(
                "Cascade step | session=%s step=%d/%d character=%s final=%s queue=%s",
                self.session_id, step, max_steps, char, is_final, list(queue),
            )
            try:
                received_inputs = await self._consume_character_inputs(char)
                if self.is_interrupted() or (
                    self.app.get_system(IRuntimeSystem).state is not ApplicationState.RUNNING
                ):
                    return ContextLimitAction.STOP
                if (received_inputs or char == required_initial_character) and not self.can_respond_as(char):
                    await self.report_unavailable_directed_target(char)
                    return ContextLimitAction.STOP
                agent_requires_tool = char in pending_required_characters
                pending_required_characters.discard(char)
                initial_request: MainAgentRequestSnapshot | None = None
                if char == self._main_agent_name:
                    initial_request = initial_main_request
                    initial_main_request = None
                result = await self._run_single_agent(
                    char,
                    activity_id=activity_id,
                    is_final_round=is_final,
                    require_tool_call=agent_requires_tool,
                    required_character_name=char if received_inputs or char == required_initial_character else None,
                    initial_main_request=initial_request,
                )
            except asyncio.CancelledError:
                logger.info("Cascade cancelled | session=%s character=%s step=%d", self.session_id, char, step)
                raise
            except ApplicationStoppingError:
                return ContextLimitAction.STOP
            except Exception:
                logger.exception(
                    "Agent worker failed, cascade interrupted | session=%s character=%s step=%d",
                    self.session_id, char, step,
                )
                raise

            if result.error:
                observe_incomplete_round(self.session_id)
            if regenerating and result.error and not self.is_interrupted():
                if not result.stop_cascade:
                    self.append_system_status(result.error, session_id=self.session_id)
                raise RegenerationFailedError(result.error, history_status_written=True)
            if self.is_interrupted() or not self.is_current_session_loop() or result.stop_cascade:
                return ContextLimitAction.STOP
            if result.context_limit_action is not ContextLimitAction.CONTINUE:
                return result.context_limit_action

            if any(name not in self._participants for name in queue):
                observe_incomplete_round(self.session_id)
            queue = deque(name for name in queue if name in self._participants)
            pending_required_characters.intersection_update(self._participants)
            for initiator, pending in list(pending_map.items()):
                retired = pending - self._participants.keys()
                if initiator not in self._participants or retired:
                    observe_incomplete_round(self.session_id)
                    del pending_map[initiator]
                    callback_count.pop(initiator, None)
                    for retired_name in retired:
                        await self.report_unavailable_directed_target(retired_name)
            char = result.character_name
            if self.is_interrupted() or not self.is_current_session_loop():
                return ContextLimitAction.STOP

            parsed = result.parsed_json
            if parsed.response_tagged:
                declared_targets = self._expand_routing_names(parsed.response_characters)
                if any(name not in self._participants for name in declared_targets) or (
                    is_final and any(name != char and name in self._participants for name in declared_targets)
                ):
                    observe_incomplete_round(self.session_id)
            content_text = parsed.content
            visible = (
                self._expand_routing_names(parsed.visible_characters)
                if parsed.visible_tagged else list(self._agent_names)
            )
            if parsed.response_tagged and not is_final:
                response = self._expand_routing_names(parsed.response_characters)
                response_field: list[str] | None = response
            else:
                response = []
                response_field = None
            logger.info(
                "Agent response | session=%s character=%s step=%d content=%s visible=%s response=%s",
                self.session_id, result.character_name, step,
                content_text[:LOG_PREVIEW_CHARS], visible, response,
            )
            parts = result.reply_parts
            msg = AssistantReplyMessage(
                character_name=result.character_name,
                parts=parts if parts is not None else build_reply_parts(str(content_text), result.reasoning),
                source=result.source,
                presentation=str(content_text) if parts is not None and str(content_text) != result.raw_json else None,
                visible_characters=visible,
                response_characters=response_field,
            )
            if result.stream_id:
                msg.bind_display_stream_id(result.stream_id)
            msg_index = self._history.add_message(msg)
            self.mark_history_dirty()
            if result.last_metrics is not None and self._session_store is not None:
                try:
                    self._session_store.merge_message_metrics([(self.session_id, msg_index, result.last_metrics)])
                except Exception:
                    logger.warning(
                        "Failed to persist message metrics for session=%s", self.session_id, exc_info=True,
                    )
            if result.stream_id:
                await emit_stream_history_link(
                    self._output_terminal, self.session_id, result.stream_id, msg_index,
                    visible_characters=visible, response_characters=response_field,
                )
            profile = result.measured_request_profile
            response_over_limit = profile is not None and is_session_context_over_limit(
                self, request=(result.character_name, profile),
            )
            if response_over_limit or is_session_context_over_limit(self):
                action = await self._handle_context_limit()
                if action is not ContextLimitAction.CONTINUE:
                    return action

            if not is_final:
                if response:
                    valid_targets = {rc for rc in response if rc in self._participants and rc != char}
                    if valid_targets:
                        pending_map[char] = valid_targets
                        callback_count.setdefault(char, 0)
                for rc in response:
                    if rc not in self._participants or rc == char:
                        continue
                    if rc in queue:
                        queue.remove(rc)
                        queue.appendleft(rc)
                    else:
                        queue.append(rc)
                for initiator, pending in list(pending_map.items()):
                    pending.discard(char)
                    if not pending and callback_count.get(initiator, 0) == 0:
                        if initiator in queue:
                            queue.remove(initiator)
                        queue.appendleft(initiator)
                        callback_count[initiator] = 1
                        logger.info(
                            "Callback enqueue: %s (pending cleared) | session=%s step=%d",
                            initiator, self.session_id, step,
                        )
            step += 1

        if step >= max_steps:
            logger.warning("Cascade step limit (%d) reached for session=%s", max_steps, self.session_id)
            if queue:
                observe_incomplete_round(self.session_id)
        if any(callback_count.get(initiator, 0) == 0 for initiator in pending_map):
            observe_incomplete_round(self.session_id)
        logger.info("Cascade completed (serial) | session=%s steps=%d", self.session_id, step)
        return ContextLimitAction.CONTINUE

    async def _run_single_agent(
        self,
        character_name: str,
        *,
        activity_id: str,
        is_final_round: bool = False,
        require_tool_call: bool = False,
        required_character_name: str | None = None,
        initial_main_request: MainAgentRequestSnapshot | None = None,
    ) -> WorkerResult:
        profile = self._participants[character_name]
        is_primary_participant = character_name == self._main_agent_name

        def request_provider() -> AgentRequestSnapshot:
            nonlocal initial_main_request
            if is_primary_participant:
                if initial_main_request is not None:
                    snapshot = initial_main_request
                    initial_main_request = None
                else:
                    snapshot = self.prepare_main_agent_request()
                request_profile = snapshot.llm_profile
                request_name = snapshot.identity.character_name
                identity = snapshot.identity
                prompts = self._participants[self._main_agent_name].system_prompts
            else:
                request_profile = profile.llm_profile
                request_name = profile.character_name
                identity = None
                prompts = profile.system_prompts
            return AgentRequestSnapshot(
                character_name=request_name, llm_profile=request_profile,
                system_prompts=list(prompts), main_identity=identity, final_round=is_final_round,
            )

        round_id = self.begin_agentspace_round(character_name)
        try:
            return await self._run_participant(
                character_name,
                request_provider=request_provider,
                round_id=round_id,
                activity_id=activity_id,
                require_tool_call=require_tool_call,
                required_character_name=required_character_name,
            )
        finally:
            self.end_agentspace_round(character_name, round_id)

    # -- Single participant complete tool loop ------------------------------

    async def _run_participant(
        self,
        character_name: str,
        *,
        request_provider: Callable[[], AgentRequestSnapshot],
        round_id: str,
        activity_id: str,
        require_tool_call: bool = False,
        required_character_name: str | None = None,
    ) -> WorkerResult:
        scope = LLMClientScope(
            self.app.get_system(IRuntimeSystem), owner=f"agent:{self.session_id}:{character_name}",
        )
        turn_counter: RefWrapper[int] = RefWrapper(value=0)
        tool_executor = ToolExecutor(loop=self)
        tool_executor.set_turn_counter(turn_counter)
        stream_consumer = StreamConsumer(output_terminal=self._output_terminal, cancel_event=self._cancel_event)
        total_token_usage = 0
        last_prompt_tokens = 0
        stream_id = ""
        primary_error: BaseException | None = None
        current_character_name = character_name
        current_round_id = round_id

        async def _emit_text(text: str, stream_id_arg: str = "") -> None:
            sid_value = stream_id_arg or f"agent_{current_character_name}_{uuid.uuid4().hex[:8]}"
            if text:
                await self.publish_output(StreamDeltaOutput(
                    session_id=self.session_id, stream_id=sid_value, delta=text,
                    character_name=current_character_name,
                ))
            await self.publish_output(StreamDoneOutput(
                session_id=self.session_id, stream_id=sid_value,
                finish_reason="error", content=text,
            ))

        async def _error_result(
            error: str, raw_text: str = "", reasoning: str | None = None, stream_id_arg: str = "",
        ) -> WorkerResult:
            had_goal = (
                self._main_agent_name is not None
                and self.app.get_system(ISessionManager).goals.is_running(self.session_id)
            )
            if had_goal and not self.is_interrupted():
                self.fail_active_goal(error)
            text = f"[{current_character_name} 响应失败: {error}]"
            sid_value = stream_id_arg or f"agent_{current_character_name}_{uuid.uuid4().hex[:8]}"
            if self._main_agent_name is not None:
                self.set_main_session_activity_phase(
                    activity_id, MainSessionActivityPhase.streaming,
                    stream_id=sid_value, character_name=current_character_name,
                )
            await _emit_text(text, sid_value)
            if had_goal:
                self.append_system_status(text, session_id=self.session_id)
            return WorkerResult(
                stop_cascade=had_goal,
                error=text,
                character_name=current_character_name,
                parsed_json=AgentResponse(
                    content=text, visible_characters=[], response_characters=[], reasoning=reasoning,
                ),
                raw_json=raw_text,
                stream_id=sid_value,
                total_token_usage=total_token_usage,
                last_prompt_tokens=last_prompt_tokens,
                reasoning=reasoning,
            )

        try:
            first_request_pending = require_tool_call
            while True:
                await self._wait_persistence()
                max_tool_turns = self.max_tool_turns
                if self.is_tool_turn_limit_reached(turn_counter.value):
                    break
                self.app.get_system(IRuntimeSystem).require_running()
                try:
                    request_snapshot = request_provider()
                except MainAgentIdentityConflictError as error:
                    return await _error_result(str(error))
                await self.publish_main_agent_identity()
                if (required_character_name is not None
                        and request_snapshot.character_name != required_character_name):
                    await self.report_unavailable_directed_target(required_character_name)
                    return WorkerResult(
                        character_name=current_character_name, parsed_json=AgentResponse(),
                        stop_cascade=True,
                    )
                if request_snapshot.character_name != current_character_name:
                    self.end_agentspace_round(current_character_name, current_round_id)
                    current_character_name = request_snapshot.character_name
                    current_round_id = self.begin_agentspace_round(current_character_name)
                tools = self._get_effective_tool_definitions(current_character_name)
                await self.prepare_mod_context()
                turn = turn_counter.value
                stream_id = f"multi_{current_character_name}_{uuid.uuid4().hex[:8]}_{turn}"
                if self.is_interrupted():
                    return await _error_result("Interrupted", stream_id_arg=stream_id)
                self.set_main_session_activity_phase(
                    activity_id, MainSessionActivityPhase.waiting_first_token,
                    stream_id=stream_id, character_name=current_character_name,
                )
                try:
                    request_profile = request_snapshot.llm_profile
                    if request_profile is None:
                        return await _error_result("No LLM Profile is selected.", stream_id_arg=stream_id)
                    client = scope.get_client(request_profile)
                    context = ToolContext(
                        loop=self,
                        session_id=self.session_id,
                        round_id=current_round_id,
                        character_name=current_character_name,
                        llm_profile=request_profile,
                    )
                    source_history = self.history
                    request = AgentHistoryContext.for_agent(
                        context, main_identity=request_snapshot.main_identity,
                        role_prompts=tuple(request_snapshot.system_prompts),
                        mode="multi", final_round=request_snapshot.final_round,
                    )
                    request_requires_tool = first_request_pending
                    await client.prepare_stream_request(
                        source_history, current_character_name, request, tools=tools,
                        require_tool_call=request_requires_tool,
                    )
                except Exception as exc:
                    if requires_lifecycle_propagation(exc):
                        raise
                    logger.exception(
                        "Multimodal preprocessing failed | session=%s character=%s",
                        self.session_id, current_character_name,
                    )
                    return await _error_result(
                        f"Multimodal preprocessing failed: {exc}", stream_id_arg=stream_id,
                    )

                async def _mark_streaming(started_stream_id: str) -> None:
                    self.set_main_session_activity_phase(
                        activity_id, MainSessionActivityPhase.streaming,
                        stream_id=started_stream_id, character_name=current_character_name,
                    )

                try:
                    first_request_pending = False
                    resp, has_complete_usage = await stream_consumer.consume(
                        self.session_id, source_history, tools, stream_id,
                        character_name=current_character_name,
                        llm=client, context=request,
                        on_first_chunk=_mark_streaming,
                        require_tool_call=request_requires_tool,
                        occupied_tool_call_ids=frozenset(index_tool_pairs(tuple(source_history.iter_messages()))),
                    )
                except asyncio.CancelledError:
                    partial = stream_consumer.partial_result(finish_reason="cancelled")
                    partial_content = partial.content if partial else ""
                    partial_metrics = partial.metrics if partial else None
                    await self.publish_output(StreamDoneOutput(
                        session_id=self.session_id, stream_id=stream_id,
                        finish_reason="cancelled", content=partial_content,
                        metrics=partial_metrics,
                    ))
                    raise
                except Exception as exc:
                    if requires_lifecycle_propagation(exc):
                        raise
                    reason = report_stream_failure(
                        exc, session_id=self.session_id,
                        character_name=current_character_name, stream_id=stream_id,
                    )
                    return await _error_result(f"LLM error: {reason}", stream_id_arg=stream_id)

                if not is_dream_memory_response_complete(resp, allow_tools=True):
                    observe_incomplete_round(self.session_id)
                if has_complete_usage:
                    self.record_request_usage(
                        session_id=self.session_id, character_name=current_character_name,
                        usage=resp.usage, profile=request_profile,
                    )
                    total_token_usage += resp.usage.total_tokens
                    last_prompt_tokens = resp.usage.prompt_tokens
                    await self._push_usage_update(self.session_id)

                await self.publish_output(StreamDoneOutput(
                    session_id=self.session_id, stream_id=stream_id,
                    finish_reason=resp.finish_reason,
                    content=resp.content or "", metrics=resp.metrics,
                ))
                if resp.finish_reason == "cancelled" or self.is_interrupted():
                    return WorkerResult(
                        character_name=current_character_name, parsed_json=AgentResponse(),
                        stop_cascade=True, context_limit_action=ContextLimitAction.STOP,
                    )

                if resp.tool_calls:
                    from entry.tool_execution import accept_tool_batch
                    resp = await accept_tool_batch(
                        resp, self.app.get_system(IToolRegistry), self._output_terminal,
                        self.session_id, stream_id,
                    )
                    self.set_main_session_activity_phase(
                        activity_id, MainSessionActivityPhase.waiting_tool,
                        stream_id=None, character_name=current_character_name,
                    )
                    assistant_msg = AssistantReplyMessage(
                        character_name=current_character_name,
                        parts=resp.reply_parts if resp.reply_parts is not None else build_reply_parts(
                            resp.content, resp.reasoning_content, resp.tool_calls,
                        ),
                        visible_characters=[current_character_name], source=resp.source,
                    )
                    assistant_msg.bind_display_stream_id(stream_id)
                    msg_index = self.history.add_message(assistant_msg)
                    self.mark_history_dirty()
                    if resp.metrics is not None and self._session_store is not None:
                        try:
                            self._session_store.merge_message_metrics([(self.session_id, msg_index, resp.metrics)])
                        except Exception:
                            logger.warning(
                                "Failed to persist message metrics for session=%s",
                                self.session_id, exc_info=True,
                            )
                    tool_card_targets = {
                        tc.id: history_row_id(msg_index, SessionHistoryRowKind.tool_card, tool_index)
                        for tool_index, tc in enumerate(resp.tool_calls)
                    }
                    tool_links = [
                        HistoryRowLink(
                            live_id=tool_card_live_id(tc.id),
                            history_row_id=tool_card_targets[tc.id],
                        )
                        for tc in resp.tool_calls
                    ]
                    if has_visible_history_message_row(assistant_msg):
                        await emit_stream_history_link(
                            self._output_terminal, self.session_id, stream_id, msg_index, links=tool_links,
                        )
                    else:
                        await emit_history_links(
                            self._output_terminal, self.session_id, links=tool_links,
                        )

                    async def emit_tool_card_result_link(tool_msg: ToolResultMessage) -> None:
                        target = None
                        for current_index, message in enumerate(self.history.iter_messages()):
                            if isinstance(message, AssistantReplyMessage):
                                for tool_index, call in enumerate(message.get_tool_calls()):
                                    if call.id == tool_msg.tool_call_id:
                                        target = history_row_id(current_index, SessionHistoryRowKind.tool_card, tool_index)
                        if target is None:
                            logger.warning(
                                "Missing tool card target | session=%s tool_call_id=%s",
                                self.session_id, tool_msg.tool_call_id,
                            )
                            return
                        await emit_history_links(
                            self._output_terminal, self.session_id,
                            links=[HistoryRowLink(
                                live_id=tool_card_live_id(tool_msg.tool_call_id),
                                history_row_id=target,
                            )],
                        )

                    postprocessing = False
                    committed_tool_ids: set[str] = set()
                    stop_current_round = False
                    try:
                        executed_tool_results: list[PreparedToolResult] = []
                        for tc in resp.tool_calls:
                            await self._wait_persistence()
                            prepared = await tool_executor.execute(
                                tc, self.session_id,
                                round_id=current_round_id,
                                character_name=current_character_name,
                                llm_profile=request_profile,
                                activity_id=activity_id,
                                stream_id=stream_id,
                            )
                            tool_msg = prepared.message
                            self.store_tool_result(prepared)
                            if any(
                                message.source not in {"ws", CONTEXT_USAGE_REMINDER_SOURCE}
                                for message in tool_msg.embedded_messages
                            ):
                                observe_incomplete_round(self.session_id)
                            committed_tool_ids.add(tc.id)
                            postprocessing = True
                            effect = await tool_executor.postprocessor.after_committed(
                                prepared, self._output_terminal,
                            )
                            postprocessing = False
                            if not effect.suppress_tool_result_event:
                                await emit_tool_card_result_link(tool_msg)
                            executed_tool_results.append(prepared)
                            if effect.stop_current_round or effect.loop_replaced:
                                self.complete_unexecuted_tool_calls(
                                    resp.tool_calls, committed_tool_ids,
                                    current_character_name, "postprocess",
                                )
                                if effect.completion_message:
                                    self.append_assistant_text(effect.completion_message)
                                    await self.publish_output(AssistantMessageOutput(
                                        session_id=self.session_id,
                                        content=effect.completion_message,
                                        character_name=current_character_name,
                                    ))
                                stop_current_round = True
                                break
                        for tool_result in executed_tool_results:
                            for fu_msg in tool_result.follow_up_messages:
                                self.history.add_message(fu_msg)
                                self.mark_history_dirty()
                            tool_result.follow_up_messages.clear()
                    except asyncio.CancelledError:
                        for tool_msg in self.complete_unexecuted_tool_calls(
                            resp.tool_calls, committed_tool_ids, current_character_name, "forced",
                        ):
                            await emit_tool_card_result_link(tool_msg)
                        raise
                    except Exception as error:
                        if postprocessing or requires_lifecycle_propagation(error):
                            raise
                        logger.exception(
                            "Worker tool loop failed | session=%s character=%s turn=%d",
                            self.session_id, current_character_name, turn,
                        )
                        for tool_msg in self.complete_unexecuted_tool_calls(
                            resp.tool_calls, committed_tool_ids, current_character_name, "unexpected",
                        ):
                            await emit_tool_card_result_link(tool_msg)
                        return WorkerResult(
                            stop_cascade=True,
                            context_limit_action=ContextLimitAction.STOP,
                            character_name=current_character_name,
                            parsed_json=AgentResponse(content=""),
                            raw_json="", stream_buffer=[], stream_id=stream_id,
                            total_token_usage=total_token_usage,
                            last_prompt_tokens=last_prompt_tokens,
                            reasoning=resp.reasoning_content,
                            last_metrics=resp.metrics,
                        )
                    if (stop_current_round or self.is_interrupted() or not self.is_current_session_loop()):
                        return WorkerResult(
                            stop_cascade=True,
                            context_limit_action=ContextLimitAction.STOP,
                            character_name=current_character_name,
                            parsed_json=AgentResponse(content=""),
                            raw_json="", stream_buffer=[], stream_id=stream_id,
                            total_token_usage=total_token_usage,
                            last_prompt_tokens=last_prompt_tokens,
                            reasoning=resp.reasoning_content,
                            last_metrics=resp.metrics,
                        )
                    action = await self._check_worker_context_limit(current_character_name, request_profile)
                    if action is not ContextLimitAction.CONTINUE:
                        return WorkerResult(
                            character_name=current_character_name,
                            parsed_json=AgentResponse(),
                            stream_id=stream_id,
                            total_token_usage=total_token_usage,
                            last_prompt_tokens=last_prompt_tokens,
                            context_limit_action=action,
                            stop_cascade=action is ContextLimitAction.STOP,
                        )
                    turn_counter.value += 1
                    continue

                text = resp.content or ""
                if not text.strip():
                    return await _error_result(
                        "Empty response", raw_text=text, reasoning=resp.reasoning_content,
                        stream_id_arg=stream_id,
                    )
                parsed = parse_routing_tags(text)
                parsed.reasoning = resp.reasoning_content
                return WorkerResult(
                    character_name=current_character_name,
                    parsed_json=parsed,
                    raw_json=text,
                    reply_parts=resp.reply_parts,
                    source=resp.source,
                    stream_buffer=[],
                    stream_id=stream_id,
                    total_token_usage=total_token_usage,
                    last_prompt_tokens=last_prompt_tokens,
                    reasoning=resp.reasoning_content,
                    measured_request_profile=(
                        request_profile if has_complete_usage and resp.usage.prompt_tokens > 0 else None
                    ),
                    last_metrics=resp.metrics,
                )
            return await _error_result(
                f"Max tool turns ({max_tool_turns}) exceeded", stream_id_arg=stream_id,
            )
        except BaseException as error:
            primary_error = error
            raise
        finally:
            failures: list[BaseException] = []
            for cleanup in (
                scope.close,
                lambda: self.end_agentspace_round(current_character_name, current_round_id),
            ):
                try:
                    cleanup()
                except BaseException as error:
                    failures.append(error)
            if failures:
                if primary_error is not None:
                    failures.insert(0, primary_error)
                if len(failures) == 1:
                    raise failures[0]
                raise BaseExceptionGroup("Agent reply and cleanup failed", failures) from None

    # ------------------------------------------------------------------
    # Sub-session (ordinary and temporary) execution
    # ------------------------------------------------------------------

    def _append_user_blocks(self, content: list[FormalBlock], character_name: str) -> int:
        index = self._history.add_message(HistoryUserMessage(
            character_name=character_name,
            content=content,
            visible_characters=[self.current_character_agent],
        ))
        self.mark_history_dirty()
        return index

    async def _prepare_subagent_mod_context(self) -> None:
        for index in await self.prepare_mod_context():
            await self._emit_user_feedback(index)

    async def _append_follow_up_user(self, message: HistoryUserMessage) -> None:
        index = self.history.add_message(message)
        self.mark_history_dirty()
        await self._emit_user_feedback(index)

    @property
    def parent_session_id(self) -> str:
        return self._parent_session_id

    @property
    def interactive(self) -> bool:
        return self._interactive

    @property
    def wait_for_input(self) -> bool:
        return self._wait_for_input

    @property
    def persists_history_on_stop(self) -> bool:
        return self._persist_history_on_stop

    @property
    def completed(self) -> bool:
        return self._completed

    @property
    def terminated(self) -> bool:
        return self._terminated

    @property
    def round_active(self) -> bool:
        return self._round_active

    @property
    def feedback_event(self) -> asyncio.Event:
        return self._outbox_event

    @property
    def outbox(self) -> list[str]:
        return self.get_outbox()

    @property
    def pending_approvals_info(self) -> list[SubAgentPendingApproval]:
        return [
            SubAgentPendingApproval(
                tool_call_id=p.tool_call_id, tool_name=p.name, arguments=p.arguments,
            )
            for p in self._pending_approvals
        ]

    @property
    def reply_wait(self) -> SubAgentReplyWait:
        return self._reply_wait

    @property
    def allowed_tool_names(self) -> set[str]:
        return self.get_effective_visible_tool_names()

    async def _set_reply_waiting(self, waiting: bool) -> None:
        if self._reply_wait.waiting != waiting:
            try:
                self._reply_wait = SubAgentReplyWait(
                    waiting=waiting, revision=self._reply_wait.revision + 1,
                )
            except Exception as error:
                raise SubAgentPresentationError("Child reply wait update failed") from error
            await self.publish_output(SubAgentStateOutput(
                session_id=self.session_id,
                reply_wait=self._reply_wait,
                completed=self._completed,
                terminated=self._terminated,
            ))

    @asynccontextmanager
    async def _reply_wait_scope(self) -> AsyncIterator[None]:
        try:
            await self._set_reply_waiting(True)
            yield
        except BaseException as original:
            try:
                await self._set_reply_waiting(False)
            except SubAgentPresentationError as publication_error:
                errors = BaseExceptionGroup("Child request and wait publication failed", [original, publication_error])
                if not requires_lifecycle_propagation(original) and isinstance(original, Exception):
                    raise SubAgentPresentationError("Child wait publication failed during a request error") from errors
                raise errors from None
            raise
        else:
            await self._set_reply_waiting(False)

    def get_pending_feedback(self) -> list[SubAgentFeedbackDelivery]:
        return [item for item in self._feedback_records if not item.delivered]

    def mark_feedback_delivered(self, sequences: list[int]) -> None:
        expected = set(sequences)
        if len(expected) != len(sequences):
            raise RuntimeError("Duplicate sub-agent feedback delivery confirmation")
        records = {item.sequence: item for item in self._feedback_records}
        for sequence in sequences:
            item = records[sequence]
            if item.delivered:
                raise RuntimeError("Sub-agent feedback was delivered twice")
        for sequence in sequences:
            records[sequence].delivered = True

    def append_feedback(self, text: str) -> None:
        with self.app.get_system(IRuntimeSystem).admission():
            sequence = self.app.get_system(IRuntimeSystem).next_input_sequence()
            self._feedback_records.append(SubAgentFeedbackDelivery(sequence=sequence, text=text))
        self._outbox_event.set()

    def get_outbox(self) -> list[str]:
        return [item.text for item in self.get_pending_feedback()]

    def add_pending_approval(self, pending: PendingToolCall) -> None:
        self._pending_approvals.append(pending)
        self._outbox_event.set()

    async def _emit_user_feedback(self, history_index: int) -> None:
        try:
            message = self.history.get_message(history_index)
            if not isinstance(message, HistoryUserMessage):
                raise ValueError("Child user feedback requires a formal user message")
            feedback = project_subagent_user_feedback(message, history_index=history_index)
        except Exception as error:
            raise SubAgentPresentationError("Child user feedback projection failed") from error
        await self.publish_output(UserMessageOutput(
            session_id=self.session_id,
            content=feedback.content,
            character_name=feedback.character_name or USER_CHARACTER_NAME,
            message_index=history_index,
            message_suffix=feedback.message_suffix,
            dynamic_message_suffix=feedback.dynamic_message_suffix,
            context_ready=feedback.context_ready,
        ))

    async def _finish_subagent_run(self, failures: list[BaseException]) -> None:
        self._terminated = True
        self._outbox_event.set()
        try:
            await self.publish_output(SubAgentStateOutput(
                session_id=self.session_id,
                reply_wait=self._reply_wait,
                completed=self._completed,
                terminated=self._terminated,
            ))
        except SubAgentPresentationError as error:
            failures.append(error)

    @staticmethod
    def _raise_run_cleanup_failures(
        failures: list[BaseException], primary_error: BaseException | None, *, primary_propagates: bool,
    ) -> None:
        if not failures:
            return
        if primary_error is not None and all(primary_error is not item for item in failures):
            if not primary_propagates and all(isinstance(item, SubAgentPresentationError) for item in failures):
                combined = BaseExceptionGroup("Child run and presentation cleanup failed", [primary_error, *failures])
                raise SubAgentPresentationError("Child terminal publication failed") from combined
            failures.insert(0, primary_error)
        if len(failures) == 1:
            raise failures[0]
        raise BaseExceptionGroup("Child run and cleanup failed", failures) from None

    def _is_auto_executable(self, name: str) -> bool:
        from system.approval.handsfree import ApprovalMode, get_approval_mode
        if get_approval_mode(self._parent_session_id) == ApprovalMode.YOLO:
            return True
        registry = self.app.get_system(IToolRegistry)
        entry = registry.get_tool_for_actor(name, self.current_character_agent)
        if entry is None:
            return False
        from system.approval.policy import SUB_SESSION_POLICY, needs_approval
        approval_mode = get_approval_mode(self._parent_session_id)
        return not needs_approval(SUB_SESSION_POLICY, entry.danger_level, approval_mode)

    def _is_auto_approved_tool(self, name: str, args: dict) -> bool:
        try:
            from system.approval.allowlist import is_allowed
            return is_allowed(name, args)
        except Exception:
            logger.warning("Failed to check approval allowlist for subagent tool=%s", name, exc_info=True)
            return False

    def _commit_model_reply(self, response: LLMResponse) -> tuple[AssistantReplyMessage, list[ToolCallRequest]]:
        parts: list[ReplyPart] = response.reply_parts if response.reply_parts is not None else build_reply_parts(
            response.content, response.reasoning_content, response.tool_calls,
        )
        message = AssistantReplyMessage(
            character_name=self.current_character_agent,
            parts=parts,
            source=response.source if response.reply_parts is not None else None,
        )
        if [(part.id, part.name) for part in message.get_tool_calls()] != [
            (call.id, call.name) for call in response.tool_calls
        ]:
            raise ValueError("Model reply tool parts do not match the execution requests")
        accepted_calls = response.tool_calls
        if accepted_calls:
            index_tool_pairs([*self._history.iter_messages(), message])
            batch = self.app.get_system(IToolRegistry).plan_tool_batch(accepted_calls)
            accepted_calls = batch.accepted
            message.retain_tool_calls({call.id for call in accepted_calls})
        self._history.add_message(message)
        self.mark_history_dirty()
        return message, accepted_calls

    async def _emit_assistant_reply(self, message: AssistantReplyMessage) -> None:
        content = project_message_display_content(message)
        reasoning = reply_reasoning_text(message.parts)
        if content or reasoning or not message.get_tool_calls():
            await self.publish_output(AssistantMessageOutput(
                session_id=self.session_id,
                content=content,
                character_name=message.character_name,
                visible_characters=message.visible_characters,
                response_characters=message.response_characters,
                reasoning=reasoning,
                reply_parts=(
                    reply_display_parts(message.parts) if message.presentation is None else None
                ),
            ))

    def approve_tools(self, decisions: list[dict[str, Any]]) -> list[SubAgentApprovalDecisionResult]:
        results: list[SubAgentApprovalDecisionResult] = []
        decision_map = {d["tool_call_id"]: d for d in decisions}
        for pending in self._pending_approvals:
            decision = decision_map.get(pending.tool_call_id)
            if decision is None:
                continue
            if decision["approved"]:
                if not pending.result.done():
                    pending.result.set_result({"approved": True})
                results.append(SubAgentApprovalDecisionResult(
                    tool_call_id=pending.tool_call_id, approved=True,
                ))
            else:
                reason = decision.get("reason", "Rejected by parent agent.")
                if not pending.result.done():
                    pending.result.set_exception(RuntimeError(reason))
                results.append(SubAgentApprovalDecisionResult(
                    tool_call_id=pending.tool_call_id, approved=False, reason=reason,
                ))
        self._pending_approvals.clear()
        self._outbox_event.set()
        return results

    def stop(self) -> None:
        self._cancel_event.set()
        self._inbox.freeze()
        self._inbox.wake()

    async def _cancel_tool_wait(self, task: asyncio.Future[Any]) -> None:
        await cancel_tool_wait(
            task, self._cancel_cleanup_tasks,
            self.app.get_system(IRuntimeSystem).record_failure,
        )

    async def _maybe_inject_inbox(self) -> bool:
        reservation_id = f"subagent-inbox-{uuid.uuid4().hex}"
        deliveries = self._inbox.reserve_pending(reservation_id=reservation_id)
        if not deliveries:
            return False
        try:
            indexes: list[int] = []
            for delivery in deliveries:
                pending_message = delivery.payload
                if pending_message.from_parent is not None:
                    self._last_message_from_parent = pending_message.from_parent
                index = self._append_user_blocks(pending_message.content, pending_message.character_name)
                self._inbox.mark_appended(delivery.sequence, index)
                indexes.append(index)
            self._inbox.mark_persisted([delivery.sequence for delivery in deliveries])
        except BaseException:
            self._inbox.release_reservation(reservation_id)
            raise
        for index in indexes:
            await self._emit_user_feedback(index)
        return True

    async def flush_inbox(self, *, history_path: str | Path | None = None) -> ShutdownInputReport:
        self._inbox.freeze()
        reservation_id = f"subagent-shutdown-{uuid.uuid4().hex}"
        deliveries = self._inbox.reserve_shutdown(reservation_id=reservation_id)
        sequences: list[int] = []
        try:
            for delivery in deliveries:
                if delivery.history_index is None:
                    pending_message = delivery.payload
                    index = self._append_user_blocks(pending_message.content, pending_message.character_name)
                    self._inbox.mark_appended(delivery.sequence, index)
                sequences.append(delivery.sequence)
            if history_path is None:
                self._inbox.mark_ephemeral(sequences)
            else:
                path = Path(history_path)
                await self.app.get_system(IHistoryPersistenceSystem).persist_explicit(
                    lambda: self._write_subagent_history_file(path),
                )
                self._inbox.mark_persisted(sequences)
        except BaseException:
            self._inbox.release_reservation(reservation_id)
            raise
        return self._inbox.buffer.shutdown_report()

    def _write_subagent_history_file(self, path: Path) -> None:
        from entity.typeref import make_config
        from util.history_storage import encode_history_for_storage

        filesystem = self.app.get_system(IFileSystem)
        filesystem.mkdir(path.parent, parents=True, exist_ok=True)
        try:
            encoded = encode_history_for_storage(self._history)
            filesystem.save(HISTORY_KEY, make_config(path), encoded)
        except Exception as exc:
            logger.exception("Failed to save subagent history to %s: %s", path, exc)
            raise HistoryPersistenceError(str(path), exc) from exc

    async def _queue_for_approval(self, tc: ToolCallRequest) -> PreparedToolResult:
        from system.approval import build_denied_tool_result

        approval_task = asyncio.ensure_future(self.interaction.request_approval(
            tool_name=tc.name,
            args=dict(tc.arguments) if tc.arguments else {},
            reason="Sub-agent initiated tool call",
            content=f"Sub-agent {tc.name} tool call",
            session_id=self._parent_session_id,
            tool_call_id=tc.id,
        ))
        cancel_wait = asyncio.ensure_future(self._cancel_event.wait())
        try:
            done, _ = await asyncio.wait(
                {approval_task, cancel_wait}, return_when=asyncio.FIRST_COMPLETED,
            )
        except BaseException:
            await self._cancel_tool_wait(approval_task)
            raise
        finally:
            cancel_wait.cancel()
        if approval_task not in done:
            await self._cancel_tool_wait(approval_task)
            return PreparedToolResult(
                message=interrupted_tool_result(tc, self.current_character_agent, "approval")
            )
        approval = approval_task.result()
        if approval.action in ("allow_once", "allow_always"):
            return await self._execute_approved_tool(tc)
        return self._make_tool_msg(tc.id, build_denied_tool_result(approval))

    async def _execute_approved_tool(self, tc: ToolCallRequest) -> PreparedToolResult:
        if not self._is_tool_authorized(tc.name, self.current_character_agent):
            return self._make_tool_msg(tc.id, {
                "success": False,
                "error": f"Tool '{tc.name}' is not authorized for this agent.",
            })
        start_mono = _time_module.monotonic()
        application_time_ms = int(_time_module.time() * 1000)
        application_time = format_unix_milliseconds(application_time_ms)
        timeout: int = self._ctx.tool_timeout if self._ctx is not None else 30
        invocation_start = start_mono
        invocation_start_offset_ms = 0
        execution: ToolExecution | None = None
        try:
            tool_registry = self.app.get_system(IToolRegistry)
            entry = tool_registry.get_tool_for_actor(tc.name, self.current_character_agent)
            if entry is None:
                return self._make_tool_msg(tc.id, {"error": f"Tool '{tc.name}' not found in registry"})
            if not self.is_toolset_loaded(entry.toolset):
                return self._make_tool_msg(tc.id, {
                    "success": False,
                    "error": (
                        f"Tool '{tc.name}' belongs to toolset '{entry.public_toolset}' which is not loaded. "
                        "Call LoadToolset with the toolset name first."
                    ),
                    "_toolset_not_loaded": True,
                    "_toolset": entry.public_toolset,
                })
            args: dict[str, Any] = dict(tc.arguments) if tc.arguments else {}
            args["_session_id"] = self.session_id
            if entry.no_timeout:
                timeout = 0
            tool_ctx = ToolContext(
                loop=self,
                session_id=self.session_id,
                round_id=self.current_agentspace_round(self.current_character_agent),
                character_name=self._name,
                llm_profile=self._ctx.llm_profile if self._ctx is not None else None,
            )
            normalized_args = entry.ensure_arguments(args)
            execution = entry.create_execution(
                arguments=normalized_args, context=tool_ctx, tool_call_id=tc.id,
            )
            coro = tool_registry.async_dispatch(execution)
            invocation_start = _time_module.monotonic()
            invocation_start_offset_ms = int((invocation_start - start_mono) * 1000)
            dispatch_task = asyncio.ensure_future(coro)
            cancel_wait = asyncio.ensure_future(self._cancel_event.wait())
            timeout_task = asyncio.ensure_future(asyncio.sleep(timeout)) if timeout else None
            done: set[asyncio.Task[Any]]
            try:
                wait_set = {dispatch_task, cancel_wait}
                if timeout_task is not None:
                    wait_set.add(timeout_task)
                done, _ = await asyncio.wait(wait_set, return_when=asyncio.FIRST_COMPLETED)
            except BaseException:
                await self._cancel_tool_wait(dispatch_task)
                raise
            finally:
                cancel_wait.cancel()
                if timeout_task is not None:
                    timeout_task.cancel()
            if dispatch_task in done and not dispatch_task.cancelled():
                dispatched = dispatch_task.result()
                if not isinstance(dispatched, ToolExecution) or dispatched.result is None:
                    raise RuntimeError("Object tool dispatch did not return an execution result")
                execution = dispatched
                result = execution.result
            elif timeout_task is not None and timeout_task in done:
                await self._cancel_tool_wait(dispatch_task)
                raise asyncio.TimeoutError()
            else:
                await self._cancel_tool_wait(dispatch_task)
                self.app.get_system(ISandbox).kill_active(self.session_id)
                return PreparedToolResult(
                    message=interrupted_tool_result(tc, self.current_character_agent, "dispatch")
                )
            invocation_duration_ms = int((_time_module.monotonic() - invocation_start) * 1000)
            end_time_offset_ms = int((_time_module.monotonic() - start_mono) * 1000)
            return prepare_tool_result(
                result, tool_name=tc.name, application_time=application_time,
                application_time_ms=application_time_ms, approval_duration_ms=0,
                invocation_start_offset_ms=invocation_start_offset_ms,
                invocation_duration_ms=invocation_duration_ms,
                end_time_offset_ms=end_time_offset_ms,
                session_id=self.session_id, tool_call_id=tc.id,
                character_name=self.current_character_agent,
                input_injector=None, execution=execution,
            )
        except asyncio.TimeoutError:
            return self._tool_error_result(
                tc, f"Tool execution timed out ({timeout}s)", application_time, application_time_ms,
                start_mono, invocation_start, invocation_start_offset_ms,
            )
        except BaseException as exc:
            if requires_lifecycle_propagation(exc):
                raise
            if not isinstance(exc, Exception):
                raise
            if execution is not None:
                execution.clear_body_result()
            return self._tool_error_result(
                tc, f"Tool execution failed: {exc}", application_time, application_time_ms,
                start_mono, invocation_start, invocation_start_offset_ms,
            )

    def _tool_error_result(
        self, tc: ToolCallRequest, message: str, application_time: str,
        application_time_ms: int, start_mono: float, invocation_start: float,
        invocation_start_offset_ms: int,
    ) -> PreparedToolResult:
        invocation_duration_ms = int((_time_module.monotonic() - invocation_start) * 1000)
        end_time_offset_ms = int((_time_module.monotonic() - start_mono) * 1000)
        return prepare_tool_result(
            error_output(message, success=False),
            tool_name=tc.name, application_time=application_time,
            application_time_ms=application_time_ms, approval_duration_ms=0,
            invocation_start_offset_ms=invocation_start_offset_ms,
            invocation_duration_ms=invocation_duration_ms,
            end_time_offset_ms=end_time_offset_ms,
            session_id=self.session_id, tool_call_id=tc.id,
            character_name=self.current_character_agent, input_injector=None,
        )

    def _maybe_record_tool_failure(self, tool_name: str, message: ToolResultMessage) -> None:
        is_failure = message.is_error
        summary: str | None = None
        for block in message.content:
            if not isinstance(block, StructuredDataBlock):
                continue
            if block.data.get("success") is False:
                is_failure = True
            candidate = block.data.get("error") or block.data.get("message")
            if summary is None and isinstance(candidate, str) and candidate.strip():
                summary = candidate
        if not is_failure:
            return
        summary = summary or message_to_plain_text(message).strip() or "Tool returned an error"
        if len(summary) > 30000:
            summary = summary[:30000] + "...(truncated)"
        self.append_feedback(f"[tool-failure] {tool_name}: {summary}")

    def _make_tool_msg(self, tool_call_id: str, content: dict[str, Any]) -> PreparedToolResult:
        return PreparedToolResult(message=make_tool_result_message(
            output_from_data(content),
            tool_call_id=tool_call_id,
            character_name=self.current_character_agent,
            call_meta=None,
        ))

    async def run(self) -> None:
        """Sub-session main loop (ordinary persistent or temporary one-shot)."""
        from entry.agent_support.multimodal import message_body_text as _message_body_text
        from interface.cron_router import ICronRouter

        if self._ctx is None:
            raise LifecycleFailure("Sub-session run requires a SubRuntimeContext")
        cron = self.app.get_system(ICronRouter)
        cron.register(self.session_id, self)
        active_round_id: str | None = None
        postprocessing = False
        scope = LLMClientScope(
            self.app.get_system(IRuntimeSystem),
            owner=f"{self._prompt_mode}agent:{self.session_id}",
        )
        primary_error: BaseException | None = None
        primary_propagates = False
        try:
            await self._wait_persistence()
            client = scope.get_client(self._ctx.llm_profile)
            await self._maybe_inject_inbox()
            turn = 0
            while True:
                await self._wait_persistence()
                max_tool_turns = self.max_tool_turns
                if turn >= max_tool_turns:
                    break
                if self._cancel_event.is_set():
                    return
                if active_round_id is None:
                    active_round_id = self.begin_agentspace_round(self.current_character_agent)
                turn += 1
                self._round_active = True
                async with self._reply_wait_scope():
                    await self._prepare_subagent_mod_context()
                    tool_ctx = ToolContext(
                        loop=self, session_id=self.session_id, round_id=active_round_id,
                        character_name=self.current_character_agent,
                        llm_profile=self._ctx.llm_profile,
                    )
                    if self._prompt_mode == "task":
                        request = AgentHistoryContext.for_agent(tool_ctx, mode="task")
                    else:
                        request = AgentHistoryContext.for_agent(
                            tool_ctx, role_prompts=tuple(self._ctx.system_prompts), mode="child",
                        )
                    tools = self._get_effective_tool_definitions(self.current_character_agent)
                    resp: LLMResponse = await client.chat(
                        self._history, tools, character=self.current_character_agent,
                        context=request,
                    )
                    if self._cancel_event.is_set():
                        return
                    assistant_msg, accepted_calls = self._commit_model_reply(resp)

                if not resp.tool_calls:
                    if self._wait_for_input:
                        if self._last_message_from_parent:
                            self.append_feedback(message_to_plain_text(assistant_msg))
                        await self._emit_assistant_reply(assistant_msg)
                        self._round_active = False
                        self.end_agentspace_round(self.current_character_agent, active_round_id)
                        active_round_id = None
                        await self._inbox.wait()
                        await self._wait_persistence()
                        await self._maybe_inject_inbox()
                        continue
                    self.append_feedback(message_to_plain_text(assistant_msg))
                    await self._emit_assistant_reply(assistant_msg)
                    self._completed = True
                    self._round_active = False
                    return

                await self._emit_assistant_reply(assistant_msg)
                committed_tool_ids: set[str] = set()
                try:
                    executed_tool_results: list[PreparedToolResult] = []
                    for tc in accepted_calls:
                        await self._wait_persistence()
                        if self._cancel_event.is_set():
                            self.complete_unexecuted_tool_calls(
                                accepted_calls, committed_tool_ids,
                                self.current_character_agent, "pending",
                            )
                            return
                        await self.publish_output(ToolCallOutput(
                            session_id=self.session_id, tool_name=tc.name,
                            tool_call_id=tc.id,
                            args=dict(tc.arguments) if tc.arguments else {},
                            character_name=self.current_character_agent,
                        ))
                        if tc.dispatch_error is not None:
                            prepared = self._make_tool_msg(tc.id, {"error": tc.dispatch_error})
                        elif not self._is_tool_authorized(tc.name, self.current_character_agent):
                            if self._approval_required:
                                prepared = self._make_tool_msg(tc.id, {
                                    "success": False,
                                    "error": f"Tool '{tc.name}' is not authorized for this agent.",
                                })
                            else:
                                prepared = self._make_tool_msg(tc.id, {
                                    "success": False,
                                    "error": (
                                        f"Tool '{tc.name}' is not authorized for this agent. "
                                        "Allowed tools must belong to a loaded toolset and satisfy "
                                        "this agent's danger-level limit."
                                    ),
                                })
                        elif not self._approval_required:
                            prepared = await self._execute_approved_tool(tc)
                        elif self._is_auto_executable(tc.name) or self._is_auto_approved_tool(
                            tc.name, dict(tc.arguments) if tc.arguments else {},
                        ):
                            prepared = await self._execute_approved_tool(tc)
                        else:
                            prepared = await self._queue_for_approval(tc)

                        self.store_tool_result(prepared)
                        committed_tool_ids.add(tc.id)
                        postprocessing = True
                        assert self._tool_postprocessor is not None
                        effect = await self._tool_postprocessor.after_committed(
                            prepared, self._output_terminal,
                        )
                        postprocessing = False
                        tool_msg = prepared.message
                        if effect.stop_current_round or effect.loop_replaced:
                            self.complete_unexecuted_tool_calls(
                                accepted_calls, committed_tool_ids,
                                self.current_character_agent, "postprocess",
                            )
                            if effect.completion_message:
                                self._history.add_message(AssistantReplyMessage(
                                    character_name=self.current_character_agent,
                                    parts=build_reply_parts(effect.completion_message, None),
                                ))
                                self.mark_history_dirty()
                                self.append_feedback(effect.completion_message)
                            if not self._wait_for_input:
                                self._completed = True
                            self._round_active = False
                            return
                        self._maybe_record_tool_failure(tc.name, tool_msg)
                        executed_tool_results.append(prepared)
                    for tool_result in executed_tool_results:
                        for fu_msg in tool_result.follow_up_messages:
                            await self._append_follow_up_user(fu_msg)
                        tool_result.follow_up_messages.clear()
                except BaseException as exc:
                    must_propagate = (
                        postprocessing or requires_lifecycle_propagation(exc)
                        or not isinstance(exc, Exception)
                    )
                    if isinstance(exc, asyncio.CancelledError):
                        logger.warning("SubAgent tool loop cancelled | session=%s", self.session_id)
                    else:
                        logger.exception("SubAgent tool loop failed | session=%s", self.session_id)
                    self.complete_unexecuted_tool_calls(
                        accepted_calls, committed_tool_ids,
                        self.current_character_agent, "unexpected",
                    )
                    if must_propagate:
                        raise
                    return
                self._round_active = False
                await self._wait_persistence()
                await self._maybe_inject_inbox()

            if not self._wait_for_input:
                self.append_feedback("[taskagent] Max tool turns reached.")
                self._completed = True
                self._round_active = False
                logger.warning(
                    "TaskAgent reached max tool turns | session=%s turns=%d",
                    self.session_id, max_tool_turns,
                )
        except BaseException as exc:
            primary_error = exc
            primary_propagates = (
                postprocessing or requires_lifecycle_propagation(exc)
                or not isinstance(exc, Exception)
            )
            if primary_propagates:
                raise
            logger.exception("SubAgent loop error for session=%s: %s", self.session_id, exc)
        finally:
            failures: list[BaseException] = []
            try:
                scope.close()
            except BaseException as error:
                failures.append(error)
            try:
                if active_round_id is not None:
                    self.end_agentspace_round(self.current_character_agent, active_round_id)
            except BaseException as error:
                if all(error is not item for item in failures):
                    failures.append(error)
            try:
                cron.unregister(self.session_id)
            except BaseException as error:
                if all(error is not item for item in failures):
                    failures.append(error)
            await self._finish_subagent_run(failures)
            self._raise_run_cleanup_failures(
                failures, primary_error, primary_propagates=primary_propagates,
            )


# ToolContext.loop 以前向引用指向 AgentLoop；定义完成后回填命名空间，
# 否则 Pydantic 在构造 ToolContext 时会因模型未完整定义而失败。
ToolContext.model_rebuild(_types_namespace={"AgentLoop": AgentLoop})
