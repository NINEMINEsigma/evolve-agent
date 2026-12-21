"""Type-preserving, strictly validated session goal persistence."""

from __future__ import annotations

import os
from pathlib import Path
import stat

from entity.constant.session_goals import (
    SESSION_GOALS_ES_FILENAME, SESSION_GOALS_ES_KEY,
    SESSION_GOAL_TRANSFERS_DIR_NAME, SESSION_GOAL_TRANSFER_ES_KEY,
    SESSION_GOAL_TRANSFER_SUFFIX,
)
from entity.error import SessionGoalsPersistenceFailure, SessionGoalsStorageError
from entity.puretype.session_goals import GoalTransferRecord, SessionGoalsData
from entity.typeref import make_config
from interface.filesystem import IFileSystem
from system.persistence_io import retry_persistence_read
from .validation import (
    require_goal_id, validate_loaded_state, validate_loaded_transfer,
    validate_session_id, validate_state, validate_transfer,
)


def _checked_path(path: Path, *, directory: bool) -> bool:
    """Return false only for absence; reject links, reparses and wrong entry kinds."""
    from system.application import Application
    filesystem = Application.current().get_system(IFileSystem)
    try:
        info = filesystem.lstat(path)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(info.st_mode):
        raise SessionGoalsStorageError(f"Goal storage must not use symbolic links: {path}")
    if os.name == "nt" and info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise SessionGoalsStorageError(f"Goal storage must not use reparse points: {path}")
    if directory != stat.S_ISDIR(info.st_mode) or (not directory and not stat.S_ISREG(info.st_mode)):
        raise SessionGoalsStorageError(f"Unexpected goal storage entry type: {path}")
    return True


class SessionGoalStore:
    """Own paths only; the session service owns state, admission and write serialization."""

    def __init__(self, sessions_dir: Path) -> None:
        self._sessions_dir = Path(sessions_dir)

    @property
    def _filesystem(self) -> IFileSystem:
        from system.application import Application
        return Application.current().get_system(IFileSystem)

    @staticmethod
    def validate_session_id(session_id: str) -> None:
        validate_session_id(session_id)

    def _session_path(self, session_id: str) -> Path:
        validate_session_id(session_id)
        _checked_path(self._sessions_dir, directory=True)
        directory = self._sessions_dir / session_id
        _checked_path(directory, directory=True)
        return directory / SESSION_GOALS_ES_FILENAME

    def _transfer_directory(self) -> Path:
        _checked_path(self._sessions_dir, directory=True)
        directory = self._sessions_dir / SESSION_GOAL_TRANSFERS_DIR_NAME
        _checked_path(directory, directory=True)
        return directory

    def _transfer_path(self, transfer_id: str) -> Path:
        require_goal_id(transfer_id, "transfer ID")
        return self._transfer_directory() / f"{transfer_id}{SESSION_GOAL_TRANSFER_SUFFIX}"

    def load(self, session_id: str) -> SessionGoalsData:
        def read() -> SessionGoalsData:
            try:
                path = self._session_path(session_id)
                if not _checked_path(path, directory=False):
                    return SessionGoalsData(session_id=session_id)
                config = make_config(path)
                if not self._filesystem.contains(SESSION_GOALS_ES_KEY, config):
                    raise SessionGoalsStorageError(f"Unsupported goal storage version for session {session_id}")
                data = self._filesystem.load(SESSION_GOALS_ES_KEY, config, ignore_missing_fields=False)
                return validate_loaded_state(data, session_id)
            except SessionGoalsStorageError:
                raise
            except Exception as error:
                raise SessionGoalsStorageError(f"Cannot read goal storage for session {session_id}") from error

        return retry_persistence_read(read, description=f"goal state load for session {session_id}")

    def save(self, data: SessionGoalsData) -> None:
        # 候选不变量错误与磁盘提交失败区分；不把非法对象降为字典。
        validate_state(data)
        try:
            path = self._session_path(data.session_id)
            _checked_path(path, directory=False)
            self._filesystem.save_model_atomic(SESSION_GOALS_ES_KEY, make_config(path), data)
        except Exception as error:
            raise SessionGoalsPersistenceFailure(f"Cannot persist goals for session {data.session_id}") from error

    def remove(self, session_id: str) -> None:
        try:
            path = self._session_path(session_id)
            if _checked_path(path, directory=False):
                self._filesystem.unlink(path)
        except Exception as error:
            raise SessionGoalsPersistenceFailure(f"Cannot remove goals for session {session_id}") from error

    def _read_transfer(self, transfer_id: str) -> GoalTransferRecord:
        try:
            path = self._transfer_path(transfer_id)
            if not _checked_path(path, directory=False):
                raise SessionGoalsStorageError(f"Missing goal transfer record {transfer_id}")
            config = make_config(path)
            if not self._filesystem.contains(SESSION_GOAL_TRANSFER_ES_KEY, config):
                raise SessionGoalsStorageError(f"Unsupported goal transfer version {transfer_id}")
            data = self._filesystem.load(SESSION_GOAL_TRANSFER_ES_KEY, config, ignore_missing_fields=False)
            return validate_loaded_transfer(data, transfer_id)
        except SessionGoalsStorageError:
            raise
        except Exception as error:
            raise SessionGoalsStorageError(f"Cannot read goal transfer {transfer_id}") from error

    def load_transfer(self, transfer_id: str) -> GoalTransferRecord:
        return retry_persistence_read(
            lambda: self._read_transfer(transfer_id),
            description=f"goal transfer load {transfer_id}",
        )

    def save_transfer(self, record: GoalTransferRecord) -> None:
        validate_transfer(record)
        try:
            path = self._transfer_path(record.id)
            _checked_path(path, directory=False)
            self._filesystem.save_model_atomic(SESSION_GOAL_TRANSFER_ES_KEY, make_config(path), record)
        except Exception as error:
            raise SessionGoalsPersistenceFailure(f"Cannot persist goal transfer {record.id}") from error

    def list_transfers(self) -> list[GoalTransferRecord]:
        def read() -> list[GoalTransferRecord]:
            try:
                directory = self._transfer_directory()
                if not _checked_path(directory, directory=True):
                    return []
                records = []
                for path in sorted(self._filesystem.iterdir(directory), key=lambda item: item.name):
                    if path.suffix != SESSION_GOAL_TRANSFER_SUFFIX:
                        continue
                    _checked_path(path, directory=False)
                    require_goal_id(path.stem, "transfer filename")
                    records.append(self._read_transfer(path.stem))
                return records
            except SessionGoalsStorageError:
                raise
            except Exception as error:
                raise SessionGoalsStorageError("Cannot enumerate goal transfer records") from error

        return retry_persistence_read(read, description="goal transfer enumeration")
