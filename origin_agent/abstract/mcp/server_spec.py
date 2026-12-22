"""Server identity independent of connection settings and array order."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel, ConfigDict


class MCPServerSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    agent_name: str | None
    config: dict[str, Any]

    @property
    def display_name(self) -> str:
        return self.name if self.agent_name is None else f"{self.name} [agent={self.agent_name}]"

    @property
    def key(self) -> str:
        # 角色键同时用作 OAuth 文件名，不能按截断或清洗后的角色名合并。
        prefix = "ea-role-"
        if self.agent_name is None:
            # 与 OAuth 对全局名称的文件名处理一致，排除清洗后落入保留范围的名称。
            from .oauth import token_filename_stem
            if token_filename_stem(self.name).casefold().startswith(prefix):
                raise ValueError(f"Reserved MCP server prefix: {prefix}")
            return self.name
        identity = json.dumps([self.name, self.agent_name], separators=(",", ":"))
        return prefix + hashlib.sha256(identity.encode("ascii")).hexdigest()

    def visible_to(self, character_name: str | None) -> bool:
        return self.agent_name is None or self.agent_name == character_name

    @classmethod
    def expand(cls, name: str, value: Any) -> list[MCPServerSpec]:
        """Reject ambiguous ownership before starting any instance of this name."""
        if not name.strip() or name != name.strip():
            raise ValueError("MCP server names must be nonempty and trimmed")
        grouped = isinstance(value, list)
        entries = value if grouped else [value]
        if not entries:
            raise ValueError("MCP server groups must not be empty")
        specs: list[MCPServerSpec] = []
        owners: set[str] = set()
        for config in entries:
            if not isinstance(config, dict):
                raise TypeError("MCP server entry must be an object")
            owner = config.get("agent_name")
            if grouped or "agent_name" in config:
                if not isinstance(owner, str) or not owner or owner != owner.strip():
                    raise ValueError("Each scoped server requires a nonempty, trimmed agent_name")
                if owner in owners:
                    raise ValueError("Duplicate agent_name for the same MCP server")
                owners.add(owner)
            specs.append(cls(name=name, agent_name=owner, config=config))
        return specs
