"""Approval backend using a complete Profile and an owned client scope."""

from __future__ import annotations

from abc import ABC, abstractmethod

from entity.constant import APPROVAL_MAX_OUTPUT_TOKENS, APPROVAL_TEMPERATURE
from entity.history_type import ModelMessage, History
from entity.puretype import LLMProfile
from interface.llm_profile_store import ILLMProfileStore
from interface.runtime_system import IRuntimeSystem
from system.llm_clients import LLMClientScope, ManagedLLMClient


class ApprovalBackend(ABC):
    @abstractmethod
    async def chat(self, messages: list[ModelMessage]) -> str:
        ...

    @abstractmethod
    def is_available(self) -> bool:
        ...


class ProfileApprovalBackend(ApprovalBackend):
    def __init__(self, runtime: IRuntimeSystem, llm_profile_store: ILLMProfileStore) -> None:
        self._llm_profile_store = llm_profile_store
        self._scope = LLMClientScope(runtime, owner="approval")

    @staticmethod
    def _approval_profile(profile: LLMProfile) -> LLMProfile:
        # 调用方已经提供独立完整图；原地覆盖副本可保持自引用回边。
        profile.temperature = APPROVAL_TEMPERATURE
        profile.max_output_tokens = APPROVAL_MAX_OUTPUT_TOKENS
        profile.reasoning_effort = ""
        return profile

    def is_available(self) -> bool:
        with self._llm_profile_store.locked():
            profile = self._llm_profile_store.get_approval_profile()
            return profile is not None and all((
                profile.llm_client_name.strip(),
                profile.base_url.strip(),
                profile.model.strip(),
            ))

    def _get_client(self) -> ManagedLLMClient:
        with self._llm_profile_store.locked():
            profile = self._llm_profile_store.get_approval_profile()
            if profile is None:
                raise RuntimeError("Approval Profile is not configured")
            missing = [
                name for name, value in (
                    ("llm_client_name", profile.llm_client_name),
                    ("base_url", profile.base_url),
                    ("model", profile.model),
                ) if not value.strip()
            ]
            if missing:
                raise ValueError(
                    f"Approval Profile {profile.name!r} is missing required fields: " + ", ".join(missing)
                )
            snapshot = self._approval_profile(self._llm_profile_store.snapshot_profile(profile))
        return self._scope.get_client(snapshot)

    def invalidate(self) -> None:
        self._scope.invalidate()

    def close(self) -> None:
        self._scope.close()

    async def chat(self, messages: list[ModelMessage]) -> str:
        client = self._get_client()
        response = await client.chat(History(messages=messages))
        return response.content or ""
