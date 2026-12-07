"""GatewaySystem：FastAPI/uvicorn/socket 与全部路由后台工作的唯一所有者。"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
import errno
import logging
import socket
from typing import Any, TypeVar

import uvicorn
from fastapi import APIRouter, FastAPI
from gateway.interagent.service import InteragentMCPService
from gateway.lifecycle import GatewayAdmission, GatewayReadyTracker
from gateway.websocket_protocol import SerializedDrainWebSocketProtocol
from system.lifecycle import TaskOwner, close_resources

from interface.api_component import APIComponent
from interface.approval_system import IApprovalSystem
from interface.agentspace_service import IAgentspaceService
from interface.cron_router import ICronRouter
from interface.dynamic_endpoint_system import IDynamicEndpointSystem
from interface.frontend_sink import IFrontendSink
from interface.filesystem import IFileSystem
from interface.gateway_system import IGatewaySystem
from interface.llm_profile_store import ILLMProfileStore
from interface.sandbox import ISandbox
from interface.session_manager import ISessionManager
from interface.session_metadata_service import ISessionMetadataService
from interface.shell_manager import IShellManager
from interface.subagent_orchestrator import ISubAgentOrchestrator
from interface.tool_discovery_system import IToolDiscoverySystem
from entity.constant import (
    GATEWAY_API_FALLBACK_PRIORITY,
    GATEWAY_SHUTDOWN_TIMEOUT_SECONDS,
    GATEWAY_START_TIMEOUT_SECONDS,
    SYSTEM_QUIESCE_TIMEOUT_SECONDS,
)
from system.session_export import SessionExportService
from entity.error import GatewayPortBusyError, LifecycleFailure

logger = logging.getLogger(__name__)

WorkT = TypeVar("WorkT")


def check_port_available(host: str, port: int) -> bool:
    """启动前探测端口是否空闲；bind 竞态仍由 GatewaySystem 处理为启动失败。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
            return True
        except OSError as exc:
            if exc.errno == errno.EADDRINUSE:
                return False
            raise


class _GatewayUvicornServer(uvicorn.Server):
    """禁用自身信号处理并在真实 startup 完成后报告就绪。"""

    def __init__(
        self,
        config: uvicorn.Config,
        ready: GatewayReadyTracker
        ) -> None:
        super().__init__(config)
        self._ready_tracker = ready

    def install_signal_handlers(self) -> None:
        # 进程信号统一由 App 层处理。
        return

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets)
        self._ready_tracker.mark_ready()


