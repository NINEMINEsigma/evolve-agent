"""动态端点工具 — agent 为自身注册 HTTP POST 端点，供前端按钮触发回调。

属于 extools，模块导出顶层 ``TOOLSET``（``BaseToolSet``），由
ToolDiscoverySystem 显式发现并注册。声明三个工具：

  - ``RegisterDynamicEndpoint``   — 注册端点，返回 URL
  - ``UnregisterDynamicEndpoint`` — 解除注册
  - ``ListDynamicEndpoints``      — 列出当前会话的端点

Registrations are persisted in ``workspace/dynamic_endpoints.v2.json``.
Only existing sessions expose their registrations; other valid records remain stored.

agent 获得 URL 后，在消息中输出包含 ``<script>`` 标签的 HTML
（触发 SafeHtml iframe 渲染路径），按钮点击时通过 fetch POST
触发端点，端点向该 agent 投递一条仅自身可见的系统消息。

POST body 支持两种内容载体：

  - ``message`` (str)：纯文本消息（向后兼容，watching service 等既有调用方使用）。
  - ``content`` (str | list[dict])：多模态有序混合内容，格式与聊天输入框一致——
    block 数组中每项为 ``{type:"text", text:"..."}``、
    ``{type:"image_url", image_url:{url:"data:image/...;base64,..."}}``、
    ``{type:"input_audio", input_audio:{data:"<base64>", format:"mp3"}}``、
    ``{type:"video_url", video_url:{url:"data:video/...;base64,..."}}``。
    也可以是纯字符串（等价于 ``message``）。

Nonempty ``content`` takes priority over ``message``. Empty arrays, blank strings,
and text-only blank blocks fall back to ``message``. Empty input and invalid
blocks receive standard HTTP 422 responses without queue acceptance.
"""

from __future__ import annotations

from interface.runtime_system import IRuntimeSystem

import logging
from typing import Any

from abstract.tools.tool import (
    TypedTool,
    BaseToolSet,
    TypedToolExecution,
    ToolHandlerResult,
    tool_error,
    tool_result,
)
from entry.base_agent_loop import ToolContext
from util.tool_results import output_from_data
from entity.puretype import ToolAvailability, ToolDangerLevel, DynamicEndpointInfo
from entity.error import (
    DynamicEndpointConflictError,
    DynamicEndpointInputError,
    DynamicEndpointNotFoundError,
)
from system.application import Application
from interface.dynamic_endpoint_system import IDynamicEndpointSystem
from util.dynamic_endpoint_urls import (
    build_dynamic_endpoint_address,
    normalize_dynamic_endpoint_name,
)

from util.time_format import format_unix_timestamp

logger = logging.getLogger(__name__)

# 动态端点状态由 DynamicEndpointSystem 唯一持有；本模块只保留工具协议适配。


# ── System适配入口 ─────────────────────────────────────────

def _endpoint_system() -> IDynamicEndpointSystem:
    return Application.current().get_system(IDynamicEndpointSystem)


def lookup_endpoint(session_id: str, agent_name: str, name: str) -> DynamicEndpointInfo | None:
    return _endpoint_system().lookup_endpoint(session_id, agent_name, name)


def list_session_endpoints(session_id: str, agent_name: str | None = None) -> list[dict[str, Any]]:
    return _endpoint_system().list_session_endpoints(session_id, agent_name)


def migrate_session_endpoints(old_sid: str, new_sid: str) -> int:
    return _endpoint_system().migrate_session_endpoints(old_sid, new_sid)


def cleanup_session_endpoints(session_id: str) -> int:
    return _endpoint_system().cleanup_session_endpoints(session_id)


# ── handler ─────────────────────────────────────────────────


def _endpoint_identity(args: dict[str, Any], context: ToolContext | None) -> tuple[str, str]:
    if context is None or not context.session_id or not context.character_name:
        raise DynamicEndpointInputError("A current session and Agent tool context is required")
    if args.get("_session_id") != context.session_id:
        raise DynamicEndpointInputError("Injected session identity does not match the tool context")
    return context.session_id, context.character_name


