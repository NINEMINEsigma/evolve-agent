"""会话文件存储工具。

会话历史使用 history.es（基于 easysave 多态序列化）持久化。
同时管理 summary.txt、token_usage.json、tool_resources.json 等辅助文件。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from entity.history_type import HISTORY_KEY, History
from entity.puretype import (
    TokenUsageRecord, LegacyTokenUsageRecord, MessageMetrics,
    ContextLimitMode, SessionContextLimitData,
)
from entity.constant import (
    SESSION_LLM_PROFILE_FILENAME,
    GLOBAL_LLM_PROFILE_FILENAME,
    LOADED_TOOLSETS_FILENAME,
    TOKEN_USAGE_JSON_FILENAME, TOKEN_USAGE_JSON_VERSION,
    SESSION_CONTEXT_LIMIT_FILENAME, SESSION_CONTEXT_LIMIT_ES_KEY,
    MAX_CONTEXT_LIMIT_REVISION,
)
from entity.typeref import make_config

from interface.filesystem import IFileSystem
from util.history_storage import encode_history_for_storage
from entity.error import (
    HistoryPersistenceError,
    LifecycleFailure,
    TokenUsageStorageError,
    SessionContextLimitStorageError,
)
from system.lifecycle import requires_lifecycle_propagation

logger = logging.getLogger(__name__)


class SessionStore:
    """封装单个 sessions 根目录下的会话文件读写。"""

    # 工具副作用资源分区 → 独立文件（磁盘唯一真相，分区写互不干扰）
    _PARTITION_FILES: dict[str, str] = {
        "task_progress": "task_progress.json",
    }

    def __init__(self, base_dir: Path | str) -> None:
        self.base_dir = Path(base_dir)

    @property
    def _filesystem(self) -> IFileSystem:
        from system.application import Application
        return Application.current().get_system(IFileSystem)

    def session_dir(self, session_id: str) -> Path:
        return self.base_dir / session_id

    def context_limit_path(self, session_id: str) -> Path:
        if (
            not session_id or session_id in {".", ".."}
            or "/" in session_id or "\\" in session_id
            or Path(session_id).name != session_id
        ):
            raise ValueError("Invalid session ID for context-limit settings")
        return self.session_dir(session_id) / SESSION_CONTEXT_LIMIT_FILENAME

    @staticmethod
    def _validate_context_limit_data(data: SessionContextLimitData) -> None:
        if not isinstance(data, SessionContextLimitData):
            raise TypeError("Context-limit settings root must be SessionContextLimitData")
        if data.model_fields_set != {"mode", "revision"}:
            raise ValueError("Context-limit settings must contain mode and revision")
        if not isinstance(data.mode, ContextLimitMode):
            raise TypeError("Context-limit settings must contain a ContextLimitMode")
        if type(data.revision) is not int or not 0 <= data.revision <= MAX_CONTEXT_LIMIT_REVISION:
            raise ValueError("Context-limit settings revision must be a nonnegative safe integer")

    def read_context_limit(self, session_id: str) -> SessionContextLimitData:
        try:
            path = self.context_limit_path(session_id)
            filesystem = self._filesystem
            backup = path.with_name(f"{path.name}.bak")
            if filesystem.exists(backup):
                raise FileExistsError(f"Context-limit settings backup requires manual inspection: {backup}")
            if not filesystem.exists(path):
                return SessionContextLimitData(mode=ContextLimitMode.ROTATE, revision=0)
            config = make_config(path)
            if not filesystem.contains(SESSION_CONTEXT_LIMIT_ES_KEY, config):
                raise ValueError("Context-limit settings have no supported version key")
            data = filesystem.load(SESSION_CONTEXT_LIMIT_ES_KEY, config, SessionContextLimitData)
            self._validate_context_limit_data(data)
            return data
        except Exception as error:
            if requires_lifecycle_propagation(error):
                raise
            raise SessionContextLimitStorageError(session_id, "read", error) from error

    def write_context_limit(self, session_id: str, data: SessionContextLimitData) -> None:
        try:
            path = self.context_limit_path(session_id)
            self._validate_context_limit_data(data)
            filesystem = self._filesystem
            if not filesystem.is_dir(path.parent):
                raise FileNotFoundError("Context-limit settings require an existing session directory")
            backup = path.with_name(f"{path.name}.bak")
            if filesystem.exists(backup):
                raise FileExistsError(f"Context-limit settings backup requires manual inspection: {backup}")
            filesystem.save_model_atomic(SESSION_CONTEXT_LIMIT_ES_KEY, make_config(path), data)
        except Exception as error:
            if requires_lifecycle_propagation(error):
                raise
            raise SessionContextLimitStorageError(session_id, "write", error) from error

    def summary_path(self, session_id: str) -> Path:
        return self.session_dir(session_id) / "summary.txt"

    def token_usage_path(self, session_id: str) -> Path:
        return self.session_dir(session_id) / TOKEN_USAGE_JSON_FILENAME

    def tool_resources_path(self, session_id: str) -> Path:
        # 旧单文件（仅兼容读取，不再写入）
        return self.session_dir(session_id) / "tool_resources.json"

    def partition_path(
        self,
        session_id: str,
        partition: str
        ) -> Path:
        """返回指定资源分区的独立文件路径。"""
        return self.session_dir(session_id) / self._PARTITION_FILES[partition]

    def read_partition(
        self,
        session_id: str,
        partition: str
        ) -> dict[str, Any]:
        """读单个分区；分区文件不存在时回退读旧单文件 tool_resources.json 对应键。"""
        path = self.partition_path(session_id, partition)
        if self._filesystem.is_file(path):
            data = json.loads(self._filesystem.read_text(path, encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        legacy = self.tool_resources_path(session_id)
        if self._filesystem.is_file(legacy):
            data = json.loads(self._filesystem.read_text(legacy, encoding="utf-8"))
            if isinstance(data, dict):
                value = data.get(partition)
                return value if isinstance(value, dict) else {}
        return {}

    def write_partition(
        self,
        session_id: str,
        partition: str,
        values: dict[str, Any]
        ) -> None:
        """原子写单个资源分区文件（write_text_atomic 自动建目录）。"""
        path = self.partition_path(session_id, partition)
        self._filesystem.mkdir(path.parent, parents=True, exist_ok=True)
        self._filesystem.write_text_atomic(path, json.dumps(dict(values), ensure_ascii=False, indent=2))

    def history_path(self, session_id: str) -> Path:
        return self.session_dir(session_id) / "history.es"

    def read_history(self, session_id: str) -> History | None:
        """读取 History 实例。"""
        path = self.history_path(session_id)
        if not self._filesystem.exists(path):
            return None
        from util.history_storage import load_history_file
        data = load_history_file(path, resource_session_id=session_id)
        data.remove_unpaired_tool_calls()
        return data

    def write_history(
        self,
        session_id: str,
        history: History
        ) -> None:
        """将 History 实例以 easysave 多态序列化写入磁盘。

        失败时抛 ``HistoryPersistenceError``（继承 ``LifecycleFailure``），
        保留原始 cause；调用方不得将其吞没为普通工具错误或成功关闭。
        """
        path = self.history_path(session_id)
        try:
            encoded = encode_history_for_storage(history)
            self._filesystem.mkdir(path.parent, parents=True, exist_ok=True)
            self._filesystem.save(HISTORY_KEY, make_config(path), encoded)
        except Exception as exc:
            logger.exception("Failed to save history for session %s: %s", session_id, exc)
            raise HistoryPersistenceError(session_id, exc) from exc

    def write_token_usage(
        self,
        session_id: str,
        record: TokenUsageRecord
        ) -> None:
        try:
            validated = TokenUsageRecord.model_validate(record)
            if type(validated.version) is not int or validated.version != TOKEN_USAGE_JSON_VERSION:
                raise ValueError("Unsupported token usage version")
            payload = validated.model_dump_json(exclude_none=False)
            self._filesystem.write_text_atomic(self.token_usage_path(session_id), payload)
        except Exception as exc:
            raise TokenUsageStorageError(session_id, "write", exc) from exc

    def read_token_usage(self, session_id: str) -> TokenUsageRecord:
        try:
            path = self.token_usage_path(session_id)
            if not self._filesystem.exists(path):
                return TokenUsageRecord()
            data = json.loads(self._filesystem.read_text(path, encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Token usage must be a JSON object")
            if "version" not in data:
                if set(data) != {"token_usage", "prompt_tokens"}:
                    raise ValueError("Invalid legacy token usage fields")
                legacy = LegacyTokenUsageRecord.model_validate(data)
                return TokenUsageRecord(token_usage=legacy.token_usage)
            if type(data["version"]) is not int or data["version"] != TOKEN_USAGE_JSON_VERSION:
                raise ValueError("Unsupported token usage version")
            if set(data) != {"version", "revision", "token_usage", "agents"}:
                raise ValueError("Invalid token usage fields")
            return TokenUsageRecord.model_validate(data)
        except Exception as exc:
            raise TokenUsageStorageError(session_id, "read", exc) from exc

    def read_summary(self, session_id: str) -> str:
        path = self.summary_path(session_id)
        if not self._filesystem.is_file(path):
            return ""
        return self._filesystem.read_text(path, encoding="utf-8").strip()

    def write_summary(
        self,
        session_id: str,
        summary: str
        ) -> None:
        self._filesystem.write_text_atomic(self.summary_path(session_id), summary)

    def read_tool_resources(self, session_id: str) -> dict[str, Any]:
        """合并读全部分区（兼容旧单文件逐分区回退）。"""
        return {
            "task_progress": self.read_partition(session_id, "task_progress"),
        }

    def write_tool_resources(
        self,
        session_id: str,
        resources: dict[str, Any]
        ) -> None:
        """按分区逐个写（会话轮转迁移用，签名保持兼容）。"""
        for partition, values in resources.items():
            if partition in self._PARTITION_FILES:
                self.write_partition(session_id, partition, values)

    def update_tool_resources(
        self,
        session_id: str,
        partition: str,
        values: dict[str, Any]
        ) -> None:
        """单分区整体覆盖写（工具模块调用点），不再读-改-写整文件。"""
        self.write_partition(session_id, partition, values)

    # -- message metrics -------------------------------------------------------

    def message_metrics_path(self, session_id: str) -> Path:
        """返回消息计时元信息文件的路径。"""
        return self.session_dir(session_id) / "message_metrics.json"

    def read_message_metrics(self, session_id: str) -> dict[str, dict[str, Any]]:
        """读取消息计时元信息，键为 message index（字符串形式）。"""
        path = self.message_metrics_path(session_id)
        if not self._filesystem.exists(path):
            return {}
        data = json.loads(self._filesystem.read_text(path, encoding="utf-8"))
        return data if isinstance(data, dict) else {}

    def write_message_metrics(
        self,
        session_id: str,
        metrics: dict[str, dict[str, Any]]
        ) -> None:
        """原子写入消息计时元信息。"""
        path = self.message_metrics_path(session_id)
        self._filesystem.mkdir(path.parent, parents=True, exist_ok=True)
        self._filesystem.write_text_atomic(path, json.dumps(metrics, ensure_ascii=False, indent=2))

    def merge_message_metrics(
        self,
        collected: list[tuple[str, int, MessageMetrics]],
    ) -> None:
        """按 session_id 分组合并写入消息计时元信息。

        应对会话旋转：同一批 collected 中可能包含不同 session_id 的条目。
        每个 session 合并已有 metrics 后原子写入，异常时吞掉不抛出。
        """
        try:
            by_session: dict[str, dict[str, dict]] = {}
            for sess_id, msg_idx, m in collected:
                by_session.setdefault(sess_id, {})
                by_session[sess_id][str(msg_idx)] = m.model_dump()
            for sess_id, new_metrics in by_session.items():
                existing = self.read_message_metrics(sess_id)
                existing.update(new_metrics)
                self.write_message_metrics(sess_id, existing)
        except Exception:
            logger.warning(
                "Failed to merge message metrics for collected=%d entries", len(collected), exc_info=True,
            )

    # -- LLM Profile 名称指针 -----------------------------------------------

    def active_profile_name_path(self, session_id: str) -> Path:
        """返回会话级活动 Profile 名称指针路径。"""
        return self.session_dir(session_id) / SESSION_LLM_PROFILE_FILENAME

    def global_profile_name_path(self) -> Path:
        """返回全局最近使用 Profile 名称指针路径。"""
        return self.base_dir / GLOBAL_LLM_PROFILE_FILENAME

    def _read_profile_name_pointer(self, path: Path) -> str | None:
        """读取新格式名称指针；旧完整快照视为没有新指针。"""
        if not self._filesystem.is_file(path):
            return None
        data = json.loads(self._filesystem.read_text(path, encoding="utf-8"))
        if isinstance(data, dict) and set(data) == {"profile_name"}:
            name = data["profile_name"]
            if not isinstance(name, str):
                raise TypeError(f"Profile name pointer in {path} must be a string")
            return name
        if isinstance(data, dict) and {
            "name", "llm_client_name", "base_url", "model",
        }.issubset(data):
            return None
        raise ValueError(f"Invalid Profile name pointer format: {path}")

    def _write_profile_name_pointer(self, path: Path, profile_name: str) -> None:
        """原子写入精确的 Profile 名称指针对象。"""
        self._filesystem.write_text_atomic(
            path,
            json.dumps({"profile_name": profile_name}, ensure_ascii=False, indent=2),
        )

    def write_session_profile_name(self, session_id: str, profile_name: str) -> None:
        """只写入会话名称指针，不改变全局最近使用配置。"""
        self._write_profile_name_pointer(self.active_profile_name_path(session_id), profile_name)

    def write_active_profile_name(
        self,
        session_id: str,
        profile_name: str
        ) -> None:
        """写入会话级名称，并同步更新全局最近使用名称。"""
        self.write_session_profile_name(session_id, profile_name)
        self.write_global_profile_name(profile_name)

    def read_active_profile_name(self, session_id: str) -> str | None:
        """先读会话名称指针，缺失时回退全局名称指针。"""
        name = self._read_profile_name_pointer(
            self.active_profile_name_path(session_id),
        )
        if name is not None:
            return name
        return self.read_global_profile_name()

    def write_global_profile_name(self, profile_name: str) -> None:
        """写入全局最近使用 Profile 名称。"""
        self._write_profile_name_pointer(
            self.global_profile_name_path(), profile_name,
        )

    def read_global_profile_name(self) -> str | None:
        """读取全局最近使用 Profile 名称。"""
        return self._read_profile_name_pointer(
            self.global_profile_name_path(),
        )

    def iter_profile_pointer_files(self) -> list[Path]:
        """列出当前存在的全局及会话级 Profile 指针文件。"""
        paths: list[Path] = []
        global_path = self.global_profile_name_path()
        if self._filesystem.is_file(global_path):
            paths.append(global_path)
        if not self._filesystem.is_dir(self.base_dir):
            return paths
        for child in self._filesystem.iterdir(self.base_dir):
            if not self._filesystem.is_dir(child):
                continue
            candidate = child / SESSION_LLM_PROFILE_FILENAME
            if self._filesystem.is_file(candidate):
                paths.append(candidate)
        return paths

    def replace_profile_name_pointers(
        self,
        old_name: str,
        new_name: str | None
        ) -> list[Path]:
        """把所有新格式指针中的旧名称替换为目标名称。"""
        replacement = new_name or ""
        changed: list[Path] = []
        for path in self.iter_profile_pointer_files():
            current = self._read_profile_name_pointer(path)
            if current == old_name:
                self._write_profile_name_pointer(path, replacement)
                changed.append(path)
        return changed

    def copy_active_profile_name(
        self,
        old_session_id: str,
        new_session_id: str
        ) -> None:
        """将来源会话的名称指针复制给延续会话。"""
        profile_name = self.read_active_profile_name(old_session_id)
        if profile_name is None:
            return
        self.write_session_profile_name(new_session_id, profile_name)

    # -- 工具集加载状态 ---------------------------------------------------

    def loaded_toolsets_path(self, session_id: str) -> Path:
        """返回会话工具集加载状态文件路径。"""
        return self.session_dir(session_id) / LOADED_TOOLSETS_FILENAME

    def read_loaded_toolsets(self, session_id: str) -> list[str]:
        """读取会话已加载的工具集名称列表；文件不存在时返回 [DEFAULT_LOADED_TOOLSET]。

        旧会话缺失该文件时安全回退到默认只加载 core。
        """
        from abstract.tools.registry import DEFAULT_LOADED_TOOLSET
        path = self.loaded_toolsets_path(session_id)
        if not self._filesystem.exists(path):
            return [DEFAULT_LOADED_TOOLSET]
        try:
            data = json.loads(self._filesystem.read_text(path, encoding="utf-8"))
            if isinstance(data, list):
                return [str(name) for name in data]
            return [DEFAULT_LOADED_TOOLSET]
        except Exception:
            logger.warning(
                "Failed to read loaded_toolsets for session=%s",
                session_id, exc_info=True,
            )
            return [DEFAULT_LOADED_TOOLSET]

    def write_loaded_toolsets(
        self,
        session_id: str,
        toolsets: list[str]
        ) -> None:
        """原子写入会话已加载的工具集名称列表。"""
        path = self.loaded_toolsets_path(session_id)
        self._filesystem.mkdir(path.parent, parents=True, exist_ok=True)
        self._filesystem.write_text_atomic(
            path,
            json.dumps(sorted(set(toolsets)), ensure_ascii=False, indent=2),
        )

    def copy_loaded_toolsets(
        self,
        old_session_id: str,
        new_session_id: str
        ) -> None:
        """将来源会话的加载工具集列表复制给延续会话。"""
        toolsets = self.read_loaded_toolsets(old_session_id)
        self.write_loaded_toolsets(new_session_id, toolsets)
