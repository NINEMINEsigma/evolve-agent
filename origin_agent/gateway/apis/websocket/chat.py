"""Chat WebSocket connection lifecycle."""

import asyncio
import json
import logging
from collections.abc import Callable, Coroutine
from typing import Any
from urllib.parse import parse_qs
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, WebSocketException
from pydantic import ValidationError
from entity.constant import GatewayErrorCode, WEBSOCKET_CLOSE_SESSION_DELETED
from entity.error import AgentspaceConnectionClosed, ApplicationStoppingError, SessionAccessError
from entity.puretype import AgentspaceEvent, ClientInfo
from gateway.chat import Message, MessageType
from gateway.connection_errors import (
    close_optional_websocket,
    is_websocket_after_close,
    websocket_disconnected,
)
from gateway.message_router import MessageRouter
from gateway.agentspace_event_bridge import attach_agentspace_events, detach_agentspace_events
from interface.api_component import APIComponent
from interface.agentspace_service import IAgentspaceService
from interface.approval_system import IApprovalSystem
from interface.frontend_sink import IFrontendSink
from interface.session_manager import ISessionManager
from system.expected_errors import is_connection_loss, split_expected_errors

logger = logging.getLogger(__name__)


async def _send_approval_mode_state(ws: WebSocket, session_id: str) -> None:
    """Send the authoritative session approval mode to this connection."""
    from system.approval import ApprovalMode, get_approval_mode
    mode = get_approval_mode(session_id)
    await ws.send_text(Message(
        type=MessageType.HANDSFREE_MODE, session_id=session_id,
        handsfree_mode=mode == ApprovalMode.HANDSFREE, approval_mode=mode.value,
    ).model_dump_json(exclude_none=True))


async def _send_agentspace_ws_event(ws: WebSocket, session_id: str, event: AgentspaceEvent) -> None:
    """Serialize a typed Agentspace event at the WebSocket boundary."""
    if websocket_disconnected(ws):
        raise AgentspaceConnectionClosed(f"agentspace connection closed | session={session_id}")

    payload = Message(
        type=MessageType.AGENTSPACE_EVENT, session_id=session_id, agentspace_event=event,
    ).model_dump_json(exclude_none=True)
    try:
        await ws.send_text(payload)
    except BaseException as error:
        _, unexpected = split_expected_errors(
            error, lambda item: isinstance(item, WebSocketDisconnect)
            or is_connection_loss(item)
            or is_websocket_after_close(item, operation="send"),
        )
        if unexpected is error:
            raise
        if unexpected is not None:
            raise unexpected
        raise AgentspaceConnectionClosed(
            f"agentspace send failed on closed connection | session={session_id}"
        ) from error


