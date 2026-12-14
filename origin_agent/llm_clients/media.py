"""Prepare an isolated multimodal view of the current History."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from functools import cache
from typing import TYPE_CHECKING, NoReturn

from abstract.llm.history_context import capture_model_messages
from entity.constant import (
    FORWARDED_AUDIO_TAG, FORWARDED_VIDEO_TAG, FORWARDED_VISION_TAG,
    RECENT_RAW_MEDIA_LIMIT, SESSION_MEDIA_PLACEHOLDER_TEMPLATE,
)
from entity.error import ModalityForwardUnavailableError
from entity.history_type import (
    AssistantReplyMessage, AudioBlock, History, ImageBlock, TextBlock, ToolResultMessage,
    UserMessage, VideoBlock, is_visible_to_model,
)
from entity.puretype import ModalityCapability, ModalityDescriptionResult
from entity.puretype_after import MessageBlockLocation, PreparedMultimodalRequest
from interface.modality_capability_system import IModalityCapabilitySystem
from interface.runtime_system import IRuntimeSystem
from system.lifecycle import requires_lifecycle_propagation
from system.templates import read_template
from util.message_content import iter_message_blocks, replace_message_block

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext


def _raise_media_preparation_error(error: BaseExceptionGroup) -> NoReturn:
    if requires_lifecycle_propagation(error):
        raise error
    leaves: list[BaseException] = []
    pending: list[BaseException] = [error]
    while pending:
        member = pending.pop()
        if isinstance(member, BaseExceptionGroup):
            pending.extend(reversed(member.exceptions))
        else:
            leaves.append(member)
    if any(not isinstance(leaf, Exception) for leaf in leaves):
        raise error
    if len(leaves) == 1:
        raise leaves[0]
    if all(isinstance(leaf, ModalityForwardUnavailableError) for leaf in leaves):
        raise ModalityForwardUnavailableError("\n".join(str(leaf) for leaf in leaves)) from error
    details = "; ".join(f"{type(leaf).__name__}: {leaf}" for leaf in leaves)
    raise BaseExceptionGroup(f"Media preparation failed: {details}", error.exceptions) from error


async def _resolve_media_text(
    block: ImageBlock | AudioBlock | VideoBlock, context: ToolContext, *, tool_path: bool,
    capability: ModalityCapability | None, probe_required: bool, placeholder: Callable[[], str],
    commit: Callable[[str, str], bool],
) -> str | None:
    from entry.history_media import safe_media_source_path

    runtime = context.app.get_system(IRuntimeSystem)
    runtime.require_running()
    if context.loop.is_interrupted():
        raise asyncio.CancelledError
    if isinstance(block, ImageBlock):
        media_type, tag = "image", FORWARDED_VISION_TAG
        supported = capability is not None and (capability.vision if tool_path else capability.user_vision)
    elif isinstance(block, AudioBlock):
        media_type, tag = "audio", FORWARDED_AUDIO_TAG
        supported = capability is not None and (capability.audio if tool_path else capability.user_audio)
    else:
        media_type, tag = "video", FORWARDED_VIDEO_TAG
        supported = capability is not None and (capability.video if tool_path else capability.user_video)
    if block.send_multimodal and (supported or not probe_required):
        return None
    if block.forward_result_verified and block.forward_result_content and block.forward_result_content.strip():
        return _wrap_description(block.forward_result_content, tag)
    system = context.app.get_system(IModalityCapabilitySystem)
    profile = context.llm_profile
    result = (
        await system.describe_media_block(context, profile, block)
        if profile is not None else ModalityDescriptionResult(status="unavailable", reason="no_reference")
    )
    runtime.require_running()
    if context.loop.is_interrupted():
        raise asyncio.CancelledError
    if result.status == "success":
        if result.description is None or not result.description.strip() or result.reason is not None:
            raise RuntimeError("Invalid successful media description result")
        commit(block.media_id, result.description)
        return _wrap_description(result.description, tag)
    if result.status != "unavailable" or result.reason is None or result.description is not None:
        raise RuntimeError("Invalid unavailable media description result")
    if block.send_multimodal:
        raise ModalityForwardUnavailableError(
            f"Active model does not support {media_type} on this message path and forwarding is unavailable "
            f"({result.reason}). Configure a usable reference Profile or switch to a supporting model."
        )
    return (
        placeholder().replace("{{media_type}}", media_type)
        .replace("{{media_id}}", block.media_id)
        .replace("{{source_path}}", safe_media_source_path(block.source_path) or "unknown")
        .replace("{{reason}}", result.reason)
    )


def _wrap_description(text: str, tag: str) -> str:
    from system.modality_capability import wrap_forwarded_description

    return wrap_forwarded_description(text, tag)


async def prepare_main_multimodal_request(
    history: History, context: ToolContext, *, last_user_message: UserMessage | None, reply_source: str | None = None,
) -> PreparedMultimodalRequest:
    return await _prepare_media_request(
        history, context, last_user_message=last_user_message, tool_only=False, reply_source=reply_source,
    )


async def prepare_tool_media_request(
    history: History, context: ToolContext, *, last_user_message: UserMessage | None, reply_source: str | None = None,
) -> PreparedMultimodalRequest:
    return await _prepare_media_request(
        history, context, last_user_message=last_user_message, tool_only=True, reply_source=reply_source,
    )


async def _prepare_media_request(
    history: History, context: ToolContext, *, last_user_message: UserMessage | None,
    tool_only: bool, reply_source: str | None,
) -> PreparedMultimodalRequest:
    runtime = context.app.get_system(IRuntimeSystem)
    runtime.require_running()
    if context.loop.is_interrupted():
        raise asyncio.CancelledError
    session_id = context.session_id
    before = tuple(history.iter_messages())
    last_index = next((i for i, message in enumerate(before) if message is last_user_message), None)
    context.loop.ensure_media_identity()
    if context.loop.history is not history:
        raise ValueError("Media preparation History changed during capture")
    after = tuple(history.iter_messages())
    if len(before) != len(after):
        raise ValueError("Media preparation changed History message positions")
    last = after[last_index] if last_index is not None else None
    if last is not None and not isinstance(last, UserMessage):
        raise TypeError("Last user position must contain a user message")
    request = capture_model_messages(after, context.character_name, last_user_message=last)
    occurrences: list[tuple[int, MessageBlockLocation, ImageBlock | AudioBlock | VideoBlock, bool]] = []
    for i, message in enumerate(request.messages):
        tool_path = isinstance(message, ToolResultMessage)
        use_presentation = isinstance(message, AssistantReplyMessage) and message.presentation is not None and not (
            reply_source is not None and message.source == reply_source and message.character_name == context.character_name
        )
        for location, block in iter_message_blocks(message):
            if location.presentation != use_presentation or not isinstance(block, (ImageBlock, AudioBlock, VideoBlock)):
                continue
            occurrences.append((i, location, block, tool_path))

    # Count all visible media before applying manual switches or path-specific handling.
    # capture_model_messages deep-copies the blocks, so History retains the user's switches.
    for _, _, block, _ in occurrences[:-RECENT_RAW_MEDIA_LIMIT]:
        block.send_multimodal = False
    if tool_only:
        occurrences = [item for item in occurrences if item[3] or not item[2].send_multimodal]

    profile = context.llm_profile
    probe_required = profile is not None and bool(profile.model)
    capability = None
    if probe_required and any(block.send_multimodal for _, _, block, _ in occurrences):
        capability = await context.app.get_system(IModalityCapabilitySystem).ensure_modality_capability(context)

    @cache
    def placeholder() -> str:
        return read_template(SESSION_MEDIA_PLACEHOLDER_TEMPLATE)

    tasks: list[asyncio.Task[str | None]] = []
    try:
        async with asyncio.TaskGroup() as group:
            for _, _, block, tool_path in occurrences:
                tasks.append(group.create_task(_resolve_media_text(
                    block, context, tool_path=tool_path, capability=capability,
                    probe_required=probe_required, placeholder=placeholder,
                    commit=lambda media_id, text: context.loop.commit_media_description(session_id, history, media_id, text),
                )))
            await _wait_media_tasks(tasks, context, group)
    except BaseExceptionGroup as error:
        _raise_media_preparation_error(error)

    for (message_index, location, _, _), task in zip(occurrences, tasks):
        text = task.result()
        if text is None:
            continue
        message = request.messages[message_index]
        updated = replace_message_block(message, location, TextBlock(text=text))
        if not is_visible_to_model(updated, context.character_name):
            raise TypeError("Media replacement changed model message visibility")
        request.messages[message_index] = updated
        if message is request.last_user_message:
            if not isinstance(updated, UserMessage):
                raise TypeError("Media replacement changed the last user message type")
            request.last_user_message = updated
    runtime.require_running()
    if context.loop.is_interrupted():
        raise asyncio.CancelledError
    return request


async def _wait_media_tasks[MediaT](
    tasks: list[asyncio.Task[MediaT]], context: ToolContext, group: asyncio.TaskGroup,
) -> None:
    if not tasks:
        return
    interrupt = group.create_task(context.loop.cancel_event.wait(), name="media-preparation-interrupt")
    try:
        pending = set(tasks)
        while pending:
            await asyncio.wait([*pending, interrupt], return_when=asyncio.FIRST_COMPLETED)
            if interrupt.done() or context.loop.is_interrupted():
                raise asyncio.CancelledError
            completed = {task for task in pending if task.done()}
            if any(task.cancelled() for task in completed):
                raise asyncio.CancelledError
            pending.difference_update(completed)
    finally:
        if not interrupt.done():
            interrupt.cancel()
