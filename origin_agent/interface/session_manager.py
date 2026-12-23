from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import TYPE_CHECKING

from entity.puretype import (
    ClientInfo,
    ApprovalMode,
    LLMProfile,
    Role,
    SessionInfo,
    SessionView,
    SessionQueryRequest,
    SessionQueryPage,
    ContextLimitMode,
    SessionContextLimitState,
    ShutdownInputReport,
    SubAgentFeedbackDelivery,
)
from .runtime_system import IDPRuntimeSystem

if TYPE_CHECKING:
    from entry.base_agent_loop import IMainSessionLoop
    from gateway.chat import SessionManager as ChatSessionManager
    from system.script_execution import ScriptExecutionService
    from system.session_goals.service import SessionGoalService


class ISessionManager(IDPRuntimeSystem, ABC):
    """Declare session index, Loop ownership and shutdown coordination."""

    @property
    @abstractmethod
    def scripts(self) -> ScriptExecutionService:
        """Return the session-owned script execution service."""
        ...

    @property
    @abstractmethod
    def goals(self) -> SessionGoalService:
        """Return the unique session-owned goal service."""
        ...

    @abstractmethod
    def close_active_goals_for_shutdown(self) -> None:
        """Persist interruption of all goals after input admission closes."""
        ...

    @property
    @abstractmethod
    def chat_manager(self) -> ChatSessionManager:
        """Return the underlying persistent session index manager."""
        ...

    @abstractmethod
    def get(self, session_id: str) -> SessionInfo | None:
        """Return persisted metadata for one session when it exists."""
        ...

    @abstractmethod
    def exists(self, session_id: str) -> bool:
        """Report whether a session exists in the persistent index."""
        ...

    @abstractmethod
    def begin_session_delete(self, session_id: str) -> bool:
        """Atomically mark a session as being permanently deleted."""
        ...

    @abstractmethod
    def is_session_deleting(self, session_id: str) -> bool:
        """Report whether permanent deletion is in progress."""
        ...

    @abstractmethod
    def end_session_delete(self, session_id: str) -> None:
        """Release the permanent-deletion marker."""
        ...

    @abstractmethod
    def get_all(self) -> list[SessionInfo]:
        """Return all indexed session metadata."""
        ...

    @abstractmethod
    def get_session_views(self, *, include_fixed_builtin: bool = True) -> list[SessionView]:
        """Project indexed metadata with all derived continuations; fixed built-in sessions included by default."""
        ...

    @abstractmethod
    def query_sessions(self, request: SessionQueryRequest) -> SessionQueryPage:
        """Capture a read-only session page synchronously on the runtime loop."""
        ...

    @abstractmethod
    def get_context_limit_state(self, session_id: str) -> SessionContextLimitState:
        """Read the authoritative main-session setting without loading a Loop."""
        ...

    @abstractmethod
    def set_context_limit_mode(
        self,
        session_id: str,
        mode: ContextLimitMode,
        *,
        expected_revision: int,
    ) -> SessionContextLimitState:
        """Save a setting on the runtime loop if its revision still matches."""
        ...

    @abstractmethod
    def create_with_context(
        self,
        context: str,
        parent_sid: str | None = None,
        parents: list[str] | None = None,
        role: Role = Role.USER,
        *, strict: bool = False, approval_mode: ApprovalMode = ApprovalMode.MANUAL,
        ) -> str:
        """Create a session with inherited context and initialized approval mode."""
        ...

    @abstractmethod
    def archive(
        self, session_id: str, *, strict: bool = False,
        successor_session_id: str | None = None,
    ) -> None:
        """Commit an archive and clean up or transfer its endpoint registrations."""
        ...

    @abstractmethod
    def bind_endpoint_archiver(self, callback: Callable[[str, str | None], None]) -> None:
        """Bind the endpoint owner's archive effects after its startup recovery."""
        ...

    @abstractmethod
    def unbind_endpoint_archiver(self) -> None:
        """Release the endpoint collaborator during its shutdown."""
        ...

    @abstractmethod
    def set_session_tags(
        self,
        session_id: str,
        tags: list[str]
        ) -> None:
        """Persist the supplied session tags."""
        ...

    @abstractmethod
    def set_store_dir(self, path: str) -> None:
        """Set the persistent session-store directory."""
        ...

    @abstractmethod
    def get_client_info(self, session_id: str) -> ClientInfo | None:
        """Return connection metadata for one session."""
        ...

    @abstractmethod
    def set_client_info(
        self,
        session_id: str,
        info: ClientInfo
        ) -> None:
        """Update connection metadata for one session."""
        ...

    @abstractmethod
    def get_all_tags(self) -> list[str]:
        """Return all known session tags."""
        ...

    @abstractmethod
    def create(
        self,
        parent_sid: str | None = None,
        parents: list[str] | None = None,
        session_id: str | None = None,
        *, strict: bool = False, approval_mode: ApprovalMode = ApprovalMode.MANUAL,
        ) -> str:
        """Create and index a new session."""
        ...

    @abstractmethod
    def remove(self, session_id: str, *, strict: bool = False) -> None:
        """Remove a session and its persistent runtime data."""
        ...

    @abstractmethod
    def remove_from_index(self, session_id: str) -> None:
        """Remove a session from the index without deleting its files."""
        ...

    @abstractmethod
    def update_title(
        self,
        session_id: str,
        title: str
        ) -> None:
        """Persist a session title update."""
        ...

    @abstractmethod
    def update_last_activity(self, session_id: str) -> None:
        """Update the session activity timestamp."""
        ...

    @abstractmethod
    def toggle_pin(self, session_id: str) -> bool:
        """Toggle and return a session's pinned state."""
        ...

    @abstractmethod
    def validate_merge_sources(self, source_ids: list[str]) -> str | None:
        """Validate merge sources and return an error message when invalid."""
        ...

    @abstractmethod
    def load_from_disk(self) -> None:
        """Load the persistent session index into memory."""
        ...

    @property
    @abstractmethod
    def count(self) -> int:
        """Return the number of indexed sessions."""
        ...

    @abstractmethod
    def get_all_loops(self) -> dict[str, IMainSessionLoop]:
        """Return a snapshot of active session Loop owners."""
        ...

    @abstractmethod
    def freeze_inputs(self) -> None:
        """Freeze new session inputs while retaining accepted deliveries."""
        ...

    @abstractmethod
    def track_retiring_loop(self, loop: IMainSessionLoop) -> None:
        """Retain a Loop until its outstanding work has finished."""
        ...

    @abstractmethod
    async def stop_rounds(self) -> None:
        """Stop active session rounds and wait for retirement tasks."""
        ...

    @abstractmethod
    def accept_shutdown_feedback(
        self,
        parent_session_id: str,
        items: list[SubAgentFeedbackDelivery]
        ) -> None:
        """Transfer frozen sub-agent feedback into a parent input queue."""
        ...

    @abstractmethod
    async def flush_inputs(self) -> ShutdownInputReport:
        """Persist all accepted session inputs in sequence order."""
        ...

    @abstractmethod
    def replace_loops_using_profile(
        self,
        source_profile: LLMProfile,
        replacement_profile: LLMProfile | None
        ) -> tuple[list[str], list[str]]:
        """Replace committed selections, reporting immediate and pending request use."""
        ...

    @abstractmethod
    def ensure_session_loop(
        self, session_id: str, *, writable: bool = False,
    ) -> IMainSessionLoop:
        """Restore an indexed main Loop on its owning runtime loop when needed."""
        ...

    @abstractmethod
    def get_loop(self, session_id: str) -> IMainSessionLoop | None:
        """Return the active main Loop for one session."""
        ...

    @abstractmethod
    def update_loaded_toolsets(
        self, session_id: str, toolsets: list[str], *, strict: bool = False,
    ) -> None:
        """Persist the session-level loaded_toolsets field after loading a toolset."""
        ...

    @abstractmethod
    def copy_loaded_toolsets(self, source_session_id: str, target_session_id: str) -> None:
        """Copy loaded_toolsets policy fields to a continuation session."""
        ...

    @abstractmethod
    async def delete_session_runtime(self, session_id: str) -> None:
        """Release runtime resources for a permanently deleted session."""
        ...

    @abstractmethod
    async def replace_loop(
        self,
        session_id: str,
        new_loop: IMainSessionLoop,
        *,
        continue_reply: bool = False,
        ) -> None:
        """Replace a Loop; optionally continue History after the source fully settles."""
        ...

    @abstractmethod
    def rotate_session(
        self,
        old_sid: str,
        new_sid: str
        ) -> None:
        """Migrate session-owned runtime routing during continuation."""
        ...

    @abstractmethod
    def ensure_colloquy_session(self) -> None:
        """Ensure the fixed built-in session is indexed."""
        ...
