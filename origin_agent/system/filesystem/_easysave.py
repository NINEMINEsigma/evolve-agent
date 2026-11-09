"""Provide type-preserving serialization without business type mappings."""

from __future__ import annotations

from pathlib import Path
from typing import Any, overload

from easysave import EasySaveConfig, contains as es_contains, load as es_load, save as es_save
from pydantic import BaseModel

from entity.constant.filesystem import FILESYSTEM_INTERNAL_ATOMIC_TMP_SUFFIX
from interface.filesystem import LoadT

from . import _atomic, _paths, _streams


def _config_path(config: EasySaveConfig) -> Path:
    if not config.path:
        raise ValueError("A non-empty physical storage path is required")
    return Path(config.path)


def contains(key: str, config: EasySaveConfig) -> bool:
    _config_path(config)
    return es_contains(key, config)


@overload
def load(
    key: str, config: EasySaveConfig, *, ignore_missing_fields: bool = False,
) -> Any: ...


@overload
def load(
    key: str, config: EasySaveConfig, dtype: type[LoadT], *,
    ignore_missing_fields: bool = False,
) -> LoadT: ...


def load(
    key: str, config: EasySaveConfig, dtype: type[LoadT] | None = None, *,
    ignore_missing_fields: bool = False,
) -> LoadT | Any:
    path = _config_path(config)
    if not contains(key, config):
        # 缺文件与缺key分开；权限、损坏与竞争产生的异常不降级。
        _paths.stat(path)
        raise KeyError(f"Key {key} not found in {path}")
    if dtype is None:
        return es_load(key, config, ignore_missing_fields=ignore_missing_fields)
    return es_load(key, config, dtype, ignore_missing_fields=ignore_missing_fields)


def save(key: str, config: EasySaveConfig, data: Any) -> None:
    _config_path(config)
    es_save(key, config, data)


def save_model_atomic(key: str, config: EasySaveConfig, data: BaseModel) -> None:
    """Finish a nested save before publishing the candidate to its real target."""
    if not isinstance(data, BaseModel):
        raise TypeError("Atomic model storage requires a BaseModel instance")
    if not isinstance(key, str) or not key:
        raise ValueError("A non-empty storage key is required")
    path = _config_path(config)
    if config.format_type != "json" or config.compress_type is not None:
        raise ValueError("Atomic model storage requires uncompressed JSON configuration")
    _paths.mkdir(path.parent, parents=True, exist_ok=True)
    try:
        original = _atomic.read_bytes_shared_delete(path)
    except FileNotFoundError:
        original = b"{}"
    descriptor, temporary = _streams.mkstemp(
        directory=path.parent, prefix=f"{path.name}.", suffix=FILESYSTEM_INTERNAL_ATOMIC_TMP_SUFFIX,
    )
    try:
        # 关闭只执行一次；未知fd不能在失败后重新交给其他所有者。
        _streams.close_fd(descriptor)
        _streams.write_bytes(temporary, original)
        temporary_config = config.model_copy(update={"path": str(temporary)})
        save(key, temporary_config, data)
        _atomic.replace_atomic(temporary, path)
    except BaseException as primary:
        try:
            _paths.unlink(temporary, missing_ok=True)
        except BaseException as cleanup:
            raise BaseExceptionGroup(
                "Atomic model save and temporary cleanup failed", [primary, cleanup],
            ) from None
        raise
