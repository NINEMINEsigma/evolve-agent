"""Restore a saved selection without hiding damaged storage or selecting another Profile."""

import logging

from entity.error import ProfileNotFoundError
from entity.puretype import LLMProfile
from interface.llm_profile_store import ILLMProfileStore
from system.session_store import SessionStore

logger = logging.getLogger(__name__)


def resolve_saved_session_profile(
    session_store: SessionStore, session_id: str, profile_store: ILLMProfileStore,
) -> LLMProfile | None:
    with profile_store.locked():
        name = session_store.read_active_profile_name(session_id)
        if not name:
            return None
        try:
            return profile_store.resolve_profile_name(name)
        except ProfileNotFoundError:
            logger.warning("Saved LLM Profile is unavailable | session=%s name=%r", session_id, name)
            return None
