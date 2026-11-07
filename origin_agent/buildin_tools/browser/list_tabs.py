"""BrowserListTabs — 枚举已接管浏览器中的全部标签页（write）。

工具对象通过模块级 ``TOOLSET``（``BaseToolSet``）声明；导入期只创建无连接工具对象。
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


def _browser_system() -> IBrowserSystem:
    return Application.current().get_system(IBrowserSystem)


async def _handle_browser_list_tabs(args: dict[str, Any]) -> dict:
    try:
        browser = await _browser_system().get_browser()
    except Exception as exc:
        if requires_lifecycle_propagation(exc):
            raise
        logger.warning("BrowserListTabs: reconnect failed: %s: %s", type(exc).__name__, exc)
        return tool_error(_NOT_CONNECTED)

    tabs: list[dict[str, Any]] = []
    for idx, page in enumerate(_connection.all_pages(browser)):
        try:
            title = await page.title()
        except Exception:
            title = ""  # 页面可能正在关闭，降级为空串
        tabs.append({"index": idx, "title": title or "", "url": page.url or ""})

    return tool_result(
        tabs=tabs,
        total=len(tabs),
        endpoint=_browser_system().current_endpoint(),
    )


_BROWSER_LIST_TABS_SCHEMA = {
    # 枚举已接管浏览器中的全部标签页，返回 index/title/url 列表。
    # index 可直接作为 BrowserScreenshot / BrowserQuery / BrowserClick 等工具的 tab 参数。
    #
    # ## 前置条件
    # - 已成功调用 BrowserConnect（或连接仍可自动重建）。
    #
    # ## 调用效果
    # 展平所有浏览器窗口的标签页，按枚举顺序编号（0 基）。
    #
    # ## 返回
    # ```json
    # {"tabs": [{"index": 0, "title": "...", "url": "..."}], "total": 3, "endpoint": "http://localhost:9222"}
    # ```
    #
    # ## 何时使用
    # - 读取页面前先确认目标标签页是否存在及其 index。
    # - 用户描述模糊时，用 title/url 列表定位目标页面。
    #
    # ## 副作用/注意
    # - 只读操作，不修改浏览器状态。
    "description": """Lists all tabs in the connected browser with index, title, and URL. The index can be passed directly as the `tab` argument of BrowserScreenshot / BrowserQuery / BrowserClick / BrowserType.

## Prerequisites
- BrowserConnect must have succeeded (or the connection can still be re-established automatically).

## Effect
Flattens tabs across all browser windows, numbered 0-based in enumeration order.

## Returns
```json
{"tabs": [{"index": 0, "title": "...", "url": "..."}], "total": 3, "endpoint": "http://localhost:9222"}
```

## When to Use
- Confirm the target tab exists and get its index before reading a page.
- Locate the target page by title/URL when the user's description is vague.

## Side Effects / Notes
- Read-only; does not modify browser state.""",
    "parameters": {
        "type": "object",
        "properties": {},
        "required": [],
    },
}


class BrowserListTabsTool(TypedTool[None]):
    """枚举已接管浏览器中的全部标签页。"""

    def __init__(self) -> None:
        super().__init__(
            name="BrowserListTabs",
            state_type=type(None),
            toolset="browser",
            schema=_BROWSER_LIST_TABS_SCHEMA,
            is_async=True,
            check_fn=_connection.playwright_available,
            danger_level=ToolDangerLevel.write,
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](
            output=output_from_data(await _handle_browser_list_tabs(execution.arguments))
        )


TOOLSET = BaseToolSet(name="browser", tools=(BrowserListTabsTool(),))
