"""Formal hook results and their shared text projection."""

import re
from collections.abc import Sequence
from typing import Self

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from entity.constant import (
    CONTEXT_EXTENSION_TAG_PATTERN,
    CONTEXT_EXTENSION_TAG_STORAGE_PREFIX,
    CONTEXT_EXTENSION_TEXT_STORAGE_PREFIX,
)


class ContextExtensionBlock(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)

    stored_tag: str
    stored_text: str

    @field_validator("stored_tag")
    @classmethod
    def _validate_stored_tag(cls, value: str) -> str:
        prefix = CONTEXT_EXTENSION_TAG_STORAGE_PREFIX
        if not value.startswith(prefix) or not re.fullmatch(CONTEXT_EXTENSION_TAG_PATTERN, value[len(prefix):]):
            raise ValueError("Invalid stored context extension tag")
        return value

    @field_validator("stored_text")
    @classmethod
    def _validate_stored_text(cls, value: str) -> str:
        prefix = CONTEXT_EXTENSION_TEXT_STORAGE_PREFIX
        if not value.startswith(prefix) or len(value) == len(prefix):
            raise ValueError("Invalid stored context extension text")
        return value

    @classmethod
    def from_text(cls, *, tag: str, text: str) -> Self:
        if not isinstance(tag, str) or not isinstance(text, str):
            raise TypeError("Context extension tag and text must be strings")
        return cls(
            stored_tag=CONTEXT_EXTENSION_TAG_STORAGE_PREFIX + tag,
            stored_text=CONTEXT_EXTENSION_TEXT_STORAGE_PREFIX + text,
        )

    @property
    def tag(self) -> str:
        return self.stored_tag[len(CONTEXT_EXTENSION_TAG_STORAGE_PREFIX):]

    @property
    def text(self) -> str:
        return self.stored_text[len(CONTEXT_EXTENSION_TEXT_STORAGE_PREFIX):]

    def as_suffix_text(self, *, fixed: bool) -> str:
        tag = f"{self.tag}_fixator" if fixed else self.tag
        return f"<|im_{tag}_start|>{self.text}<|im_{tag}_end|>"


def require_context_extension_block(value: object) -> ContextExtensionBlock:
    if type(value) is not ContextExtensionBlock:
        raise TypeError("Expected a formal context extension block")
    if not {"stored_tag", "stored_text"} <= value.model_fields_set:
        raise ValueError("Context extension block fields are missing")
    try:
        ContextExtensionBlock(stored_tag=value.stored_tag, stored_text=value.stored_text)
    except ValidationError:
        raise ValueError("Invalid context extension block fields") from None
    return value


def render_context_extension_blocks(
    blocks: Sequence[ContextExtensionBlock], *, fixed: bool,
) -> str | None:
    return "\n".join(block.as_suffix_text(fixed=fixed) for block in blocks) or None
