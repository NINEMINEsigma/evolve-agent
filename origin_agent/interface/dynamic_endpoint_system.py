from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from entity.puretype.extools import DynamicEndpointInfo
from .runtime_system import IDPRuntimeSystem
from .session_manager import ISessionManager


class IDynamicEndpointSystem(IDPRuntimeSystem, ABC):
    """Declare dynamic endpoint registration and session migration operations."""

    @property
    @abstractmethod
    def session_manager(self) -> ISessionManager:
        """Return the owning session manager."""
        ...

    @property
    @abstractmethod
    def store_path(self) -> Path:
        """Return the persistent dynamic-endpoint store path."""
        ...

    @abstractmethod
    def close_admission(self) -> None:
        """Reject new endpoint mutations during shutdown."""
        ...

    @abstractmethod
    def lookup_endpoint(
        self, session_id: str, agent_name: str, name: str,
    ) -> DynamicEndpointInfo | None:
        """Look up a copy by its complete session, Agent, and name identity."""
        ...

    @abstractmethod
    def list_session_endpoints(
        self,
        session_id: str,
        agent_name: str | None = None
        ) -> list[dict[str, str | float]]:
        """List endpoints belonging to one session and optional Agent."""
        ...

    @abstractmethod
    def list_session_endpoint_records(
        self, session_id: str, agent_name: str | None = None,
    ) -> list[DynamicEndpointInfo]:
        """Return independent records without choosing a transport address origin."""
        ...

    @abstractmethod
    def ensure_main_endpoint(self, session_id: str) -> tuple[DynamicEndpointInfo, bool]:
        """Return or create the current main Agent's communication endpoint."""
        ...

    @abstractmethod
    def register_endpoint(
        self,
        session_id: str,
        agent_name: str,
        name: str
        ) -> DynamicEndpointInfo:
        """Register and persist one endpoint."""
        ...

    @abstractmethod
    def unregister_endpoint(
        self, session_id: str, agent_name: str, name: str,
    ) -> DynamicEndpointInfo:
        """Remove only the endpoint owned by this session and Agent."""
        ...

    @abstractmethod
    def migrate_session_endpoints(
        self,
        old_sid: str,
        new_sid: str
        ) -> int:
        """Move all endpoint ownership from one session to another."""
        ...

    @abstractmethod
    def cleanup_session_endpoints(self, session_id: str) -> int:
        """Remove all endpoint records belonging to one deleted session."""
        ...
