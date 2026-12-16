"""Locate the runtime MCP file without adding a file access endpoint."""

import unicodedata

from fastapi import APIRouter, Response

from entity.constant import AGENTSPACE_TRASH_DIR_NAME, GatewayErrorCode
from entity.puretype import MCPConfigLocation
from gateway.http_boundary import business_http_error, require_business_http
from interface.agentspace_service import IAgentspaceService
from interface.api_component import APIComponent
from interface.filesystem import IFileSystem
from interface.runtime_system import IRuntimeSystem


class MCPConfigLocationAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route(
            "/api/mcp/config-location", self.handler, methods=["GET"],
            name="get_mcp_config_location", response_model=MCPConfigLocation,
        )

    async def handler(self, response: Response) -> MCPConfigLocation:
        require_business_http(self.gateway.admission)
        path = self.get_system(IRuntimeSystem).context.mcp_config_path
        if path:
            root = self.get_system(IAgentspaceService).root
            target = self.get_system(IFileSystem).resolve(path)
            if target != root and target.is_relative_to(root):
                relative = target.relative_to(root).as_posix()
                if (
                    unicodedata.is_normalized("NFC", relative)
                    and "\\" not in relative and ":" not in relative
                    and relative.split("/", 1)[0].casefold() != AGENTSPACE_TRASH_DIR_NAME.casefold()
                ):
                    response.headers["Cache-Control"] = "no-store"
                    return MCPConfigLocation(path=relative)
        raise business_http_error(
            404, GatewayErrorCode.MCP_CONFIG_NOT_EDITABLE,
            "No MCP configuration file is located inside Agentspace",
        )


api = MCPConfigLocationAPI()