async def _handle_register_dynamic_endpoint(
    args: dict[str, Any],
    context: ToolContext | None = None,
) -> dict:
    """注册一个动态 HTTP 端点，返回 URL 供 agent 在消息中渲染按钮。

    端点路径格式为 ``/dynamic/{session_id}/{agent_name}/{name}``。
    agent 获得 URL 后，在消息中输出包含 ``<script>`` 标签的 HTML
    （触发 SafeHtml iframe 渲染），按钮点击时通过 fetch POST 触发端点。

    POST body 支持两种内容载体：

    - ``message`` (str)：纯文本，投递格式为 ``[dynamic-endpoint] {name}\\n{message}``。
    - ``content`` (str | list[dict])：多模态有序混合内容，格式与聊天输入框一致——
      block 数组中每项为 ``{type:"text", text:"..."}``、
      ``{type:"image_url", image_url:{url:"data:image/...;base64,..."}}``、
      ``{type:"input_audio", input_audio:{data:"<base64>", format:"mp3"}}``、
      ``{type:"video_url", video_url:{url:"data:video/...;base64,..."}}``。
      也可以是纯字符串（等价于 ``message``）。

    Nonempty ``content`` takes priority over ``message``. Empty arrays, blank
    strings, and text-only blank blocks fall back to ``message``. Empty input
    and invalid content blocks receive standard HTTP 422 without queue acceptance.
    """
    try:
        session_id, agent_name = _endpoint_identity(args, context)
        safe_name = normalize_dynamic_endpoint_name(str(args.get("name", "")))
        info = _endpoint_system().register_endpoint(session_id, agent_name, safe_name)
        ctx = Application.current().get_system(IRuntimeSystem).context
        address = build_dynamic_endpoint_address(
            info, gateway_host=ctx.gateway_host, gateway_port=ctx.gateway_port,
        )
    except (DynamicEndpointInputError, DynamicEndpointConflictError) as error:
        return tool_error(str(error))

    logger.info(
        "Dynamic endpoint registered | name=%s session=%s agent=%s url=%s",
        safe_name, session_id, agent_name, address.url,
    )

    return tool_result(
        success=True,
        name=safe_name,
        url=address.url,
        absolute_url=address.absolute_url,
        absolute_url_note=address.absolute_url_note,
        agent_name=agent_name,
        _note=(
            f"Dynamic endpoint '{safe_name}' registered for this session and Agent. "
            "Use the already-encoded relative url in browser widgets; do not encode it again. "
            f"{address.absolute_url_note} "
            "HTTP 202 acknowledges queue acceptance, not consumption. The target receives "
            "input through its tools, before its next queued cascade step, or when idle. "
            "Body accepts either {\"message\": \"text\"} (plain text) or "
            "{\"content\": [{\"type\": \"text\", \"text\": \"...\"}, {\"type\": \"image_url\", \"image_url\": {\"url\": \"data:image/...;base64,...\"}}, ...]} "
            "(multimodal blocks, same format as the chat input). Nonempty 'content' takes priority over 'message'. "
            "Empty arrays, blank strings, and text-only blank blocks fall back to 'message'. "
            "If neither field supplies non-blank text or valid media, HTTP 422 rejects the input without queue acceptance."
        ),
    )


async def _handle_unregister_dynamic_endpoint(
    args: dict[str, Any],
    context: ToolContext | None = None,
) -> dict:
    """解除注册指定端点，后续 POST 请求将返回 404。"""
    name: str = str(args.get("name", "")).strip()

    if not name:
        return tool_error("'name' is required")

    try:
        session_id, agent_name = _endpoint_identity(args, context)
        removed = _endpoint_system().unregister_endpoint(session_id, agent_name, name)
    except (DynamicEndpointInputError, DynamicEndpointNotFoundError) as error:
        return tool_error(str(error))

    logger.info(
        "Dynamic endpoint unregistered | name=%s session=%s agent=%s",
        name, removed.session_id, removed.agent_name,
    )

    return tool_result(
        success=True,
        unregistered=True,
        name=name,
        message=f"Endpoint '{name}' unregistered. POST requests to it will now return 404.",
    )


async def _handle_list_dynamic_endpoints(
    args: dict[str, Any],
    context: ToolContext | None = None,
) -> dict:
    """列出当前会话中属于当前 agent 的动态端点。"""
    try:
        session_id, character_name = _endpoint_identity(args, context)
        registered_endpoints = list_session_endpoints(session_id, agent_name=character_name)
    except DynamicEndpointInputError as error:
        return tool_error(str(error))

    endpoints: list[dict[str, Any]] = []
    for endpoint in registered_endpoints:
        result = dict(endpoint)
        result["created_at"] = format_unix_timestamp(endpoint["created_at"])
        endpoints.append(result)

    return tool_result(success=True, count=len(endpoints), endpoints=endpoints)


