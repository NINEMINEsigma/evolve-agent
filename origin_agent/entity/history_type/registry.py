"""Select the schema that wrote an easysave History key."""

from entity.constant import (
    LEGACY_HISTORY_VERSION, LEGACY_HISTORY_V2_VERSION, LEGACY_HISTORY_V3_VERSION,
)
from . import A1V1, v1, v2, v3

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
    A1V1.HISTORY_KEY: (A1V1.History, _A1V1_NAMES),
}


def read_namespace(key: str) -> dict[str, type]:
    try:
        root, names = SCHEMAS[key]
    except KeyError:
        raise ValueError(f"Unsupported History key: {key}") from None
    return names | {f"{key}::History": root}
