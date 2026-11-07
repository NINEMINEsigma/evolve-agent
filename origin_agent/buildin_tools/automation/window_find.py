"""窗口查找工具 — 通过标题定位 Win32 窗口并返回 HWND。

工具类通过模块级 ``TOOLSET`` 对象声明 ``WindowFind``。

仅兼容 Windows。使用 ``ctypes`` 调用 ``user32.dll`` Win32 API，
无第三方依赖。

本工具是 automation 工具链的入口：先通过标题获取 HWND，
后续的 ``WindowFocus`` / ``ScreenCapture`` / ``MouseClick`` 均以
HWND 为参数，不再各自按标题查找窗口。
"""

from __future__ import annotations

import ctypes
import logging
from typing import Any

from abstract.tools.tool import TypedTool, BaseToolSet, TypedToolExecution, ToolHandlerResult, tool_error, tool_result
from util.tool_results import output_from_data
from buildin_tools.automation._win32 import WNDENUMPROC, get_client_rect, get_window_rect, user32
from entity.puretype import ToolAvailability, ToolDangerLevel

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Win32 API 常量
# ---------------------------------------------------------------------------

_GW_ENABLED: int = 2  # GW_ENABLED — 仅枚举可见且可用的窗口

# ---------------------------------------------------------------------------
# 窗口查找核心
# ---------------------------------------------------------------------------


def find_windows_by_title(title: str) -> list[int]:
    """通过标题部分匹配查找所有顶层窗口 HWND（公共 API）。

    遍历所有可见顶层窗口，返回标题中包含 *title* 的全部窗口 HWND 列表。
    找不到时返回空列表。
    """
    title_lower: str = title.lower()
    found_hwnds: list[int] = []
    callback_error: BaseException | None = None

    def _enum_callback(hwnd: int, lparam: int) -> bool:
        nonlocal callback_error
        if callback_error is not None:
            return False
        try:
            if not user32.IsWindowVisible(hwnd):
                return True

            length: int = user32.GetWindowTextLengthW(hwnd)
            if length == 0:
                return True
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buffer, length + 1)

            if title_lower in buffer.value.lower():
                found_hwnds.append(hwnd)
        except BaseException as exc:
            # 仅跨 C 回调边界转交异常，原生枚举返回后原样抛出。
            callback_error = exc
            return False

        return True  # 始终继续枚举，收集所有匹配窗口

    callback = WNDENUMPROC(_enum_callback)
    ctypes.set_last_error(0)
    completed = user32.EnumWindows(callback, 0)
    if callback_error is not None:
        raise callback_error
    if not completed:
        error = ctypes.get_last_error()
        raise ctypes.WinError(error)

    return found_hwnds


def _get_window_rect(hwnd: int) -> dict[str, int]:
    """获取窗口矩形坐标。"""
    rect = get_window_rect(hwnd)
    return {
        "left": rect.left,
        "top": rect.top,
        "right": rect.right,
        "bottom": rect.bottom,
    }


def _get_window_title(hwnd: int) -> str:
    """获取窗口完整标题。"""
    length: int = user32.GetWindowTextLengthW(hwnd)
    if length == 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def _get_client_rect(hwnd: int) -> dict[str, int]:
    """获取窗口客户区尺寸。"""
    rect = get_client_rect(hwnd)
    return {
        "left": rect.left,
        "top": rect.top,
        "right": rect.right,
        "bottom": rect.bottom,
    }


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------


