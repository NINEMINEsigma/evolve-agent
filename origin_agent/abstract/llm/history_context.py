"""Request-local context provider contract."""

from typing import Protocol
from collections.abc import Callable, Sequence
from typing import Any

from entity.history_type import (
    AssistantReplyMessage, AudioBlock, History, HistoryMessage, ImageBlock, ModelMessage, ToolResultMessage, UserMessage, VideoBlock,
    index_tool_pairs, is_visible_to_model,
)
from entity.puretype_after import PreparedMultimodalRequest
from util.message_content import copy_message_content


MediaWireObserver = Callable[[ImageBlock | AudioBlock | VideoBlock, dict[str, Any]], None]
RequestBodyEncoder = Callable[[PreparedMultimodalRequest, MediaWireObserver | None], dict[str, Any]]


class HistoryContext(Protocol):
    async def build_request_body(self, encode: RequestBodyEncoder) -> dict[str, Any]: ...

    def require_request_ready(self) -> None: ...

    def request_template_reader(self) -> Callable[[str], str]: ...

    def find_initial_stream_body(
        self, owner: object, *, tools: list[dict[str, Any]] | None,
        response_format: dict[str, str] | None, require_tool_call: bool,
    ) -> dict[str, Any] | None: ...

    def remember_initial_stream_body(
        self, owner: object, body: dict[str, Any], *, tools: list[dict[str, Any]] | None,
        response_format: dict[str, str] | None, require_tool_call: bool,
    ) -> None: ...

    async def prepare(
        self, history: History, character: str, *, reply_source: str | None = None,
    ) -> PreparedMultimodalRequest: ...


def capture_model_messages(
    messages: Sequence[HistoryMessage], character: str, *, last_user_message: UserMessage | None = None,
) -> PreparedMultimodalRequest:
    visible_by_index = {i: message for i, message in enumerate(messages) if is_visible_to_model(message, character)}
    calls_by_index: dict[int, set[str]] = {}
    results: set[int] = set()
    for call_id, (reply_index, result_index) in index_tool_pairs(messages).items():
        if result_index is not None and reply_index in visible_by_index and result_index in visible_by_index:
            calls_by_index.setdefault(reply_index, set()).add(call_id)
            results.add(result_index)

    copied: list[ModelMessage] = []
    last_user = None
    for i, message in visible_by_index.items():
        if isinstance(message, ToolResultMessage) and i not in results:
            continue
        snapshot = copy_message_content(message)
        if isinstance(snapshot, AssistantReplyMessage):
            snapshot.retain_tool_calls(calls_by_index.get(i, set()))
        if message is last_user_message and isinstance(snapshot, UserMessage):
            last_user = snapshot
        copied.append(snapshot)
    return PreparedMultimodalRequest(messages=copied, last_user_message=last_user)
