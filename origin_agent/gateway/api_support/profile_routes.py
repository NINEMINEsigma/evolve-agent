"""Keep sensitive Profile input out of request validation responses."""

from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response

from gateway.http_boundary import GatewayAPIRoute


class ProfileConfigurationRoute(GatewayAPIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()

        async def route(request: Request) -> Response:
            try:
                return await original(request)
            except RequestValidationError as exc:
                errors = [
                    {
                        "loc": error["loc"],
                        "type": error["type"],
                        "msg": "Invalid profile request field",
                    }
                    for error in exc.errors()
                ]
                raise RequestValidationError(errors) from None

        return route
