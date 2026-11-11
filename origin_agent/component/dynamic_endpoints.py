"""动态端点注册表及其进程生命周期所有权。"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from entity.constant import (
    DYNAMIC_ENDPOINTS_STORE_FILENAME,
    DYNAMIC_ENDPOINTS_V2_STORE_FILENAME,
    DYNAMIC_ENDPOINTS_SCHEMA_VERSION,
    INTERAGENT_ENDPOINT_NAME,
)
from entity.puretype import DynamicEndpointInfo, DynamicEndpointStoreV2, SessionStatus
from util.dynamic_endpoint_urls import (
    build_dynamic_endpoint_address,
    build_dynamic_endpoint_path,
    normalize_dynamic_endpoint_name,
)
from entity.error import (
    ApplicationStoppingError,
    DynamicEndpointConflictError,
    DynamicEndpointInputError,
    DynamicEndpointNotFoundError,
    LifecycleFailure,
)
from interface.dynamic_endpoint_system import IDynamicEndpointSystem
from interface.filesystem import IFileSystem
from interface.session_manager import ISessionManager


class DynamicEndpointSystem(IDynamicEndpointSystem):
    """Own scoped registrations, their lock, and versioned JSON persistence."""

    def __init__(self) -> None:
        super().__init__(dependencies=(ISessionManager, IFileSystem))
        self._session_manager: ISessionManager | None = None
        self._store_path: Path | None = None
        self._records: dict[tuple[str, str, str], DynamicEndpointInfo] = {}
        self._lock = threading.RLock()
        self._frozen = False
        self._archiver_bound = False

    async def virtual_awake(self) -> None:
        self._session_manager = self.get_system(ISessionManager)
        self._store_path = self.runtime.context.workspace / DYNAMIC_ENDPOINTS_V2_STORE_FILENAME
        self._load_all_endpoints()
        self._purge_inactive_endpoints()
        self.session_manager.bind_endpoint_archiver(self._on_session_archived)
        self._archiver_bound = True

    async def virtual_prepare_shutdown(self) -> None:
        self.close_admission()
        if self._archiver_bound:
            self.session_manager.unbind_endpoint_archiver()
            self._archiver_bound = False

    async def virtual_prepare_failed_startup(self) -> None:
        await self.virtual_prepare_shutdown()

    @property
    def session_manager(self) -> ISessionManager:
        if self._session_manager is None:
            raise LifecycleFailure("DynamicEndpointSystem has not been awakened")
        return self._session_manager

    @property
    def store_path(self) -> Path:
        if self._store_path is None:
            raise LifecycleFailure("DynamicEndpointSystem has not been awakened")
        return self._store_path

    def close_admission(self) -> None:
        with self._lock:
            self._frozen = True

    def _require_open(self) -> None:
        if self._frozen:
            raise ApplicationStoppingError("Dynamic endpoint admission has been closed")

    def _session_accepts_endpoints(self, session_id: str) -> bool:
        info = self.session_manager.get(session_id)
        return bool(
            info is not None and info.status != SessionStatus.archived
            and not self.session_manager.is_session_deleting(session_id)
        )

    def _require_active_session(self, session_id: str) -> None:
        if not self._session_accepts_endpoints(session_id):
            raise DynamicEndpointInputError("Endpoints require an existing, active main session")

    def _purge_inactive_endpoints(self) -> None:
        """Remove archived or absent owners before binding archive effects at startup."""
        with self._lock:
            candidate = {
                identity: info for identity, info in self._records.items()
                if self._session_accepts_endpoints(info.session_id)
            }
            if len(candidate) != len(self._records):
                self._write_candidate_locked(candidate)

    def _on_session_archived(self, session_id: str, successor_session_id: str | None) -> None:
        if successor_session_id is not None:
            self.migrate_session_endpoints(session_id, successor_session_id)
            return
        with self.runtime.admission(), self._lock:
            self._require_open()
            self.cleanup_session_endpoints(session_id)

    def lookup_endpoint(
        self, session_id: str, agent_name: str, name: str,
    ) -> DynamicEndpointInfo | None:
        with self._lock:
            info = self._records.get((session_id, agent_name, name))
            if info is None or not self._session_accepts_endpoints(session_id):
                return None
            return info.model_copy(deep=True)

    def list_session_endpoints(
        self,
        session_id: str,
        agent_name: str | None = None
        ) -> list[dict[str, str | float]]:
        ctx = self.runtime.context
        endpoints: list[dict[str, str | float]] = []
        for info in self.list_session_endpoint_records(session_id, agent_name):
            address = build_dynamic_endpoint_address(
                info, gateway_host=ctx.gateway_host, gateway_port=ctx.gateway_port,
            )
            endpoints.append({
                "name": info.name,
                "url": address.url,
                "absolute_url": address.absolute_url,
                "absolute_url_note": address.absolute_url_note,
                "agent_name": info.agent_name,
                "created_at": info.created_at,
            })
        return endpoints

    def list_session_endpoint_records(
        self, session_id: str, agent_name: str | None = None,
    ) -> list[DynamicEndpointInfo]:
        with self._lock:
            if not self._session_accepts_endpoints(session_id):
                return []
            return [
                info.model_copy(deep=True) for info in self._records.values()
                if info.session_id == session_id
                and (agent_name is None or info.agent_name == agent_name)
            ]

    def ensure_main_endpoint(self, session_id: str) -> tuple[DynamicEndpointInfo, bool]:
        loop = self.session_manager.ensure_session_loop(session_id, writable=True)
        agent_name = loop.main_agent_identity.character_name
        with self.runtime.admission(), self._lock:
            self._require_open()
            self._require_active_session(session_id)
            identity = (session_id, agent_name, INTERAGENT_ENDPOINT_NAME)
            existing = self._records.get(identity)
            if existing is not None:
                return existing.model_copy(deep=True), False
            info = DynamicEndpointInfo(
                session_id=session_id, agent_name=agent_name,
                name=INTERAGENT_ENDPOINT_NAME, created_at=time.time(),
            )
            self._validate_record(info)
            candidate = dict(self._records)
            candidate[identity] = info
            self._write_candidate_locked(candidate)
            return info.model_copy(deep=True), True

    def register_endpoint(
        self,
        session_id: str,
        agent_name: str,
        name: str
        ) -> DynamicEndpointInfo:
        with self.runtime.admission(), self._lock:
            self._require_open()
            self._require_active_session(session_id)
            if normalize_dynamic_endpoint_name(name) != name:
                raise DynamicEndpointInputError("Endpoint name must already be normalized")
            build_dynamic_endpoint_path(session_id, agent_name, name)
            info = DynamicEndpointInfo(
                session_id=session_id,
                agent_name=agent_name,
                name=name,
                created_at=time.time(),
            )
            self._validate_record(info)
            identity = (session_id, agent_name, name)
            if identity in self._records:
                raise DynamicEndpointConflictError(
                    f"Endpoint already registered for this session and Agent: {name!r}"
                )
            candidate = dict(self._records)
            candidate[identity] = info
            self._write_candidate_locked(candidate)
            return info.model_copy(deep=True)

    def unregister_endpoint(
        self, session_id: str, agent_name: str, name: str,
    ) -> DynamicEndpointInfo:
        with self.runtime.admission(), self._lock:
            self._require_open()
            identity = (session_id, agent_name, name)
            info = self._records.get(identity)
            if info is None:
                raise DynamicEndpointNotFoundError(
                    f"Endpoint not found for this session and Agent: {name!r}"
                )
            candidate = dict(self._records)
            del candidate[identity]
            self._write_candidate_locked(candidate)
            return info.model_copy(deep=True)

    def migrate_session_endpoints(
        self,
        old_sid: str,
        new_sid: str
        ) -> int:
        with self.runtime.admission(), self._lock:
            self._require_open()
            if old_sid == new_sid:
                return 0
            self._require_active_session(new_sid)
            replacements = [
                info.model_copy(update={"session_id": new_sid})
                for info in self._records.values()
                if info.session_id == old_sid
            ]
            if not replacements:
                return 0
            for info in replacements:
                self._validate_record(info)
            candidate = {
                identity: info for identity, info in self._records.items()
                if info.session_id != old_sid
            }
            for info in replacements:
                identity = (info.session_id, info.agent_name, info.name)
                if identity in candidate:
                    raise DynamicEndpointConflictError(
                        f"Endpoint migration conflicts with destination identity: {identity!r}"
                    )
                candidate[identity] = info
            self._write_candidate_locked(candidate)
            return len(replacements)

    def cleanup_session_endpoints(self, session_id: str) -> int:
        with self._lock:
            candidate = {
                identity: info for identity, info in self._records.items()
                if info.session_id != session_id
            }
            count = len(self._records) - len(candidate)
            if count:
                self._write_candidate_locked(candidate)
            return count

    def _decode_v2(self, raw: object) -> dict[tuple[str, str, str], DynamicEndpointInfo]:
        if not isinstance(raw, dict):
            raise TypeError("Dynamic endpoint v2 store must be an object")
        version = raw.get("schema_version")
        if type(version) is not int or version != DYNAMIC_ENDPOINTS_SCHEMA_VERSION:
            raise ValueError("Dynamic endpoint schema_version must be the integer 2")
        data = DynamicEndpointStoreV2.model_validate(raw)
        records: dict[tuple[str, str, str], DynamicEndpointInfo] = {}
        for info in data.endpoints:
            self._validate_record(info)
            identity = (info.session_id, info.agent_name, info.name)
            if identity in records:
                raise ValueError(f"Duplicate dynamic endpoint identity in v2 store: {identity!r}")
            records[identity] = info
        return records

    def _decode_legacy(self, raw: object) -> dict[tuple[str, str, str], DynamicEndpointInfo]:
        if not isinstance(raw, dict):
            raise TypeError("Legacy dynamic endpoint store must be an object")
        records: dict[tuple[str, str, str], DynamicEndpointInfo] = {}
        for name, value in raw.items():
            info = DynamicEndpointInfo.model_validate(value)
            if name != info.name:
                raise ValueError(f"Legacy dynamic endpoint key does not match its name: {name!r}")
            self._validate_record(info)
            identity = (info.session_id, info.agent_name, info.name)
            if identity in records:
                raise ValueError(f"Duplicate legacy dynamic endpoint identity: {identity!r}")
            records[identity] = info
        return records

    def _load_all_endpoints(self) -> None:
        with self._lock:
            filesystem = self.get_system(IFileSystem)
            if filesystem.exists(self.store_path):
                raw = json.loads(filesystem.read_text(self.store_path, encoding="utf-8"))
                self._records = self._decode_v2(raw)
                return
            legacy_path = self.runtime.context.workspace / DYNAMIC_ENDPOINTS_STORE_FILENAME
            if filesystem.exists(legacy_path):
                raw = json.loads(filesystem.read_text(legacy_path, encoding="utf-8"))
                self._records = self._decode_legacy(raw)

    def _validate_record(self, info: DynamicEndpointInfo) -> None:
        ctx = self.runtime.context
        build_dynamic_endpoint_address(
            info, gateway_host=ctx.gateway_host, gateway_port=ctx.gateway_port,
        )

    def _write_candidate_locked(
        self, candidate: dict[tuple[str, str, str], DynamicEndpointInfo],
    ) -> None:
        data = DynamicEndpointStoreV2(
            schema_version=DYNAMIC_ENDPOINTS_SCHEMA_VERSION,
            endpoints=[candidate[identity] for identity in sorted(candidate)],
        )
        payload = data.model_dump_json(indent=2)
        filesystem = self.get_system(IFileSystem)
        filesystem.mkdir(self.store_path.parent, parents=True, exist_ok=True)
        filesystem.write_text_atomic(
            self.store_path,
            payload,
            tmp_suffix=".tmp",
        )
        self._records = candidate
