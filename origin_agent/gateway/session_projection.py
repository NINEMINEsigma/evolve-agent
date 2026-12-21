"""从单一 parents 事实生成调用局部的会话关系投影。"""

from collections.abc import Sequence

from entity.puretype import SessionInfo, SessionView


def project_session_views(sessions: Sequence[SessionInfo]) -> list[SessionView]:
    """保持输入列表顺序，复制元数据并派生完整、有序的延续关系。"""
    by_id = {info.id: info for info in sessions}
    children: dict[str, set[str]] = {info.id: set() for info in sessions}
    for info in sessions:
        for parent_id in info.parents:
            if parent_id in children:
                children[parent_id].add(info.id)

    result: list[SessionView] = []
    for info in sessions:
        continuations = sorted(
            children[info.id], key=lambda sid: (by_id[sid].created_at, sid),
        )
        result.append(SessionView(
            id=info.id,
            status=info.status,
            created_at=info.created_at,
            title=info.title,
            parents=list(info.parents),
            parent=info.parents[0] if info.parents else None,
            pinned=info.pinned,
            last_activity_at=info.last_activity_at,
            tags=list(info.tags),
            fixed_builtin=info.fixed_builtin,
            loaded_toolsets_locked=info.loaded_toolsets_locked,
            loaded_toolsets=list(info.loaded_toolsets),
            continuations=continuations,
        ))
    return result
