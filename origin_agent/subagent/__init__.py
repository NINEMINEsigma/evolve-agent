"""子 Agent 子系统。

核心模块：
- ``context.py`` — Complete startup material builders
- ``loop.py`` — SubAgentLoop
- ``orchestrator.py`` — SubAgentOrchestrator（按主会话管理多个上下文）
"""

from .loop import SubAgentLoop
from .orchestrator import SubAgentOrchestrator

from .profile import CharacterProfileResolver

__all__ = [
    "SubAgentLoop",
    "SubAgentOrchestrator",
    "CharacterProfileResolver",
]