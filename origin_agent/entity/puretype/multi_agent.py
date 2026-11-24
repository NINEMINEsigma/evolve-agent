"""Pre-message response data for shared-history multi-Agent execution."""

from pydantic import BaseModel, Field

from .llm import MessageMetrics
from .assistant import AssistantContent
from .context_limit import ContextLimitAction


class AgentResponse(BaseModel):
    content: str = ""
    visible_characters: list[str] = Field(default_factory=list)
    response_characters: list[str] = Field(default_factory=list)
    reasoning: str | None = None


class WorkerResult(BaseModel):
    assistant_content: AssistantContent | None = None
    character_name: str
    parsed_json: AgentResponse
    raw_json: str = ""
    stream_buffer: list[str] = Field(default_factory=list)
    stream_id: str = ""
    total_token_usage: int = 0
    last_prompt_tokens: int = 0
    reasoning: str | None = None
    context_over_limit: bool = False
    context_limit_action: ContextLimitAction = ContextLimitAction.CONTINUE
    last_metrics: MessageMetrics | None = None
    stop_cascade: bool = False
    error: str | None = None
