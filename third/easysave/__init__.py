import json
import logging
import os
import tempfile
import zipfile
from enum import Enum
from io import BytesIO
from pathlib import Path
from typing import * # type: ignore
from pydantic import BaseModel

try:
    from .private.index import build_ref_count
    from .private.util import (
        type_format, 
        seek_fields, 
        wrapper_ref, 
        unwrapper_ref, 
        load_type_from_format_str
    )
    from .private.token import type_token, value_token, ref_token, root_token
    from .private.config import EasySaveConfig, DefaultConfig
    from .private.atomic_io import (
        create_backup_no_replace,
        get_path_lock,
        remove_temp,
        replace_atomic,
    )
    from .private.data_reader import raw_read_all_data
    from .private.data_writer import raw_write_all_data
except ImportError:
    from private.index import build_ref_count
    from private.util import (
        type_format, 
        seek_fields, 
        wrapper_ref, 
        unwrapper_ref, 
        load_type_from_format_str
    )
    from private.token import type_token, value_token, ref_token, root_token
    from private.config import EasySaveConfig, DefaultConfig
    from private.atomic_io import (
        create_backup_no_replace,
        get_path_lock,
        remove_temp,
        replace_atomic,
    )
    from private.data_reader import raw_read_all_data
    from private.data_writer import raw_write_all_data

logger = logging.getLogger(__name__)


class EasySaveBackupConflictError(FileExistsError):
    """A previous save left a backup that requires manual inspection."""


class EasySaveBackupCleanupError(OSError):
    """The new target is installed but its backup could not be removed."""


def _backup_path(path: Path) -> Path:
    return path.with_name(f"{path.name}.bak")


def build_raw_graph(
    root_data:                      object,
    slow_object_queue:              list, 
    input_target_slot_parent_queue: list, 
    input_target_slot_field_queue:  list,
    ref_count:                      dict[int, tuple[int,Any]],
    hash_id:                        dict[int, int],
    layer:                          int = 0,
    config:                         EasySaveConfig = DefaultConfig,
    ) -> None:
    queue = []
    while slow_object_queue:
        queue = slow_object_queue
        slow_object_queue = []
        layer += 1
        while queue:
            current_data = queue.pop(0)
            target_slot_parent = input_target_slot_parent_queue.pop(0)
            target_slot_field = input_target_slot_field_queue.pop(0)
            if layer > 1 and ref_count.get(id(current_data), (0,))[0] > 1:
                target_slot_parent[target_slot_field] = wrapper_ref(current_data, root_data, hash_id)
            elif current_data is None:
                target_slot_parent[target_slot_field] = None
            elif isinstance(current_data, Enum):
                target_slot_parent[target_slot_field] = {
                    type_token: type_format(type(current_data), config),
                    value_token: current_data.value
                }
            elif isinstance(current_data, (int, float, str, bool)):
                target_slot_parent[target_slot_field] = current_data
            elif isinstance(current_data, (list, tuple, set)):
                target = [None] * len(current_data)
                target_slot_parent[target_slot_field] = {
                    type_token: type_format(type(current_data), config),
                    value_token: target
                }
                for index, item in enumerate(current_data):
                    slow_object_queue.append(item)
                    input_target_slot_parent_queue.append(target)
                    input_target_slot_field_queue.append(index)
            elif isinstance(current_data, dict):
                target = {}
                target_slot_parent[target_slot_field] = {
                    type_token: type_format(type(current_data), config),
                    value_token: target
                }
                for key, value in current_data.items():
                    slow_object_queue.append(value)
                    input_target_slot_parent_queue.append(target)
                    input_target_slot_field_queue.append(key)
            else:
                target = {}
                target_slot_parent[target_slot_field] = {
                    type_token: type_format(type(current_data), config),
                    value_token: target
                }
                fields = seek_fields(current_data)
                for field in fields:
                    slow_object_queue.append(getattr(current_data, field))
                    input_target_slot_parent_queue.append(target)
                    input_target_slot_field_queue.append(field)

def raw_save(
    data:   Any|None, 
    config: EasySaveConfig = DefaultConfig
    ) -> dict|None:
    if data is None:
        return None
    if isinstance(data, Enum):
        return {root_token: {
            type_token: type_format(type(data), config),
            value_token: data.value
        }}
    if isinstance(data, (int, float, str, bool)):
        return {root_token: data}
    # database
    ref_count = build_ref_count(data)
    hash_id = {}
    # result data
    result = {root_token: None}
    # bfs build raw graph
    build_raw_graph(data, [data], [result], [root_token], ref_count, hash_id, config=config)
    # build refs
    if len(ref_count) > 0:
        target = {}
        for count, value in ref_count.values():
            if count > 1 and value != data:
                target_field = wrapper_ref(value, data, hash_id)
                target[target_field] = None
                build_raw_graph(data, [value], [target], [target_field], ref_count, hash_id, config=config)
        if len(target.keys()) > 0:
            result.update(target)
    # result return 
    return result

