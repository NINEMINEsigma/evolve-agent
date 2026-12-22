"""Object tools and non-persistent, invocation-owned phase materials."""

from __future__ import annotations

from abc import ABC, abstractmethod
import inspect
import threading
from typing import Any, Awaitable, Callable, Generic, TYPE_CHECKING, TypeVar

from pydantic import BaseModel, ConfigDict, model_validator

from entity.error import LifecycleFailure
from entity.messages import ToolResultMessage
from entity.puretype import ToolDangerLevel
from entity.puretype_after import ToolOutput
from util.tool_results import check_error_result_effects

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext


S = TypeVar("S", bound=BaseModel | None)


class ToolHandlerResult(BaseModel, Generic[S]):
    """Keep the public result separate from private invocation state."""

    model_config = ConfigDict(strict=True, extra="forbid", revalidate_instances="never")

    output: ToolOutput
    state: S | None = None

    @model_validator(mode="before")
    @classmethod
    def _require_existing_state(cls, value: object) -> object:
        if isinstance(value, ToolHandlerResult):
            state = value.state
        elif isinstance(value, dict):
            state = value.get("state")
        else:
            raise TypeError("Tool handler results require named fields")
        if state is not None and not isinstance(state, BaseModel):
            raise TypeError("Tool state must be an existing concrete model instance")
        return value


class ToolPostprocessEffect:
    """Carry completed postprocessing effects back to the owning Loop."""

    def __init__(
        self,
        *,
        suppress_tool_result_event: bool = False,
        discarded_tool_call_ids: tuple[str, ...] = (),
        replacement_result: ToolOutput | None = None,
        stop_current_round: bool = False,
        loop_replaced: bool = False,
        evolution_requested: bool = False,
        completion_message: str | None = None,
        system_message: str | None = None
        ) -> None:
        self.suppress_tool_result_event = suppress_tool_result_event
        self.discarded_tool_call_ids = discarded_tool_call_ids
        self.replacement_result = replacement_result
        self.stop_current_round = stop_current_round
        self.loop_replaced = loop_replaced
        self.evolution_requested = evolution_requested
        self.completion_message = completion_message
        self.system_message = system_message


class ToolExecution(ABC):
    """Hold mutable state for exactly one call, never on a shared tool instance."""

    def __init__(
        self,
        *,
        tool: BaseTool,
        arguments: dict[str, Any],
        context: ToolContext,
        tool_call_id: str
        ) -> None:
        self.tool = tool
        self.arguments = arguments
        self.context = context
        self.tool_call_id = tool_call_id
        self.result: ToolOutput | None = None
        self.body_executed = False
        self.body_completed_normally = False
        self.history_index: int | None = None
        self.result_message: ToolResultMessage | None = None
        self.history_updated = False
        self._cancel_requested = threading.Event()

    def mark_cancelled(self) -> None:
        self._cancel_requested.set()

    @property
    def cancel_requested(self) -> bool:
        return self._cancel_requested.is_set()

    def mark_history_updated(self) -> None:
        """Record a structural History change after required commit/persistence succeeds."""
        self.history_updated = True

    @abstractmethod
    def invoke_before(self) -> None | Awaitable[None]:
        """Invoke the typed tool's preparation phase."""
        raise NotImplementedError

    @abstractmethod
    def invoke_body_sync(self) -> None:
        """Run and publish a synchronous typed result."""
        raise NotImplementedError

    @abstractmethod
    async def invoke_body_async(self) -> None:
        """Run and publish an asynchronous typed result."""
        raise NotImplementedError

    @abstractmethod
    def invoke_after(self) -> ToolPostprocessEffect | Awaitable[ToolPostprocessEffect]:
        """Invoke the typed tool's post-commit phase."""
        raise NotImplementedError

    @abstractmethod
    def clear_body_result(self) -> None:
        """Clear unpublished body material while retaining execution facts."""
        raise NotImplementedError


