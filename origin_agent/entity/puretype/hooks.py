"""Transient callback declarations for message hooks."""

from collections.abc import Callable

from pydantic import BaseModel

from entity.context_extension import ContextExtensionBlock


class MessageHookDefinition(BaseModel):
    source_name: str
    msg_fn: Callable[..., ContextExtensionBlock | None] | None = None
    fixator_fn: Callable[..., ContextExtensionBlock | None] | None = None
    system_prompt_fn: Callable[..., str | None] | None = None
