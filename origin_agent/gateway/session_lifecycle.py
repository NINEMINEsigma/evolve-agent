"""Shared main-session operations; request state stays with the calling Gateway task."""

from __future__ import annotations

import asyncio
import logging
from contextlib import nullcontext

from entity.constant import (
    GatewayErrorCode, InteragentErrorCode, INHERIT_LAST_ROUNDS, Namespace,
    SESSIONS_DIR_NAME, SYSTEM_CHARACTER_NAME,
)
from entity.error import (
    LifecycleFailure, ProfileNotFoundError, SessionAccessError, SessionMetadataError,
    SessionOperationError, SessionVariableCleanupFailure, SessionVariableError,
)
from entity.history_type import History, UserMessage
from entity.puretype import (
    ApprovalMode, CreatedMainSession, InitialSessionProfile, Role,
    SessionMergeResult, SessionStatus, SessionTerminationResult, SessionVariableInheritanceData,
)
from entry.agent_support.history_summary import extract_last_rounds, messages_to_text
from entry.agent_support.messages import extend_summary_message_context, load_message_hooks
from interface.agentspace_service import IAgentspaceService
from interface.gateway_system import IGatewaySystem
from interface.history_persistence import IHistoryPersistenceSystem
from interface.llm_profile_store import ILLMProfileStore
from interface.sandbox import ISandbox
from interface.session_manager import ISessionManager
from interface.session_metadata_service import ISessionMetadataService
from interface.subagent_orchestrator import ISubAgentOrchestrator
from system.lifecycle import requires_lifecycle_propagation
from system.session_profile_selection import resolve_saved_session_profile
from system.session_store import SessionStore
from system.soul import read_main_agent_identity
from system.templates import read_template
from util.message_content import text_content_blocks

logger = logging.getLogger(__name__)


def _require_operation_admission(gateway: IGatewaySystem) -> None:
    if asyncio.get_running_loop() is not gateway.runtime.loop:
        raise LifecycleFailure("Session operations require the owning runtime loop")
    with gateway.admission.admit_business():
        pass


def _validate_sources(manager: ISessionManager, sources: list[str]) -> None:
    if not sources or any(not isinstance(sid, str) or not sid for sid in sources):
        raise SessionOperationError(
            InteragentErrorCode.INVALID_ARGUMENT, "Sources must contain non-empty session IDs",
            sources=sources,
        )
    if len(set(sources)) != len(sources):
        raise SessionOperationError(
            InteragentErrorCode.INVALID_ARGUMENT, "Source session IDs must be unique", sources=sources,
        )
    for sid in sources:
        info = manager.get(sid)
        if info is None or manager.is_session_deleting(sid):
            raise SessionOperationError(
                GatewayErrorCode.SESSION_NOT_FOUND, "Source session not found",
                session_id=sid, sources=sources,
            )
        if info.status is not SessionStatus.archived:
            raise SessionOperationError(
                GatewayErrorCode.MERGE_SOURCE_NOT_ARCHIVED, "Source session must be archived",
                session_id=sid, sources=sources,
            )


def _select_creation_profile(
    gateway: IGatewaySystem, *, llm_profile_name: str | None,
    source_session_id: str | None = None,
) -> InitialSessionProfile:
    profiles = gateway.get_system(ILLMProfileStore)
    session_store = SessionStore(gateway.runtime.context.workspace / SESSIONS_DIR_NAME)
    with profiles.locked():
        if llm_profile_name is not None:
            try:
                profiles.get_profile(llm_profile_name)
            except ProfileNotFoundError as error:
                raise SessionOperationError(
                    GatewayErrorCode.PROFILE_NOT_FOUND, str(error), profile_name=llm_profile_name,
                ) from error
            return InitialSessionProfile(name=llm_profile_name, explicit=True)
        name = (
            session_store.read_active_profile_name(source_session_id)
            if source_session_id is not None else session_store.read_global_profile_name()
        )
        return InitialSessionProfile(name=name or "", explicit=False)


