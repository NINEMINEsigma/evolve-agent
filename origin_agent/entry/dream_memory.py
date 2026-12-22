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
from threading import Lock
from typing import TYPE_CHECKING, Iterator

from pydantic import BaseModel, ConfigDict, Field, field_validator

from entity.constant import (
    ApplicationState,
    DREAM_MEMORY_DIRECTORY, DREAM_MEMORY_MESSAGE_LIMIT, DREAM_MEMORY_MOD_PATH,
    DREAM_MEMORY_NOTE_LIMIT, DREAM_MEMORY_REGIONS, DREAM_MEMORY_REPLACE_LIMIT, DREAM_MEMORY_REVIEW_TIMEOUT,
    DREAM_MEMORY_SUMMARY_FILE, DREAM_MEMORY_SUMMARY_MAX_BYTES, DREAM_MEMORY_TRANSCRIPT_LIMIT,
)
from entity.history_type import AssistantReplyMessage, History, SystemPromptMessage, UserMessage
from entity.puretype import AgentspaceFileSnapshot, MainSessionActivityPhase, SystemMessageOutput
from entity.puretype_after import LLMResponse
from interface.agentspace_service import IAgentspaceService
from interface.history_persistence import IHistoryPersistenceSystem
from interface.runtime_system import IRuntimeSystem
from system.lifecycle import requires_lifecycle_propagation
from system.llm_clients import LLMClientScope
from system.templates import read_template
from util.message_content import message_to_plain_text, text_content_blocks

if TYPE_CHECKING:
    from entry.agent_loop import AgentLoop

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
    """Hold one reply's evidence boundary and synchronized review eligibility."""

    def __init__(
        self, session_id: str, initial_users: tuple[UserMessage, ...], *,
        primary_character: str, participant_names: frozenset[str],
    ) -> None:
        self.session_id = session_id
        self.initial_users = initial_users
        self.primary_character = primary_character
        self.participant_names = participant_names
        self.saw_tool_call = False
        self.touched_memory = False
        self.incomplete = False
        self.active = True
        self._sealed = False
        self._lock = Lock()

    def _can_review_locked(self) -> bool:
        return (
            self.active and not self._sealed and self.saw_tool_call
            and not self.touched_memory and not self.incomplete and bool(self.initial_users)
        )

    def can_review(self) -> bool:
        with self._lock:
            return self._can_review_locked()

    def try_seal(self) -> bool:
        """Set the observation cutoff before the first possible write or recap."""
        with self._lock:
            if not self._can_review_locked():
                return False
            self._sealed = True
            return True

    def close(self) -> None:
        with self._lock:
            self.active = False

    def _mark_tool_call(self) -> None:
        with self._lock:
            if self.active and not self._sealed:
                self.saw_tool_call = True

    def _mark_memory_touched(self) -> None:
        with self._lock:
            if self.active and not self._sealed:
                self.touched_memory = True

    def _replace_user(self, original: UserMessage, replacement: UserMessage) -> None:
        with self._lock:
            if self.active and not self._sealed:
                self.initial_users = tuple(
                    replacement if message is original else message for message in self.initial_users
                )

    def _mark_incomplete(self) -> None:
        with self._lock:
            if self.active and not self._sealed:
                self.incomplete = True

    def transcript(self, loop: AgentLoop) -> str | None:
        with self._lock:
            if not self._can_review_locked():
                return None
            initial_users = self.initial_users
        character = self.primary_character
        participants = self.participant_names
        if (not loop.is_main_session or loop.primary_agent_name != character
                or frozenset(loop.get_agents()) != participants):
            return None

        messages = tuple(loop.history.iter_messages())
        positions = {id(message): index for index, message in enumerate(messages)}
        initial_positions = [positions.get(id(message), -1) for message in initial_users]
        if (initial_positions[0] < 0
                or any(left >= right for left, right in zip(initial_positions, initial_positions[1:]))):
            return None
        if any(
            message.visible_characters == [] or not all(message.is_visible_to(name) for name in participants)
            for message in initial_users
        ):
            return None

        lines: deque[str] = deque()
        used = 0
        anchor = initial_users[0]
        initial_ids = {id(message) for message in initial_users}
        first_line = ""
        for message in messages[initial_positions[0]:]:
            if isinstance(message, UserMessage):
                if id(message) not in initial_ids:
                    continue
            elif not isinstance(message, AssistantReplyMessage):
                continue
            if message.visible_characters == [] or not all(message.is_visible_to(name) for name in participants):
                continue
            text = message_to_plain_text(message)[:DREAM_MEMORY_MESSAGE_LIMIT]
            if isinstance(message, AssistantReplyMessage) and message.character_name == character:
                # 其他角色的工具调用属于其私有上下文，即使回复正文共享。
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
        return first_line + "".join(lines) if first_line or lines else None


_CURRENT_ROUND: ContextVar[DreamMemoryRound | None] = ContextVar("dream_memory_round", default=None)


@contextmanager
def observe_dream_memory_round(
    session_id: str, *, enabled: bool, initial_users: tuple[UserMessage, ...] = (),
    primary_character: str, participant_names: frozenset[str],
) -> Iterator[DreamMemoryRound | None]:
    """Bind the observer only for a round admitted by the input source."""
    review = (
        DreamMemoryRound(
            session_id, initial_users,
            primary_character=primary_character, participant_names=participant_names,
        )
        if enabled and initial_users and primary_character in participant_names else None
    )
    token = _CURRENT_ROUND.set(review)
    try:
        yield review
    finally:
        if review is not None:
            review.close()
        _CURRENT_ROUND.reset(token)


