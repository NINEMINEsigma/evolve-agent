"""Shared typed queries for local tools and the interagent MCP boundary."""

from entity.puretype import CurrentAgentContext, ListLLMProfilesResult, SessionUsageResult
from interface.llm_profile_store import ILLMProfileStore
from interface.session_manager import ISessionManager


def get_session_usage(manager: ISessionManager, session_id: str) -> SessionUsageResult:
    loop = manager.ensure_session_loop(session_id)
    usage = loop.get_usage_snapshot()
    contexts: dict[str, CurrentAgentContext] = {}
    for name, limit in loop.get_context_limits().items():
        measured = usage.agents.get(name)
        contexts[name] = CurrentAgentContext(
            prompt_tokens=measured.prompt_tokens if measured is not None else None,
            max_context_tokens=limit.max_context_tokens,
            model=limit.model,
        )
    return SessionUsageResult(session_id=session_id, usage=usage, contexts=contexts)


def list_llm_profiles(profiles: ILLMProfileStore) -> ListLLMProfilesResult:
    with profiles.locked():
        return ListLLMProfilesResult(profile_names=sorted(profile.name for profile in profiles.list_profiles()))
