"""HTTP translation for explicit goal business rejections."""

from collections.abc import Iterator
from contextlib import contextmanager

from entity.constant import GatewayErrorCode
from entity.error import SessionGoalsRequestError
from gateway.http_boundary import business_http_error


@contextmanager
def goal_http_errors() -> Iterator[None]:
    try:
        yield
    except SessionGoalsRequestError as error:
        if error.code in (GatewayErrorCode.SESSION_NOT_FOUND, GatewayErrorCode.GOAL_NOT_FOUND, GatewayErrorCode.GOAL_TODO_NOT_FOUND):
            status = 404
        elif error.code in (GatewayErrorCode.SESSION_ARCHIVED, GatewayErrorCode.GOAL_ACTOR_FORBIDDEN):
            status = 403
        elif error.code == GatewayErrorCode.GOAL_INVALID_REQUEST:
            status = 422
        else:
            status = 409
        raise business_http_error(status, error.code, str(error),
                                  details={"current_revision": error.current_revision}) from error
