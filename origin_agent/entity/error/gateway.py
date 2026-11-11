"""Gateway-layer business exceptions."""

from .system import LifecycleFailure


class SessionAccessError(ValueError):
    """An expected refusal to access or restore an indexed main session."""

    def __init__(self, code: str, session_id: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.session_id = session_id


class SessionOperationError(ValueError):
    """An expected refusal shared by HTTP and interagent session operations."""

    def __init__(
        self, code: str, message: str, *, session_id: str | None = None,
        sources: list[str] | None = None, profile_name: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.session_id = session_id
        self.sources = list(sources) if sources is not None else None
        self.profile_name = profile_name


class SessionArchiveEffectsError(LifecycleFailure):
    """The archive index committed before endpoint effects failed."""

    def __init__(
        self,
        session_id: str,
        successor_session_id: str | None,
        cause: BaseException,
    ) -> None:
        super().__init__(f"Session archive committed but endpoint effects failed: {session_id}")
        self.session_id = session_id
        self.successor_session_id = successor_session_id
        self.cause = cause
        self.__cause__ = cause


class GatewayPortBusyError(RuntimeError):
    """启动前端口已被占用的明确业务拒绝；调用方按普通停止处理。"""


class AgentspaceSendTimeout(TimeoutError):
    """Per-event send timeout for a slow agentspace WebSocket consumer."""


class AgentspaceConnectionClosed(Exception):
    """聊天 WebSocket 对端已断开：连接级例常结束，不作为应用级失败上报。

    由传输层发送回调在发现连接已关闭（或发送时收到对端断开）时抛出，
    转发循环原样传播。与 `AgentspaceSendTimeout` 的区别是对端已不存在，
    无需也不能再发送 1011 关闭帧。
    """
