"""ColloquyLoop — "随意聊聊"会话循环，继承 ParentAgentLoop。

与 ParentAgentLoop 的差异：
- 工具集仅限 buildin_tools/tools 和 buildin_tools/extools（排除 multiagenttools/automation/MCP）
- 会话永不旋转/过期，不可删除/终结
- 上下文超限时采用滑动窗口压缩最早 30% 消息，而非旋转会话
"""

from __future__ import annotations

from interface.tool_registry import IToolRegistry

import logging

from entity.puretype import Loop, SessionTerminationResult
from entity.constant import COLLOQUY_TOOLSET_WHITELIST
from entry.parent_agent_loop import ParentAgentLoop

logger = logging.getLogger(__name__)


class ColloquyLoop(ParentAgentLoop):
    """随意聊聊会话循环 — 不旋转、不归档，超限时滑动窗口压缩。

    继承 ParentAgentLoop 的全部工具循环、流式 LLM 和 hooks 能力，
    会话服务固定原地压缩策略，仅覆写工具过滤和 session 保护逻辑。
    """

    @property
    def loop_type(self) -> Loop:
        """Return the actual built-in Colloquy main-session Loop type."""
        return Loop.colloquy

    # ========================================================================
    # 工具过滤
    # ========================================================================

    def _get_tool_definitions(self) -> list[dict]:
        """返回白名单范围内且已加载的工具 schema。

        在 `_get_effective_tool_definitions()`（已加载工具集 × MAIN scope）基础上，
        叠加 ColloquyLoop 工具集白名单过滤。
        """
        definitions: list[dict] = self._get_effective_tool_definitions()
        from system.application import Application
        tool_registry = Application.current().get_system(IToolRegistry)
        filtered: list[dict] = []
        for d in definitions:
            func = d.get("function") or {}
            name = func.get("name", "")
            entry = tool_registry.get_tool(name)
            if entry and entry.toolset in COLLOQUY_TOOLSET_WHITELIST:
                filtered.append(d)
        return filtered

    # ========================================================================
    # Session 保护
    # ========================================================================

    async def terminate_session(self) -> SessionTerminationResult:
        """colloquy session 不可终结。"""
        logger.warning("Colloquy session terminate rejected | session=%s", self.session_id)
        return SessionTerminationResult(
            terminated=False,
            session_id=self.session_id,
            error="colloquy session cannot be terminated",
        )

    def pop_session_rotated(self) -> str | None:
        """colloquy session 永不旋转。"""
        return None