@overload
def raw_load(
    refs:                   dict, 
    *, 
    ignore_missing_fields:  bool           = False, 
    config:                 EasySaveConfig = DefaultConfig
    ) -> Any: ...
@overload
def raw_load(
    refs:                   None, 
    *, 
    ignore_missing_fields:  bool           = False, 
    config:                 EasySaveConfig = DefaultConfig
    ) -> None: ...

def raw_load(
    refs:                   dict[str, Any]|None, 
    ignore_missing_fields:  bool           = False, 
    config:                 EasySaveConfig = DefaultConfig
    ) -> Any:
    if refs is None:
        return None
    root = refs[root_token]
    if root is None:
        return None
    if isinstance(root, (int, float, str, bool)):
        return root
    # reconstructed object lookup (norm_key -> object)
    reconstructed:dict[str, Any] = {}
    # phase 1: create empty mutable containers for all top-level entries
    for key, node in refs.items():
        norm_key = key if key == root_token else key.split("::")[1]
        # NOTE: None是全局引用
        if node is None and key != root_token and key.startswith(ref_token):
            reconstructed[norm_key] = None
            continue
        if not isinstance(node, dict) or type_token not in node:
            continue
        obj_type = load_type_from_format_str(node[type_token], config)
        if issubclass(obj_type, tuple):
            pass
        elif issubclass(obj_type, set):
            reconstructed[norm_key] = set()
        elif issubclass(obj_type, list):
            reconstructed[norm_key] = []
        elif issubclass(obj_type, dict):
            reconstructed[norm_key] = {}
        elif issubclass(obj_type, Enum):
            reconstructed[norm_key] = None  # placeholder, constructed in phase 2b
        else:
            if hasattr(obj_type, "model_construct"):
                reconstructed[norm_key] = obj_type.model_construct()
            else:
                reconstructed[norm_key] = obj_type()
    # resolve a serialized node into a Python object
    def resolve(node:Any) -> Any:
        if node is None:
            return None
        if isinstance(node, (int, float, bool)):
            return node
        if isinstance(node, str):
            is_ref, val = unwrapper_ref(node, reconstructed)
            return val if is_ref else node
        if isinstance(node, dict) and type_token in node:
            obj_type = load_type_from_format_str(node[type_token], config)
            value = node[value_token]
            if issubclass(obj_type, Enum):
                return obj_type(resolve(value))
            if issubclass(obj_type, list):
                return [resolve(item) for item in value]
            elif issubclass(obj_type, tuple):
                return tuple(resolve(item) for item in value)
            elif issubclass(obj_type, set):
                return set(resolve(item) for item in value)
            elif issubclass(obj_type, dict):
                return {k: resolve(v) for k, v in value.items()}
            else:
                if issubclass(obj_type, BaseModel):
                    obj = obj_type.model_construct()
                    for field, v in value.items():
                        if ignore_missing_fields and field not in obj_type.model_fields:
                            continue
                        setattr(obj, field, resolve(v))
                    return obj
                else:
                    obj = obj_type()
                    for field, v in value.items():
                        setattr(obj, field, resolve(v))
                    return obj
        return node
    # phase 2a: build immutable shared types (tuple, set)
    for key, node in refs.items():
        if not isinstance(node, dict) or type_token not in node:
            continue
        obj_type = load_type_from_format_str(node[type_token], config)
        if not issubclass(obj_type, tuple):
            continue
        norm_key = key if key == root_token else key.split("::")[1]
        reconstructed[norm_key] = obj_type(resolve(item) for item in node[value_token])
    # phase 2b: fill mutable shared types (list, dict, custom objects)
    for key, node in refs.items():
        if not isinstance(node, dict) or type_token not in node:
            continue
        obj_type = load_type_from_format_str(node[type_token], config)
        if issubclass(obj_type, tuple):
            continue
        norm_key = key if key == root_token else key.split("::")[1]
        value = node[value_token]
        if issubclass(obj_type, list):
            list_target: list = reconstructed[norm_key]
            list_target.extend(resolve(item) for item in value)
        elif issubclass(obj_type, set):
            set_target: set = reconstructed[norm_key]
            set_target.update(resolve(item) for item in value)
        elif issubclass(obj_type, dict):
            dict_target: dict = reconstructed[norm_key]
            dict_target.update({k: resolve(v) for k, v in value.items()})
        else:
            obj_target: Any = reconstructed[norm_key]
            if issubclass(obj_type, Enum):
                reconstructed[norm_key] = obj_type(resolve(value))
            else:
                if issubclass(obj_type, BaseModel):
                    for field, v in value.items():
                        if ignore_missing_fields and field not in obj_type.model_fields:
                            continue
                        setattr(obj_target, field, resolve(v))
                else:
                    for field, v in value.items():
                        setattr(obj_target, field, resolve(v))
    # result return
    return reconstructed[root_token]