class BaseTool(ABC):
    """An invocation-independent tool definition with optional lifecycle phases."""

    def __init__(
        self,
        *,
        name: str,
        toolset: str,
        schema: dict[str, Any],
        is_async: bool = False,
        description: str = "",
        max_result_size_chars: int | None = None,
        dynamic_schema_overrides: Callable[[], dict[str, Any]] | None = None,
        danger_level: ToolDangerLevel = ToolDangerLevel.safe,
        no_timeout: bool = False,
        resets_turn_counter: bool = False,
        accepts_following_calls: bool = True,
        main_agent_only: bool = False,
        check_fn: Callable[[], bool] | None = None,
        requires_env: tuple[str, ...] = ()
        ) -> None:
        self.name = name
        self.toolset = toolset
        # 公开名称供模型和 History 使用，默认与内部注册键一致。
        self.public_name = name
        self.public_toolset = toolset
        self.schema = schema
        self.is_async = is_async
        self.description = description or str(schema.get("description", ""))
        self.max_result_size_chars = max_result_size_chars
        self.dynamic_schema_overrides = dynamic_schema_overrides
        self.danger_level = danger_level
        self.no_timeout = no_timeout
        self.resets_turn_counter = resets_turn_counter
        self.accepts_following_calls = accepts_following_calls
        self.main_agent_only = main_agent_only
        self.check_fn = check_fn
        self.requires_env = tuple(requires_env)

    def schema_overrides_for_actor(self, character_name: str | None) -> dict[str, Any]:
        """Keep existing context-free schema callbacks compatible."""
        return self.dynamic_schema_overrides() if self.dynamic_schema_overrides else {}

    def ensure_arguments(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """Copy arguments; concrete tools may perform pure validation here."""
        return dict(arguments)

    @abstractmethod
    def create_execution(
        self, *, arguments: dict[str, Any], context: ToolContext, tool_call_id: str,
    ) -> ToolExecution:
        """Create an invocation with the concrete tool's state association."""
        raise NotImplementedError


class TypedTool(BaseTool, Generic[S]):
    """Associate every phase with the declared invocation state type."""

    def __init__(
        self,
        *,
        state_type: type[S],
        name: str,
        toolset: str,
        schema: dict[str, Any],
        is_async: bool = False,
        description: str = "",
        max_result_size_chars: int | None = None,
        dynamic_schema_overrides: Callable[[], dict[str, Any]] | None = None,
        danger_level: ToolDangerLevel = ToolDangerLevel.safe,
        no_timeout: bool = False,
        resets_turn_counter: bool = False,
        accepts_following_calls: bool = True,
        main_agent_only: bool = False,
        check_fn: Callable[[], bool] | None = None,
        requires_env: tuple[str, ...] = (),
    ) -> None:
        if not isinstance(state_type, type) or (
            state_type is not type(None) and (state_type is BaseModel or not issubclass(state_type, BaseModel))
        ):
            raise TypeError("Tool state declarations require a concrete model type or NoneType")
        super().__init__(
            name=name, toolset=toolset, schema=schema, is_async=is_async,
            description=description, max_result_size_chars=max_result_size_chars,
            dynamic_schema_overrides=dynamic_schema_overrides, danger_level=danger_level,
            no_timeout=no_timeout,
            resets_turn_counter=resets_turn_counter, accepts_following_calls=accepts_following_calls,
            main_agent_only=main_agent_only, check_fn=check_fn, requires_env=requires_env,
        )
        self._state_type = state_type

    @property
    def state_type(self) -> type[S]:
        return self._state_type

    def create_execution(
        self, *, arguments: dict[str, Any], context: ToolContext, tool_call_id: str,
    ) -> TypedToolExecution[S]:
        return TypedToolExecution(
            typed_tool=self, arguments=arguments, context=context, tool_call_id=tool_call_id,
        )

    def before_handle(self, execution: TypedToolExecution[S]) -> None | Awaitable[None]:
        """Prepare an approved call. The default phase has no side effects."""
        return None

    @abstractmethod
    def handle(self, execution: TypedToolExecution[S]) -> ToolHandlerResult[S] | Awaitable[ToolHandlerResult[S]]:
        """Perform the tool operation."""
        raise NotImplementedError

    def after_handle(self, execution: TypedToolExecution[S]) -> ToolPostprocessEffect | Awaitable[ToolPostprocessEffect]:
        """Run only after a normally returned body result is committed."""
        return ToolPostprocessEffect()


class TypedToolExecution(ToolExecution, Generic[S]):
    """Retain the concrete tool/state relationship behind common scheduling."""

    def __init__(
        self, *, typed_tool: TypedTool[S], arguments: dict[str, Any],
        context: ToolContext, tool_call_id: str,
    ) -> None:
        super().__init__(
            tool=typed_tool, arguments=arguments, context=context, tool_call_id=tool_call_id,
        )
        self.typed_tool = typed_tool
        self.state: S | None = None

    def invoke_before(self) -> None | Awaitable[None]:
        return self.typed_tool.before_handle(self)

    def invoke_body_sync(self) -> None:
        self.body_executed = True
        result = self.typed_tool.handle(self)
        if isinstance(result, ToolHandlerResult):
            self._accept_result(result)
            return
        if inspect.isawaitable(result):
            raise LifecycleFailure("Synchronous tool body returned an awaitable")
        raise TypeError(f"Tool {self.tool.name} must return a typed ToolHandlerResult")

    async def invoke_body_async(self) -> None:
        self.body_executed = True
        result = self.typed_tool.handle(self)
        if inspect.isawaitable(result):
            result = await result
        if not isinstance(result, ToolHandlerResult):
            raise TypeError(f"Tool {self.tool.name} must return a typed ToolHandlerResult")
        self._accept_result(result)

    def _accept_result(self, result: ToolHandlerResult[S]) -> None:
        check_error_result_effects(result.output)
        state = result.state
        if state is not None and type(state) is not self.typed_tool.state_type:
            raise TypeError(f"Tool {self.tool.name} returned an incompatible state type")
        if result.output.is_error and state is not None:
            raise ValueError("Failed tool results must not publish invocation state")
        self.result = result.output
        self.state = state
        self.body_completed_normally = True

    def invoke_after(self) -> ToolPostprocessEffect | Awaitable[ToolPostprocessEffect]:
        return self.typed_tool.after_handle(self)

    def clear_body_result(self) -> None:
        self.result = None
        self.state = None
        self.body_completed_normally = False


class BaseToolSet:
    """Toolset metadata and immutable declaration snapshot, not a second index."""

    def __init__(
        self,
        *,
        name: str,
        tools: tuple[BaseTool, ...] = (),
        description: str = "",
        usage_guide: str = "",
        loaded_by_default: bool = False,
        check_fn: Callable[[], bool] | None = None,
        requires_env: tuple[str, ...] = ()
        ) -> None:
        self.name = name
        self.public_name = name
        self.agent_name: str | None = None
        self.tools = tuple(tools)
        self.description = description
        self.usage_guide = usage_guide
        self.loaded_by_default = loaded_by_default
        self.check_fn = check_fn
        self.requires_env = tuple(requires_env)
        for tool in self.tools:
            if tool.toolset != name:
                raise ValueError(f"Tool {tool.name!r} belongs to {tool.toolset!r}, not {name!r}")

    def is_visible_to(self, character_name: str | None) -> bool:
        """Limit discovery and invocation independently of session loading."""
        return self.agent_name is None or self.agent_name == character_name

    def preheat(self) -> bool:
        """Check registration availability without starting heavyweight resources."""
        return True


def tool_result(data: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
    """Build a normal tool result payload."""
    return data if data is not None else kwargs


def tool_error(message: str, **extra: Any) -> dict[str, Any]:
    """Build an explicit business rejection payload."""
    return {"error": str(message), **extra}