class GatewaySystem(IGatewaySystem):
    """最后唤醒、首先注销；History 刷新完成前只封闭输入不关闭输出。"""

    def __init__(self) -> None:
        super().__init__(dependencies=(
            IToolDiscoverySystem, ISessionManager, ISubAgentOrchestrator,
            IDynamicEndpointSystem, IFrontendSink, IAgentspaceService, IApprovalSystem,
            ILLMProfileStore, ISessionMetadataService, ICronRouter, IShellManager, ISandbox, IFileSystem,
        ))
        self._admission: GatewayAdmission | None = None
        self._ready = GatewayReadyTracker()
        self._owner: TaskOwner | None = None
        self._app: FastAPI | None = None
        self._server: _GatewayUvicornServer | None = None
        self._serve_task: asyncio.Task[None] | None = None
        self._socket: socket.socket | None = None
        self._session_exports: SessionExportService | None = None
        self._interagent_mcp: InteragentMCPService | None = None
        self._api_assembly_started: bool = False

    # -- 唤醒期入口（P22 装配前由 virtual_awake 使用）--

    @property
    def session_exports(self) -> SessionExportService:
        if self._session_exports is None:
            raise LifecycleFailure("Session export service has not been awakened")
        return self._session_exports

    @property
    def interagent_mcp(self) -> InteragentMCPService:
        if self._interagent_mcp is None:
            raise LifecycleFailure("Interagent MCP service has not been awakened")
        return self._interagent_mcp

    @property
    def fastapi_app(self) -> FastAPI:
        if self._app is None:
            raise LifecycleFailure("GatewaySystem has not built its FastAPI application")
        return self._app

    @property
    def admission(self) -> GatewayAdmission:
        if self._admission is None:
            raise LifecycleFailure("GatewaySystem has not been awakened")
        return self._admission

    @property
    def ready_tracker(self) -> GatewayReadyTracker:
        return self._ready

    @property
    def task_owner(self) -> TaskOwner:
        if self._owner is None:
            raise LifecycleFailure("GatewaySystem has not been awakened")
        return self._owner

    def display_apis(self, router: APIRouter) -> None:
        """Discover once, assemble every endpoint, then display ordered routes."""
        # 唤醒期间不反查尚未awake的Gateway槽位，也不在模块导入时装配组件。
        if self._api_assembly_started or any(
            isinstance(component, APIComponent) for component in self.system_components
        ):
            raise RuntimeError("Gateway API assembly has already started")
        self._api_assembly_started = True

        from abstract.discovery import StrictDiscovery
        import gateway.apis as api_package
        from gateway.api_routes import validate_api_routes

        components = StrictDiscovery().collect_vars_from_discover_package(
            api_package, typen=APIComponent,
        )
        if not components:
            raise RuntimeError("Gateway discovery found no API components")
        fallback_count = 0
        for component in components:
            if type(component.priority) is not int:
                raise TypeError(f"API component priority must be an integer: {component.name}")
            if component.priority > GATEWAY_API_FALLBACK_PRIORITY:
                raise ValueError(f"API component priority exceeds the fallback boundary: {component.name}")
            if component.priority == GATEWAY_API_FALLBACK_PRIORITY:
                fallback_count += 1
        if fallback_count != 1:
            raise ValueError("Gateway requires exactly one terminal-priority API component")
        # 稳定排序保留同优先级的发现次序；末尾声明是本应用策略，不属于通用发现器。
        components.sort(key=lambda component: component.priority)
        for component in components:
            self.add_component(component)
        for component in components:
            component.display(router)
        validate_api_routes(router)
        logger.info(
            "Gateway API assembly complete: %d components, %d routes",
            len(components), len(router.routes),
        )

    def spawn_work(
        self,
        coro: Coroutine[Any, Any, WorkT],
        *,
        name: str
        ) -> asyncio.Task[WorkT]:
        """登记路由启动的后台任务；输入登记必须在创建本任务之前完成。"""
        return self.task_owner.create(coro, name=name)

    async def virtual_awake(self) -> None:
        runtime = self.runtime
        try:
            self._admission = GatewayAdmission(runtime)
            self._owner = TaskOwner("gateway", runtime.record_failure)
            self._session_exports = SessionExportService(
                runtime, self.get_system(ISessionManager), self.get_system(ISandbox),
                self.get_system(IAgentspaceService).visual_resources,
            )
            self._interagent_mcp = InteragentMCPService(self)
            await self._start()
        except BaseException as original:
            try:
                await self.prepare_failed_startup()
            except BaseException as cleanup:
                raise BaseExceptionGroup(
                    "Gateway startup and cleanup failed", [original, cleanup],
                ) from None
            raise

    async def virtual_prepare_failed_startup(self) -> None:
        await self._release_startup_resources()

    async def _start(self) -> None:
        from gateway.server import build_router_app

        runtime = self.runtime
        ctx = runtime.context
        if not check_port_available(ctx.gateway_host, ctx.gateway_port):
            raise GatewayPortBusyError(
                f"Gateway port {ctx.gateway_port} on {ctx.gateway_host} is already in use"
            )
        self._app = build_router_app(self)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((ctx.gateway_host, ctx.gateway_port))
            sock.listen(socket.SOMAXCONN)
            sock.setblocking(False)
            sock.set_inheritable(False)
        except BaseException:
            sock.close()
            raise
        self._socket = sock
        config = uvicorn.Config(
            app=self._app,
            proxy_headers=False,
            log_level="warning",
            ws=SerializedDrainWebSocketProtocol,
            ws_max_size=100 * 1024 * 1024,  # 100MB — 容纳大视频 base64
        )
        self._server = _GatewayUvicornServer(config, self._ready)
        self._serve_task = asyncio.create_task(
            self._server.serve(sockets=[sock]), name="gateway-uvicorn-serve",
        )
        wait_ready = asyncio.create_task(self._ready.wait_ready(), name="gateway-ready-wait")
        try:
            done, _ = await asyncio.wait(
                {wait_ready, self._serve_task},
                timeout=GATEWAY_START_TIMEOUT_SECONDS,
                return_when=asyncio.FIRST_COMPLETED,
            )
        finally:
            if not wait_ready.done():
                wait_ready.cancel()
                await asyncio.gather(wait_ready, return_exceptions=True)
        if self._serve_task in done:
            # serve 在 ready 前结束：启动失败，传播真实异常。
            self._serve_task.result()
            raise LifecycleFailure("Gateway server exited before becoming ready")
        if not self._ready.ready:
            raise LifecycleFailure(
                f"Gateway did not finish startup within {GATEWAY_START_TIMEOUT_SECONDS}s"
            )
        logger.info(
            f"Webpage http://localhost:{ctx.gateway_port}",
        )
        logger.info(
            "Gateway listening on http://%s:%d (ws /ws/chat)",
            ctx.gateway_host, ctx.gateway_port,
        )

    async def _release_startup_resources(self) -> None:
        """半初始化失败的资源回收；不恢复业务状态。"""
        async def stop_serve() -> None:
            server, task = self._server, self._serve_task
            if task is None:
                return
            if server is not None:
                server.should_exit = True
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            self._server = None
            self._serve_task = None

        async def close_socket() -> None:
            sock = self._socket
            if sock is not None:
                await asyncio.to_thread(sock.close)
                self._socket = None

        async def close_owner() -> None:
            if self._owner is not None and not self._owner.is_idle:
                await self._owner.cancel_and_wait(timeout=SYSTEM_QUIESCE_TIMEOUT_SECONDS)

        async def close_exports() -> None:
            if self._session_exports is not None:
                await self._session_exports.close()
                self._session_exports = None

        await close_resources((stop_serve, close_socket, close_owner, close_exports))
        self._interagent_mcp = None

    # -- P3 关闭阶段接口 --

    def stop_accepting(self) -> None:
        """封闭新业务与 WS 输入；既有输出连接保留到 History 刷新完成。"""
        self.admission.stop_accepting()

    async def cancel_background_work(self) -> None:
        """取消自动标题、恢复、路由后台工作；连接与发送任务不受影响。"""
        await self.task_owner.cancel_and_wait(timeout=SYSTEM_QUIESCE_TIMEOUT_SECONDS)

    async def stop_server(self) -> None:
        """结束 SSE/WS、uvicorn 与套接字；任务终局必须确认，失败上抛。"""
        server = self._server
        serve_task = self._serve_task

        async def stop_serve() -> None:
            if serve_task is None:
                return
            if server is not None:
                server.should_exit = True
            done, _ = await asyncio.wait(
                {serve_task}, timeout=GATEWAY_SHUTDOWN_TIMEOUT_SECONDS,
            )
            if not done:
                logger.warning("Gateway server cleanup is still pending")
                return
            if not serve_task.cancelled():
                error = serve_task.exception()
                if error is not None:
                    raise error
            self._server = None
            self._serve_task = None

        async def close_socket() -> None:
            sock = self._socket
            if sock is not None:
                await asyncio.to_thread(sock.close)
                self._socket = None

        await close_resources((stop_serve, close_socket))

    async def virtual_prepare_shutdown(self) -> None:
        self.stop_accepting()
        await self.stop_server()
        serve_task = self._serve_task
        if serve_task is not None:
            await asyncio.shield(serve_task)
            self._serve_task = None
            self._server = None
        if not self.task_owner.is_idle:
            raise LifecycleFailure("Gateway requests have not finished before removal")
        if self._session_exports is not None:
            await self._session_exports.close()
            self._session_exports = None
        self._interagent_mcp = None
