"""Shared routing rules for queued dynamic callbacks."""

from entity.constant import DYNAMIC_ENDPOINT_SOURCE
from entity.error import LifecycleFailure
from entity.puretype import QueuedMessage


def dynamic_endpoint_target(item: QueuedMessage) -> str | None:
    if item.source != DYNAMIC_ENDPOINT_SOURCE:
        return None
    visible = item.visible_characters
    response = item.response_characters
    if (
        visible is None or len(visible) != 1 or not visible[0]
        or response != visible
    ):
        raise LifecycleFailure("Dynamic endpoint inputs must declare one matching visible and response target")
    return visible[0]


def blocks_tool_input(item: QueuedMessage) -> bool:
    return item.require_tool_call or item.goal_ticket is not None
