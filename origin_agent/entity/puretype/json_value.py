"""Shared recursive JSON value types; boundaries also validate finite numbers."""

from typing import TypeAlias

from pydantic import JsonValue


JSONValue: TypeAlias = JsonValue
JSONObject: TypeAlias = dict[str, JSONValue]