# ── 工具对象声明 ─────────────────────────────────────────────


class RegisterDynamicEndpointTool(TypedTool[None]):
    """注册动态 HTTP POST 端点，返回 URL 供 agent 在消息中渲染按钮。"""

    def __init__(self) -> None:
        super().__init__(
            state_type=type(None),
            name="RegisterDynamicEndpoint",
            toolset="dynamic",
            is_async=True,
            danger_level=ToolDangerLevel.safe,
            availability=ToolAvailability.MAIN | ToolAvailability.MULTI_AGENT,
            schema={
            # 注册一个动态 HTTP POST 端点，返回 URL 供 agent 在消息中渲染可点击按钮。
            #
            # ## 前置条件
            # 仅主会话Agent及多Agent参与者可调用，须有当前工具上下文。
            # 当前 agent 角色名和 session_id 从 ToolContext 自动获取，无需传入。
            #
            # ## 调用效果
            # 在注册表中创建一条端点记录，路径格式为
            # /dynamic/{session_id}/{agent_name}/{name}，每个路径段自动编码。
            # 注册表持久化至 workspace/dynamic_endpoints.v2.json，
            # 进程重启后按会话存在性恢复，unregister 后端点立即失效。
            #
            # ## 返回
            # ```json
            # {"success": true, "name": "my-button", "url": "/dynamic/sid/agent/my-button", "absolute_url": "http://127.0.0.1:8765/dynamic/sid/agent/my-button", "absolute_url_note": "Gateway machine only.", "agent_name": "..."}
            # ```
            #
            # ## 何时使用
            # - 需要用户通过点击按钮触发回调时。
            # - 需要向自己投递一条自定义内容的系统消息时。
            #
            # ## 副作用/注意
            # - 注册写入持久化文件（workspace 下），重启后可恢复。
            # - agent 输出按钮时必须包含 <script> 标签才能触发 SafeHtml iframe 渲染路径，
            #   纯 <button onclick="..."> 不含 <script> 时走 ReactMarkdown 路径，onclick 不生效。
            # - POST body 支持两种内容载体：
            #   message (str)：纯文本消息（向后兼容，watching service 等既有调用方使用）。
            #   content (str | list[dict])：多模态有序混合内容，格式与聊天输入框一致——
            #     block 数组中每项为 {type:"text", text:"..."}、
            #     {type:"image_url", image_url:{url:"data:image/...;base64,..."}}、
            #     {type:"input_audio", input_audio:{data:"<base64>", format:"mp3"}}、
            #     {type:"video_url", video_url:{url:"data:video/...;base64,..."}}。
            #     也可以是纯字符串（等价于 message）。
            # - content 优先于 message；空数组、空白字符串或仅含空白文字块时回退到 message。
            # - 两者均无非空白文字或合法媒体时返回422，不入队。
            # - block 数组严格校验，不合法返回标准422及字段位置。
            # - 投递的消息格式为 [dynamic-endpoint] {name}\n{message}；
            #   使用 content block 数组时，前缀作为独立的首个 text block 注入。
            # - 端点无鉴权，与现有 API 一致（localhost 信任模型）。
            "description": """Register a dynamic HTTP POST endpoint that delivers a self-visible system message when triggered.

## Prerequisites
Available to main-session Agents and multi-Agent participants, not separate sub-Agents or temporary Agents. A current session and Agent ToolContext is required; callers do not supply ownership fields.

## Effect
Creates a registration identified by session, Agent, and name. Different owners may use the same name. The path is /dynamic/{session_id}/{agent_name}/{name}, with each logical segment automatically URL-encoded, including Chinese names. Registrations use workspace/dynamic_endpoints.v2.json. UnregisterDynamicEndpoint removes only your own registration.

## Returns
```json
{"success": true, "name": "my-button", "url": "/dynamic/sid/agent/my-button", "absolute_url": "http://127.0.0.1:8765/dynamic/sid/agent/my-button", "absolute_url_note": "Gateway machine only.", "agent_name": "..."}
```

## When to Use
- When you need the user to trigger a callback by clicking a button.
- When you need to deliver a custom-content system message to yourself.

## Side Effects / Notes
- Use the returned already-encoded relative `url` directly in browser widgets. Do not encode it again. For external calls, use the correct origin with that path and read `absolute_url_note`.
- When the Gateway binds to 0.0.0.0, `absolute_url` uses 127.0.0.1 and is only for callers on the Gateway machine. Remote callers need the server's actual IP address or domain. No public origin is inferred.
- HTTP 202 acknowledges queue acceptance, not a completed response. Only the registered Agent receives input: through its tool chain, before its next existing cascade step, or when idle. Other busy Agents leave it queued.
- Registrations are restored after restart for existing sessions. Legacy storage is read-only compatibility, not an automatically updated rollback copy.
- When outputting a button, you MUST include a <script> tag in the HTML to trigger the SafeHtml iframe rendering path. A bare <button onclick="..."> without <script> goes through ReactMarkdown where onclick does not work.
- POST body accepts two content carriers:
  - `message` (str): plain text message (backward compatible, used by watching service and other existing callers).
  - `content` (str | list[dict]): multimodal ordered mixed content, same format as the chat input — each block is {"type": "text", "text": "..."}, {"type": "image_url", "image_url": {"url": "data:image/...;base64,..."}}, {"type": "input_audio", "input_audio": {"data": "<base64>", "format": "mp3"}}, or {"type": "video_url", "video_url": {"url": "data:video/...;base64,..."}}. Can also be a plain string (equivalent to `message`).
  In an iframe button page, use FileReader.readAsDataURL to construct data URLs from user-selected files.
- Nonempty `content` takes priority over `message`; an empty array, blank string, or array containing only blank text blocks falls back to `message`. If neither field supplies non-blank text or valid media, HTTP 422 rejects the input without queue acceptance.
- Invalid requests return standard HTTP 422 with field locations. Missing registrations return structured 404; unavailable targets return structured 409.
- The delivered message format is: [dynamic-endpoint] {name}\\n{message}; when using `content` blocks, the prefix is injected as a separate leading text block.
- Endpoints have no authentication, consistent with existing APIs (localhost trust model).
- Use UnregisterDynamicEndpoint when no longer needed. RecallMod with DynamicEndpoints provides full guidance.""",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {
                        "type": "string",
                        # 注册此端点的原因说明。
                        "description": """Reason for registering this dynamic endpoint.""",
                    },
                    "name": {
                        "type": "string",
                        # 逻辑名称支持中文，在当前会话的当前Agent内唯一；URL自动编码。
                        "description": """Logical name unique within the current session and Agent. Chinese is supported. Spaces become hyphens and slashes become underscores; empty names, dot segments, control characters, backslashes, and {}<>\"#? are rejected. Use the returned name for unregistering and the returned encoded url for requests.""",
                    },
                },
                "required": ["reason", "name"],
            },
        },
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        """注册动态端点。复用模块级 handler，显式传入调用参数与上下文。"""
        return ToolHandlerResult[None](
            output=output_from_data(await _handle_register_dynamic_endpoint(execution.arguments, execution.context))
        )


