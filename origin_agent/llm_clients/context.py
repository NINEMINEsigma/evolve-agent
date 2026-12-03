"""Per-request context assembly shared by History-consuming clients."""

from collections.abc import Callable
from typing import Literal, TYPE_CHECKING

from entity.history_type import History, SystemPromptMessage
from entity.puretype_after import PreparedMultimodalRequest
from entity.puretype.soul import MainAgentIdentity
from util.message_content import text_content_blocks

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext


class AgentHistoryContext:
    """Own the isolated model view for one logical request, including its retries."""

    def __init__(
        self, actor: "ToolContext", system_prompts: Callable[[], list[str]], *,
        tool_media_only: bool = False, dynamic_suffix: bool = True,
    ) -> None:
        self.actor = actor
        self.system_prompts = system_prompts
        self.tool_media_only = tool_media_only
        self.dynamic_suffix = dynamic_suffix
        self._view: PreparedMultimodalRequest | None = None
        self._source: History | None = None
        self._reply_source: str | None = None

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
            scope = loop.get_tool_availability_scope()
            loaded = loop.get_loaded_toolsets()
            prompts = []
            if main_identity is not None:
                prompts.extend(build_agent_system_prompt(
                    actor.runtime_context, collect_skill_prompts(), scope, profile=actor.llm_profile,
                    session_id=actor.session_id, loaded_toolsets=loaded, main_identity=main_identity,
                ))
            prompts.extend(role_prompts)
            spaces = build_dynamic_sandbox_spaces_block(actor.app.get_system(ISandbox))
            if spaces:
                prompts.append(spaces)
            if mode == "child":
                catalog = build_toolset_catalog_block(loaded, scope)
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

        return cls(actor, instructions, tool_media_only=mode in ("child", "task"), dynamic_suffix=mode != "multi")

    async def prepare(
        self, history: History, character: str, *, reply_source: str | None = None,
    ) -> PreparedMultimodalRequest:
        current = self._source if self._view is not None else self.actor.loop.history
        if character != self.actor.character_name or history is not current:
            raise ValueError("History context does not belong to this Agent request")
        if self._view is not None:
            if self._reply_source != reply_source:
                raise ValueError("History context reply source changed during a logical request")
            return self._view

        from llm_clients.media import prepare_main_multimodal_request, prepare_tool_media_request

        prompts = [SystemPromptMessage(character_name=character, content=text_content_blocks(text))
                   for text in self.system_prompts()]
        last = history.find_last_user_message() if self.dynamic_suffix else None
        prepare = prepare_tool_media_request if self.tool_media_only else prepare_main_multimodal_request
        request = await prepare(history, self.actor, last_user_message=last, reply_source=reply_source)
        request.messages[:0] = prompts
        self._view = request
        self._source = history
        self._reply_source = reply_source
        return request
