"""Pure JSON validation and type-aware structural comparison."""

import math

from entity.puretype.json_value import JSONValue


def _validate_json_value(value: object, active_containers: set[int]) -> None:
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("JSON numbers must be finite")
        return
    if not isinstance(value, (list, dict)):
        raise TypeError("Structured data must contain only JSON values")
    identity = id(value)
    if identity in active_containers:
        raise ValueError("Structured data must not contain cycles")
    active_containers.add(identity)
    try:
        if isinstance(value, dict):
            for key, item in value.items():
                if not isinstance(key, str):
                    raise TypeError("JSON object keys must be strings")
                _validate_json_value(item, active_containers)
        else:
            for item in value:
                _validate_json_value(item, active_containers)
    finally:
        active_containers.remove(identity)


def validate_json_value(value: object) -> None:
    """Validate finite, acyclic JSON without coercing or copying its values."""
    _validate_json_value(value, set())


def same_json_value(left: JSONValue, right: JSONValue) -> bool:
    """Compare validated JSON, distinguishing booleans from numbers."""
    if isinstance(left, dict):
        return (
            isinstance(right, dict)
            and left.keys() == right.keys()
            and all(same_json_value(value, right[key]) for key, value in left.items())
        )
    if isinstance(left, list):
        return (
            isinstance(right, list)
            and len(left) == len(right)
            and all(same_json_value(first, second) for first, second in zip(left, right))
        )
    if type(left) in (int, float) and type(right) in (int, float):
        return left == right
    return type(left) is type(right) and left == right
