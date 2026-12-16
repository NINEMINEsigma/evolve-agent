class UnsupportedModalityError(RuntimeError):
    """LLM 客户端无法忠实表达输入多模态内容块。"""


class LLMEmptyResponseError(RuntimeError):
    """LLM 空响应重试耗尽，或只有未完成工具增量而没有有效响应。"""


class LLMAPIStatusError(RuntimeError):
    """Provider HTTP failure with structured diagnostics and a chained SDK cause."""

    def __init__(
        self,
        message: str,
        status_code: int,
        *,
        request_id: str | None = None,
        provider_code: str | None = None,
        provider_type: str | None = None,
        param: str | None = None,
        provider_message: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.request_id = request_id
        self.provider_code = provider_code
        self.provider_type = provider_type
        self.param = param
        self.provider_message = provider_message


class LLMStreamInterrupted(Exception):
    """A retryable SDK stream interruption; the client owns the partial state."""


class InvalidMcpUrlError(ValueError):
    """Raised when a remote MCP server's ``url`` cannot be parsed as http(s)://.

    Validated once at startup so we fail fast with a clear message instead of
    burning through the reconnect-backoff loop on every attempt.  (Ported from
    anomalyco/opencode#25019.)
    """


class OAuthNonInteractiveError(RuntimeError):
    """Raised when OAuth requires browser interaction in a non-interactive env."""


class ModConfigurationError(ValueError):
    """Invalid local mod declaration; never treated as an empty catalog."""

    def __init__(self, message: str, mod_name: str = "") -> None:
        super().__init__(message)
        self.mod_name = mod_name


class ModRequestError(ValueError):
    """Invalid explicit mod request."""


class ModBudgetExceededError(ValueError):
    """A complete mod delivery exceeds its declared budget."""


class ModSourceChangedError(RuntimeError):
    """A local declaration changed during an operation."""


class ModTemplateError(ValueError):
    """Unsupported or unavailable template value."""

    def __init__(self, message: str, mod_name: str = "") -> None:
        super().__init__(message)
        self.mod_name = mod_name

