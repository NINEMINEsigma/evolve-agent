"""Select the schema that wrote an easysave History key."""

from entity.constant import (
    LEGACY_HISTORY_VERSION, LEGACY_HISTORY_V2_VERSION, LEGACY_HISTORY_V3_VERSION,
    LEGACY_HISTORY_V4_VERSION, LEGACY_HISTORY_V5_VERSION, LEGACY_HISTORY_V6_KEY,
)
from . import A1V1, v1, v2, v3, v4, v5
from .A1V1.tokens import VERSIONED_TYPES

_A1V1_NAMES = {
    **{token: cls for cls, token in A1V1.WRITE_NAMES.items()},
    "entity.messages, History": v2.History,
    "entity.messages, ToolResultMessage": v2.ToolResultMessage,
}

# Keep these associations pinned when a newer writer is introduced.
SCHEMAS = {
    LEGACY_HISTORY_VERSION: (v1.History, v1.READ_NAMES),
    LEGACY_HISTORY_V2_VERSION: (v2.History, v2.READ_NAMES),
    LEGACY_HISTORY_V3_VERSION: (v3.History, v3.READ_NAMES),
    LEGACY_HISTORY_V4_VERSION: (v4.History, v4.READ_NAMES),
    LEGACY_HISTORY_V5_VERSION: (v5.History, v5.READ_NAMES),
    A1V1.HISTORY_KEY: (A1V1.History, _A1V1_NAMES),
    LEGACY_HISTORY_V6_KEY: (A1V1.History, {
        **_A1V1_NAMES,
        **{f"{LEGACY_HISTORY_V6_KEY}::{cls.__name__}": cls for cls in VERSIONED_TYPES},
    }),
}


def read_namespace(key: str) -> dict[str, type]:
    try:
        root, names = SCHEMAS[key]
    except KeyError:
        raise ValueError(f"Unsupported History key: {key}") from None
    return names | {f"{key}::History": root}
