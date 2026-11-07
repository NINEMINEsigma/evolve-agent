"""BrowserWait — 等待页面/元素达到指定状态（safe）。

供 goto/click 等操作后同步状态：等网络空闲或等元素可见/隐藏。
无任何副作用。工具对象通过模块级 ``TOOLSET``（``BaseToolSet``）声明；
导入期只创建无连接工具对象。
"""

from __future__ import annotations

from interface.browser_system import IBrowserSystem

import logging
from typing import Any

from abstract.tools.tool import BaseToolSet, TypedTool, TypedToolExecution, ToolHandlerResult, tool_error, tool_result
from util.tool_results import output_from_data
from buildin_tools.browser import _connection
from entity.puretype import ToolDangerLevel
from system.application import Application
from system.lifecycle import requires_lifecycle_propagation

logger = logging.getLogger(__name__)

_NOT_CONNECTED: str = (
    "Browser not connected or CDP endpoint unreachable. Call BrowserConnect first; "
    "if BrowserConnect returned guidance, follow those steps before retrying."
)

_TAB_NOT_FOUND: str = (
    "Tab not found. Use BrowserListTabs to confirm existing tabs."
)

_VALID_STATES: tuple[str, ...] = ("attached", "detached", "visible", "hidden")
_DEFAULT_TIMEOUT_MS: int = 2000


def _browser_system() -> IBrowserSystem:
    return Application.current().get_system(IBrowserSystem)


async def _handle_browser_wait(args: dict[str, Any]) -> dict:
    tab: str = str(args.get("tab", "")).strip()
    selector: str = str(args.get("selector", "")).strip()
    state: str = str(args.get("state", "visible")).strip().lower()
    timeout: int = int(args.get("timeout_ms", _DEFAULT_TIMEOUT_MS))

    if not tab:
        return tool_error("tab is required")
    if state not in _VALID_STATES:
        return tool_error(f"state must be one of {list(_VALID_STATES)}")
    if timeout < 0:
        return tool_error("timeout_ms cannot be negative")

    try:
        browser = await _browser_system().get_browser()
    except Exception as exc:
        if requires_lifecycle_propagation(exc):
            raise
        logger.warning("BrowserWait: reconnect failed: %s: %s", type(exc).__name__, exc)
        return tool_error(_NOT_CONNECTED)
    page = await _connection.find_page(browser, tab)
    if page is None:
        return tool_error(_TAB_NOT_FOUND, tab=tab)

    try:
        if selector:
            await page.wait_for_selector(selector, state=state, timeout=timeout)
        else:
            await page.wait_for_load_state("networkidle", timeout=timeout)
    except Exception as exc:
        return tool_error(
            f"wait condition not met within {timeout}ms: {type(exc).__name__}: {exc}",
            selector=selector or None,
            state=state,
        )

    return tool_result(waited=True, condition=selector or "networkidle", state=state if selector else None)


_BROWSER_WAIT_SCHEMA = {
    # 等待页面或元素达到指定状态。
    #
    # ## 调用效果
    # - 提供 selector：等待该元素达到 state（attached/detached/visible/hidden，默认 visible）。
    # - 不提供 selector：等待页面网络空闲（networkidle）。
    # - 超时（默认 2000ms）未满足则返回错误。
    #
    # ## 何时使用
    # - BrowserGoto / BrowserClick 等操作后同步页面状态。
    # - 等待动态加载的元素出现后再读取。
    #
    # ## 副作用/注意
    # - 只读等待，无副作用；正常模式下无需审批。
    "description": """Waits for the page or an element to reach a given state.

## Effect
- With `selector`: waits until that element reaches `state` (attached/detached/visible/hidden, default visible).
- Without `selector`: waits for the page network to be idle (networkidle).
- Errors when the condition is not met within `timeout_ms` (default 2000).

## When to Use
- Sync page state after BrowserGoto / BrowserClick.
- Wait for dynamically loaded elements before reading them.

## Side Effects / Notes
- Read-only wait; no side effects; no approval needed in normal mode.""",
    "parameters": {
        "type": "object",
        "properties": {
            "tab": {
                "type": "string",
                # 目标标签页：BrowserListTabs 的 0 基 index（如 "0"），或 url/title 的子串。
                "description": "Target tab: the 0-based index from BrowserListTabs, or a substring of its URL or title.",
            },
            "selector": {
                "type": "string",
                # 可选：CSS 选择器，等待该元素达到 state。缺省时等待网络空闲。
                "description": "Optional: CSS selector to wait for. Omit to wait for network idle.",
                "default": "",
            },
            "state": {
                "type": "string",
                # 元素状态：attached / detached / visible / hidden（默认 visible）。仅与 selector 搭配。
                "description": "Element state to wait for: attached / detached / visible / hidden (default visible). Only used with selector.",
                "default": "visible",
            },
            "timeout_ms": {
                "type": "integer",
                # 等待超时毫秒（默认 2000）。
                "description": "Timeout in milliseconds (default 2000).",
                "default": 2000,
            },
        },
        "required": ["tab"],
    },
}


class BrowserWaitTool(TypedTool[None]):
    """等待页面或元素达到指定状态。"""

    def __init__(self) -> None:
        super().__init__(
            name="BrowserWait",
            state_type=type(None),
            toolset="browser",
            schema=_BROWSER_WAIT_SCHEMA,
            is_async=True,
            check_fn=_connection.playwright_available,
            danger_level=ToolDangerLevel.safe,
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](
            output=output_from_data(await _handle_browser_wait(execution.arguments))
        )


TOOLSET = BaseToolSet(name="browser", tools=(BrowserWaitTool(),))