def save(
    key:        str, 
    config:     str|EasySaveConfig, 
    data:       Any
    ) -> None:
    if isinstance(config, str):
        config = EasySaveConfig(path=config)
    if config.path is None:
        raise ValueError("Path is not set")

    target = Path(config.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = _backup_path(target)

    with get_path_lock(target):
        if backup.exists():
            raise EasySaveBackupConflictError(
                f"Backup file already exists for {target}: {backup}. "
                "Inspect and handle it manually before saving again."
            )

        target_existed = target.exists()
        all_data = raw_read_all_data(target, config) if target_existed else {}
        all_data[key] = raw_save(data, config)
        serialized = raw_write_all_data(all_data, config)

        backup_installed = False
        target_replaced = False
        temp_path: Path | None = None
        try:
            if target_existed:
                try:
                    create_backup_no_replace(target, backup)
                except FileExistsError as exc:
                    raise EasySaveBackupConflictError(
                        f"Backup file already exists for {target}: {backup}. "
                        "Inspect and handle it manually before saving again."
                    ) from exc
                backup_installed = True

            fd, temp_name = tempfile.mkstemp(
                prefix=f"{target.name}.",
                suffix=".tmp",
                dir=str(target.parent),
            )
            temp_path = Path(temp_name)
            with os.fdopen(fd, "wb") as stream:
                stream.write(serialized)
                stream.flush()
                os.fsync(stream.fileno())

            replace_atomic(temp_path, target)
            target_replaced = True
            temp_path = None

            if backup_installed:
                try:
                    backup.unlink()
                except OSError as exc:
                    raise EasySaveBackupCleanupError(
                        f"Saved {target}, but failed to remove backup {backup}. "
                        "Inspect and handle the backup manually."
                    ) from exc
                backup_installed = False
        except EasySaveBackupCleanupError:
            raise
        except BaseException as original_error:
            if target_replaced and backup_installed:
                try:
                    replace_atomic(backup, target)
                    backup_installed = False
                except BaseException as restore_error:
                    raise OSError(
                        f"EasySave write failed for {target}; restoring the previous "
                        f"file also failed: {restore_error}"
                    ) from original_error
            elif backup_installed:
                try:
                    backup.unlink()
                    backup_installed = False
                except OSError as cleanup_error:
                    raise OSError(
                        f"EasySave write failed for {target}; the backup {backup} "
                        f"was retained because cleanup failed: {cleanup_error}"
                    ) from original_error
            raise
        finally:
            if temp_path is not None:
                try:
                    remove_temp(temp_path)
                except OSError:
                    logger.exception("Failed to remove easysave temporary file: %s", temp_path)


LoadT = TypeVar("LoadT")

@overload
def load(
    key:                    str, 
    config:                 str|EasySaveConfig, 
    *, 
    ignore_missing_fields:  bool = False
    ) -> Any: ...
@overload
def load(
    key:                    str, 
    config:                 str|EasySaveConfig, 
    _dtype:                 type[LoadT], 
    *, 
    ignore_missing_fields:  bool = False
    ) -> LoadT: ...

def load(
    key:                    str, 
    config:                 str|EasySaveConfig, 
    _dtype:                 type[LoadT] | None = None, 
    ignore_missing_fields:  bool = False
    ) -> Any:
    """
    When target type is subclass of BaseModel and setting validate_assignment, will error with recursion_loop
    """
    if isinstance(config, str):
        config = EasySaveConfig(path=config)
    if config.path is None:
        raise ValueError("Path is not set")
    target = Path(config.path)
    with get_path_lock(target):
        if not target.exists():
            raise FileNotFoundError(f"File {target} not found")
        all_data = raw_read_all_data(target, config)
        if key not in all_data:
            raise KeyError(f"Key {key} not found in {target}")
        result = raw_load(
            all_data[key], 
            ignore_missing_fields=ignore_missing_fields, 
            config=config
            )
        if _dtype is not None and not isinstance(result, _dtype):
            raise TypeError(f"Expected {_dtype}, got {type(result)}")
        return result
            


def contains(
    key:        str, 
    config:     str|EasySaveConfig
    ) -> bool:
    if isinstance(config, str):
        config = EasySaveConfig(path=config)
    if config.path is None:
        raise ValueError("Path is not set")
    target = Path(config.path)
    with get_path_lock(target):
        if not target.exists():
            return False
        return key in raw_read_all_data(target, config)
