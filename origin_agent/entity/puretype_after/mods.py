"""Invocation-local message replacements; never persisted as a separate store."""

from pydantic import BaseModel

from entity.history_type import UserMessage


class ModMessageReplacement(BaseModel):
    index: int
    original: UserMessage
    replacement: UserMessage
