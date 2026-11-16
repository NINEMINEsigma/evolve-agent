"""聊天 gateway 的消息协议类型和 session 管理。

定义所有 WebSocket 消息类型，包括流式相关消息：
  - ``STREAM_DELTA`` — LLM 响应增量（content / reasoning_content）
  - ``STREAM_DONE`` — 流式结束标记（携带 finish_reason）
"""

from __future__ import annotations

from interface.filesystem import IFileSystem
from interface.runtime_system import IRuntimeSystem

import json
import logging
import threading
import uuid
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel

from entity.puretype import LoopMeta, Role, SessionInfo, SessionStatus, SessionView, Loop, GoalRecoveryIndex
from entity.error import LifecycleFailure, SessionAccessError, SessionGoalsStorageError
from entity.constant import COLLOQUY_SESSION_ID, GatewayErrorCode
from gateway.session_projection import project_session_views
from system.session_goals.validation import validate_session_id

logger = logging.getLogger(__name__)


# Re-export from puretype for backward compatibility
from entity.puretype import MessageType, Message


# ---------------------------------------------------------------------------
# Session 管理器
# ---------------------------------------------------------------------------



class SessionManager:
    """
    每个连接的客户端获得唯一 session_id。
    Session 元数据持久化到 JSON 索引文件，使列表在 server 重启后仍然存在。
    """

    def __init__(self, store_path: str | None = None, *, strict_startup: bool = False) -> None:
        import time
        self._sessions: dict[str, SessionInfo] = {}  # sid -> SessionInfo
        self._store_dir: Path | None = Path(store_path) if store_path else None
        self._index_lock: threading.Lock = threading.Lock()
        self._tags: list[str] = []
        self._goal_recovery_index = GoalRecoveryIndex(primary_trusted=False)
        if self._store_dir:
            if not strict_startup:
                self._filesystem.mkdir(self._store_dir, parents=True, exist_ok=True)
            self.load_from_disk(strict_startup=strict_startup)

    @property
    def _filesystem(self) -> IFileSystem:
        from system.application import Application

        return Application.current().get_system(IFileSystem)

    # -- 持久化辅助方法 ------------------------------------------------

    def _index_path(self) -> Path:
        """返回 session 索引 JSON 文件的路径。"""
        assert self._store_dir is not None
        return self._store_dir / "_index.json"

    def _tags_path(self) -> Path:
        """返回全局标签 JSON 文件的路径。"""
        assert self._store_dir is not None
        return self._store_dir / "tags.json"

    def _read_primary_index_strict(self) -> list[dict]:
        """Read original primary evidence without recovery, reconstruction or writes."""
        try:
            data = json.loads(self._filesystem.read_text(self._index_path(), encoding="utf-8"))
            if not isinstance(data, list):
                raise ValueError("Primary session index must be a list")
            seen: set[str] = set()
            for entry in data:
                if not isinstance(entry, dict):
                    raise ValueError("Session index entries must be objects")
                sid = validate_session_id(entry.get("id"))
                if sid in seen:
                    raise ValueError("Duplicate session index identity")
                seen.add(sid)
                if type(entry.get("status")) is not str or entry["status"] not in ("active", "archived"):
                    raise ValueError("Session status must be explicit and valid")
                parents = entry.get("parents")
                if not isinstance(parents, list):
                    raise ValueError("Session parents must be an explicit list")
                for parent in parents:
                    validate_session_id(parent)
                if len(set(parents)) != len(parents):
                    raise ValueError("Duplicate session parents")
                loop_type = entry.get("loop_type", "parent")
                if type(loop_type) is not str or loop_type not in ("parent", "multi", "colloquy"):
                    raise ValueError("Invalid session Loop type")
            return data
        except Exception as error:
            raise SessionGoalsStorageError("Original primary session index is unavailable or invalid") from error

    def get_goal_recovery_index(self) -> GoalRecoveryIndex:
        """Return an isolated startup index snapshot before later initialization writes."""
        return self._goal_recovery_index.model_copy(deep=True)

    def _read_index(self) -> list[dict]:
        """从磁盘读取持久化的 session 索引，损坏时尝试从 .bak 恢复。"""
        if not self._store_dir:
            return []
        idx: Path = self._index_path()
        data: list[dict]
        filesystem = self._filesystem
        if not filesystem.exists(idx):
            # 主文件不存在时尝试从 .bak 恢复（例如前一次写入中途失败）
            backup = idx.with_suffix(".json.bak")
            if filesystem.exists(backup):
                logger.warning("Primary index missing, recovering from backup")
                try:
                    filesystem.copy_file(backup, idx)
                    data = json.loads(filesystem.read_text(idx, encoding="utf-8"))
                    if isinstance(data, list):
                        logger.info("Recovered %d sessions from backup", len(data))
                        return self._upgrade_index_entries(data)
                except Exception:
                    logger.exception("Backup recovery failed")
            return []
        try:
            data = json.loads(filesystem.read_text(idx, encoding="utf-8"))
            return self._upgrade_index_entries(data if isinstance(data, list) else [])
        except Exception:
            logger.exception("Failed to parse session index, trying backup")
            # 尝试读取 .bak 备份
            backup = idx.with_suffix(".json.bak")
            if filesystem.exists(backup):
                try:
                    data = json.loads(filesystem.read_text(backup, encoding="utf-8"))
                    if isinstance(data, list):
                        logger.info("Recovered %d sessions from backup", len(data))
                        return self._upgrade_index_entries(data)
                except Exception:
                    logger.exception("Backup also corrupted")
            # 最终兜底：从会话目录重建索引
            logger.info("Rebuilding session index from directory scan")
            import time as _time
            recovered: list[dict] = []
            for entry in sorted(filesystem.iterdir(self._store_dir)):
                if not filesystem.is_dir(entry):
                    continue
                sid: str = entry.name
                if len(sid) != 12 or not all(c in "0123456789abcdef" for c in sid):
                    continue
                created_at: float = 0.0
                try:
                    created_at = filesystem.stat(entry).st_ctime
                except OSError:
                    created_at = _time.time()
                recovered.append({
                    "id": sid,
                    "created_at": created_at,
                    "status": "active",
                    "title": "",
                    "parents": [],
                    "pinned": False,
                    "last_activity_at": created_at,
                    "tags": [],
                })
            if recovered:
                logger.info("Recovered %d sessions from directory scan", len(recovered))
                return recovered
            logger.critical("Session index lost — no valid backup or directories available")
            return []

    @staticmethod
    def _upgrade_index_entries(entries: list[dict]) -> list[dict]:
        """将旧格式索引中的 parent 升级为 parents 数组，并补齐 tags / loop_type / agents。"""
        for entry in entries:
            if "parent" in entry and "parents" not in entry:
                p = entry.pop("parent")
                entry["parents"] = [p] if p else []
            elif "parents" not in entry:
                entry["parents"] = []
            if "tags" not in entry:
                entry["tags"] = []
            if "loop_type" not in entry:
                entry["loop_type"] = "parent"
            if "agents" not in entry:
                entry["agents"] = None
        return entries

    def _write_index(self, entries: list[dict], *, strict: bool = False) -> None:
        """将 session 索引持久化到磁盘（原子写入 + 备份）。"""
        if not self._store_dir:
            if strict:
                raise SessionGoalsStorageError("Strict index persistence requires a store directory")
            return
        idx = self._index_path()
        # 正常写入时剔除派生与退役字段，不迁移旧反向关系。
        clean_entries: list[dict] = []
        for e in entries:
            clean: dict = dict(e)
            clean.pop("parent", None)
            clean.pop("continuation", None)
            clean.pop("continuations", None)
            clean_entries.append(clean)
        content = json.dumps(clean_entries, ensure_ascii=False, indent=2)
        # 备份失败沿原政策警告；正式写入或替换失败直接传播。
        filesystem = self._filesystem
        if filesystem.exists(idx):
            try:
                filesystem.copy_file(idx, idx.with_suffix(".json.bak"))
            except Exception:
                logger.warning("Failed to backup session index", exc_info=True)
        filesystem.write_text_atomic(idx, content, tmp_suffix=".json.tmp")

    def _write_index_locked(self, entries: list[dict]) -> None:
        """线程安全的 _write_index 包装。"""
        with self._index_lock:
            self._write_index(entries)

    def load_from_disk(self, *, strict_startup: bool = False) -> None:
        """从磁盘加载持久化的 session 到内存。"""
        # 存储目录未显式设置时（例如在代码进化期间丢失），
        # 从 RuntimeContext 获取 workspace 路径。
        if self._store_dir is None:
            try:
                from system.application import Application
                from entity.constant import SESSIONS_DIR_NAME
                ws: Path = Application.current().get_system(IRuntimeSystem).context.workspace
                candidate: Path = ws / SESSIONS_DIR_NAME
                if self._filesystem.exists(candidate):
                    self._store_dir = candidate
            except Exception:
                logger.warning("Failed to resolve workspace sessions directory", exc_info=True)
        if not self._store_dir:
            return
        entries: list[dict] = self._read_primary_index_strict() if strict_startup else self._read_index()
        self._tags = self._read_tags()
        sessions: dict[str, SessionInfo] = {}
        for entry in entries:
            sid: str = entry.get("id", "")
            if sid:
                parents_list: list[str] = entry.get("parents", [])
                sessions[sid] = SessionInfo(
                    id=sid,
                    status=entry.get("status", "active"),
                    created_at=entry.get("created_at", 0),
                    title=entry.get("title", ""),
                    parents=parents_list,
                    parent=parents_list[0] if parents_list else None,
                    pinned=entry.get("pinned", False),
                    last_activity_at=entry.get("last_activity_at", entry.get("created_at", 0)),
                    tags=entry.get("tags", []),
                    loop_type=entry.get("loop_type", "parent"),
                    agents=entry.get("agents"),
                )
        self._goal_recovery_index = GoalRecoveryIndex(
            primary_trusted=strict_startup,
            sessions=[info.model_copy(deep=True) for info in sessions.values()],
        )
        self._sessions = sessions
        if entries:
            logger.info("Loaded %d sessions from disk", len(entries))

    def set_store_dir(self, path: str) -> None:
        """设置或更新存储目录并重新从磁盘加载。"""
        self._store_dir = Path(path)
        self._filesystem.mkdir(self._store_dir, parents=True, exist_ok=True)
        self.load_from_disk()

    # -- CRUD ----------------------------------------------------------------

    def _create_strict(
        self, *, parent_sid: str | None, parents: list[str] | None,
        session_id: str | None, loop_meta: LoopMeta | None,
    ) -> str:
        import time
        if self._store_dir is None:
            raise SessionGoalsStorageError("Strict session creation requires a store directory")
        sid = session_id if session_id is not None else uuid.uuid4().hex[:12]
        validate_session_id(sid)
        effective_parents = list(parents or [])
        if parent_sid and parent_sid not in effective_parents:
            effective_parents.insert(0, parent_sid)
        for parent in effective_parents:
            validate_session_id(parent)
        now = time.time()
        candidate = SessionInfo(
            id=sid, created_at=now, last_activity_at=now, parents=effective_parents,
            parent=effective_parents[0] if effective_parents else None,
            loop_type=loop_meta.loopType if loop_meta else Loop.parent,
            agents=loop_meta.agents if loop_meta else None,
        )
        directory = self._store_dir / sid
        with self._index_lock:
            entries = self._read_primary_index_strict()
            if sid in self._sessions or any(entry["id"] == sid for entry in entries):
                raise ValueError("Session identity already exists")
            filesystem = self._filesystem
            filesystem.mkdir(directory, exist_ok=False)
            try:
                self._write_index([*entries, candidate.model_dump()], strict=True)
            except BaseException as primary:
                try:
                    filesystem.rmdir(directory)
                except BaseException as cleanup:
                    raise BaseExceptionGroup("Strict session creation and cleanup failed", [primary, cleanup]) from None
                raise
            self._sessions[sid] = candidate
        return sid

    def create(
        self,
        parent_sid: str | None = None,
        parents: list[str] | None = None,
        session_id: str | None = None,
        *, strict: bool = False,
        ) -> str:
        if strict:
            return self._create_strict(parent_sid=parent_sid, parents=parents,
                                       session_id=session_id, loop_meta=None)
        import time
        sid: str = session_id if session_id else uuid.uuid4().hex[:12]
        now: float = time.time()
        # 兼容旧参数：parent_sid 存在时纳入 parents
        effective_parents: list[str] = []
        if parents:
            effective_parents = list(parents)
        if parent_sid and parent_sid not in effective_parents:
            effective_parents.insert(0, parent_sid)
        self._sessions[sid] = SessionInfo(
            id=sid, created_at=now, parents=effective_parents,
            parent=effective_parents[0] if effective_parents else None,
            last_activity_at=now,
        )
        # 持久化到磁盘
        if self._store_dir:
            with self._index_lock:
                entries: list[dict] = self._read_index()
                entries.append(self._sessions[sid].model_dump())
                self._write_index(entries)
            self._filesystem.mkdir(self._store_dir / sid, parents=True, exist_ok=True)
        logger.debug("Session created | id=%s parents=%s", sid, effective_parents)
        return sid

    def archive(self, sid: str, *, strict: bool = False) -> None:
        """将会话标记为已归档；延续关系只从子会话 parents 派生。"""
        current = self._sessions.get(sid)
        if sid == COLLOQUY_SESSION_ID or (current is not None and current.loop_type == Loop.colloquy):
            raise SessionAccessError(
                GatewayErrorCode.COLLOQUY_OPERATION_FORBIDDEN, sid,
                "Colloquy sessions cannot be archived",
            )
        if strict:
            with self._index_lock:
                entries = self._read_primary_index_strict()
                current = self._sessions.get(sid)
                if current is None or not any(entry["id"] == sid for entry in entries):
                    raise ValueError("Cannot archive an absent session")
                candidate = current.model_copy(deep=True)
                candidate.status = SessionStatus.archived
                updated = [dict(entry) for entry in entries]
                for entry in updated:
                    if entry["id"] == sid:
                        entry["status"] = SessionStatus.archived.value
                self._write_index(updated, strict=True)
                self._sessions[sid] = candidate
            return
        if sid in self._sessions:
            self._sessions[sid].status = SessionStatus.archived
        if self._store_dir:
            with self._index_lock:
                entries: list[dict] = self._read_index()
                for e in entries:
                    if e.get("id") == sid:
                        e["status"] = "archived"
                        # 保留 tags 字段
                        if "tags" not in e:
                            e["tags"] = self._sessions[sid].tags if sid in self._sessions else []
                        break
                self._write_index(entries)
        logger.info("Session archived | id=%s", sid)

    def create_with_context(
        self,
        content: str,
        parent_sid: str | None = None,
        parents: list[str] | None = None,
        role: Role = Role.SYSTEM,
        loop_meta: LoopMeta | None = None,
        *, strict: bool = False,
        ) -> str:
        """创建新会话并以指定角色的消息作为初始内容。支持多父合并。"""
        if strict:
            return self._create_strict(parent_sid=parent_sid, parents=parents,
                                       session_id=None, loop_meta=loop_meta)
        new_sid: str = self.create(parent_sid=parent_sid, parents=parents)
        # 如果提供了 loop_meta，更新新 session 的 loop_type 和 agents
        if loop_meta is not None:
            self.update_loop_type(new_sid, loop_meta.loopType, loop_meta.agents)
        logger.info("Session created | new=%s parents=%s role=%s", new_sid, parents or [parent_sid], role.value)
        return new_sid

    def update_loop_type(
        self,
        sid: str,
        loop_type: Loop,
        agents: list[str] | None = None,
        *, strict: bool = False,
        ) -> None:
        """更新 session 的 loop 类型和 agents 列表，同步写入内存和磁盘索引。"""
        if strict:
            if self._store_dir is None or sid not in self._sessions:
                raise LifecycleFailure("Cannot persist participants for an unknown session")
            try:
                with self._index_lock:
                    entries = self._read_primary_index_strict()
                    entry = next((entry for entry in entries if entry["id"] == sid), None)
                    if entry is None:
                        raise LifecycleFailure("Session is absent from the primary index")
                    entry["loop_type"] = loop_type
                    entry["agents"] = list(agents) if agents is not None else None
                    self._write_index(entries, strict=True)
                self._sessions[sid].loop_type = loop_type
                self._sessions[sid].agents = list(agents) if agents is not None else None
            except LifecycleFailure:
                raise
            except Exception as error:
                raise LifecycleFailure("Failed to persist the participant roster") from error
            return
        if sid in self._sessions:
            self._sessions[sid].loop_type = loop_type
            self._sessions[sid].agents = agents
        if self._store_dir:
            with self._index_lock:
                entries: list[dict] = self._read_index()
                for e in entries:
                    if e.get("id") == sid:
                        e["loop_type"] = loop_type
                        e["agents"] = agents
                        break
                self._write_index(entries)

    def exists(self, sid: str) -> bool:
        return sid in self._sessions

    def remove(self, sid: str, *, strict: bool = False) -> None:
        if strict:
            validate_session_id(sid)
            info = self._sessions.get(sid)
            if info and info.loop_type.value == "colloquy":
                raise ValueError("Colloquy session cannot be removed")
            with self._index_lock:
                entries = self._read_primary_index_strict()
                self._write_index([entry for entry in entries if entry["id"] != sid], strict=True)
                self._sessions.pop(sid, None)
            if self._store_dir is not None:
                directory = self._store_dir / sid
                filesystem = self._filesystem
                if filesystem.exists(directory):
                    filesystem.rmtree(directory)
            return
        # colloquy session 不可删除
        from entity.puretype import Loop
        info = self._sessions.get(sid)
        if info and info.loop_type == Loop.colloquy:
            logger.warning("Colloquy session cannot be removed | id=%s", sid)
            return
        self._sessions.pop(sid, None)
        # 清理磁盘
        if self._store_dir:
            with self._index_lock:
                entries: list[dict] = self._read_index()
                entries = [e for e in entries if e.get("id") != sid]
                self._write_index(entries)
            sdir: Path = self._store_dir / sid
            filesystem = self._filesystem
            if filesystem.exists(sdir):
                filesystem.rmtree(sdir)
        logger.info("Session removed | id=%s", sid)

    def remove_from_index(self, sid: str) -> None:
        """仅从索引中移除 session，不删除磁盘目录（用于不兼容格式场景）。"""
        self._sessions.pop(sid, None)
        if self._store_dir:
            with self._index_lock:
                entries: list[dict] = self._read_index()
                entries = [e for e in entries if e.get("id") != sid]
                self._write_index(entries)
        logger.warning("Session removed from index only (incompatible format) | id=%s", sid)

    def update_title(
        self,
        sid: str,
        title: str
        ) -> None:
        """更新内存和磁盘中 session 的标题。"""
        logger.info("Update title | session=%s title=%s", sid, title)
        if sid in self._sessions:
            self._sessions[sid].title = title
        if self._store_dir:
            with self._index_lock:
                entries: list[dict] = self._read_index()
                for e in entries:
                    if e.get("id") == sid:
                        e["title"] = title
                        break
                else:
                    info = self._sessions.get(sid)
                    if info:
                        new_entry = info.model_dump()
                        new_entry["title"] = title
                        entries.append(new_entry)
                self._write_index(entries)

    def update_last_activity(self, sid: str) -> None:
        """更新 session 的最后活动时间。"""
        import time
        now: float = time.time()
        if sid in self._sessions:
            self._sessions[sid].last_activity_at = now
        if self._store_dir:
            with self._index_lock:
                entries: list[dict] = self._read_index()
                for e in entries:
                    if e.get("id") == sid:
                        e["last_activity_at"] = now
                        break
                self._write_index(entries)

    def toggle_pin(self, sid: str) -> bool:
        """切换 session 的置顶状态，返回新的 pinned 值。"""
        if sid not in self._sessions:
            return False
        new_val: bool = not self._sessions[sid].pinned
        self._sessions[sid].pinned = new_val
        if self._store_dir:
            with self._index_lock:
                entries: list[dict] = self._read_index()
                for e in entries:
                    if e.get("id") == sid:
                        e["pinned"] = new_val
                        break
                self._write_index(entries)
        logger.info("Toggle pin | session=%s pinned=%s", sid, new_val)
        return new_val

    def get(self, sid: str) -> SessionInfo | None:
        """返回单个 session 及其完整元数据，不存在时返回 None。"""
        return self._sessions.get(sid)

    def cleanup_expired(self) -> int:
        # 禁用过期清理：会话应永久保留在索引中，避免历史丢失。
        return 0

    def get_all(self) -> list[SessionInfo]:
        """返回所有 session 及其元数据的列表。

        排序规则：置顶的 session 排在最前面；
        同一层级内按 last_activity_at 降序（最近的在前）。
        过滤掉 colloquy session（不在普通列表中显示）。
        """
        from entity.puretype import Loop
        items: list[SessionInfo] = [
            s for s in self._sessions.values()
            if s.loop_type != Loop.colloquy
        ]
        items.sort(key=lambda s: (-int(s.pinned), -s.last_activity_at))
        return items

    def get_session_views(self, *, include_colloquy: bool = False) -> list[SessionView]:
        """从当前可见记录派生关系，不缓存或保存反向列表。"""
        if include_colloquy:
            items = list(self._sessions.values())
            items.sort(key=lambda info: (-int(info.pinned), -info.last_activity_at))
        else:
            items = self.get_all()
        return project_session_views(items)

    @staticmethod
    def validate_tag(tag: str) -> bool:
        """校验单个标签格式：最多5个汉字或10个英文字母，不含空格。"""
        if not tag:
            return False
        import re
        return bool(re.fullmatch(r"[\u4e00-\u9fa5]{1,5}|[a-zA-Z]{1,10}", tag))

    def get_all_tags(self) -> list[str]:
        """返回全局已有标签列表。"""
        return list(self._tags)

    def _read_tags(self) -> list[str]:
        """从磁盘读取全局标签列表。"""
        if not self._store_dir:
            return []
        path = self._tags_path()
        filesystem = self._filesystem
        if not filesystem.exists(path):
            return []
        try:
            data = json.loads(filesystem.read_text(path, encoding="utf-8"))
            if isinstance(data, list):
                return [str(t) for t in data if self.validate_tag(str(t))]
        except Exception as exc:
            logger.warning("Failed to read tags file: %s", exc)
        return []

    def _write_tags(self, tags: list[str]) -> None:
        """原子写入全局标签列表。"""
        if not self._store_dir:
            return
        try:
            path = self._tags_path()
            self._filesystem.write_text_atomic(
                path,
                json.dumps(tags, ensure_ascii=False, indent=2),
                tmp_suffix=".json.tmp",
            )
        except Exception as exc:
            logger.warning("Failed to write tags file: %s", exc)

    def add_tags(self, new_tags: list[str]) -> bool:
        """把新标签合并到全局标签列表，返回是否发生变化。"""
        valid = [t for t in new_tags if self.validate_tag(t)]
        if not valid:
            return False
        changed = False
        for t in valid:
            if t not in self._tags:
                self._tags.append(t)
                changed = True
        if changed and self._store_dir:
            with self._index_lock:
                self._write_tags(list(self._tags))
        return changed

    def set_session_tags(
        self,
        sid: str,
        tags: list[str]
        ) -> list[str]:
        """更新会话标签并同步全局标签。返回最终有效的标签列表。"""
        valid = [t for t in tags if self.validate_tag(t)]
        if sid in self._sessions:
            self._sessions[sid].tags = valid
        if self._store_dir:
            with self._index_lock:
                entries: list[dict] = self._read_index()
                for e in entries:
                    if e.get("id") == sid:
                        e["tags"] = valid
                        break
                else:
                    info = self._sessions.get(sid)
                    if info:
                        new_entry = info.model_dump()
                        new_entry["tags"] = valid
                        entries.append(new_entry)
                self._write_index(entries)
        self.add_tags(valid)
        return valid

    def validate_merge_sources(self, source_ids: list[str]) -> str | None:
        """校验所有源会话是否已归档。返回错误信息，全部通过则返回 None。"""
        for sid in source_ids:
            info = self._sessions.get(sid)
            if info is None:
                return f"session {sid} not found"
            if info.status != SessionStatus.archived:
                return f"session {sid} is not archived"
        return None

    @property
    def count(self) -> int:
        return len(self._sessions)
