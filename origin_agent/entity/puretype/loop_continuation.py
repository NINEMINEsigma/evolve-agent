"""Transient continuation state shared by replacement session queues."""

from typing import Literal

from pydantic import BaseModel


class LoopContinuationState(BaseModel):
    activity_id: str
    phase: Literal["held", "ready", "running", "finished", "cancelled", "failed"] = "held"
