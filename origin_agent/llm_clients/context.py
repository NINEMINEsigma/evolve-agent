"""Per-request context assembly shared by History-consuming clients."""

from collections.abc import Callable
from copy import deepcopy
from typing import Any, Literal, TYPE_CHECKING

from abstract.llm.history_context import RequestBodyEncoder
from entity.history_type import History, SystemPromptMessage
from llm_clients.media import MediaRequestPlan, prepare_media_request, require_media_request_ready
from llm_clients.message_view import request_template_reader
from system.templates import read_template
from util.json_value import same_json_value
from entity.puretype_after import PreparedMultimodalRequest
from entity.puretype.soul import MainAgentIdentity
from util.message_content import text_content_blocks

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext


def _stream_options(
    tools: list[dict[str, Any]] | None, response_format: dict[str, str] | None, require_tool_call: bool,
) -> dict[str, Any]:
    return {"tools": tools, "response_format": response_format, "require_tool_call": require_tool_call}


class AgentHistoryContext:
    """Own the isolated model view for one logical request, including its retries."""

    def __init__(
        self, actor: "ToolContext", system_prompts: Callable[[], list[str]], *,
        dynamic_suffix: bool = True,
    ) -> None:
        self.actor = actor
        self.system_prompts = system_prompts
        self.dynamic_suffix = dynamic_suffix
        self._plan: MediaRequestPlan | None = None
        self._source: History | None = None
        self._reply_source: str | None = None
        self._reader = request_template_reader(read_template)
        self._stream_body: dict[str, Any] | None = None
        self._stream_owner: object | None = None
        self._stream_options: dict[str, Any] | None = None

    @classmethod
    def for_agent(cls, actor: "ToolContext", *, main_identity: MainAgentIdentity | None = None,
                  role_prompts: tuple[str, ...] = (), mode: Literal["main", "multi", "child", "task"] = "main",
                  final_round: bool = False) -> "AgentHistoryContext":
        def instructions() -> list[str]:
            if mode == "task":
                return []
            from entry.agent_support.messages import build_agent_system_prompt, build_toolset_catalog_block, collect_skill_prompts
            from interface.sandbox import ISandbox
            from system.prompt import build_dynamic_sandbox_spaces_block
            from system.mods import load_mod_catalog_block

            loop = actor.loop
            loaded = loop.get_loaded_toolsets()
            prompts = []
            if main_identity is not None:
                prompts.extend(build_agent_system_prompt(
                    actor.runtime_context, collect_skill_prompts(), profile=actor.llm_profile,
                    session_id=actor.session_id, loaded_toolsets=loaded, main_identity=main_identity,
                ))
            prompts.extend(role_prompts)
            spaces = build_dynamic_sandbox_spaces_block(actor.app.get_system(ISandbox))
            if spaces:
                prompts.append(spaces)
            if mode == "child":
                catalog = build_toolset_catalog_block(loaded, actor.character_name)
                if catalog:
                    prompts.append(catalog)
            if mode == "multi":
                prompts.extend(loop.collect_system_prompt_extensions())
                if final_round:
                    from interface.filesystem import IFileSystem
                    from system.paths import get_templates_dir
                    from util.templates import render_multi_agent_prompt
                    path = get_templates_dir() / "multiagent" / "multi_agent_final_round_prompt.txt"
                    template = actor.app.get_system(IFileSystem).read_text(path, encoding="utf-8")
                    prompts.append(render_multi_agent_prompt(template, actor.character_name))
            mods = load_mod_catalog_block()
            if mods:
                prompts.append(mods)
            if mode != "multi":
                prompts.extend(loop.collect_system_prompt_extensions())
            if mode != "child":
                from entity.constant.session_goals import GOAL_STATE_TEMPLATE
                from interface.session_manager import ISessionManager
                from system.session_goals.prompt import build_goal_state_block
                from system.templates import read_template
                goal = actor.app.get_system(ISessionManager).goals.prompt_snapshot(actor.session_id, actor.character_name)
                block = build_goal_state_block(goal)
                if goal.can_manage:
                    block = read_template(GOAL_STATE_TEMPLATE).replace("{{state}}", block)
                prompts.append(block)
            return prompts

        return cls(actor, instructions, dynamic_suffix=mode != "multi")

    async def prepare(
        self, history: History, character: str, *, reply_source: str | None = None,
    ) -> PreparedMultimodalRequest:
        current = self._source if self._plan is not None else self.actor.loop.history
        if character != self.actor.character_name or history is not current:
            raise ValueError("History context does not belong to this Agent request")
        if self._plan is not None:
            if self._reply_source != reply_source:
                raise ValueError("History context reply source changed during a logical request")
            return self._plan.view

        prompts = [SystemPromptMessage(character_name=character, content=text_content_blocks(text))
                   for text in self.system_prompts()]
        last = history.find_last_user_message() if self.dynamic_suffix else None
        plan = await prepare_media_request(history, self.actor, last_user_message=last, reply_source=reply_source)
        plan.prepend_prompts(prompts)
        self._plan = plan
        self._source = history
        self._reply_source = reply_source
        return plan.view

    async def build_request_body(self, encode: RequestBodyEncoder) -> dict[str, Any]:
        if self._plan is None:
            raise RuntimeError("Agent request context was not prepared")
        return await self._plan.with_budget(encode)

    def require_request_ready(self) -> None:
        require_media_request_ready(self.actor)

    def request_template_reader(self) -> Callable[[str], str]:
        return self._reader

    def find_initial_stream_body(
        self, owner: object, *, tools: list[dict[str, Any]] | None,
        response_format: dict[str, str] | None, require_tool_call: bool,
    ) -> dict[str, Any] | None:
        if self._stream_body is not None and (
            self._stream_owner is not owner or self._stream_options is None or not same_json_value(
                self._stream_options, _stream_options(tools, response_format, require_tool_call),
            )
        ):
            raise ValueError("Initial stream request changed during a logical request")
        return self._stream_body

    def remember_initial_stream_body(
        self, owner: object, body: dict[str, Any], *, tools: list[dict[str, Any]] | None,
        response_format: dict[str, str] | None, require_tool_call: bool,
    ) -> None:
        if self._plan is None or self._stream_body is not None:
            raise RuntimeError("Invalid initial stream body registration")
        self._stream_options = deepcopy(_stream_options(tools, response_format, require_tool_call))
        self._stream_owner = owner
        self._stream_body = body
