"""Typed execution boundary for discovered MCP tools."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from mcp.types import ToolAnnotations
from pydantic import BaseModel, ValidationError

from entity.error import LifecycleFailure

if TYPE_CHECKING:
    from gateway.interagent.context import InteragentToolContext

InputT = TypeVar("InputT", bound=BaseModel)
OutputT = TypeVar("OutputT", bound=BaseModel)


class BaseInteragentTool(ABC):
    name: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    annotations: ToolAnnotations

    @abstractmethod
    async def call(self, context: InteragentToolContext, arguments: dict[str, Any]) -> BaseModel:
        """Validate arguments and run one invocation."""


class InteragentTool(BaseInteragentTool, Generic[InputT, OutputT]):
    input_model: type[InputT]
    output_model: type[OutputT]
    annotations = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)

    async def call(self, context: InteragentToolContext, arguments: dict[str, Any]) -> OutputT:
        request = self.input_model.model_validate(arguments)
        try:
            result = await self.handle(context, request)
            if not isinstance(result, self.output_model):
                raise LifecycleFailure(f"MCP tool returned the wrong result type: {self.name}")
            return self.output_model.model_validate(result.model_dump(mode="python"))
        except ValidationError as error:
            raise LifecycleFailure(f"MCP tool result validation failed: {self.name}") from error

    @abstractmethod
    async def handle(self, context: InteragentToolContext, request: InputT) -> OutputT:
        """Implement one typed business operation."""
