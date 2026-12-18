"""Measure compact SDK request JSON without allocating the full encoding."""

import json
from collections.abc import Mapping, Sequence
from typing import Any

from entity.puretype import RequestPayloadMeasurement


# 按有界字符段计量，引号只计算一次，避免为长 Base64 分配完整 UTF-8 副本。
_STRING_CHUNK_CHARS = 8192


def _string_bytes(value: str) -> int:
    if value.isascii() and value.isprintable() and '"' not in value and "\\" not in value:
        return len(value) + 2
    return 2 + sum(
        len(json.dumps(value[start:start + _STRING_CHUNK_CHARS], ensure_ascii=False).encode("utf-8")) - 2
        for start in range(0, len(value), _STRING_CHUNK_CHARS)
    )


def measure_request_body(body: dict[str, Any], media_nodes: Mapping[int, str]) -> RequestPayloadMeasurement:
    costs: list[tuple[str, int]] = []
    seen_media: set[str] = set()
    active: set[int] = set()

    def measure(value: object) -> int:
        if isinstance(value, str):
            return _string_bytes(value)
        if value is None or isinstance(value, (bool, int, float)):
            return len(json.dumps(value, ensure_ascii=False, allow_nan=False))
        if not isinstance(value, (list, dict)):
            raise TypeError("SDK request contains a non-JSON value")
        identity = id(value)
        if identity in active:
            raise ValueError("SDK request contains a JSON cycle")
        active.add(identity)
        size = 2 + max(len(value) - 1, 0)
        if isinstance(value, list):
            size += sum(map(measure, value))
        else:
            media_id = media_nodes.get(identity)
            position = len(costs)
            if media_id is not None:
                if media_id in seen_media:
                    raise ValueError("A media instance was encoded more than once")
                seen_media.add(media_id)
                costs.append((media_id, 0))
            for key, member in value.items():
                if not isinstance(key, str):
                    raise TypeError("SDK request JSON keys must be strings")
                size += _string_bytes(key) + 1 + measure(member)
            if media_id is not None:
                costs[position] = (media_id, size)
        active.remove(identity)
        return size

    total = measure(body)
    return RequestPayloadMeasurement(total_bytes=total, media_costs=tuple(costs))


def select_recent_auto_media(costs: Sequence[tuple[str, int]], *, budget_bytes: int) -> frozenset[str]:
    retained: set[str] = set()
    for media_id, size in reversed(costs):
        if size > budget_bytes:
            break
        retained.add(media_id)
        budget_bytes -= size
    return frozenset(retained)