class UnregisterDynamicEndpointTool(TypedTool[None]):
    """解除注册指定动态端点。"""

    def __init__(self) -> None:
        super().__init__(
            state_type=type(None),
            name="UnregisterDynamicEndpoint",
            toolset="dynamic",
            is_async=True,
            danger_level=ToolDangerLevel.safe,
            availability=ToolAvailability.MAIN | ToolAvailability.MULTI_AGENT,
            schema={
            # 解除注册指定端点，后续 POST 请求将返回 404。
            #
            # ## 前置条件
            # name 为RegisterDynamicEndpoint返回的逻辑名称，只注销当前归属。
            #
            # ## 调用效果
            # 从注册表删除该端点并同步移除持久化记录，
            # 后续 POST 请求将因找不到注册而返回 404。
            #
            # ## 返回
            # ```json
            # {"success": true, "unregistered": true, "name": "my-button", "message": "..."}
            # ```
            #
            # ## 何时使用
            # - 端点不再需要时。
            # - 防止旧端点被意外触发时。
            #
            # ## 副作用/注意
            # - 同时从持久化文件（workspace 下）删除该记录。
            # - 已经发出的 POST 请求不受影响（在途请求仍会处理）。
            "description": """Unregister your own dynamic endpoint by its returned logical name. Later requests to that registration return 404; other owners' same-named endpoints are unaffected.

## Prerequisites
Requires a current main-session or multi-Agent participant ToolContext. Use the logical name returned by RegisterDynamicEndpoint, not an encoded URL segment.

## Effect
Removes the exact current session+Agent+name registration from memory and v2 storage. No other owner is affected.

## Returns
```json
{"success": true, "unregistered": true, "name": "my-button", "message": "..."}
```

## When to Use
- When the endpoint is no longer needed.
- To prevent stale endpoints from being accidentally triggered.

## Side Effects / Notes
- The persisted record is also removed from disk; the endpoint cannot be restored after restart.
- In-flight POST requests that have already been received are not affected.""",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        # RegisterDynamicEndpoint返回的原始逻辑名称，不是编码路径段。
                        "description": """Logical name returned by RegisterDynamicEndpoint for your own endpoint.""",
                    },
                },
                "required": ["name"],
            },
        },
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        """解除注册动态端点。复用模块级 handler，显式传入调用参数与上下文。"""
        return ToolHandlerResult[None](
            output=output_from_data(await _handle_unregister_dynamic_endpoint(execution.arguments, execution.context))
        )


