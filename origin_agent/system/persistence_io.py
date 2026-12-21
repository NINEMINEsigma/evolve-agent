"""会话持久化层的 I/O 错误分类与启动期有限重试辅助。"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import TypeVar

from entity.constant import (
    HISTORY_PERSISTENCE_MAX_ATTEMPTS,
    HISTORY_PERSISTENCE_RETRY_DELAY_SECONDS,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")


def contains_persistence_os_error(error: BaseException) -> bool:
    """Return whether the exception chain contains any OSError, including groups."""
    seen: set[int] = set()
    stack: list[BaseException] = [error]
    while stack:
        current = stack.pop()
        identity = id(current)
        if identity in seen:
            continue
        seen.add(identity)
        if isinstance(current, OSError):
            return True
        if isinstance(current, BaseExceptionGroup):
            stack.extend(current.exceptions)
        if current.__cause__ is not None:
            stack.append(current.__cause__)
        if current.__context__ is not None:
            stack.append(current.__context__)
    return False


def retry_persistence_read(operation: Callable[[], T], *, description: str) -> T:
    """Retry a synchronous persistence read on OSError with the shared bounded policy.

    Non-I/O errors propagate immediately without retry. Exhausted I/O errors also
    propagate unchanged so startup failure preserves the original cause chain.
    """
    for attempt in range(1, HISTORY_PERSISTENCE_MAX_ATTEMPTS + 1):
        try:
            return operation()
        except Exception as error:
            if not contains_persistence_os_error(error):
                raise
            if attempt >= HISTORY_PERSISTENCE_MAX_ATTEMPTS:
                logger.error(
                    "Persistence read failed after %d attempts | %s",
                    attempt, description,
                    exc_info=(type(error), error, error.__traceback__),
                )
                raise
            logger.warning(
                "Persistence read I/O failure; retrying | %s attempt=%d/%d error=%s",
                description, attempt, HISTORY_PERSISTENCE_MAX_ATTEMPTS, error,
            )
            time.sleep(HISTORY_PERSISTENCE_RETRY_DELAY_SECONDS)
    raise AssertionError("Persistence read retry loop did not terminate")
