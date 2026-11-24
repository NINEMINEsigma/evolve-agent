"""
Agentspace changes hook for dynamic context.

The snapshot is stored with the user message and sent only through the
existing dynamic suffix path for the last user message.

格式：
<|im_agentspace_changes_start|>
User changes in agentspace:
- modified: path/to/file
- created: path/to/new
<|im_agentspace_changes_end|>

内部导入全部放在函数体内：hook 以 spec_from_file_location 动态加载，
模块级导入会在 sys.path 尚未注入 agent 根目录时导致整个文件加载失败。
"""

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from entity.messages import ContextExtensionBlock

logger = logging.getLogger(__name__)


def hook_message(session_id: str = "", workspace: str = "", **kwargs) -> "ContextExtensionBlock | None":
    """Consume pending changes and return no block when there are none."""
    from entity.messages import ContextExtensionBlock

    try:
        from system.application import Application
        from interface.agentspace_service import IAgentspaceService
        result = Application.current().get_system(IAgentspaceService).flush_pending_changes()
        return ContextExtensionBlock.from_text(tag="agentspace_changes", text=result) if result else None
    except Exception:
        logger.debug("agentspace_changes_hook failed", exc_info=True)
        return None