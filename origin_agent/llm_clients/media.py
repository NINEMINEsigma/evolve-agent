"""Prepare and budget an isolated multimodal view for one logical request."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from functools import cache
from typing import TYPE_CHECKING, Any, NoReturn

from abstract.llm.history_context import RequestBodyEncoder, capture_model_messages
from abstract.llm.payload_budget import measure_request_body, select_recent_auto_media
from entity.constant import (
    FORWARDED_AUDIO_TAG, FORWARDED_VIDEO_TAG, FORWARDED_VISION_TAG,
    REQUEST_AUTO_MEDIA_BUDGET_BYTES, REQUEST_MEDIA_BUDGET_TRIGGER_BYTES, SESSION_MEDIA_PLACEHOLDER_TEMPLATE,
)
from entity.error import ModalityForwardUnavailableError, UnsupportedModalityError
from entity.history_type import (
    AssistantReplyMessage, AudioBlock, History, ImageBlock, ReplyBodyPart, TextBlock, ToolResultMessage,
    SystemPromptMessage, UserMessage, VideoBlock, is_visible_to_model,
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


MediaBlock = ImageBlock | AudioBlock | VideoBlock
MediaOccurrence = tuple[int, MessageBlockLocation, MediaBlock, bool]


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


def require_media_request_ready(context: ToolContext) -> None:
    context.app.get_system(IRuntimeSystem).require_running()
    if context.loop.is_interrupted():
        raise asyncio.CancelledError


def _kind_and_support(
    block: MediaBlock, capability: ModalityCapability | None, *, tool_path: bool,
) -> tuple[str, str, bool]:
    if isinstance(block, ImageBlock):
        return "image", FORWARDED_VISION_TAG, bool(capability and (capability.vision if tool_path else capability.user_vision))
    if isinstance(block, AudioBlock):
        return "audio", FORWARDED_AUDIO_TAG, bool(capability and (capability.audio if tool_path else capability.user_audio))
    return "video", FORWARDED_VIDEO_TAG, bool(capability and (capability.video if tool_path else capability.user_video))


def _replace_occurrences(
    view: PreparedMultimodalRequest, occurrences: Sequence[MediaOccurrence], descriptions: dict[str, str], character: str,
) -> PreparedMultimodalRequest:
    messages = list(view.messages)
    last_user = view.last_user_message
    for index, location, block, _ in occurrences:
        original = messages[index]
        updated = replace_message_block(original, location, TextBlock(text=descriptions[block.media_id]))
        if not is_visible_to_model(updated, character):
            raise TypeError("Media replacement changed model message visibility")
        messages[index] = updated
        if original is last_user:
            if not isinstance(updated, UserMessage):
                raise TypeError("Media replacement changed the last user message type")
            last_user = updated
    return PreparedMultimodalRequest(messages=messages, last_user_message=last_user)


class MediaRequestPlan:
    def __init__(self, view: PreparedMultimodalRequest, history: History, context: ToolContext) -> None:
        self.view = view
        self._history = history
        self._context = context
        self._session_id = context.session_id
        self._auto: tuple[MediaOccurrence, ...] = ()
        self._descriptions: dict[str, str] = {}
        self._placeholder = cache(lambda: read_template(SESSION_MEDIA_PLACEHOLDER_TEMPLATE))

    async def prepare(self, occurrences: Sequence[MediaOccurrence]) -> None:
        require_media_request_ready(self._context)
        profile = self._context.llm_profile
        probe_required = profile is not None and bool(profile.model)
        capability = None
        if probe_required and any(block.media_policy != "fixed_forward" for _, _, block, _ in occurrences):
            capability = await self._context.app.get_system(IModalityCapabilitySystem).ensure_modality_capability(self._context)
        require_media_request_ready(self._context)
        auto: list[MediaOccurrence] = []
        mandatory: list[MediaOccurrence] = []
        for occurrence in occurrences:
            _, _, block, tool_path = occurrence
            media_type, _, supported = _kind_and_support(block, capability, tool_path=tool_path)
            if block.media_policy == "fixed_forward":
                mandatory.append(occurrence)
            elif supported or not probe_required:
                if block.media_policy == "auto":
                    auto.append(occurrence)
            elif block.media_policy == "no_forward":
                raise UnsupportedModalityError(f"Active model does not support {media_type} on this message path; forwarding is disabled.")
            else:
                mandatory.append(occurrence)
        if mandatory:
            await self._prepare_descriptions(mandatory, budget=False)
            self.view = _replace_occurrences(self.view, mandatory, self._descriptions, self._context.character_name)
        self._auto = tuple(auto)

    def prepend_prompts(self, prompts: list[SystemPromptMessage]) -> None:
        if not prompts:
            return
        self.view.messages[:0] = prompts
        count = len(prompts)
        self._auto = tuple((index + count, location, block, tool_path) for index, location, block, tool_path in self._auto)

    async def with_budget(self, encode: RequestBodyEncoder) -> dict[str, Any]:
        require_media_request_ready(self._context)
        auto_ids = {block.media_id for _, _, block, _ in self._auto}
        # Retain marked nodes as long as their identities are used by the measurement.
        marked: dict[int, tuple[dict[str, Any], str]] = {}

        def observe(block: MediaBlock, node: dict[str, Any]) -> None:
            if block.media_id not in auto_ids:
                return
            identity = id(node)
            if identity in marked:
                raise ValueError("Media JSON node was marked more than once")
            marked[identity] = node, block.media_id

        body = encode(self.view, observe)
        measurement = measure_request_body(body, {identity: media_id for identity, (_, media_id) in marked.items()})
        if measurement.total_bytes > REQUEST_MEDIA_BUDGET_TRIGGER_BYTES:
            kept = select_recent_auto_media(measurement.media_costs, budget_bytes=REQUEST_AUTO_MEDIA_BUDGET_BYTES)
            removed = {media_id for media_id, _ in measurement.media_costs} - kept
            if removed:
                del body
                marked.clear()
                trimmed = [occurrence for occurrence in self._auto if occurrence[2].media_id in removed]
                await self._prepare_descriptions(trimmed, budget=True)
                view = _replace_occurrences(self.view, trimmed, self._descriptions, self._context.character_name)
                body = encode(view, None)
                measure_request_body(body, {})
        require_media_request_ready(self._context)
        return body

    async def _prepare_descriptions(self, occurrences: Sequence[MediaOccurrence], *, budget: bool) -> None:
        context = self._context
        require_media_request_ready(context)
        pending = [block for _, _, block, _ in occurrences if block.media_id not in self._descriptions]
        tasks: list[asyncio.Task[str]] = []
        try:
            async with asyncio.TaskGroup() as group:
                for block in pending:
                    tasks.append(group.create_task(self._describe(block, allow_placeholder=budget or block.media_policy == "fixed_forward")))
                await _wait_media_tasks(tasks, context, group)
        except BaseExceptionGroup as error:
            _raise_media_preparation_error(error)
        self._descriptions.update((block.media_id, task.result()) for block, task in zip(pending, tasks))
        require_media_request_ready(context)

    async def _describe(self, block: MediaBlock, *, allow_placeholder: bool) -> str:
        from entry.history_media import safe_media_source_path
        from system.modality_capability import wrap_forwarded_description

        context = self._context
        require_media_request_ready(context)
        media_type, tag, _ = _kind_and_support(block, None, tool_path=False)
        if block.forward_result_verified and block.forward_result_content and block.forward_result_content.strip():
            return wrap_forwarded_description(block.forward_result_content, tag)
        profile = context.llm_profile
        result = (
            await context.app.get_system(IModalityCapabilitySystem).describe_media_block(context, profile, block)
            if profile is not None else ModalityDescriptionResult(status="unavailable", reason="no_reference")
        )
        require_media_request_ready(context)
        if result.status == "success":
            if result.description is None or not result.description.strip() or result.reason is not None:
                raise RuntimeError("Invalid successful media description result")
            context.loop.commit_media_description(self._session_id, self._history, block.media_id, result.description)
            return wrap_forwarded_description(result.description, tag)
        if result.status != "unavailable" or result.reason is None or result.description is not None:
            raise RuntimeError("Invalid unavailable media description result")
        if not allow_placeholder:
            raise ModalityForwardUnavailableError(
                f"Active model does not support {media_type} on this message path and forwarding is unavailable "
                f"({result.reason}). Configure a usable reference Profile or switch to a supporting model."
            )
        return (
            self._placeholder().replace("{{media_type}}", media_type)
            .replace("{{media_id}}", block.media_id)
            .replace("{{source_path}}", safe_media_source_path(block.source_path) or "unknown")
            .replace("{{reason}}", result.reason)
        )


async def prepare_media_request(
    history: History, context: ToolContext, *, last_user_message: UserMessage | None, reply_source: str | None,
) -> MediaRequestPlan:
    require_media_request_ready(context)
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
    view = capture_model_messages(after, context.character_name, last_user_message=last)
    occurrences: list[MediaOccurrence] = []
    for i, message in enumerate(view.messages):
        if isinstance(message, AssistantReplyMessage) and reply_source is not None and (
            message.source == reply_source and message.character_name == context.character_name
        ):
            if any(isinstance(block, MediaBlock) for part in message.parts if isinstance(part, ReplyBodyPart) for block in part.blocks):
                raise UnsupportedModalityError("Native assistant replay requires text body blocks")
            continue
        tool_path = isinstance(message, ToolResultMessage)
        use_presentation = isinstance(message, AssistantReplyMessage) and message.presentation is not None
        for location, block in iter_message_blocks(message):
            if location.presentation == use_presentation and isinstance(block, MediaBlock):
                occurrences.append((i, location, block, tool_path))
    plan = MediaRequestPlan(view, history, context)
    await plan.prepare(occurrences)
    return plan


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
