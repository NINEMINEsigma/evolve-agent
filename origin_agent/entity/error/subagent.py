"""Subagent-layer business exceptions."""


from .system import LifecycleFailure


class SubAgentPresentationError(LifecycleFailure):
    """A synchronous child-session display publication failed."""


class CharacterProfileError(ValueError):
    """角色档案不存在、无效或引用不可用 Profile。"""
