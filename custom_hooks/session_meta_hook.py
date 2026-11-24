"""
会话元数据 hook。

在每轮用户消息中，通过 hook_message 注入：
1. 当前会话标题 + 完整会话 ID + tags
2. 当前审批模式（manual / handsfree / yolo）
3. 父子会话簇（主父祖先及全部后代分支，完整标注多父关系、标题与 ID）
4. 跨会话导航追踪（吸收原 session_track_hook 逻辑）

关系通过公开 get_session_views(include_colloquy=True) 取得调用局部投影；
标题等元数据通过 get(sid) 获取内部 SessionInfo，不维护反向关系。
Application 只注册接口槽位（ISessionManager / IAgentspaceService），
用具体实现类查询会抛 RuntimeError，因此这里一律按接口取系统。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from interface.session_manager import ISessionManager
    from entity.puretype import SessionInfo
    from entity.messages import ContextExtensionBlock

logger = logging.getLogger(__name__)


def _get_session_title(sid: str, sm: ISessionManager) -> str:
    """获取会话标题，colloquy 会话强制返回 '随意聊聊'。"""
    from entity.constant import COLLOQUY_SESSION_ID
    if sid == COLLOQUY_SESSION_ID:
        return "随意聊聊"
    info = sm.get(sid)
    if info is None:
        return "(unknown)"
    return info.title or "(untitled)"


def _format_session_identity(sid: str, sm: ISessionManager) -> str:
    """统一保留标题和完整会话 ID，供会话召回使用。"""
    return f"{_get_session_title(sid, sm)} (id: {sid})"


def _collect_merge_sources(
    info: SessionInfo | None,
    sm: ISessionManager,
    *,
    tree_parent_id: str | None,
) -> str:
    """标注树行实际父会话之外的所有现存父会话，不消耗遍历状态。"""
    if info is None:
        return ""
    extras: list[str] = []
    seen: set[str] = set()
    for parent_sid in info.parents:
        if parent_sid == tree_parent_id or parent_sid in seen:
            continue
        seen.add(parent_sid)
        if sm.get(parent_sid) is None:
            continue
        extras.append(_format_session_identity(parent_sid, sm))
    if not extras:
        return ""
    return f" (also from: {', '.join(extras)})"


def _build_cluster_tree(
    session_id: str,
    sm: ISessionManager,
    visited: set[str] | None = None,
) -> list[tuple[str, int, bool]]:
    """从主父系最远祖先展开全部后代，实体去重但完整标注父边。

    关系只读公开投影；树行记录实际展示父，避免非主父先到时丢失主父。
    迭代遍历允许历史中的汇聚或环，且不修改或修复原始关系。
    """
    if visited is None:
        visited = set()
    if session_id in visited:
        return []
    views = {view.id: view for view in sm.get_session_views(include_colloquy=True)}
    if session_id not in views:
        return []

    # 祖先查找与实体渲染使用不同集合，不能提前屏蔽祖先或合并节点。
    root_sid = session_id
    ancestors = {session_id}
    while views[root_sid].parents:
        parent_sid = views[root_sid].parents[0]
        if parent_sid in ancestors or parent_sid not in views:
            break
        ancestors.add(parent_sid)
        root_sid = parent_sid

    result: list[tuple[str, int, bool]] = []
    stack: list[tuple[str, int, str | None]] = [(root_sid, 0, None)]
    while stack or session_id not in visited:
        if not stack:
            # 外部 visited 或异常历史可能屏蔽祖先路径，当前会话仍需展示。
            stack.append((session_id, 0, None))
        sid, level, tree_parent_id = stack.pop()
        if sid in visited:
            continue
        visited.add(sid)
        info = views[sid]
        merge_note = _collect_merge_sources(info, sm, tree_parent_id=tree_parent_id)
        identity = _format_session_identity(sid, sm) + merge_note
        result.append((identity, level, sid == session_id))
        for child_sid in reversed(info.continuations):
            if child_sid not in visited:
                stack.append((child_sid, level + 1, sid))
    return result


def _format_cluster(cluster: list[tuple[str, int, bool]]) -> str:
    """将会话簇扁平列表格式化为树状缩进文本。"""
    if not cluster:
        return ""
    lines: list[str] = []
    for title, level, is_current in cluster:
        prefix = "  " * level + "- "
        if is_current:
            lines.append(f"{prefix}← Current: {title}")
        else:
            lines.append(f"{prefix}{title}")
    return "\n".join(lines)


def _format_navigation(session_id: str, workspace: str) -> str:
    """
    跨会话导航追踪（吸收原 session_track_hook 逻辑）。
    使用全局 cache 文件 session_meta_hook.json。
    """
    cache_path: Path = Path(workspace) / "session_cache" / "session_meta_hook.json"
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    if not cache_path.exists():
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump({"session_queue": [session_id]}, f, ensure_ascii=False)
        return ""

    with open(cache_path, "r", encoding="utf-8") as f:
        cache_data = json.load(f)

    session_queue: list[str] = cache_data["session_queue"]

    if session_id not in session_queue:
        session_queue.append(session_id)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump({"session_queue": session_queue}, f, ensure_ascii=False)
        return ""

    between_sessions = session_queue[session_queue.index(session_id) + 1:]
    session_queue.remove(session_id)
    session_queue.append(session_id)
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump({"session_queue": session_queue}, f, ensure_ascii=False)

    if not between_sessions:
        return ""

    return (
        "Between this message and the user's previous message, "
        f"the user was also chatting in the following conversations: "
        f"{', '.join(between_sessions)}"
    )


def _format_approval_mode(session_id: str) -> str:
    """返回当前会话的审批模式状态文本。"""
    try:
        from system.approval import (
            ApprovalMode,
            get_approval_mode,
            is_handsfree_available,
        )

        mode = get_approval_mode(session_id)
        if mode == ApprovalMode.YOLO:
            return "Approval: yolo"
        if mode == ApprovalMode.HANDSFREE:
            return "Approval: handsfree"
        if is_handsfree_available():
            return "Approval: manual (handsfree available)"
        return "Approval: manual"
    except Exception:
        logger.debug("Failed to get approval mode", exc_info=True)
        return ""


def _format_visual_resources(session_id: str) -> str:
    """格式化服务端解析的三项会话视觉资源状态。"""
    try:
        from system.application import Application
        from interface.agentspace_service import IAgentspaceService
        resources = Application.current().get_system(IAgentspaceService).visual_resources.get_all_states(session_id)
        payload = {}
        for name, state in (
            ("stage", resources.stage),
            ("site", resources.site),
            ("chat_style", resources.chat_style),
        ):
            payload[name] = {
                "status": state.status.value,
                "source_path": state.source_path,
                "effective_path": state.effective_path,
                "redirected": state.redirected,
            }
            if state.redirect_error:
                payload[name]["redirect_error"] = state.redirect_error
        return "VisualResources: " + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        logger.debug("Failed to get session visual resources", exc_info=True)
        return ""


def hook_message(session_id: str = "", workspace: str = "", **kwargs) -> "ContextExtensionBlock | None":
    from entity.messages import ContextExtensionBlock

    try:
        from system.application import Application

        from interface.session_manager import ISessionManager
        sm = Application.current().get_system(ISessionManager)
        info = sm.get(session_id)
        if info is None:
            return None

        # 会话身份处理：标题与完整 ID 使用统一格式
        identity = _format_session_identity(session_id, sm)

        # tags 处理
        tags_str = f" [{', '.join(info.tags)}]" if info.tags else ""

        # 会话簇
        cluster = _build_cluster_tree(session_id, sm)
        cluster_text = _format_cluster(cluster)

        # 导航追踪
        nav_text = _format_navigation(session_id, workspace)

        # 拼接
        parts: list[str] = [f"Session: {identity}{tags_str}"]
        approval_text = _format_approval_mode(session_id)
        if approval_text:
            parts.append(approval_text)
        visual_text = _format_visual_resources(session_id)
        if visual_text:
            parts.append(visual_text)
        if cluster_text:
            parts.append(f"Cluster:\n{cluster_text}")
        if nav_text:
            parts.append(f"Navigation: {nav_text}")

        return ContextExtensionBlock.from_text(tag="session_meta", text="\n".join(parts))
    except Exception:
        logger.debug("session_meta_hook failed", exc_info=True)
        return None