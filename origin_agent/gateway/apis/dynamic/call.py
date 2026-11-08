"""Registered dynamic endpoint message delivery."""

import json
import logging
from fastapi import APIRouter
from fastapi.responses import Response
from entity.constant import DYNAMIC_ENDPOINT_SOURCE, GatewayErrorCode, SYSTEM_CHARACTER_NAME
from entity.error import LifecycleFailure
from entity.puretype import DynamicEndpointRequest, MessageContent
from entry.agent_support.multimodal import validate_content_blocks
from gateway.api_support.sessions import require_session_loop, require_writable_session
from gateway.http_boundary import business_http_error, raise_request_validation, require_business_http
from interface.api_component import APIComponent
from interface.dynamic_endpoint_system import IDynamicEndpointSystem
from interface.session_manager import ISessionManager

logger = logging.getLogger(__name__)


class DynamicEndpointAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_route("/dynamic/{session_id}/{agent_name}/{endpoint_name}", self.handler, methods=["POST"], name="dynamic_endpoint_handler")

    async def handler(self, session_id: str, agent_name: str, endpoint_name: str, payload: DynamicEndpointRequest) -> Response:
        """Deliver a registered endpoint callback as an Agent-private system message.

        Content accepts text or ordered multimodal blocks, and takes precedence over
        message; empty arrays, blank text, and text-only blank blocks fall back to
        message. Blocks retain their order behind a separate endpoint-prefix text
        block. Empty input and invalid media fields receive standard 422 before
        queue acceptance.
        """
        raw_content = payload.content
        message = payload.message
        raw_blocks = None
        has_content = False
        if isinstance(raw_content, list):
            raw_blocks = [block.model_dump(mode="json") for block in raw_content]
            error = validate_content_blocks(raw_blocks)
            if error is not None:
                raise_request_validation(error, location=("body", "content"))
            has_content = any(
                block.type != "text" or bool(block.text.strip())
                for block in raw_content
            )
        elif isinstance(raw_content, str):
            has_content = bool(raw_content.strip())
        if not has_content and not message.strip():
            raise_request_validation(
                "Either 'content' or 'message' must contain non-blank text or valid media",
                location=("body",),
            )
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
        content: MessageContent
        used: str
        if not has_content:
            content = f"[dynamic-endpoint] {endpoint_name}\n{message}"
            used = "message"
        elif isinstance(raw_content, list):
            assert raw_blocks is not None
            content = [{"type": "text", "text": f"[dynamic-endpoint] {endpoint_name}\n"}] + raw_blocks
            used = "content"
            logger.info("Dynamic endpoint content blocks | endpoint=%s types=%s", endpoint_name, [block.type for block in raw_content])
        else:
            content = f"[dynamic-endpoint] {endpoint_name}\n{raw_content}"
            used = "content"
        manager = self.get_system(ISessionManager)
        require_writable_session(manager, session_id)
        loop = require_session_loop(manager, session_id)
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
        queue.push(
            content, character_name=SYSTEM_CHARACTER_NAME, source=DYNAMIC_ENDPOINT_SOURCE,
            visible_characters=[agent_name], response_characters=[agent_name],
        )
        logger.info("Dynamic endpoint triggered | endpoint=%s session=%s agent=%s used=%s", endpoint_name, session_id, agent_name, used)
        return Response(json.dumps({
            "delivered": True, "queued": True, "endpoint_name": endpoint_name,
            "session_id": session_id, "agent_name": agent_name, "used": used,
            "message": "Input accepted into the target queue; HTTP 202 does not confirm consumption.",
        }, ensure_ascii=False), media_type="application/json", status_code=202)


api = DynamicEndpointAPI()
