"""OpenAI Responses client with stateless, ordered History replay."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Callable
from copy import deepcopy
from typing import Any

import openai
from openai.types.responses import Response
from openai.types.responses.response_output_item import ResponseOutputItem

from abstract.llm.client import BaseLLMClient
from llm_clients.responses_format import responses_input
from llm_clients.responses_codec import decode_items
from abstract.llm.history_context import HistoryContext, MediaWireObserver
from llm_clients.api_errors import api_status_error
from entity.history_type import History, index_tool_pairs
from entity.puretype_after import LLMResponse, PreparedMultimodalRequest, StreamChunk
from entity.puretype import (
    JSONObject, LLMProfile, ReplyTextPart, ToolCallDelta, ToolCallDeltaPhase, ToolCallRequest, Usage,
)
from system.templates import read_template
from util.json_value import validate_json_value
from util.assistant_content import reply_body_text, reply_reasoning_text, source_identity


logger = logging.getLogger(__name__)


def _wire_item(item: ResponseOutputItem | dict[str, Any]) -> dict[str, Any]:
    # Extensions can arrive as raw objects or an SDK union variant with extra fields.
    # Only fields actually on the wire belong in a replayable item.
    return item if isinstance(item, dict) else item.model_dump(mode="json", exclude_unset=True)


def _merge_summary(
    item: dict[str, Any], index: int, candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    summary: list[dict[str, Any]] = list(item.get("summary") or ())
    for position, fragment in enumerate(candidates):
        if position == len(summary):
            summary.append(fragment)
        elif summary[position]["text"] != fragment["text"]:
            raise ValueError(f"Conflicting Responses summary at output {index}, part {position}")
    return {**item, "summary": summary}


def _ordered_output(response: Response, done_items: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    terminal_items = response.output if "output" in response.model_fields_set else None
    if terminal_items is None and not done_items:
        raise ValueError("Responses terminal snapshot has no output or completed items")
    if not terminal_items:
        try:
            return [done_items[index] for index in range(len(done_items))]
        except KeyError as exc:
            raise ValueError(f"Missing completed Responses output at index {exc.args[0]}") from exc
    output = [_wire_item(item) for item in terminal_items]
    for index, done in done_items.items():
        item = output[index]
        if item["type"] != done["type"] or item.get("id") != done.get("id"):
            raise ValueError(f"Conflicting Responses output at index {index}")
        # Retain fields received only at item completion; the response owns the final order and values.
        merged = {**done, **{k: v for k, v in item.items() if v is not None or k not in done}}
        if item["type"] == "reasoning" and done.get("summary"):
            merged = _merge_summary(merged, index, done["summary"])
        output[index] = merged
    return output


class _StreamSummary:
    def __init__(self) -> None:
        self.deltas: dict[tuple[int, str, int], list[str]] = {}
        self.completed: dict[tuple[int, str, int], str] = {}

    def finish(self, key: tuple[int, str, int], value: str) -> None:
        if self.completed.setdefault(key, value) != value:
            index, _, position = key
            raise ValueError(f"Conflicting Responses summary at output {index}, part {position}")

    def merge(self, output: list[dict[str, Any]]) -> None:
        for key in sorted(self.deltas.keys() | self.completed.keys()):
            index, reference, position = key
            if index >= len(output) or output[index]["type"] != "reasoning" or output[index].get("id") != reference:
                raise ValueError(f"Missing Responses reasoning item {reference!r} at output {index}")
            item = output[index]
            summary: list[dict[str, Any]] = list(item.get("summary") or ())
            delta = "".join(self.deltas.get(key, ()))
            completed = self.completed.get(key)
            if position > len(summary):
                raise ValueError(f"Missing Responses summary parts at output {index} before part {position}")
            if position == len(summary):
                summary.append({"type": "summary_text", "text": completed if completed is not None else delta})
                output[index] = {**item, "summary": summary}
            text = summary[position]["text"]
            if (completed is not None and text != completed) or not text.startswith(delta):
                raise ValueError(f"Conflicting Responses summary at output {index}, part {position}")


def _completed(
    response: Response, scope: str, tools: list[dict[str, Any]] | None,
    done_items: dict[int, dict[str, Any]] | None = None, summary: _StreamSummary | None = None,
    *, occupied_call_ids: frozenset[str] = frozenset(), pending_calls: dict[int, str] | None = None,
) -> LLMResponse:
    if response.status != "completed":
        raise RuntimeError(f"Responses request {response.status}: {response.error or response.incomplete_details}")
    items: list[JSONObject] = []
    calls: list[ToolCallRequest] = []
    call_ids: set[str] = set()
    local_names = {tool["function"]["name"] for tool in tools or ()}
    output = _ordered_output(response, done_items or {})
    if summary is not None:
        summary.merge(output)
    if pending_calls is not None:
        for index, call_id in pending_calls.items():
            if index >= len(output) or output[index]["type"] != "function_call" or output[index]["call_id"] != call_id:
                raise ValueError(f"Responses terminal output conflicts with streamed function call at index {index}")
    for item in output:
        kind = item["type"]
        if kind == "function_call":
            call_id, name = item["call_id"], item["name"]
            if (item.get("status") not in (None, "completed") or not name or not call_id
                    or call_id in call_ids or call_id in occupied_call_ids):
                raise ValueError("Invalid or duplicate Responses function call")
            arguments = json.loads(item["arguments"])
            if not isinstance(arguments, dict):
                raise ValueError("Responses function arguments must be a JSON object")
            validate_json_value(arguments)
            dispatch_error = None
            if name not in local_names:
                if tools is None:
                    raise ValueError(f"Tool-free Responses request returned a function call {name!r}")
                dispatch_error = f"No local function {name!r} was advertised for this request. Check the available tools."
                logger.warning(
                    "Rejected Responses function_call | response=%r call_id=%r name=%r",
                    response.id, call_id, name,
                )
            calls.append(ToolCallRequest(id=call_id, name=name, arguments=arguments, dispatch_error=dispatch_error))
            call_ids.add(call_id)
            # Keep only its position. The accepted History tool call owns the arguments.
            items.append({key: value for key, value in item.items() if key not in ("name", "arguments")})
            continue
        items.append(item)
    usage = response.usage
    measured_usage = Usage(
        prompt_tokens=usage.input_tokens, completion_tokens=usage.output_tokens, total_tokens=usage.total_tokens,
    ) if usage is not None else Usage()
    finish_reason = "tool_calls" if calls else "stop"
    parts = decode_items(items, {call.id: call for call in calls})
    return LLMResponse(
        content=reply_body_text(parts), reasoning_content=reply_reasoning_text(parts), tool_calls=calls,
        reply_parts=parts, source=scope, finish_reason=finish_reason, usage=measured_usage,
    )


class ResponsesClient(BaseLLMClient):
    def __init__(self, profile: LLMProfile) -> None:
        self._profile = profile
        options: dict[str, Any] = {"max_retries": 0, **deepcopy(profile.client_kwargs)}
        self._client = openai.AsyncOpenAI(
            api_key=profile.api_key or None, base_url=profile.base_url or None,
            default_headers=deepcopy(profile.default_headers), **options,
        )
        self._scope = source_identity("responses", str(self._client.base_url), profile.model, profile.name)

    @property
    def _history_reply_source(self) -> str:
        return self._scope

    async def aclose(self) -> None:
        await self._client.close()

    def _request(
        self, view: PreparedMultimodalRequest, tools: list[dict[str, Any]] | None,
        response_format: dict[str, str] | None, character: str,
        require_tool_call: bool, *, stream: bool, template_reader: Callable[[str], str],
        observe_media: MediaWireObserver | None = None,
    ) -> dict[str, Any]:
        profile = self._profile
        input_items = responses_input(view, character, self._scope, template_reader, observe_media=observe_media)
        request: dict[str, Any] = {
            "model": profile.model, "max_output_tokens": profile.max_output_tokens, "input": input_items, "stream": stream,
        }
        request["store"] = False
        request["include"] = ["reasoning.encrypted_content"]
        if profile.reasoning_effort:
            request["reasoning"] = {"effort": profile.reasoning_effort}
            if profile.reasoning_effort != "none":
                request["reasoning"]["summary"] = "auto"
        if not profile.reasoning_effort or profile.reasoning_effort == "none":
            request["temperature"] = profile.temperature
        if response_format:
            request["text"] = {"format": response_format}
        if tools is not None:
            functions = []
            for tool in tools:
                if tool["type"] != "function":
                    raise ValueError(f"Unsupported local tool type {tool['type']!r}")
                functions.append({"type": "function", "strict": False, **tool["function"]})
            request["tools"] = functions
        if require_tool_call:
            request["tool_choice"] = "required"
        return request

    def _encode_initial_stream_request(
        self, view: PreparedMultimodalRequest, *, character: str, tools: list[dict[str, Any]] | None,
        response_format: dict[str, str] | None, require_tool_call: bool,
        observe_media: MediaWireObserver | None, template_reader: Callable[[str], str],
    ) -> dict[str, Any]:
        return self._request(view, tools, response_format, character, require_tool_call, stream=True,
                             template_reader=template_reader, observe_media=observe_media)

    async def _prepare_responses_view(
        self, history: History, character: str, context: HistoryContext | None,
    ) -> tuple[PreparedMultimodalRequest, frozenset[str]]:
        occupied = frozenset(index_tool_pairs(tuple(history.iter_messages())))
        return await self.prepare_context(history, character, context), occupied

    async def chat(
        self, history: History, tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, str] | None = None, character: str = "", *,
        context: HistoryContext | None = None, require_tool_call: bool = False,
    ) -> LLMResponse:
        view, occupied = await self._prepare_responses_view(history, character, context)
        reader = context.request_template_reader() if context is not None else read_template
        request = await self.build_request_body(view, context, lambda candidate, observe: self._request(
            candidate, tools, response_format, character, require_tool_call, stream=False,
            template_reader=reader, observe_media=observe,
        ))
        if context is not None:
            context.require_request_ready()
        try:
            response = await self._client.responses.create(**request)
        except openai.APIStatusError as exc:
            raise api_status_error(
                exc, status_code=exc.status_code, body=exc.body, request_id=exc.request_id,
            ) from exc
        return _completed(response, self._scope, tools, occupied_call_ids=occupied)

    async def chat_stream(
        self, history: History, tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, str] | None = None, character: str = "", *,
        context: HistoryContext | None = None, require_tool_call: bool = False,
    ) -> AsyncIterator[StreamChunk]:
        view, occupied = await self._prepare_responses_view(history, character, context)
        if context is not None:
            await self.prepare_stream_request(history, character, context, tools=tools, response_format=response_format,
                                              require_tool_call=require_tool_call)
            request = context.find_initial_stream_body(self, tools=tools, response_format=response_format,
                                                       require_tool_call=require_tool_call)
            if request is None:
                raise RuntimeError("Initial Responses stream body is missing")
        else:
            request = await self.build_request_body(view, None, lambda candidate, observe: self._encode_initial_stream_request(
                candidate, character=character, tools=tools, response_format=response_format,
                require_tool_call=require_tool_call, observe_media=observe, template_reader=read_template,
            ))
        pending_calls: dict[int, str] = {}
        call_positions: dict[str, int] = {}
        done_items: dict[int, dict[str, Any]] = {}
        summary = _StreamSummary()
        streamed_text = False
        if context is not None:
            context.require_request_ready()
        try:
            async with await self._client.responses.create(**request) as stream:
                async for event in stream:
                    if event.type == "error":
                        raise RuntimeError(f"Responses stream error {event.code}: {event.message}")
                    if event.type in ("response.failed", "response.incomplete"):
                        raise RuntimeError(f"{event.type}: {event.response.error or event.response.incomplete_details}")
                    if event.type == "response.completed":
                        final = _completed(
                            event.response, self._scope, tools, done_items, summary,
                            occupied_call_ids=occupied, pending_calls=pending_calls,
                        )
                        has_usage = event.response.usage is not None
                        break
                    if event.type in ("response.output_text.delta", "response.refusal.delta"):
                        streamed_text |= bool(event.delta)
                        yield StreamChunk(content_delta=event.delta, reply_part=ReplyTextPart(
                            index=event.output_index, kind="answer", text=event.delta,
                        ))
                    elif event.type == "response.reasoning_summary_text.delta":
                        key = (event.output_index, event.item_id, event.summary_index)
                        summary.deltas.setdefault(key, []).append(event.delta)
                        yield StreamChunk(reasoning_delta=event.delta, reply_part=ReplyTextPart(
                            index=event.output_index, kind="summary", text=event.delta,
                            part_index=event.summary_index,
                        ))
                    elif event.type in ("response.reasoning_summary_text.done", "response.reasoning_summary_part.done"):
                        key = (event.output_index, event.item_id, event.summary_index)
                        text = event.text if event.type == "response.reasoning_summary_text.done" else event.part.text
                        summary.finish(key, text)
                        yield StreamChunk()
                    elif event.type == "response.reasoning_text.delta":
                        yield StreamChunk(reasoning_delta=event.delta, reply_part=ReplyTextPart(
                            index=event.output_index, kind="reasoning", text=event.delta,
                        ))
                    elif event.type in ("response.output_item.added", "response.output_item.done"):
                        item = _wire_item(event.item)
                        index = event.output_index
                        done = event.type == "response.output_item.done"
                        if done:
                            done_items[index] = item
                        if item["type"] == "function_call":
                            call_id = item["call_id"]
                            if (
                                type(index) is not int or index < 0 or not isinstance(call_id, str) or not call_id
                                or call_id in occupied or pending_calls.get(index, call_id) != call_id
                                or call_positions.get(call_id, index) != index
                            ):
                                raise ValueError(f"Invalid or conflicting Responses function call at output {index}")
                            pending_calls[index] = call_id
                            call_positions[call_id] = index
                            yield StreamChunk(tool_call_delta=ToolCallDelta(
                                id=call_id, index=index, name=item["name"],
                                phase=ToolCallDeltaPhase.DONE if done else ToolCallDeltaPhase.START,
                            ))
                        else:
                            yield StreamChunk()
                    elif event.type == "response.function_call_arguments.delta":
                        call_id = pending_calls.get(event.output_index)
                        if call_id is None:
                            yield StreamChunk(unbound_tool_delta=ToolCallDelta(
                                index=event.output_index, args_delta=event.delta, phase=ToolCallDeltaPhase.APPEND,
                            ))
                            continue
                        yield StreamChunk(tool_call_delta=ToolCallDelta(
                            id=call_id, index=event.output_index,
                            args_delta=event.delta, phase=ToolCallDeltaPhase.APPEND,
                        ))
                    else:
                        # Non-text events still reset the stream idle timer.
                        yield StreamChunk()
                else:
                    raise RuntimeError("Responses stream ended before response.completed")
        except openai.APIStatusError as exc:
            raise api_status_error(
                exc, status_code=exc.status_code, body=exc.body, request_id=exc.request_id,
            ) from exc

        if streamed_text and not final.content:
            raise ValueError("Responses terminal output is missing streamed text")
        if not set(pending_calls.values()).issubset(call.id for call in final.tool_calls):
            raise ValueError("Responses terminal output is missing a streamed function call")
        measured_usage = final.usage if has_usage else None
        yield StreamChunk(completed_response=final, usage=measured_usage, finish_reason=final.finish_reason)


def create_llm_client(profile: LLMProfile) -> ResponsesClient:
    return ResponsesClient(profile)