class ListDynamicEndpointsTool(TypedTool[None]):
    """列出当前 agent 自己注册的动态端点。"""

    def __init__(self) -> None:
        super().__init__(
            state_type=type(None),
            name="ListDynamicEndpoints",
            toolset="dynamic",
            is_async=True,
            danger_level=ToolDangerLevel.safe,
            availability=ToolAvailability.MAIN | ToolAvailability.MULTI_AGENT,
            schema={
            # 列出当前 agent 自己注册的动态端点（按 agent 过滤，看不到其他 agent 的端点）。
            #
            # ## 前置条件
            # 无。
            #
            # ## 调用效果
            # 返回当前 agent 自己注册的所有动态端点，包括 name、url 等信息。
            # 在多 agent 模式下，只能看到自己注册的端点，看不到其他 agent 的端点。
            #
            # ## 返回
            # ```json
            # {"success": true, "count": 1, "endpoints": [{"name": "callback", "url": "/dynamic/sid/agent/callback", "absolute_url": "http://127.0.0.1:8765/dynamic/sid/agent/callback", "absolute_url_note": "Gateway machine only.", "agent_name": "agent", "created_at": "2026-11-06 14:30:00 +08:00"}]}
            # ```
            #
            # ## 何时使用
            # - 查看自己当前有哪些动态端点。
            # - 获取name以便注销，url已编码，absolute_url_note说明地址作用域。
            #
            # ## 副作用/注意
            # - 纯查询，不会修改端点状态。
            # - 只返回当前 agent 自己注册的端点，不含其他 agent 的端点。
            "description": """List dynamic endpoints registered by the current agent (not all agents' endpoints).

## Prerequisites
Requires a current main-session or multi-Agent participant ToolContext. Missing ownership is rejected rather than listing other Agents' endpoints.

## Effect
Returns name, already-encoded relative url, absolute_url, absolute_url_note, agent_name, and created_at for your registrations. created_at is a host-local time string with an explicit UTC offset (YYYY-MM-DD HH:MM:SS +HH:MM). Chinese logical names are preserved; do not encode the returned url again. Other owners' same-named endpoints are independent.

## Returns
```json
{"success": true, "count": 1, "endpoints": [{"name": "callback", "url": "/dynamic/sid/agent/callback", "absolute_url": "http://127.0.0.1:8765/dynamic/sid/agent/callback", "absolute_url_note": "Gateway machine only.", "agent_name": "agent", "created_at": "2026-11-06 14:30:00 +08:00"}]}
```

## When to Use
- Check what dynamic endpoints you have registered.
- Obtain logical name values for UnregisterDynamicEndpoint.

## Side Effects / Notes
- Read-only query; does not modify endpoint state.
- Only returns the current agent's own endpoints, not those of other agents.""",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        """列出动态端点。复用模块级 handler，显式传入调用参数与上下文。"""
        return ToolHandlerResult[None](
            output=output_from_data(await _handle_list_dynamic_endpoints(execution.arguments, execution.context))
        )


TOOLSET = BaseToolSet(
    name="dynamic",
    tools=(
        RegisterDynamicEndpointTool(),
        UnregisterDynamicEndpointTool(),
        ListDynamicEndpointsTool(),
    ),
)
