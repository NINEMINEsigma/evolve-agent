"""Pre-message response data for shared-history multi-Agent execution."""

from pydantic import BaseModel, Field

class AgentResponse(BaseModel):
    content: str = ""
    visible_characters: list[str] = Field(default_factory=list)
    response_characters: list[str] = Field(default_factory=list)
    reasoning: str | None = None
    visible_tagged: bool = False
    response_tagged: bool = False

