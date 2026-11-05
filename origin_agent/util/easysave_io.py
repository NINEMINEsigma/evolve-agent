"""Atomic publication of a type-preserving easysave model."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile

from easysave import save
from pydantic import BaseModel

from entity.constant import AGENTSPACE_ATOMIC_TMP_SUFFIX
from entity.typeref import make_config
from util.atomic_io import read_bytes_shared_delete, replace_atomic


def save_model_atomic(key: str, path: Path, data: BaseModel) -> None:
    """Save a candidate before replacing its destination; the caller owns serialization."""
    if not isinstance(data, BaseModel):
        raise TypeError("Atomic model storage requires a BaseModel instance")
    if not isinstance(key, str) or not key:
        raise ValueError("A non-empty storage key is required")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # 只对目标确实不存在初始化；读取权限、损坏和其他I/O错误不能当空数据。
    try:
        original = read_bytes_shared_delete(path)
    except FileNotFoundError:
        original = b"{}"
    descriptor, name = tempfile.mkstemp(
        prefix=f"{path.name}.", suffix=AGENTSPACE_ATOMIC_TMP_SUFFIX, dir=path.parent,
    )
    temporary = Path(name)
    try:
        # fd只关闭一次；关闭失败也不把未知fd再次交给其他所有者。
        os.close(descriptor)
        temporary.write_bytes(original)
        # 保存实例而不是model_dump；嵌套easysave清理完成后才发布正式目标。
        save(key, make_config(temporary), data)
        replace_atomic(temporary, path)
    except BaseException as primary:
        try:
            temporary.unlink(missing_ok=True)
        except BaseException as cleanup:
            raise BaseExceptionGroup(
                "Atomic model save and temporary cleanup failed", [primary, cleanup],
            ) from None
        raise
    # replace成功就是提交点，没有多余的成功尾部清理或日志副作用。