class ChatWebSocketAPI(APIComponent):
    def display(self, router: APIRouter) -> None:
        router.add_api_websocket_route("/ws/chat", self.handler, name="ws_chat")

    async def handler(self, ws: WebSocket) -> None:
        """Receive user messages, route them to Agent Loops and deliver replies."""
        gateway = self.gateway
        try:
            with gateway.admission.admit_connection():
                pass
        except ApplicationStoppingError:
            logger.info("WebSocket rejected (application shutting down)")
            raise WebSocketException(code=1001, reason="shutting_down")
        qs: dict[str, list[str]] = parse_qs(ws.scope.get("query_string", b"").decode())
        resume: str | None = qs.get("resume", [None])[0]
        conn_token: str | None = qs.get("conn_token", [None])[0]
        manager = self.get_system(ISessionManager)
        if resume:
            if manager.is_session_deleting(resume):
                logger.info("WebSocket rejected (session deleting) | session=%s", resume)
                raise WebSocketException(code=WEBSOCKET_CLOSE_SESSION_DELETED, reason="session_deleted")
            if not manager.exists(resume):
                manager.load_from_disk()
            if not manager.exists(resume) or manager.is_session_deleting(resume):
                logger.info("WebSocket rejected (session missing) | session=%s", resume)
                raise WebSocketException(code=WEBSOCKET_CLOSE_SESSION_DELETED, reason="session_deleted")
            sid = resume
        else:
            sid = manager.create()
        sink = self.get_system(IFrontendSink)
        if sink.is_session_occupied(sid, conn_token):
            logger.info("WebSocket rejected (session locked) | session=%s", sid)
            raise WebSocketException(code=4001, reason="session_locked")
        await ws.accept()
        if manager.is_session_deleting(sid) or not manager.exists(sid):
            logger.info("WebSocket closed after accept (session deleted) | session=%s", sid)
            await ws.close(code=WEBSOCKET_CLOSE_SESSION_DELETED, reason="session_deleted")
            return
        try:
            sink.register_ws(sid, ws, conn_token or "")
        except ApplicationStoppingError:
            await ws.close(code=1001, reason="shutting_down")
            return
        logger.info("WebSocket connected | session=%s", sid)
        agentspace_subscription_id: str | None = None
        agentspace_event_task: asyncio.Task[None] | None = None
        try:
            client_ip = ws.client.host if ws.client else ""
            if client_ip:
                existing = manager.get_client_info(sid)
                manager.set_client_info(sid, existing.model_copy(update={"client_ip": client_ip}) if existing else ClientInfo(client_ip=client_ip))
            try:
                manager.ensure_session_loop(sid)
            except SessionAccessError as error:
                code = WEBSOCKET_CLOSE_SESSION_DELETED if error.code == GatewayErrorCode.SESSION_NOT_FOUND else 1008
                await ws.close(code=code, reason=error.code)
                return
            await ws.send_text(json.dumps(Message(type=MessageType.SYSTEM, session_id=sid, content="Connected to Evolve Agent").model_dump(exclude_none=True), ensure_ascii=False))
            build_hash: str = ws.app.state.build_hash
            if build_hash:
                await ws.send_text(json.dumps(Message(type=MessageType.SYSTEM, session_id=sid, content=json.dumps({"build_hash": build_hash})).model_dump(exclude_none=True), ensure_ascii=False))
            state = self.get_system(IApprovalSystem).backend_manager.get_state()
            await ws.send_text(Message(type=MessageType.SYSTEM, session_id=sid, content=json.dumps({"server_info": {
                "approval_model_name": state.profile_name or "", "approval_model_available": state.available,
            }})).model_dump_json(exclude_none=True))
            await _send_approval_mode_state(ws, sid)
            loop = manager.get_loop(sid)
            if loop is not None:
                agents_info: list[str] | None = []
                from entry.multi_agent_loop import MultiAgentLoop
                if isinstance(loop, MultiAgentLoop):
                    agents_info = list(loop.get_agents().keys())
                await sink.emit_main_agent_identity(sid, loop.main_agent_identity, agents=agents_info)
                # 身份发送可能等待；重新确认当前Loop，不能用旧名单覆盖模式替换通知。
                current_loop = manager.get_loop(sid)
                history_loop = current_loop if current_loop is not None else loop
                agents_info = None
                if current_loop is not None:
                    agents_info = list(current_loop.get_agents().keys()) if isinstance(current_loop, MultiAgentLoop) else []
                history_payload = json.dumps(Message(
                    type=MessageType.HISTORY_SYNC, session_id=sid,
                    history_count=history_loop.loop.history.count,
                    processing=current_loop.is_active() if current_loop is not None else False,
                    usage=history_loop.get_usage_snapshot(),
                    agents=agents_info,
                ).model_dump(exclude_none=True), ensure_ascii=False)
                await ws.send_text(history_payload)
            agentspace_service = self.get_system(IAgentspaceService)

            async def _send_current_agentspace_event(event: AgentspaceEvent) -> None:
                await _send_agentspace_ws_event(ws, sid, event)

            def _start_agentspace_forwarder(
                factory: Callable[[], Coroutine[Any, Any, None]], name: str,
            ) -> asyncio.Task[None]:
                gateway.admission.require_open_connection()
                return gateway.spawn_work(factory(), name=name)

            failure_close_requested = False

            def _schedule_agentspace_failure_close() -> None:
                nonlocal failure_close_requested
                if failure_close_requested or websocket_disconnected(ws):
                    return
                failure_close_requested = True
                try:
                    gateway.admission.require_open_connection()
                except ApplicationStoppingError:
                    logger.debug("Gateway closing; skip agentspace failure close | session=%s", sid)
                    return
                gateway.spawn_work(
                    close_optional_websocket(ws, code=1011, reason="agentspace_event_forward_failed"),
                    name=f"agentspace-ws-close-{sid[:8]}",
                )

            def _on_agentspace_send_timeout() -> None:
                logger.warning("Agentspace WebSocket send timeout; evicting slow connection | session=%s", sid)
                _schedule_agentspace_failure_close()

            def _close_on_agentspace_failure(task: asyncio.Task[None]) -> None:
                if task.cancelled():
                    return
                failure = task.exception()
                if failure is None:
                    return
                logger.error(
                    "Agentspace WebSocket forwarding failed | session=%s", sid,
                    exc_info=(type(failure), failure, failure.__traceback__),
                )
                try:
                    _schedule_agentspace_failure_close()
                except Exception as error:
                    gateway.runtime.record_failure(error)

            try:
                agentspace_subscription_id, agentspace_event_task = await attach_agentspace_events(
                    agentspace_service,
                    _send_current_agentspace_event,
                    connection_label=conn_token or sid,
                    on_send_timeout=_on_agentspace_send_timeout,
                    start_forwarder=_start_agentspace_forwarder,
                )
            except ApplicationStoppingError:
                await close_optional_websocket(ws, code=1001, reason="shutting_down")
                return
            agentspace_event_task.add_done_callback(_close_on_agentspace_failure)
            message_router = MessageRouter(ws, sid, conn_token=conn_token or "")
            message_router.bind_round_done_callback()
            while True:
                raw = await ws.receive_text()
                try:
                    gateway.admission.require_open_connection()
                except ApplicationStoppingError:
                    await ws.close(code=1001, reason="shutting_down")
                    return
                try:
                    msg = Message.model_validate_json(raw)
                except ValidationError as exc:
                    await ws.send_text(json.dumps(Message(type=MessageType.ERROR, session_id=sid, message=f"Invalid message: {exc}").model_dump(exclude_none=True), ensure_ascii=False))
                    continue
                ok = await message_router.route(msg)
                if not ok:
                    return
                sid = message_router.sid
        except (WebSocketDisconnect, ConnectionResetError, ConnectionAbortedError, BrokenPipeError, AgentspaceConnectionClosed):
            logger.info("WebSocket disconnected | session=%s", sid)
        except asyncio.CancelledError:
            logger.debug("WebSocket handler cancelled for session=%s (server shutting down)", sid)
            raise
        finally:
            try:
                await detach_agentspace_events(self.get_system(IAgentspaceService), agentspace_subscription_id, agentspace_event_task)
            finally:
                sink = self.get_system(IFrontendSink)
                # 旧连接不得释放已接管的新连接及其交互。
                if sink.get_ws(sid) is ws:
                    sink.unregister_ws(sid)


api = ChatWebSocketAPI()
