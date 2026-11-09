"""Select Systems for lifecycle preparation without owning their lifecycle."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from interface.runtime_system import IDPRuntimeSystem

if TYPE_CHECKING:
    from framework import AsyncArchitecture, AsyncSystem


def collect_failed_awake_systems(
    architecture: AsyncArchitecture,
    systems: Sequence[tuple[type[AsyncSystem], AsyncSystem]],
) -> tuple[IDPRuntimeSystem, ...]:
    """Return still-bound Runtime-dependent Systems whose awakening is incomplete."""
    return tuple(
        instance for slot, instance in systems
        if isinstance(instance, IDPRuntimeSystem)
        and architecture.has_system(slot) is instance
        and instance.system_slot is not None
        and not instance.is_awake
    )
