"""Select the schema that wrote an easysave History key."""

from easysave import type_format

from entity.constant import (
    HISTORY_A1V1_KEY, HISTORY_A1V2_KEY, LEGACY_HISTORY_VERSION, LEGACY_HISTORY_V2_VERSION, LEGACY_HISTORY_V3_VERSION,
)
from entity.puretype import Role

from . import A1V1, v1, v2, v3
from .A1V1.tokens import READ_A1V1_NAMES
from .v1.blocks import MediaBlock

SCHEMAS = {
    LEGACY_HISTORY_VERSION: (v1.History, v1.READ_NAMES),
    LEGACY_HISTORY_V2_VERSION: (v2.History, v2.READ_NAMES),
    LEGACY_HISTORY_V3_VERSION: (v3.History, v3.READ_NAMES),
    HISTORY_A1V1_KEY: (A1V1.History, READ_A1V1_NAMES),
    HISTORY_A1V2_KEY: (A1V1.History, {token: cls for cls, token in A1V1.WRITE_NAMES.items()}),
}


def history_root(key: str) -> type:
    try:
        return SCHEMAS[key][0]
    except KeyError:
        raise ValueError(f"Unsupported History key: {key}") from None


def read_namespace(key: str) -> dict[str, type]:
    root = history_root(key)
    names = SCHEMAS[key][1]
    common = {type_format(cls): cls for cls in (list, dict, tuple, Role)}
    if key in (HISTORY_A1V1_KEY, HISTORY_A1V2_KEY):
        return common | names
    # 旧文件可使用已登记稳定名，也可使用这些已知类的 Python 类型名。
    return common | {type_format(cls): cls for cls in (*names.values(), MediaBlock)} | names | {f"{key}::History": root}
