"""LLM 客户端抽象基类。

``BaseLLMClient`` 声明所有 LLM 后端必须支持的 ``chat`` 和 ``chat_stream`` 接口。
构造函数由各具体实现自行定义，抽象层不依赖 ``RuntimeContext``，以保持后端无关。

客户端必须忠实转换收到的多模态内容块；无法表达某种模态时必须抛出异常，
禁止静默删除、用普通文本替换或伪造成功。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Callable
from typing import Any

from abstract.llm.history_context import HistoryContext, MediaWireObserver, RequestBodyEncoder, capture_model_messages
from abstract.llm.payload_budget import measure_request_body
from entity.history_type import History
from entity.puretype_after import LLMResponse, PreparedMultimodalRequest, StreamChunk


class BaseLLMClient(ABC):
    """LLM 客户端抽象基类。

    提供两种调用方式：
      - ``chat()``：非流式，返回完整 ``LLMResponse``
      - ``chat_stream()``：流式，逐块 yield ``StreamChunk``

    具体实现类负责处理认证、重试、流式消费、错误恢复等后端细节。
    对 ``ImageBlock``、``AudioBlock``、``VideoBlock`` 等多模态内容，
    实现必须完整转换并发送；无法支持时必须抛出异常，禁止静默降级。

    客户端负责将正式消息转换成各自的 wire format。tools=None 表示无工具请求；
    Agent 轮次显式传递其可用本地函数列表。
    """

    @property
    def _history_reply_source(self) -> str | None:
        """Return the source when native replay uses the original reply body."""
        return None

    async def prepare_context(
        self, history: History, character: str, context: HistoryContext | None,
    ) -> PreparedMultimodalRequest:
        if context is not None:
            return await context.prepare(history, character, reply_source=self._history_reply_source)
        return capture_model_messages(tuple(history.iter_messages()), character)

    async def build_request_body(
        self, view: PreparedMultimodalRequest, context: HistoryContext | None, encode: RequestBodyEncoder,
    ) -> dict[str, Any]:
        if context is not None:
            return await context.build_request_body(encode)
        body = encode(view, None)
        measure_request_body(body, {})
        return body

    def _encode_initial_stream_request(
        self, view: PreparedMultimodalRequest, *, character: str, tools: list[dict[str, Any]] | None,
        response_format: dict[str, str] | None, require_tool_call: bool,
        observe_media: MediaWireObserver | None, template_reader: Callable[[str], str],
    ) -> dict[str, Any]:
        raise NotImplementedError

    async def prepare_stream_request(
        self, history: History, character: str, context: HistoryContext, *, tools: list[dict[str, Any]] | None,
        response_format: dict[str, str] | None = None, require_tool_call: bool = False,
    ) -> None:
        view = await self.prepare_context(history, character, context)
        options = dict(tools=tools, response_format=response_format, require_tool_call=require_tool_call)
        if context.find_initial_stream_body(self, **options) is not None:
            return
        reader = context.request_template_reader()
        body = await self.build_request_body(view, context, lambda candidate, observe: self._encode_initial_stream_request(
            candidate, character=character, observe_media=observe, template_reader=reader, **options,
        ))
        context.remember_initial_stream_body(self, body, **options)

    @abstractmethod
    async def aclose(self) -> None:
        """Close owned connections after all real operations have settled."""
        raise NotImplementedError

    @abstractmethod
    async def chat(
        self,
        history: History,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, str] | None = None,
        character: str = "",
        *,
        context: HistoryContext | None = None,
        require_tool_call: bool = False
        ) -> LLMResponse:
        """发送聊天请求，返回完整结构化响应。

        *history* 为正式 History，客户端负责构建视图并转换为 wire format。
        *tools* 为可选的 OpenAI 格式工具 schema 列表。
        *response_format* 用于指定结构化输出格式（如 json_object）。
        *require_tool_call* 为 true 时使用 Provider 原生参数要求本次逻辑请求至少发出一个
        任意工具调用；false 保持 Provider 默认行为。不检查响应或保证工具执行成功，
        同次请求内部重试必须保留该值，所有客户端实现必须接收此关键字。
        *character* 当前角色名，供客户端进行可见性过滤和身份修饰。
        context 提供角色提示词来源和媒体处理能力，客户端从 History 的末用户引用定位动态后缀。

        多模态内容块必须完整转换并发送；无法支持时必须抛出异常，禁止静默删除、
        文本占位或伪造成功。
        """
        raise NotImplementedError

    @abstractmethod
    async def chat_stream(
        self,
        history: History,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, str] | None = None,
        character: str = "",
        *,
        context: HistoryContext | None = None,
        require_tool_call: bool = False
        ) -> AsyncIterator[StreamChunk]:
        """发送流式聊天请求，逐块返回增量内容。

        *require_tool_call* 与 chat 相同，仅作用于本次逻辑调用；内部续传保留该值，
        不增加响应检查、工具执行成功保证或专门重试。

        实现应支持 content 增量、reasoning 增量、tool_calls 累积输出，
        并在流结束时发出带 ``finish_reason`` 的 chunk。
        返回的异步迭代器必须支持 ``aclose()``；消费侧负责关闭外层流，
        客户端装饰器负责在退出或重试之前关闭其持有的底层流。

        *character* 当前角色名，供客户端进行可见性过滤和身份修饰。
        同一逻辑调用的重试共用已经固定的 context。

        多模态内容块必须完整转换并发送；无法支持时必须抛出异常，禁止静默删除、
        文本占位或伪造成功。
        """
        raise NotImplementedError
        yield None  # noqa
