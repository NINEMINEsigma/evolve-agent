'''
Token 使用量上下文扩展 hook。
注入会话累计消耗及按角色的最近请求用量快照；unknown 与已测零分开。
通过 Loop 的公共查询读取，首次查询可由 Loop 恢复持久化记录。

内部导入全部放在函数体内：hook 以 spec_from_file_location 动态加载，
模块级导入会在 sys.path 尚未注入 agent 根目录时导致整个文件加载失败。
'''

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from entity.messages import ContextExtensionBlock

logger = logging.getLogger(__name__)


def hook_message(session_id: str = "", workspace: str = "", **kwargs) -> "ContextExtensionBlock | None":
    from entity.messages import ContextExtensionBlock

    try:
        from system.application import Application
        from interface.session_manager import ISessionManager
        sm = Application.current().get_system(ISessionManager)
        if sm is None:
            return None
        loop_wrap = sm.get_loop(session_id)
        if loop_wrap is None:
            return None
        snapshot = loop_wrap.get_usage_snapshot()
        entries = []
        for name, usage in snapshot.agents.items():
            if usage is None:
                entries.append(f"{name}: unknown")
            else:
                entries.append(
                    f"{name}: prompt_tokens={usage.prompt_tokens}, "
                    f"max_context_tokens={usage.max_context_tokens}, model={usage.model}"
                )
        text = (
            f"Token usage: cumulative_session_total={snapshot.token_usage} "
            "(cumulative consumption, not context occupancy). "
            "Per-Agent recent-request snapshots (not a live History token estimate; "
            "unknown means no valid measurement, 0 means measured zero): "
            + "; ".join(entries)
        )
        return ContextExtensionBlock.from_text(tag="token_usage", text=text)
    except Exception:
        logger.debug("token_usage_hook failed", exc_info=True)
        return None
