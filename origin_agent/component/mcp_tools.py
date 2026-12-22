"""MCP management tool objects discovered through the TOOLSET declaration."""

from __future__ import annotations

from interface.mcp_system import IMCPSystem

from abstract.tools.tool import BaseToolSet, TypedTool, TypedToolExecution, ToolHandlerResult
from entity.puretype import ToolDangerLevel
from util.tool_results import output_from_data

_MCP_REFRESH_SCHEMA = {
    "description": """Hot-reload MCP server connections from the config file.

Re-reads ``mcp_config.json`` and applies a diff against the currently
connected servers:

- **Removed**: servers present in the config before but absent now (or
  explicitly ``enabled: false``) are shut down and their tools deregistered.
- **Added**: servers newly present in the config (including servers that
  failed to connect at startup) are connected and their tools registered.
- **Agent scope**: changing agent_name replaces the server. The refresh is
  shared, but all returned lists and errors are limited to your role.
- **Circuit breaker**: error counts are reset for all affected servers.

No parameters. Returns a JSON object with keys:
``refreshed`` (bool), ``removed`` (list), ``added`` (list),
``failed`` (list of server names that could not be used), ``status`` (list of
server status dicts, where skipped servers carry an ``error`` field),
``cleanup_pending`` (list of server names whose resource release is not yet
confirmed), and
``errors`` (mapping of server name to failure summary).

Use this after editing ``mcp_config.json`` to add, remove, or re-enable
MCP servers without restarting the agent.""",
    "parameters": {"type": "object", "properties": {}},
}


class MCPRefreshTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            name="MCPRefresh",
            state_type=type(None),
            toolset="mcp",
            schema=_MCP_REFRESH_SCHEMA,
            is_async=True,
            danger_level=ToolDangerLevel.safe,
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        return ToolHandlerResult[None](
            output=output_from_data(await execution.context.app.get_system(IMCPSystem).refresh(
                character_name=execution.context.character_name,
            ))
        )


TOOLSET = BaseToolSet(name="mcp", tools=(MCPRefreshTool(),))
