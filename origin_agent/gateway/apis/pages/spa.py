"""Frontend SPA fallback after explicit HTTP endpoints."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response
from entity.constant import (
    GatewayErrorCode, GATEWAY_API_FALLBACK_PRIORITY,
    GATEWAY_BUSINESS_HTTP_PREFIXES, HTTP_NO_CACHE_HEADERS,
)
from gateway.frontend_assets import frontend_dist
from gateway.http_boundary import business_http_error
from interface.api_component import APIComponent
from interface.filesystem import IFileSystem
from util.media_files import guess_file_media_type


class SpaFallbackAPI(APIComponent):
    priority = GATEWAY_API_FALLBACK_PRIORITY

    def display(self, router: APIRouter) -> None:
        router.add_api_route("/{full_path:path}", self.handler, methods=["GET"], name="spa_fallback")

    async def handler(self, full_path: str) -> Response:
        """Serve real dist files or the SPA entry after explicit API routes.

        Reserved business paths return structured 404 instead of a successful SPA.
        A missing frontend entry returns 404.
        """
        path = "/" + full_path
        if any(path == prefix or path.startswith(prefix + "/") for prefix in GATEWAY_BUSINESS_HTTP_PREFIXES):
            raise business_http_error(404, GatewayErrorCode.ROUTE_NOT_FOUND, f"Not found: {full_path}")
        dist = frontend_dist()
        candidate = dist / full_path
        filesystem = self.get_system(IFileSystem)
        if full_path and filesystem.is_file(candidate):
            return FileResponse(str(candidate), media_type=guess_file_media_type(candidate, charset=True), headers=dict(HTTP_NO_CACHE_HEADERS))
        index_html = dist / "index.html"
        if filesystem.exists(index_html):
            return HTMLResponse(filesystem.read_text(index_html, encoding="utf-8"), headers=dict(HTTP_NO_CACHE_HEADERS))
        raise HTTPException(status_code=404, detail=f"Not found: {full_path}")


api = SpaFallbackAPI()
