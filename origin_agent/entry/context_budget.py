from __future__ import annotations

from typing import TYPE_CHECKING

from entity.constant import CONTEXT_BUDGET_MARGIN, CONTEXT_OUTPUT_RESERVE_CAP, CONTEXT_OUTPUT_RESERVE_DIVISOR
from entity.puretype import LLMProfile

if TYPE_CHECKING:
    from entry.base_agent_loop import IMainSessionLoop


def effective_context_limit(profile: LLMProfile) -> int:
    """Return the context limit used by budget checks; 0 uses the Profile default."""
    return profile.max_context_tokens or LLMProfile().max_context_tokens


def is_session_context_over_limit(
    main_loop: IMainSessionLoop, *, request: tuple[str, LLMProfile] | None = None,
) -> bool:
    """Check current participants, or one request using its fixed role and profile."""
    candidates = (request,) if request is not None else main_loop.iter_context_profiles()
    for character_name, profile in candidates:
        prompt_tokens = main_loop.get_context_tokens(character_name)
        if prompt_tokens == 0 or profile is None:
            continue
        max_output = profile.max_output_tokens or LLMProfile().max_output_tokens
        max_context = effective_context_limit(profile)
        # Dropping the fractional token is exact when comparing >= an integer limit.
        reserve = min(CONTEXT_OUTPUT_RESERVE_CAP, max_output // CONTEXT_OUTPUT_RESERVE_DIVISOR)
        if prompt_tokens + reserve + CONTEXT_BUDGET_MARGIN >= max_context:
            return True
    return False
