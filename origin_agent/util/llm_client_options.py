"""Validate Profile client option structures without interpreting SDK options."""

from util.json_value import validate_json_value


def validate_llm_default_headers(value: object) -> None:
    if not isinstance(value, dict):
        raise TypeError("Default headers must be a JSON object")
    if any(not isinstance(key, str) or not isinstance(item, str) for key, item in value.items()):
        raise TypeError("Default header names and values must be strings")


def validate_llm_client_kwargs(value: object) -> None:
    if not isinstance(value, dict):
        raise TypeError("SDK initialization parameters must be a JSON object")
    validate_json_value(value)
