"""Explicit Profile projections shared by HTTP configuration endpoints."""

from entity.puretype import LLMProfile, LLMProfilePayload, ModalityProfileState, ModalityProfileStates
from gateway.http_boundary import raise_request_validation
from util.llm_client_options import validate_llm_default_headers, validate_llm_client_kwargs
from interface.llm_profile_store import ILLMProfileStore


def validate_profile_client_options(
    payload: LLMProfilePayload, *, location_prefix: tuple[str | int, ...],
) -> None:
    try:
        validate_llm_default_headers(payload.default_headers)
    except (TypeError, ValueError):
        raise_request_validation(
            "Expected an object with string header names and values",
            location=(*location_prefix, "default_headers"),
        )
    try:
        validate_llm_client_kwargs(payload.client_kwargs)
    except (TypeError, ValueError):
        raise_request_validation(
            "Expected an object containing finite JSON values",
            location=(*location_prefix, "client_kwargs"),
        )


def missing_profile_connection_fields(profile: LLMProfile) -> list[str]:
    return [
        name for name, value in (
            ("llm_client_name", profile.llm_client_name),
            ("base_url", profile.base_url),
            ("model", profile.model),
        ) if not value.strip()
    ]


def modality_profile_state(profile: LLMProfile | None) -> ModalityProfileState:
    if profile is None:
        return ModalityProfileState()
    return ModalityProfileState(
        profile_name=profile.name, model=profile.model or None,
        available=not missing_profile_connection_fields(profile),
    )


def get_modality_profile_states(store: ILLMProfileStore) -> ModalityProfileStates:
    data = store.get_data()
    return ModalityProfileStates(
        image=modality_profile_state(data.global_vision_image_profile),
        audio=modality_profile_state(data.global_audio_profile),
        video=modality_profile_state(data.global_vision_video_profile),
    )
