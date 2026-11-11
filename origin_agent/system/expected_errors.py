"""Structural classification of failures explicitly expected by an owner."""

from __future__ import annotations

from collections.abc import Callable

from entity.error import LifecycleFailure


def is_connection_loss(error: BaseException) -> bool:
    """Recognize a lost connection, not arbitrary operating-system failures."""
    return isinstance(error, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError))


def split_expected_errors(
    error: BaseException,
    predicate: Callable[[BaseException], bool],
) -> tuple[BaseException | None, BaseException | None]:
    """Preserve unexpected leaves, traceback and groups at a declared boundary.

    Lifecycle failures are never downgraded, including ones whose cause is an
    expected network error. Cancellation is only expected if the owner says so.
    """
    def matches(member: BaseException) -> bool:
        return (
            isinstance(member, Exception)
            and not isinstance(member, (BaseExceptionGroup, LifecycleFailure))
            and predicate(member)
        )

    if isinstance(error, BaseExceptionGroup):
        return error.split(matches)
    return (error, None) if matches(error) else (None, error)
