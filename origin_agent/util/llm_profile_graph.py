"""Complete Profile graph copies and cycle-safe structural comparison."""

from collections.abc import Sequence

from entity.puretype.llm import LLMProfile
from util.json_value import same_json_value


def _without_references(profile: LLMProfile) -> LLMProfile:
    # 只清空新副本，避免深复制原图的循环回边。
    copy = profile.model_copy()
    copy.vision_image_profile = None
    copy.audio_profile = None
    copy.vision_video_profile = None
    return copy


def _references(profile: LLMProfile) -> tuple[LLMProfile | None, ...]:
    return (
        profile.vision_image_profile,
        profile.audio_profile,
        profile.vision_video_profile,
    )


def clone_profile_graph(profiles: Sequence[LLMProfile]) -> list[LLMProfile]:
    """Copy complete values while preserving cycles and shared reference identity."""
    originals: dict[int, LLMProfile] = {}
    copies: dict[int, LLMProfile] = {}
    pending = list(profiles)
    while pending:
        original = pending.pop()
        key = id(original)
        if key in copies:
            continue
        originals[key] = original
        copies[key] = _without_references(original).model_copy(deep=True)
        pending.extend(reference for reference in _references(original) if reference is not None)

    def copied(profile: LLMProfile | None) -> LLMProfile | None:
        return None if profile is None else copies[id(profile)]

    for key, original in originals.items():
        copy = copies[key]
        copy.vision_image_profile = copied(original.vision_image_profile)
        copy.audio_profile = copied(original.audio_profile)
        copy.vision_video_profile = copied(original.vision_video_profile)
    return [copies[id(profile)] for profile in profiles]


def same_profile_graph(left: LLMProfile, right: LLMProfile) -> bool:
    """Compare complete values and reference topology without recursive equality."""
    left_to_right: dict[int, int] = {}
    right_to_left: dict[int, int] = {}
    pending = [(left, right)]
    while pending:
        first, second = pending.pop()
        first_id, second_id = id(first), id(second)
        if first_id in left_to_right:
            if left_to_right[first_id] != second_id:
                return False
            continue
        if second_id in right_to_left:
            return False
        if type(first) is not type(second):
            return False
        if not same_json_value(first.client_kwargs, second.client_kwargs):
            return False
        if _without_references(first) != _without_references(second):
            return False
        left_to_right[first_id] = second_id
        right_to_left[second_id] = first_id
        for first_ref, second_ref in zip(_references(first), _references(second)):
            if first_ref is None or second_ref is None:
                if first_ref is not second_ref:
                    return False
            else:
                pending.append((first_ref, second_ref))
    return True