async def _initialize_main_session(
    gateway: IGatewaySystem, *, sources: list[str], profile_selection: InitialSessionProfile,
    approval_mode: ApprovalMode, context: str | None,
    inheritance: SessionVariableInheritanceData | None,
) -> CreatedMainSession:
    if (context is None) != (inheritance is None) or bool(sources) != (context is not None):
        raise LifecycleFailure("Session initialization context and inheritance must agree")
    _require_operation_admission(gateway)
    manager = gateway.get_system(ISessionManager)
    if sources:
        _validate_sources(manager, sources)
    profiles = gateway.get_system(ILLMProfileStore)
    session_store = SessionStore(gateway.runtime.context.workspace / SESSIONS_DIR_NAME)
    variables = gateway.get_system(IAgentspaceService).session_variables
    new_sid: str | None = None
    with profiles.locked():
        if profile_selection.explicit:
            try:
                profiles.get_profile(profile_selection.name)
            except ProfileNotFoundError as error:
                raise SessionOperationError(
                    GatewayErrorCode.PROFILE_NOT_FOUND, str(error), profile_name=profile_selection.name,
                ) from error
        try:
            if context is None:
                new_sid = manager.create(strict=True, approval_mode=approval_mode)
            else:
                new_sid = manager.create_with_context(
                    context, parents=sources, role=Role.USER, strict=True, approval_mode=approval_mode,
                )
            with (variables.install_inheritance(inheritance, new_sid) if inheritance is not None else nullcontext()):
                session_store.write_session_profile_name(new_sid, profile_selection.name)
                if context is not None:
                    profile = resolve_saved_session_profile(session_store, new_sid, profiles)
                    runtime_context = gateway.runtime.context
                    identity = read_main_agent_identity(
                        runtime_context.agentspace, profile, owner_id=new_sid, revision=0,
                    )
                    summary = UserMessage(
                        character_name=SYSTEM_CHARACTER_NAME, content=text_content_blocks(context),
                        visible_characters=[identity.character_name],
                    )
                    hooks = load_message_hooks(gateway.get_system(ISandbox).get_base(Namespace.CUSTOM_HOOKS), logger)
                    history = History()
                    history.add_message(extend_summary_message_context(
                        summary, hooks=hooks, session_id=new_sid,
                        workspace=str(runtime_context.workspace), runtime_ctx=runtime_context,
                    ))
                    persistence = gateway.get_system(IHistoryPersistenceSystem)
                    await persistence.persist_explicit(
                        lambda: session_store.write_history(new_sid, history),
                    )
                if sources:
                    _validate_sources(manager, sources)
                if not manager.exists(new_sid) or manager.is_session_deleting(new_sid):
                    raise SessionOperationError(
                        GatewayErrorCode.SESSION_NOT_FOUND, "Target session changed during initialization",
                        session_id=new_sid,
                    )
        except BaseException as failure:
            if new_sid is not None and manager.exists(new_sid):
                try:
                    manager.remove(new_sid, strict=True)
                except BaseException as cleanup:
                    cleanup_failure = SessionVariableCleanupFailure("Failed to remove incomplete main session")
                    cleanup_failure.__cause__ = cleanup
                    raise BaseExceptionGroup(
                        "Session initialization and cleanup failed", [failure, cleanup_failure],
                    ) from None
            raise
    if new_sid is None:
        raise LifecycleFailure("Session initialization did not produce a session ID")
    return CreatedMainSession(
        session_id=new_sid, llm_profile_name=profile_selection.name or None, parents=list(sources),
    )


async def _flush_loaded_source_history(manager: ISessionManager, sources: list[str]) -> None:
    for sid in sources:
        loaded = manager.get_loop(sid)
        if loaded is not None:
            await loaded.loop.flush_history_now()


async def merge_main_sessions(
    gateway: IGatewaySystem, sources: list[str], *,
    profile_selection: InitialSessionProfile | None = None,
    approval_mode: ApprovalMode = ApprovalMode.MANUAL,
) -> SessionMergeResult:
    _require_operation_admission(gateway)
    manager = gateway.get_system(ISessionManager)
    _validate_sources(manager, sources)
    await _flush_loaded_source_history(manager, sources)
    selection = profile_selection if profile_selection is not None else _select_creation_profile(
        gateway, llm_profile_name=None, source_session_id=sources[0],
    )
    metadata = gateway.get_system(ISessionMetadataService)
    summaries: list[tuple[str, str]] = []
    for sid in sources:
        try:
            summary = await metadata.ensure_summary(sid)
        except SessionMetadataError as error:
            _require_operation_admission(gateway)
            _validate_sources(manager, sources)
            logger.warning("Session merge blocked by missing summary | source=%s error=%s", sid, error)
            return SessionMergeResult(
                merged=False, sources=sources, error=f"Cannot prepare source summary for {sid}: {error}",
            )
        _require_operation_admission(gateway)
        _validate_sources(manager, sources)
        summaries.append((sid, summary))
    if len(summaries) == 1:
        sid, summary = summaries[0]
        context = read_template("session_inherit.txt").replace("{{old_sid}}", sid).replace("{{summary}}", summary)
    else:
        joined = "\n\n---\n\n".join(f"[Session {sid}]: {summary}" for sid, summary in summaries)
        threshold = gateway.runtime.context.merge_concat_threshold
        if threshold > 0 and len(joined) > threshold:
            joined = joined[-threshold:]
        context = "This session merges multiple previous sessions. Here are their summaries:\n\n" + joined
    session_store = SessionStore(gateway.runtime.context.workspace / SESSIONS_DIR_NAME)
    tail_blocks: list[str] = []
    for sid in sources:
        try:
            history = session_store.read_history(sid)
            if history is None or history.count == 0:
                continue
            tail = extract_last_rounds(history, rounds=INHERIT_LAST_ROUNDS, include_tool_messages=False)
            if tail:
                tail_blocks.append(f"### Source session {sid}\n" + messages_to_text(tail))
        except Exception as error:
            if requires_lifecycle_propagation(error):
                raise
            logger.exception("Failed to append tail rounds for source=%s", sid)
    if tail_blocks:
        context += "\n\n## Recent conversation rounds\n" + "\n\n---\n\n".join(tail_blocks)
    variables = gateway.get_system(IAgentspaceService).session_variables
    try:
        _require_operation_admission(gateway)
        _validate_sources(manager, sources)
        inheritance = variables.capture_inheritance(sources)
        created = await _initialize_main_session(
            gateway, sources=sources, profile_selection=selection, approval_mode=approval_mode,
            context=context, inheritance=inheritance,
        )
    except SessionVariableError as error:
        return SessionMergeResult(
            merged=False, sources=sources,
            error=(f"Variable inheritance rejected ({error.code}) at "
                   f"{error.logical_path or variables.source_path(sources[0])}: {error}. "
                   "Repair the affected files and retry."),
        )
    if selection.explicit:
        session_store.write_global_profile_name(selection.name)
    await _flush_loaded_source_history(manager, sources)
    for sid in sources:
        manager.archive(sid)
    logger.info("Sessions merged | new=%s sources=%s summaries=%d", created.session_id, sources, len(summaries))
    return SessionMergeResult(merged=True, session_id=created.session_id, sources=sources)


