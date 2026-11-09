"""Transient callback declarations for message hooks."""

from collections.abc import Callable

from pydantic import BaseModel


class MessageHookDefinition(BaseModel):
    source_name: str
    tag_fn: Callable[..., str]
    msg_fn: Callable[..., str | None] | None = None
    fixator_fn: Callable[..., str | None] | None = None
    system_prompt_fn: Callable[..., str | None] | None = None
