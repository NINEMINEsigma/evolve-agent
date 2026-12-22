"""LoadToolset — 按需加载工具集到当前会话。

通过模块级 ``TOOLSET`` 对象声明工具。
属于 core 工具集，始终对当前 Loop 可见。
"""

from __future__ import annotations

from interface.tool_registry import IToolRegistry

from typing import TYPE_CHECKING, Any

from abstract.tools.tool import TypedTool, BaseToolSet, TypedToolExecution, ToolHandlerResult, tool_error, tool_result
from util.tool_results import output_from_data
from entity.puretype import ToolDangerLevel

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext


def _get_registry() -> IToolRegistry:
    """运行期取得唯一 ToolRegistry System 实例。"""
    from system.application import Application
    return Application.current().get_system(IToolRegistry)


def _handle_load_toolset(args: dict[str, Any], context: ToolContext | None = None) -> dict:
    """批量加载工具集到当前会话。

    对每个名称：检查工具集是否存在，存在则加入会话已加载集合并持久化。
    返回逐项结果，不返回完整 schema。
    """
    names = args.get("names")
    if not isinstance(names, list) or not names:
        return tool_error("'names' must be a non-empty list of toolset names")

    if context is None:
        return tool_error("No loop context available")
    loop = context.loop
    if loop.loaded_toolsets_locked:
        return tool_error(
            "This session's loaded toolsets are locked and cannot be modified.",
            code="loaded_toolsets_locked",
        )

    catalog = {
        item.name: item for item in _get_registry().get_toolset_catalog(
            set(), character_name=context.character_name, available_only=False,
        )
    }
    results: dict[str, Any] = {}
    loaded: list[str] = []

    for raw in names:
        name: str = str(raw).strip()
        if not name:
            results[name or "<empty>"] = {"loaded": False, "code": "empty_name", "error": "Toolset name must not be empty."}
            continue

        # 检查工具集是否已注册
        ts_entry = catalog.get(name)
        if ts_entry is None:
            results[name] = {"loaded": False, "code": "unknown_toolset", "error": f"Unknown toolset: {name}"}
            continue

        # 加载工具集（幂等）
        newly = loop.load_toolsets([ts_entry.load_key])
        tool_names = sorted(ts_entry.tools)
        results[name] = {
            "loaded": True,
            "tools": tool_names,
            "already_loaded": ts_entry.load_key not in newly,
        }
        loaded.append(name)

    return tool_result(loaded=loaded, results=results)


def _build_load_toolset_description(
    registry: IToolRegistry | None = None, character_name: str | None = None,
) -> str:
    """构建 LoadToolset 的描述，包含当前已注册的工具集名称列表。"""
    base = """Load toolsets into the current session so their tools become available in subsequent LLM requests.

## Prerequisites
None. This tool is always available.

## Effect
Adds the named toolsets to the session's loaded set. Loading a toolset does not grant permission by itself: tools appear in the next LLM request only if they also pass the current role's danger-level limit, runtime-availability check, and other authorization filters. Already-loaded toolsets are idempotent (no error). Sessions whose loaded toolsets are locked reject this tool.

## Returns
```json
{
  "loaded": ["filesystem", "shell"],
  "results": {
    "filesystem": {"loaded": true, "tools": ["Read", "Write", "PatchEdit", "Delete", "Copy", "Move", "SearchFiles", "Grep", "ListUploads"], "already_loaded": false},
    "shell": {"loaded": true, "tools": ["StartShell", "ReadShell", "WriteShell", "InterruptShell", "StopShell"], "already_loaded": false},
    "missing": {"loaded": false, "code": "unknown_toolset", "error": "Unknown toolset: missing"}
  }
}
```

## When to Use
- Before calling a tool that belongs to a toolset not yet loaded in this session.
- When you need to discover what tools a toolset provides.

## Note
The returned tool names are discovery information for all registered members of each toolset; they are not a guarantee that every listed tool is visible or callable in the current Loop. Full schemas become available in subsequent LLM requests only for tools that pass all current Loop filters. The ``core`` toolset is always loaded and cannot be unloaded."""

    # 动态追加当前已注册的工具集名称
    catalog = registry.get_toolset_catalog(
        set(), character_name=character_name, available_only=False,
    ) if registry is not None else []
    if catalog:
        base += "\n\n## Available Toolsets\n"
        for item in catalog:
            description = f": {item.description}" if item.description else ""
            base += f"- {item.name}{description}\n"

    return base


# ── schema 常量 ─────────────────────────────────────────────

_LOAD_TOOLSET_SCHEMA_BASE = {
    "parameters": {
        "type": "object",
        "properties": {
            "names": {
                "type": "array",
                "items": {"type": "string"},
                "description": "List of toolset names to load. Each name must match a registered toolset.",
            },
        },
        "required": ["names"],
    },
}


# ── 注册 ─────────────────────────────────────────────────────

class LoadToolsetTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None), name="LoadToolset", toolset="core",
            schema={**_LOAD_TOOLSET_SCHEMA_BASE, "description": _build_load_toolset_description()},
            danger_level=ToolDangerLevel.safe,
        )

    def schema_overrides_for_actor(self, character_name: str | None) -> dict[str, Any]:
        return {"description": _build_load_toolset_description(_get_registry(), character_name)}

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](output=output_from_data(_handle_load_toolset(execution.arguments, execution.context)))


TOOLSET = BaseToolSet(name="core", tools=(LoadToolsetTool(),))