def observe_tool_call(loop: AgentLoop, session_id: str) -> None:
    review = _CURRENT_ROUND.get()
    if review is not None and review.session_id == session_id and loop.is_main_session:
        review._mark_tool_call()


def observe_agentspace_access(session_id: str, paths: list[tuple[str, bool]]) -> None:
    review = _CURRENT_ROUND.get()
    if review is None or review.session_id != session_id:
        return
    for path, recursive in paths:
        namespace, separator, relpath = path.strip().casefold().partition(":")
        if not separator or namespace.strip() != "ws":
            continue
        relative = relpath.lstrip("/")
        if relative == DREAM_MEMORY_DIRECTORY or relative.startswith(f"{DREAM_MEMORY_DIRECTORY}/") or (recursive and not relative):
            review._mark_memory_touched()
            return


def observe_user_replacement(session_id: str, original: UserMessage, replacement: UserMessage) -> None:
    review = _CURRENT_ROUND.get()
    if review is not None and review.session_id == session_id:
        review._replace_user(original, replacement)


def observe_incomplete_round(session_id: str) -> None:
    review = _CURRENT_ROUND.get()
    if review is not None and review.session_id == session_id:
        review._mark_incomplete()


def is_dream_memory_response_complete(response: LLMResponse, *, allow_tools: bool) -> bool:
    """Accept only known normal reply endings for automatic review."""
    if response.tool_calls:
        return allow_tools and response.finish_reason in {"tool_calls", "function_call", "stop"}
    return response.finish_reason in {"stop", "stop_sequence"} and bool(response.content.strip())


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
    loop: AgentLoop,
    review: DreamMemoryRound,
    activity_id: str,
) -> None:
    sid = review.session_id
    runtime = loop.app.get_system(IRuntimeSystem)

    def still_current() -> bool:
        activity = loop.get_main_session_activity()
        return (
            loop.is_main_session and loop.session_id == sid and runtime.state is ApplicationState.RUNNING
            and not loop.is_interrupted() and not loop.is_disgusted() and loop.is_current_session_loop()
            and activity is not None and activity.activity_id == activity_id
            and loop.primary_agent_name == review.primary_character
            and frozenset(loop.get_agents()) == review.participant_names
        )

    if runtime.context.mode != "fast" or not still_current() or not review.can_review():
        return
    if review.transcript(loop) is None:
        return
    service = loop.app.get_system(IAgentspaceService)
    try:
        service.sandbox.stat(DREAM_MEMORY_MOD_PATH)
    except FileNotFoundError:
        return

    await loop.app.get_system(IHistoryPersistenceSystem).wait_if_paused()
    if not still_current() or not review.can_review():
        return
    transcript = review.transcript(loop)
    if transcript is None:
        return
    profile = loop.capture_active_llm_profile()
    if profile is None:
        return
    activity = loop.get_main_session_activity()
    if activity is None or activity.activity_id != activity_id:
        return

    guard = loop.get_session_export_guard()
    loop.set_main_session_activity_phase(activity_id, MainSessionActivityPhase.reviewing_memory)
    recap = "Dream Memory recap: Nothing new to remember."
    pending_write: tuple[_Decision, AgentspaceFileSnapshot | None] | None = None
    cleanup_failed = False
    sealed = False

    def failure_recap(error: Exception) -> str:
        # 模型内容、用户材料及异常正文不进入日志或失败回顾。
        logger.warning("Dream Memory review failed | session=%s error_type=%s", sid, type(error).__name__)
        return "Dream Memory recap: The review could not confirm a saved update."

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
            if not still_current() or loop.get_session_export_guard() != guard or not review.can_review():
                return
            async with asyncio.timeout(DREAM_MEMORY_REVIEW_TIMEOUT):
                scope = LLMClientScope(runtime, owner=f"dream-memory:{sid}")
                try:
                    response = await scope.get_client(profile).chat(History(messages=[
                        SystemPromptMessage(content=text_content_blocks(prompt)),
                        UserMessage(content=text_content_blocks(evidence)),
                    ]), character=review.primary_character)
                except BaseException as error:
                    try:
                        scope.close()
                    except BaseException as cleanup_error:
                        cleanup_failed = True
                        raise BaseExceptionGroup("Dream Memory review and cleanup failed", [error, cleanup_error]) from None
                    raise
                else:
                    try:
                        scope.close()
                    except BaseException:
                        cleanup_failed = True
                        raise
            if not is_dream_memory_response_complete(response, allow_tools=False):
                raise ValueError("Dream Memory review did not finish with a text decision")
            content = response.content.strip()
            if content != "null":
                decision = _Decision.model_validate_json(content)
                pending_write = (decision, summaries[decision.region])
        except Exception as error:
            if cleanup_failed or requires_lifecycle_propagation(error):
                raise
            recap = failure_recap(error)

        if not still_current() or loop.get_session_export_guard() != guard:
            return
        sealed = review.try_seal()
        if not sealed:
            return
        if pending_write is not None:
            decision, snapshot = pending_write
            try:
                saved_note = _save_note(service, decision, snapshot, sid)
                if saved_note is not None:
                    recap = f"Dream Memory recap: {saved_note}"
            except Exception as error:
                if requires_lifecycle_propagation(error):
                    raise
                recap = failure_recap(error)

        if not sealed or not still_current() or loop.get_session_export_guard() != guard:
            return
        index = loop.append_system_status(recap, session_id=sid)
        await loop.publish_output(SystemMessageOutput(
            session_id=sid, content=recap, history_index=index, is_system_status=True,
        ))
    finally:
        loop.set_main_session_activity_phase(
            activity_id, activity.phase, stream_id=activity.stream_id, character_name=activity.character_name,
        )
