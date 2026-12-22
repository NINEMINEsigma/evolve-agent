from __future__ import annotations

from abc import ABC, abstractmethod

from .runtime_system import IDPRuntimeSystem


class IMCPSystem(IDPRuntimeSystem, ABC):
    """Declare MCP activation, refresh, status and shutdown operations."""

    @abstractmethod
    def activate(self) -> None:
        """Schedule initial connections after Gateway and Runtime are ready."""
        ...

    @abstractmethod
    async def refresh(self, *, character_name: str) -> dict[str, object]:
        """Reload the shared configuration and report only servers visible to the caller."""
        ...

    @abstractmethod
    def status(self) -> list[dict[str, str | int | float | bool | None]]:
        """Return a serializable status snapshot for configured MCP servers."""
        ...

    @abstractmethod
    def close_admission(self) -> None:
        """Reject new MCP work while preserving cleanup ownership."""
        ...

    @abstractmethod
    async def stop_calls(self) -> None:
        """Stop active MCP calls and wait for native work to finish."""
        ...
