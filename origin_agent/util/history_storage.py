"""Select and load a stored History using the same decoder as the offline reader."""

from collections.abc import Collection
from pathlib import Path

from entity.constant import HISTORY_READ_KEYS, LEGACY_HISTORY_VERSION
from entity.history_type import History, check_history_links, normalize_history
from entity.history_type.registry import SCHEMAS
from entity.typeref import make_config, make_history_read_config

__all__ = ["check_history_links", "load_history_file", "normalize_loaded_history", "select_history_key"]


def select_history_key(available_keys: Collection[str]) -> str:
    for key in HISTORY_READ_KEYS:
        if key in available_keys:
            return key
    raise ValueError("History file has no supported version key")


def normalize_loaded_history(history: object, stored_key: str) -> History:
    if type(history) is not SCHEMAS[stored_key][0]:
        raise TypeError(f"History root does not match its storage key {stored_key}")
    return normalize_history(history)


def load_history_file(path: Path) -> History:
    from interface.filesystem import IFileSystem
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    if not filesystem.exists(path):
        raise FileNotFoundError(f"History file not found: {path}")
    config = make_config(path)
    selected = next((key for key in HISTORY_READ_KEYS if filesystem.contains(key, config)), None)
    if selected is None:
        raise ValueError("History file has no supported version key")
    loaded = filesystem.load(
        selected, make_history_read_config(path, selected),
        ignore_missing_fields=selected == LEGACY_HISTORY_VERSION,
    )
    return normalize_loaded_history(loaded, selected)
