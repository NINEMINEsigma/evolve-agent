"""Services and request origin for one MCP invocation."""

from pydantic import BaseModel, ConfigDict
from starlette.requests import Request

from entity.puretype import DynamicEndpointInfo, InteragentEndpoint
from interface.dynamic_endpoint_system import IDynamicEndpointSystem
from interface.gateway_system import IGatewaySystem
from interface.session_manager import ISessionManager
from util.dynamic_endpoint_urls import build_dynamic_endpoint_path


class InteragentToolContext(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True)

    request: Request
    gateway: IGatewaySystem

    @property
    def session_manager(self) -> ISessionManager:
        return self.gateway.get_system(ISessionManager)

    @property
    def dynamic_endpoints(self) -> IDynamicEndpointSystem:
        return self.gateway.get_system(IDynamicEndpointSystem)

    @property
    def request_origin(self) -> str:
        url = self.request.url
        return f"{url.scheme}://{url.netloc}"

    def project_endpoint(self, info: DynamicEndpointInfo) -> InteragentEndpoint:
        url = build_dynamic_endpoint_path(info.session_id, info.agent_name, info.name)
        return InteragentEndpoint(
            session_id=info.session_id, agent_name=info.agent_name, name=info.name,
            created_at=info.created_at, url=url, absolute_url=self.request_origin + url,
        )
