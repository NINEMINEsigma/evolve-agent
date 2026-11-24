"""Request-local context provider contract."""

from typing import Protocol
from entity.history_type import History


class HistoryContext(Protocol):
    async def prepare(self, history: History, character: str) -> History: ...
