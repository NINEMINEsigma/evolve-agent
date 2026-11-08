"""Build character runtime Profiles without creating model connections."""

from __future__ import annotations

from collections.abc import Mapping
import logging

from entity.puretype import AgentProfile, CharacterProfile, LLMProfile, ToolAvailability
from entity.puretype.soul import MainAgentIdentity
from entry.agent_support.messages import build_agent_system_prompt, collect_skill_prompts
from interface.llm_profile_store import ILLMProfileStore
from subagent.profile import get_character_system_prompts
from system.context import RuntimeContext
from util.templates import render_multi_agent_prompt

logger = logging.getLogger(__name__)


def resolve_main_agent_prompts(
    parent_ctx: RuntimeContext,
    profile: LLMProfile,
    *,
    main_identity: MainAgentIdentity,
    session_id: str,
    loaded_toolsets: set[str] | None = None,
) -> list[str]:
    return build_agent_system_prompt(
        parent_ctx,
        collect_skill_prompts(),
        tool_availability_scope=ToolAvailability.MULTI_AGENT,
        profile=profile,
        main_identity=main_identity,
        session_id=session_id,
        loaded_toolsets=loaded_toolsets,
    )


def build_agent_profiles(
    agents: list[str],
    main_agent_name: str,
    system_prompt_template: str,
    profiles: Mapping[str, CharacterProfile],
    profile_store: ILLMProfileStore,
    *,
    session_id: str = "",
    skip_missing_subagent: bool = False,
) -> dict[str, AgentProfile]:
    result: dict[str, AgentProfile] = {}
    for name in agents:
        common = render_multi_agent_prompt(system_prompt_template, name)
        if name == main_agent_name:
            result[name] = AgentProfile(character_name=name, system_prompts=[common])
            continue
        character = profiles.get(name)
        if character is None or character.error is not None or character.llm_profile is None:
            error = (
                f"Character profile '{name}' not found (session={session_id})"
                if character is None
                else character.error or f"Character profile '{name}' has no LLM Profile"
            )
            if skip_missing_subagent:
                logger.warning("Skipping unavailable character | session=%s name=%s error=%s", session_id, name, error)
                continue
            raise ValueError(error)
        snapshot = profile_store.snapshot_profile(character.llm_profile)
        result[name] = AgentProfile(
            character_name=name,
            system_prompts=[*get_character_system_prompts(character), common],
            llm_profile=snapshot,
        )
    return result
