"""Request and response data that depends on the A1V1 message types."""

from pydantic import BaseModel, ConfigDict, Field

from entity.history_type import ModelMessage, ReplyPart, UserMessage
from entity.puretype import (
    AgentResponse, ContextLimitAction, LLMProfile, MessageMetrics, ReplyDisplayPart, ToolCallDelta,
    ToolCallRequest, Usage,
)


class PreparedMultimodalRequest(BaseModel):
    messages: list[ModelMessage]
    last_user_message: UserMessage | None = None


class LLMResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    content: str = ""
    reply_parts: list[ReplyPart] | None = None
    source: str | None = None
    tool_calls: list[ToolCallRequest] = Field(default_factory=list)
    finish_reason: str = "stop"
    reasoning_content: str | None = None
    usage: Usage = Field(default_factory=Usage)
    metrics: MessageMetrics | None = None


class StreamChunk(BaseModel):
    model_config = ConfigDict(frozen=True)

    content_delta: str | None = None
    completed_response: LLMResponse | None = None
    reply_parts: list[ReplyPart] | None = None
    source: str | None = None
    reply_part: ReplyDisplayPart | None = None
    reasoning_delta: str | None = None
    tool_call: ToolCallRequest | None = None
    tool_call_delta: ToolCallDelta | None = None
    # 尚未绑定调用 ID 的工具名或参数也参与计时，不传输展示片段。
    unbound_tool_delta: ToolCallDelta | None = Field(default=None, exclude=True)
    # 同一流续传时，清理上一请求留下的未完成调用，不对外传输。
    discarded_tool_call_indices: tuple[int, ...] = Field(default=(), exclude=True)
    finish_reason: str | None = None
    usage: Usage | None = None
    error: str | None = None
    error_code: int | None = None


class WorkerResult(BaseModel):
    reply_parts: list[ReplyPart] | None = None
    source: str | None = None
    character_name: str
    parsed_json: AgentResponse
    raw_json: str = ""
    stream_buffer: list[str] = Field(default_factory=list)
    stream_id: str = ""
    total_token_usage: int = 0
    last_prompt_tokens: int = 0
    reasoning: str | None = None
    # 仅供回复保存后按原请求配置复核预算，不对外传输。
    measured_request_profile: LLMProfile | None = Field(default=None, exclude=True, repr=False)
    context_limit_action: ContextLimitAction = ContextLimitAction.CONTINUE
    last_metrics: MessageMetrics | None = None
    stop_cascade: bool = False
    error: str | None = None