def _handle_window_find(args: dict[str, Any]) -> dict:
    """通过窗口标题查找窗口，返回所有匹配窗口信息。"""
    window_title: str = str(args.get("window_title", "")).strip()

    if not window_title:
        return tool_error("window_title is required")

    hwnds: list[int] = find_windows_by_title(window_title)
    if not hwnds:
        return tool_error(
            f"No window found with title containing '{window_title}'",
            window_title=window_title,
        )

    # 构造所有匹配窗口的信息列表
    matches: list[dict[str, Any]] = []
    for hwnd in hwnds:
        title: str = _get_window_title(hwnd)
        rect: dict[str, int] = _get_window_rect(hwnd)
        client: dict[str, int] = _get_client_rect(hwnd)
        matches.append({
            "hwnd": hwnd,
            "title": title,
            "rect": rect,
            "width": rect["right"] - rect["left"],
            "height": rect["bottom"] - rect["top"],
            "client_width": client["right"] - client["left"],
            "client_height": client["bottom"] - client["top"],
        })

    # 第一个匹配用于向后兼容
    first: dict[str, Any] = matches[0]

    logger.info(
        "WindowFind | title='%s' → %d match(es), first hwnd=%d '%s' %dx%d (client %dx%d)",
        window_title, len(matches), first["hwnd"], first["title"],
        first["width"], first["height"], first["client_width"], first["client_height"],
    )

    return tool_result(
        success=True,
        query=window_title,
        count=len(matches),
        matches=matches,
    )


# ---------------------------------------------------------------------------
# schema 常量
# ---------------------------------------------------------------------------

_WINDOW_FIND_SCHEMA = {
        # 通过窗口标题查找窗口，返回所有匹配窗口的 HWND 及尺寸信息。
        # 前置条件：仅 Windows；目标窗口必须存在且可见。
        # 调用效果：遍历所有可见顶层窗口，返回标题包含指定字符串的全部窗口。
        # 返回值：matches 列表（每个含 hwnd、title、rect、尺寸），count 匹配数。
        # 典型场景：自动化流程的第一步，获取 HWND 后传给其他工具。
        # 副作用：只读操作，不修改窗口状态。
        "description": """Find windows by title and return all matching HWNDs.

## Prerequisites
- Windows only.
- The target window must exist and be visible.

## Effect
Searches all visible top-level windows for ones whose title contains the given `window_title` (case-insensitive partial match). Returns all matching windows.

## Returns
```json
{
  "success": true,
  "query": "notepad",
  "count": 2,
  "matches": [
    {"hwnd": 12345, "title": "Notepad - Untitled", "rect": {"left": 100, "top": 100, "right": 900, "bottom": 700}, "width": 800, "height": 600, "client_width": 784, "client_height": 564},
    {"hwnd": 67890, "title": "Notepad - readme.txt", "rect": {"left": 200, "top": 200, "right": 1000, "bottom": 800}, "width": 800, "height": 600, "client_width": 784, "client_height": 564}
  ]
}
```

Inspect the `matches` array to pick the correct window by its full title, then pass that `hwnd` to `WindowFocus`, `ScreenCapture`, or `MouseClick`.

## When to Use
- As the first step in any automation flow to obtain the HWND.
- Before `ScreenCapture` to capture a specific window.
- Before `MouseClick` with background mode to click into an obscured window.
- Before `WindowFocus` to bring a specific window to the foreground.

## Side Effects / Notes
- Read-only operation — does not modify window state.
- Returns all matching windows; use `matches` to disambiguate when multiple windows share similar titles.
- HWND values are valid only within the current session; they may change if the window is closed and reopened.""",
        "parameters": {
            "type": "object",
            "properties": {
                "window_title": {
                    "type": "string",
                    # 窗口标题的部分匹配字符串（不区分大小写），返回所有匹配的可见顶层窗口。
                    "description": "Partial window title to search for (case-insensitive). All matching visible top-level windows will be returned.",
                },
            },
            "required": ["window_title"],
        },
}


# ---------------------------------------------------------------------------
# 注册
# ---------------------------------------------------------------------------

class WindowFindTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None),
            name="WindowFind",
            toolset="automation",
            schema=_WINDOW_FIND_SCHEMA,
            is_async=False,
            danger_level=ToolDangerLevel.safe,
            availability=ToolAvailability.EVERY,
        )

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(_handle_window_find(execution.arguments)))


TOOLSET = BaseToolSet(name="automation", tools=(WindowFindTool(),))
