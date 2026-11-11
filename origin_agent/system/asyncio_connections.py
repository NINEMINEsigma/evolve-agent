"""Narrow recovery of CPython's Windows connection-loss cleanup callback."""

from __future__ import annotations

import asyncio
import inspect
import logging
import socket
import sys
from typing import Any

from system.expected_errors import is_connection_loss

logger = logging.getLogger(__name__)


def finish_expected_connection_loss(context: dict[str, Any]) -> bool:
    """Finish interrupted native cleanup, never suppress arbitrary callbacks."""
    error = context.get("exception")
    handle = context.get("handle")
    if sys.platform != "win32" or not is_connection_loss(error) or not isinstance(handle, asyncio.Handle):
        return False

    # CPython没有公开的“完成失败关闭回调”接口。此处为必要的外部兼容边界：
    # 核对真实方法及最内层栈帧，只接管标准库自身的socket关闭失败，不接管
    # protocol.connection_lost内的业务异常，也不修改标准库或重新调用协议回调。
    from asyncio.proactor_events import _ProactorBasePipeTransport

    callback = handle._callback
    if not inspect.ismethod(callback) or callback.__func__ is not _ProactorBasePipeTransport._call_connection_lost:
        return False
    transport = callback.__self__
    if not isinstance(transport, _ProactorBasePipeTransport):
        return False
    traceback = error.__traceback__
    if traceback is None:
        return False
    while traceback.tb_next is not None:
        traceback = traceback.tb_next
    if traceback.tb_frame.f_code is not _ProactorBasePipeTransport._call_connection_lost.__code__:
        return False
    sock = transport._sock
    if not isinstance(sock, socket.socket):
        return False

    sock.close()
    transport._sock = None
    server = transport._server
    if server is not None:
        # CPython各版本的Server._detach分别使用无参或transport参数；仅在此
        # 标准库兼容边界按实际签名选择，不把未知签名伪装为释放成功。
        detach = server._detach
        signature = inspect.signature(detach)
        try:
            signature.bind(transport)
        except TypeError:
            signature.bind()
            detach()
        else:
            detach(transport)
        transport._server = None
    transport._called_connection_lost = True
    logger.warning("Connection lost during Windows socket shutdown; native cleanup completed | error=%s", type(error).__name__)
    return True


def install_connection_loss_handler(loop: asyncio.AbstractEventLoop) -> None:
    """Preserve the main loop's existing exception policy for every other error."""
    previous = loop.get_exception_handler()

    def handler(current: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
        try:
            if finish_expected_connection_loss(context):
                return
        except Exception as cleanup:
            original = context.get("exception")
            failure = cleanup if original is None else BaseExceptionGroup(
                "Windows connection cleanup failed", [original, cleanup],
            )
            context = {**context, "exception": failure}
        if previous is None:
            current.default_exception_handler(context)
        else:
            previous(current, context)

    loop.set_exception_handler(handler)
