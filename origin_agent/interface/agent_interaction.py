from __future__ import annotations

from abc import ABC, abstractmethod

from entity.puretype import ApprovalResult


class IAgentInteraction(ABC):
    """Asynchronous request/response boundary for approvals and questions.

    Implementations are provided by the main-session frontend and by the
    child-session parent-Agent proxy. Waiting for an answer uses this interface,
    never the input event queue or an output subscriber callback.
    """

    @abstractmethod
    async def ask_question(
        self,
        questions: list[dict],
        session_id: str = ""
        ) -> dict:
        """Ask the user a multi-question form and await its answer."""
        ...

    @abstractmethod
    async def request_approval(
        self,
        tool_name: str,
        args: dict,
        reason: str = "",
        content: str = "",
        session_id: str = "",
        *,
        tool_call_id: str | None = None
        ) -> ApprovalResult:
        """Request approval for one tool invocation.

        ``tool_call_id`` preserves the originating tool call identity for
        child-session approval feedback when the caller has one.
        """
        ...
