"""Pre-message pure types for tool batch planning and toolset catalog."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .llm import ToolCallRequest


class ToolBatchDecision(BaseModel):
    """Accepted and discarded calls from one model tool-call batch."""

    model_config = ConfigDict(frozen=True)

    accepted: list[ToolCallRequest]
    discarded: list[ToolCallRequest]
    cutoff_tool_call_id: str | None = None


class ToolsetCatalogEntry(BaseModel):
    """One toolset row of the prompt-facing catalog.

    description carries the short description before the toolset is loaded and
    the usage guide after it is loaded; tools lists only the members visible in
    the requested availability scope. Only load_key is used to record loading;
    name and tools are the public names shown to the caller.
    """

    model_config = ConfigDict(frozen=True)

    name: str
    load_key: str
    description: str = ""
    loaded: bool = False
    tools: list[str] = Field(default_factory=list)
