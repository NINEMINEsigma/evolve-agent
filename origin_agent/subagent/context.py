"""Build complete startup material for ordinary and temporary Agents."""

from __future__ import annotations

from entity.puretype import CharacterProfile, LLMProfile, SubRuntimeContext
from interface.llm_profile_store import ILLMProfileStore
from subagent.profile import get_character_system_prompts
from system.context import RuntimeContext
from system.templates import read_template


def build_subagent_context(
    profile: CharacterProfile,
    parent_ctx: RuntimeContext,
    profile_store: ILLMProfileStore,
) -> SubRuntimeContext:
    if profile.error is not None or profile.llm_profile is None:
        raise ValueError(profile.error or f"Character profile '{profile.name}' has no LLM Profile")
    snapshot = profile_store.snapshot_profile(profile.llm_profile)
    prompts = [_default_system_prompt()]
    tools_doc = read_template("tools.txt")
    if tools_doc:
        prompts.append(tools_doc.replace("{{gateway_port}}", str(parent_ctx.gateway_port)))
    prompts.extend(get_character_system_prompts(profile))
    return SubRuntimeContext(llm_profile=snapshot, system_prompts=prompts)


def build_taskagent_context(
    profile: LLMProfile,
    parent_ctx: RuntimeContext,
) -> SubRuntimeContext:
    if not profile.llm_client_name:
        raise ValueError("The inherited LLM Profile has an empty LLM client module name")
    return SubRuntimeContext(
        llm_profile=profile,
        system_prompts=[],
        tool_timeout=parent_ctx.tool_timeout,
    )


def _default_system_prompt() -> str:
    return read_template("subagent/subagent_system.txt")
