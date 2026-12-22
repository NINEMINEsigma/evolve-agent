"""Review a completed tool-using reply and maintain one Dream Memory entry."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import stat
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from typing import TYPE_CHECKING, Iterator

from pydantic import BaseModel, ConfigDict, Field, field_validator

from entity.constant import (
    ALL_AGENTS_CHARACTER_REF_NAME, ApplicationState,
    DREAM_MEMORY_DIRECTORY, DREAM_MEMORY_MESSAGE_LIMIT, DREAM_MEMORY_MOD_PATH,
    DREAM_MEMORY_NOTE_LIMIT, DREAM_MEMORY_REGIONS, DREAM_MEMORY_REPLACE_LIMIT, DREAM_MEMORY_REVIEW_TIMEOUT,
    DREAM_MEMORY_SUMMARY_FILE, DREAM_MEMORY_SUMMARY_MAX_BYTES, DREAM_MEMORY_TRANSCRIPT_LIMIT,
)
from entity.history_type import AssistantReplyMessage, History, SystemPromptMessage, UserMessage
from entity.puretype import AgentspaceFileSnapshot, MainSessionActivityPhase
from interface.agentspace_service import IAgentspaceService
from interface.runtime_system import IRuntimeSystem
from system.lifecycle import requires_lifecycle_propagation
from system.llm_clients import LLMClientScope
from system.templates import read_template
from util.message_content import message_to_plain_text, text_content_blocks

if TYPE_CHECKING:
    from entry.base_agent_loop import BaseAgentLoop, IMainSessionLoop

logger = logging.getLogger(__name__)


class _Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    region: str
    note: str = Field(min_length=1, max_length=DREAM_MEMORY_NOTE_LIMIT)
    replace_lines: list[int] = Field(max_length=DREAM_MEMORY_REPLACE_LIMIT)

    @field_validator("replace_lines")
    @classmethod
    def distinct_line_numbers(cls, numbers: list[int]) -> list[int]:
        if any(number < 1 for number in numbers) or len(set(numbers)) != len(numbers):
            raise ValueError("Dream Memory replacement line numbers must be positive and distinct")
        return sorted(numbers)

    @field_validator("region")
    @classmethod
    def known_region(cls, value: str) -> str:
        if value not in DREAM_MEMORY_REGIONS:
            raise ValueError("Unknown Dream Memory region")
        return value

    @field_validator("note")
    @classmethod
    def single_line(cls, value: str) -> str:
        note = value.strip()
        if not note or not note.isprintable() or not any(character.isalnum() for character in note):
            raise ValueError("Dream Memory note must be one non-empty, printable line")
        return note


class DreamMemoryRound:
    """Hold only the evidence-selection boundary and touch flag for one reply."""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self.first_user: UserMessage | None = None
        self.saw_tool_call = False
        self.touched_memory = False
        self.incomplete = False

    def transcript(self, loop: IMainSessionLoop) -> str | None:
        if self.incomplete or not self.saw_tool_call or self.touched_memory or self.first_user is None:
            return None
        history = loop.loop.history
        character = loop.primary_agent_name
        participants = {name for name, _ in loop.iter_context_profiles()}
        lines: deque[str] = deque()
        used = 0
        found = False
        anchor = self.first_user
        first_line = ""
        for message in history.iter_messages():
            if not found:
                if message is not anchor:
                    continue
                found = True
            if not isinstance(message, (UserMessage, AssistantReplyMessage)):
                continue
            audience = message.visible_characters
            shared = (
                not audience or ALL_AGENTS_CHARACTER_REF_NAME in audience
                or not participants - {message.character_name, *audience}
            )
            if not shared or not message.is_visible_to(character):
                if message is anchor:
                    return None
                continue
            text = message_to_plain_text(message)[:DREAM_MEMORY_MESSAGE_LIMIT]
            if isinstance(message, AssistantReplyMessage):
                # 仅交付调用名称，不交付工具参数、结果正文、推理或媒体载荷。
                names = ", ".join(call.name for call in message.get_tool_calls())[:DREAM_MEMORY_MESSAGE_LIMIT]
                if names:
                    text += f"\nTools requested: {names}"
            if not text:
                continue
            line = f"{message.role.value}: {text}\n"
            if message is anchor:
                first_line = line
                used += len(line)
                continue
            lines.append(line)
            used += len(line)
            while used > DREAM_MEMORY_TRANSCRIPT_LIMIT and lines:
                used -= len(lines.popleft())
        return first_line + "".join(lines) if found and (first_line or lines) else None


_CURRENT_ROUND: ContextVar[DreamMemoryRound | None] = ContextVar("dream_memory_round", default=None)


@contextmanager
def observe_dream_memory_round(session_id: str, *, enabled: bool) -> Iterator[DreamMemoryRound | None]:
    """Bind the observer only for a round admitted by the input source."""
    review = DreamMemoryRound(session_id) if enabled else None
    token = _CURRENT_ROUND.set(review)
    try:
        yield review
    finally:
        _CURRENT_ROUND.reset(token)


def observe_tool_call(loop: BaseAgentLoop, session_id: str) -> None:
    review = _CURRENT_ROUND.get()
    if review is None or review.session_id != session_id or review.saw_tool_call:
        return
    review.saw_tool_call = True
    review.first_user = loop.history.find_last_user_message()


def observe_agentspace_access(session_id: str, paths: list[tuple[str, bool]]) -> None:
    review = _CURRENT_ROUND.get()
    if review is None or review.session_id != session_id or review.touched_memory:
        return
    for path, recursive in paths:
        namespace, separator, relpath = path.strip().casefold().partition(":")
        if not separator or namespace.strip() != "ws":
            continue
        relative = relpath.lstrip("/")
        if relative == DREAM_MEMORY_DIRECTORY or relative.startswith(f"{DREAM_MEMORY_DIRECTORY}/") or (recursive and not relative):
            review.touched_memory = True
            return


def _check_memory_path(
    service: IAgentspaceService,
    relative: str,
    *,
    directory: bool = False,
) -> bool:
    """Reject redirected memory paths and require an ordinary file or directory."""
    sandbox = service.sandbox
    logical = f"ws:{relative}"
    if sandbox.resolve_read(logical).real != sandbox.agentspace / relative:
        raise ValueError("Dream Memory paths must not be redirected")
    try:
        info = sandbox.stat(logical)
    except FileNotFoundError:
        return False
    expected_type = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected_type(info.st_mode):
        raise ValueError("Dream Memory target has an unexpected file type")
    if not directory and info.st_size > DREAM_MEMORY_SUMMARY_MAX_BYTES:
        raise ValueError("Dream Memory summary exceeds the automatic review size limit")
    return True


def _summary_path(region: str) -> str:
    return f"{DREAM_MEMORY_DIRECTORY}/{region}/{DREAM_MEMORY_SUMMARY_FILE}"


def _read_summaries(service: IAgentspaceService) -> dict[str, AgentspaceFileSnapshot | None]:
    return {
        region: service.read_file(path) if _check_memory_path(service, path) else None
        for region in DREAM_MEMORY_REGIONS
        for path in (_summary_path(region),)
    }


_PROVENANCE_SUFFIX = re.compile(r" \((?:Recorded at: [0-9T:+Z-]+; )?Source session ID: [^()\r\n]+\)$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def _split_note(line: str) -> tuple[str, list[str]]:
    """Separate the note from current and legacy sources without inventing older dates."""
    note = line.removeprefix("- ").rstrip()
    sources: list[str] = []
    while match := _PROVENANCE_SUFFIX.search(note):
        sources.append(match.group())
        note = note[:match.start()].rstrip()
    sources.reverse()
    return note, sources


def _summary_editability(lines: list[str]) -> tuple[list[int], bool]:
    """Offer standalone bullets and report whether appending stays outside fenced text."""
    editable: list[int] = []
    fence = ""
    in_comment = False
    for index, line in enumerate(lines):
        if marker := _FENCE.match(line):
            opening = marker[1]
            if not fence and not in_comment:
                fence = opening
            elif fence and opening.startswith(fence) and not line[marker.end():].strip():
                fence = ""
            continue
        if fence:
            continue
        if in_comment or "<!--" in line:
            in_comment = line.rfind("<!--") > line.rfind("-->") if "<!--" in line else "-->" not in line
            continue
        if not line.startswith("- "):
            continue
        note, _ = _split_note(line)
        if not note or not note.isprintable() or any(mark in note for mark in ("[", "<", "ws:")):
            continue
        next_index = index + 1
        while next_index < len(lines) and not lines[next_index].strip():
            next_index += 1
        if next_index < len(lines):
            following = lines[next_index]
            if following.startswith((" ", "\t")) or (next_index == index + 1 and not following.startswith(("- ", "#"))):
                continue
        editable.append(index + 1)
    return editable, not fence and not in_comment


def _save_note(
    service: IAgentspaceService,
    decision: _Decision,
    snapshot: AgentspaceFileSnapshot | None,
    session_id: str,
) -> str | None:
    note = decision.note
    old_content = snapshot.content if snapshot is not None else ""
    lines = old_content.split("\n")
    targets = set(decision.replace_lines)
    editable, can_append = _summary_editability(lines)
    if not targets.issubset(editable) or (not targets and not can_append):
        raise ValueError("Dream Memory decision would edit outside an allowed summary location")

    same_note = {
        number for number, line in enumerate(lines, start=1)
        if line.startswith("- ") and _split_note(line)[0].casefold() == note.casefold()
    }
    if same_note - targets or (len(targets) == 1 and same_note == targets):
        return None

    sources = [source for number in decision.replace_lines for source in _split_note(lines[number - 1])[1]]
    if decision.region in {"topics", "events"}:
        recorded_at = datetime.now().astimezone().isoformat(timespec="seconds")
        sources.append(f" (Recorded at: {recorded_at}; Source session ID: {session_id})")
    line = f"- {note}{''.join(dict.fromkeys(sources))}"
    if targets:
        first_target = decision.replace_lines[0]
        content = "\n".join(
            line if number == first_target else previous
            for number, previous in enumerate(lines, start=1)
            if number == first_target or number not in targets
        )
    else:
        separator = "" if not old_content or old_content.endswith("\n") else "\n"
        content = f"{old_content}{separator}{line}\n"
    if len(content.encode("utf-8")) > DREAM_MEMORY_SUMMARY_MAX_BYTES:
        raise ValueError("Dream Memory summary cannot grow beyond the automatic review size limit")
    path = _summary_path(decision.region)
    _check_memory_path(service, path)
    for directory in (DREAM_MEMORY_DIRECTORY, f"{DREAM_MEMORY_DIRECTORY}/{decision.region}"):
        if not _check_memory_path(service, directory, directory=True):
            service.create_directory(directory)
    service.write_file(path, content, snapshot.version if snapshot is not None else None)
    action = "Consolidated" if len(targets) > 1 else "Updated" if targets else "Added"
    return f"{action} in {decision.region}: {note}"


def _read_review_prompt() -> str:
    template = read_template("dream_memory_review.txt")
    replacements = {
        "{{DREAM_MEMORY_REPLACE_LIMIT}}": DREAM_MEMORY_REPLACE_LIMIT,
        "{{DREAM_MEMORY_NOTE_LIMIT}}": DREAM_MEMORY_NOTE_LIMIT,
    }
    if not template or any(template.count(marker) != 1 for marker in replacements):
        raise ValueError("Invalid or missing dream_memory_review.txt template")
    for marker, limit in replacements.items():
        template = template.replace(marker, str(limit))
    return template


async def review_dream_memory(
    loop: IMainSessionLoop,
    review: DreamMemoryRound,
    activity_id: str,
) -> None:
    base = loop.loop
    sid = review.session_id
    runtime = base.app.get_system(IRuntimeSystem)

    def still_current() -> bool:
        return (base.session_id == sid and runtime.state is ApplicationState.RUNNING
                and not base.is_interrupted() and not base.is_disgusted() and loop.is_current_session_loop())

    if runtime.context.mode != "fast" or not still_current():
        return
    activity = base.get_main_session_activity()
    if activity is None or activity.activity_id != activity_id:
        return
    transcript = review.transcript(loop)
    if transcript is None:
        return
    service = base.app.get_system(IAgentspaceService)
    try:
        service.sandbox.stat(DREAM_MEMORY_MOD_PATH)
    except FileNotFoundError:
        return
    profile = base.capture_active_llm_profile()
    if profile is None:
        return

    guard = base.get_session_export_guard()
    base.set_main_session_activity_phase(activity_id, MainSessionActivityPhase.reviewing_memory)
    recap = "Dream Memory recap: Nothing new to remember."
    try:
        try:
            summaries = _read_summaries(service)
            summary_lines = {
                region: snapshot.content.split("\n") if snapshot else []
                for region, snapshot in summaries.items()
            }
            evidence = json.dumps({
                "completed_turn": transcript,
                "existing_memory": {
                    region: {"lines": lines, "editable_line_numbers": editable, "can_append": can_append}
                    for region, lines in summary_lines.items()
                    for editable, can_append in (_summary_editability(lines),)
                },
            }, ensure_ascii=False)
            prompt = _read_review_prompt()
            async with asyncio.timeout(DREAM_MEMORY_REVIEW_TIMEOUT):
                scope = LLMClientScope(runtime, owner=f"dream-memory:{sid}")
                try:
                    response = await scope.get_client(profile).chat(History(messages=[
                        SystemPromptMessage(content=text_content_blocks(prompt)),
                        UserMessage(content=text_content_blocks(evidence)),
                    ]), character=loop.primary_agent_name)
                except BaseException as error:
                    try:
                        scope.close()
                    except BaseException as cleanup_error:
                        raise BaseExceptionGroup("Dream Memory review and cleanup failed", [error, cleanup_error]) from None
                    raise
                else:
                    scope.close()
            if not still_current() or base.get_session_export_guard() != guard or review.touched_memory:
                return
            if response.tool_calls or response.finish_reason in {"error", "cancelled", "length", "max_tokens", "incomplete"}:
                raise ValueError("Dream Memory review did not finish with a text decision")
            content = response.content.strip()
            if content != "null":
                decision = _Decision.model_validate_json(content)
                saved_note = _save_note(service, decision, summaries[decision.region], sid)
                if saved_note is not None:
                    recap = f"Dream Memory recap: {saved_note}"
        except Exception as error:
            if requires_lifecycle_propagation(error):
                raise
            # 模型内容、用户材料及异常正文不进入日志或失败回顾。
            logger.warning("Dream Memory review failed | session=%s error_type=%s", sid, type(error).__name__)
            recap = "Dream Memory recap: The review could not confirm a saved update."

        if not still_current() or base.get_session_export_guard() != guard:
            return
        index = base.append_system_status(recap, session_id=sid)
        await base.get_sink().emit_system_message(sid, recap, history_index=index, is_system_status=True)
    finally:
        base.set_main_session_activity_phase(activity_id, activity.phase, character_name=activity.character_name)
