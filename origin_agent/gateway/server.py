"""Construct the Gateway HTTP application; endpoint components live in apis."""

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import Response

from gateway.frontend_assets import compute_build_hash, frontend_dist
from gateway.http_boundary import (
    GatewayAdmissionMiddleware, GatewayAPIRoute, handle_http_exception,
)
from interface.filesystem import IFileSystem
from interface.gateway_system import IGatewaySystem
from util.media_files import guess_file_media_type

logger = logging.getLogger(__name__)


class FrontendStaticFiles(StaticFiles):
    """Use the shared file MIME inference for static assets."""

    def file_response(self, *args, **kwargs) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Content-Type"] = guess_file_media_type(response.path, charset=True)
        return response


def build_router_app(gateway: IGatewaySystem) -> FastAPI:
    """Build one application using its already-bound, not-yet-awake owner."""
    @asynccontextmanager
    async def lifespan(_application: FastAPI):
        async with gateway.interagent_mcp.lifespan():
            yield

    application = FastAPI(title="Evolve Agent Gateway", lifespan=lifespan)
    application.add_exception_handler(HTTPException, handle_http_exception)
    application.add_middleware(GatewayAdmissionMiddleware, admission=gateway.admission)
    router = APIRouter(route_class=GatewayAPIRoute)
    gateway.display_apis(router)
    application.include_router(router)
    application.state.build_hash = compute_build_hash()
    dist = frontend_dist()
    filesystem = gateway.get_system(IFileSystem)
    if filesystem.is_dir(dist):
        assets_dir = dist / "assets"
        if filesystem.is_dir(assets_dir):
            # 保留原include_router之后的挂载顺序与静态响应语义。
            application.mount("/assets", FrontendStaticFiles(directory=str(assets_dir)), name="assets")
        logger.info(
            "Frontend dist found at %s (build=%s)",
            dist, application.state.build_hash or "unknown",
        )
    return application
