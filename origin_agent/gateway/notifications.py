"""Optional WebSocket notifications shared outside endpoint implementations."""

import asyncio
import json
import logging

from fastapi import WebSocket
from starlette.websockets import WebSocketState

from entity.constant import SHUTDOWN_SEND_TIMEOUT_SECONDS
from entity.puretype import Message, MessageType, SubAgentUpdate
from gateway.connection_errors import close_optional_websocket, is_peer_disconnection
from system.expected_errors import split_expected_errors
from interface.frontend_sink import IFrontendSink

logger = logging.getLogger(__name__)


async def send_optional_ws_message(ws: WebSocket, message: Message) -> None:
    payload = message.model_dump_json(exclude_none=True)
    if ws.application_state is WebSocketState.DISCONNECTED:
        return
    try:
        await ws.send_text(payload)
    except BaseException as error:
        expected, unexpected = split_expected_errors(error, is_peer_disconnection)
        if expected is not None:
            logger.info("WebSocket disconnected during notification | session=%s", message.session_id)
        if unexpected is not None:
            raise unexpected


def get_subagent_update_socket(parent_session_id: str) -> WebSocket | None:
    from system.application import Application

    return Application.current().get_system(IFrontendSink).get_ws(parent_session_id)


async def push_subagent_update(
    parent_session_id: str, update: SubAgentUpdate, *, expected_ws: WebSocket,
) -> None:
    if get_subagent_update_socket(parent_session_id) is not expected_ws:
        return
    message = Message(
        type=MessageType.SUBAGENT_UPDATE,
        session_id=parent_session_id,
        result=json.dumps({
            **update.model_dump(mode="json", exclude={"removed"}),
            "_removed": update.removed,
        }, ensure_ascii=False),
    )
    deadline = asyncio.timeout(SHUTDOWN_SEND_TIMEOUT_SECONDS)
    try:
        async with deadline:
            await send_optional_ws_message(expected_ws, message)
    except TimeoutError:
        if not deadline.expired():
            raise
        if get_subagent_update_socket(parent_session_id) is expected_ws:
            await close_optional_websocket(expected_ws, code=1011, reason="Child update send timed out")
