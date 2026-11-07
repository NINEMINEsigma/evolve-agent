"""子窗口枚举工具 — 列出指定窗口的所有子窗口。

工具类通过模块级 ``TOOLSET`` 对象声明 ``WindowEnumChild``。

仅兼容 Windows。使用 ``ctypes`` 调用 ``user32.dll`` Win32 API，
无第三方依赖。

本工具用于获取窗口的子控件列表。某些窗口（如记事本）的顶层 HWND
不直接处理键盘输入，真正接收输入的是其子控件（如 Edit）。
使用本工具枚举子窗口后，可将子控件 HWND 传给 ``KeyboardType``、
``KeyboardPress`` 等工具的 ``hwnd`` 参数，实现精准的后台输入。
"""

from __future__ import annotations

import ctypes
import logging
from typing import Any

from abstract.tools.tool import TypedTool, BaseToolSet, TypedToolExecution, ToolHandlerResult, tool_error, tool_result
from util.tool_results import output_from_data
from buildin_tools.automation._win32 import WNDENUMPROC, get_window_rect, user32
from entity.puretype import ToolAvailability, ToolDangerLevel

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 子窗口信息采集
# ---------------------------------------------------------------------------


def _get_class_name(hwnd: int) -> str:
    """获取窗口类名。"""
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _get_window_text(hwnd: int) -> str:
    """获取窗口文本（标题 / 控件内容）。"""
    length = user32.GetWindowTextLengthW(hwnd)
    if length == 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def _get_window_rect(hwnd: int) -> dict[str, int]:
    """获取窗口矩形坐标（屏幕坐标）。"""
    rect = get_window_rect(hwnd)
    return {
        "left": rect.left,
        "top": rect.top,
        "right": rect.right,
        "bottom": rect.bottom,
    }


def enum_child_windows(parent_hwnd: int) -> list[dict[str, Any]]:
    """枚举指定窗口的所有直接子窗口（公共 API）。

    返回每个子窗口的 hwnd、class_name、text、visible、enabled、rect。
    """
    children: list[dict[str, Any]] = []
    callback_error: BaseException | None = None

    def _enum_callback(hwnd: int, lparam: int) -> bool:
        nonlocal callback_error
        if callback_error is not None:
            return False
        try:
            cls = _get_class_name(hwnd)
            text = _get_window_text(hwnd)
            visible = bool(user32.IsWindowVisible(hwnd))
            enabled = bool(user32.IsWindowEnabled(hwnd))
            rect = _get_window_rect(hwnd)

            children.append({
                "hwnd": hwnd,
                "class_name": cls,
                "text": text,
                "visible": visible,
                "enabled": enabled,
                "rect": rect,
                "width": rect["right"] - rect["left"],
                "height": rect["bottom"] - rect["top"],
            })
        except BaseException as exc:
            # 仅跨 C 回调边界转交异常，不交付已采集的部分结果。
            callback_error = exc
            return False
        return True  # 继续枚举

    callback = WNDENUMPROC(_enum_callback)
    # 此 API 的返回值未使用；无子窗口不是枚举失败。
    user32.EnumChildWindows(parent_hwnd, callback, 0)
    if callback_error is not None:
        raise callback_error
    return children


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------


def _handle_window_enum_child(args: dict[str, Any]) -> dict:
    """枚举指定窗口的所有子窗口，返回子窗口列表。"""
    hwnd: int = int(args.get("hwnd", 0))

    if hwnd <= 0:
        return tool_error("hwnd is required and must be a positive integer")

    if not user32.IsWindow(hwnd):
        return tool_error(f"Invalid window handle: hwnd={hwnd}", hwnd=hwnd)

    children = enum_child_windows(hwnd)

    if not children:
        logger.info("WindowEnumChild | hwnd=%d → no children", hwnd)
        return tool_result(
            success=True,
            hwnd=hwnd,
            count=0,
            children=[],
        )

    logger.info(
        "WindowEnumChild | hwnd=%d → %d child(ren)",
        hwnd, len(children),
    )

    return tool_result(
        success=True,
        hwnd=hwnd,
        count=len(children),
        children=children,
    )


# ---------------------------------------------------------------------------
# schema 常量
# ---------------------------------------------------------------------------

_WINDOW_ENUM_CHILD_SCHEMA = {
        # 枚举指定窗口的所有子窗口，返回每个子窗口的 HWND、类名、文本、可见性等。
        # 前置条件：仅 Windows；hwnd 必须是有效的窗口句柄（来自 WindowFind）。
        # 调用效果：遍历 hwnd 的所有直接子窗口，返回详细信息列表。
        # 返回值：children 列表（每个含 hwnd、class_name、text、visible、enabled、rect），count 子窗口数。
        # 典型场景：后台输入时，顶层窗口不处理 WM_CHAR，需要找到子控件（如 Edit）的 HWND。
        # 副作用：只读操作，不修改窗口状态。
        "description": """Enumerate child windows of a given window and return their details.

## Prerequisites
- Windows only.
- `hwnd` must be a valid window handle (obtain from `WindowFind`).

## Effect
Calls `EnumChildWindows` to list all direct child windows of the given `hwnd`. Returns each child's HWND, class name, text, visibility, enabled state, and screen rectangle.

## Returns
```json
{
  "success": true,
  "hwnd": 12345,
  "count": 1,
  "children": [
    {
      "hwnd": 67890,
      "class_name": "Edit",
      "text": "",
      "visible": true,
      "enabled": true,
      "rect": {"left": 110, "top": 110, "right": 890, "bottom": 690},
      "width": 780,
      "height": 580
    }
  ]
}
```

## When to Use
- **Before `KeyboardType` (background)**: The top-level window may not process `WM_CHAR` — only its child control (e.g. `Edit`) does. Use this tool to find the child's HWND, then pass it directly as the `hwnd` parameter to `KeyboardType`.
- **Before `KeyboardPress` (background)**: Same reason — send key events to the child control, not the top-level window.
- **Before `MouseClick` (background)**: To inspect the structure of a complex window before clicking specific controls.
- **General window exploration**: To understand the UI structure of a target window.

## How to Pick the Right Child
- Look at `class_name`: `Edit` / `RichEdit` / `RichEdit20W` / `Scintilla` are typical text input controls.
- Look at `visible` and `enabled`: usually you want `visible: true` and `enabled: true`.
- Look at `rect` / `width` / `height`: the largest child is often the main content area.

## Side Effects / Notes
- Read-only operation — does not modify window state.
- Only direct children are enumerated. For nested children, call this tool again with a child's HWND.
- HWND values are valid only within the current session.""",
        "parameters": {
            "type": "object",
            "properties": {
                "hwnd": {
                    "type": "integer",
                    # 父窗口句柄（HWND），来自 WindowFind。枚举该窗口的所有直接子窗口。
                    "description": "Parent window handle (HWND) from `WindowFind`. All direct child windows of this window will be enumerated.",
                },
            },
            "required": ["hwnd"],
        },
}


# ---------------------------------------------------------------------------
# 注册
# ---------------------------------------------------------------------------

class WindowEnumChildTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None),
            name="WindowEnumChild",
            toolset="automation",
            schema=_WINDOW_ENUM_CHILD_SCHEMA,
            is_async=False,
            danger_level=ToolDangerLevel.safe,
            availability=ToolAvailability.EVERY,
        )

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(_handle_window_enum_child(execution.arguments)))


TOOLSET = BaseToolSet(name="automation", tools=(WindowEnumChildTool(),))
