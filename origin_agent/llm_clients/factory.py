"""Built-in client catalog. Import the selected SDK only when a Profile is used."""

from importlib import import_module

from abstract.llm.client import BaseLLMClient
from abstract.llm.retry import EmptyResponseRetryClient
from entity.puretype import LLMProfile

_CLIENTS = ("anthropic_client", "lmstudio_client", "openai_client", "responses_client")


def list_llm_clients() -> list[str]:
    return list(_CLIENTS)


def create_llm_client(profile: LLMProfile) -> BaseLLMClient:
    name = profile.llm_client_name
    if name not in _CLIENTS:
        raise ValueError(f"Unknown built-in LLM client: {name!r}")
    implementation = import_module(f"llm_clients.{name}")
    return EmptyResponseRetryClient(implementation.create_llm_client(profile))