async def create_main_session(
    gateway: IGatewaySystem, *, llm_profile_name: str | None = None, sources: list[str],
) -> CreatedMainSession:
    _require_operation_admission(gateway)
    if sources:
        _validate_sources(gateway.get_system(ISessionManager), sources)
    selection = _select_creation_profile(gateway, llm_profile_name=llm_profile_name)
    if sources:
        result = await merge_main_sessions(
            gateway, sources, profile_selection=selection, approval_mode=ApprovalMode.YOLO,
        )
        if not result.merged:
            raise SessionOperationError(
                GatewayErrorCode.SESSION_MERGE_REJECTED, result.error or "Session merge rejected", sources=sources,
            )
        if result.session_id is None:
            raise LifecycleFailure("Merged session result has no session ID")
        return CreatedMainSession(
            session_id=result.session_id, llm_profile_name=selection.name or None, parents=list(sources),
        )
    created = await _initialize_main_session(
        gateway, sources=[], profile_selection=selection, approval_mode=ApprovalMode.YOLO,
        context=None, inheritance=None,
    )
    if selection.explicit:
        SessionStore(gateway.runtime.context.workspace / SESSIONS_DIR_NAME).write_global_profile_name(selection.name)
    return created


async def terminate_main_session(gateway: IGatewaySystem, session_id: str) -> SessionTerminationResult:
    _require_operation_admission(gateway)
    manager = gateway.get_system(ISessionManager)
    info = manager.get(session_id)
    if info is None or manager.is_session_deleting(session_id):
        raise SessionOperationError(GatewayErrorCode.SESSION_NOT_FOUND, "Session not found", session_id=session_id)
    if info.fixed_builtin:
        raise SessionOperationError(
            GatewayErrorCode.COLLOQUY_OPERATION_FORBIDDEN, "Fixed built-in session cannot be terminated",
            session_id=session_id,
        )
    if manager.goals.is_terminating(session_id):
        raise SessionOperationError(
            GatewayErrorCode.SESSION_TERMINATING, "Session termination is already in progress", session_id=session_id,
        )
    if info.status is SessionStatus.archived:
        return SessionTerminationResult(terminated=True, session_id=session_id)
    loop = manager.ensure_session_loop(session_id, writable=True)
    with manager.goals.termination_scope(session_id):
        await loop.interrupt_for_termination()
        _require_operation_admission(gateway)
        if manager.ensure_session_loop(session_id, writable=True) is not loop:
            raise SessionAccessError(
                GatewayErrorCode.SESSION_ROTATING, session_id, "Session Loop changed during termination",
            )
        await gateway.get_system(ISubAgentOrchestrator).shutdown(session_id)
        _require_operation_admission(gateway)
        if manager.ensure_session_loop(session_id, writable=True) is not loop:
            raise SessionAccessError(
                GatewayErrorCode.SESSION_ROTATING, session_id, "Session Loop changed during termination",
            )
        result = await loop.loop.terminate_session()
        if not result.terminated:
            raise LifecycleFailure("Session termination returned an unsuccessful result")
        return result
