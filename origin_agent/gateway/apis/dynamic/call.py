"""Registered dynamic endpoint message delivery."""

import json
import logging
from fastapi import APIRouter, Request
from fastapi.responses import Response
from entity.constant import DYNAMIC_ENDPOINT_SOURCE, GatewayErrorCode
from entity.error import LifecycleFailure
from entity.puretype import DynamicEndpointRequest
from gateway.api_support.sessions import require_writable_session, require_writable_session_loop
from gateway.dynamic_input import prepare_dynamic_input
from gateway.http_boundary import business_http_error, require_business_http
from interface.api_component import APIComponent
from interface.dynamic_endpoint_system import IDynamicEndpointSystem
from interface.session_manager import ISessionManager

logger = logging.getLogger(__name__)


class DynamicEndpointAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route("/dynamic/{session_id}/{agent_name}/{endpoint_name}", self.handler, methods=["POST"], name="dynamic_endpoint_handler")

    async def handler(
        self, request: Request, session_id: str, agent_name: str, endpoint_name: str,
        payload: DynamicEndpointRequest,
    ) -> Response:
        """Queue an input visible to the Agent that owns the endpoint."""
        prepared = prepare_dynamic_input(payload, request, endpoint_name)
        manager = self.get_system(ISessionManager)
        require_writable_session(manager, session_id)
        identity_details = {
            "session_id": session_id, "agent_name": agent_name, "endpoint_name": endpoint_name,
        }
        info = self.get_system(IDynamicEndpointSystem).lookup_endpoint(session_id, agent_name, endpoint_name)
        if info is None:
            raise business_http_error(
                404, GatewayErrorCode.DYNAMIC_ENDPOINT_NOT_FOUND,
                "Dynamic endpoint not found for this session and Agent",
                details={
                    **identity_details,
                    "hint": "Use the encoded URL returned by RegisterDynamicEndpoint or ListDynamicEndpoints without encoding it again.",
                },
            )
        loop = require_writable_session_loop(manager, session_id)
        if not loop.can_respond_as(agent_name):
            raise business_http_error(
                409, GatewayErrorCode.DYNAMIC_ENDPOINT_TARGET_UNAVAILABLE,
                "The registered Agent is unavailable in this session",
                details=identity_details,
            )
        queue = loop.loop.message_queue
        if queue is None:
            raise LifecycleFailure("Dynamic endpoint delivery requires a main-session input queue")
        require_business_http(self.gateway.admission)
        from entry.input_terminal import build_queued_input
        loop.loop.input_terminal.publish(build_queued_input(
            prepared.content,
            character_name=prepared.character_name,
            source=DYNAMIC_ENDPOINT_SOURCE,
            visible_characters=[agent_name],
            response_characters=[agent_name],
        ))
        logger.info("Dynamic endpoint triggered | endpoint=%s session=%s agent=%s used=%s", endpoint_name, session_id, agent_name, prepared.used)
        return Response(json.dumps({
            "delivered": True, "queued": True, "endpoint_name": endpoint_name,
            "session_id": session_id, "agent_name": agent_name, "used": prepared.used,
            "message": "Input accepted into the target queue; HTTP 202 does not confirm consumption.",
        }, ensure_ascii=False), media_type="application/json", status_code=202)


api = DynamicEndpointAPI()
