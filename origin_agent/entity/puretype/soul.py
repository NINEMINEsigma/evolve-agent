"""Pre-message SOUL selections and request identity snapshots."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from .llm import LLMProfile


class SoulFilesResponse(BaseModel):
    files: list[str]


class SoulFileSelection(BaseModel):
    model_config = ConfigDict(frozen=True)

    soul_file: str
    soul_path: Path
    meta_path: Path
    meta_logical_path: str | None


class MainAgentIdentity(BaseModel):
    model_config = ConfigDict(frozen=True)

    character_name: str
    soul_file: str
    soul_meta_file: str
    meta_logical_path: str | None
    owner_id: str
    revision: int


class MainAgentRequestSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    llm_profile: LLMProfile | None
    identity: MainAgentIdentity


class AgentRequestSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    character_name: str
    llm_profile: LLMProfile | None
    system_prompts: list[str]
    main_identity: MainAgentIdentity | None = None
    final_round: bool = False
