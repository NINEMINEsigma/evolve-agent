"""MCP lifecycle adapter; all blocking work has a real native owner."""

from __future__ import annotations

import asyncio
import json
import logging
import math
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import Any, Callable

from framework import AsyncSystem

from abstract.mcp.client import (
    MCPCore, _MCP_AVAILABLE, _failure_summary, _is_expected_mcp_error, _validate_remote_mcp_url,
)
from abstract.mcp.server_spec import MCPServerSpec
from abstract.mcp.work import MCPThreadWork
from interface.mcp_system import IMCPSystem
from interface.filesystem import IFileSystem
from interface.tool_registry import IToolRegistry
from entity.constant import SYSTEM_QUIESCE_TIMEOUT_SECONDS
from entity.error import ApplicationStoppingError, LifecycleFailure
from system.lifecycle import TaskOwner, close_resources

logger = logging.getLogger(__name__)


def _positive(
    value: Any,
    name: str,
    *,
    integer: bool = False,
    zero: bool = False
    ) -> None:
    if isinstance(value, bool) or not isinstance(value, int if integer else (int, float)):
        raise TypeError(f"{name} must be a number of the required type")
    if not math.isfinite(value) or (value < 0 if zero else value <= 0):
        raise ValueError(f"{name} must be finite and {'nonnegative' if zero else 'positive'}")


def _validate_server(name: str, config: Any) -> None:
    """Validate one server entry; unsupported values raise instead of guessing."""
    if not isinstance(config, dict):
        raise TypeError(f"MCP server entry must be an object: {name}")
    if not isinstance(config.get("enabled", True), bool):
        raise TypeError(f"MCP enabled must be boolean: {name}")
    if not config.get("enabled", True):
        return
    if "url" in config:
        _validate_remote_mcp_url(name, config["url"])
        if config.get("transport", "http") not in ("http", "streamable_http", "streamable-http", "sse"):
            raise ValueError(f"Unsupported MCP transport: {name}")
    elif not isinstance(config.get("command"), str) or not config["command"].strip():
        raise ValueError(f"MCP server requires command or url: {name}")
    if not isinstance(config.get("args", []), list) or not all(isinstance(arg, str) for arg in config.get("args", [])):
        raise TypeError(f"MCP args must be a string list: {name}")
    for key in ("headers", "env"):
        value = config.get(key)
        if value is not None and (not isinstance(value, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in value.items()
        )):
            raise TypeError(f"MCP {key} must map strings to strings: {name}")
    for key in ("timeout", "connect_timeout"):
        if key in config:
            _positive(config[key], f"{name}.{key}")
    for key in ("ssl_verify", "supports_parallel_tool_calls"):
        if key in config and not isinstance(config[key], bool):
            raise TypeError(f"MCP {key} must be boolean: {name}")
    auth = config.get("auth", "")
    if not isinstance(auth, str) or auth.lower().strip() not in ("", "oauth"):
        raise ValueError(f"Unsupported MCP auth configuration: {name}")
    oauth = config.get("oauth")
    if oauth is not None:
        if not isinstance(oauth, dict):
            raise TypeError(f"MCP oauth must be an object: {name}")
        if "redirect_port" in oauth:
            _positive(oauth["redirect_port"], f"{name}.oauth.redirect_port", integer=True, zero=True)
            if oauth["redirect_port"] > 65535:
                raise ValueError("OAuth redirect port exceeds 65535")
        if "timeout" in oauth:
            _positive(oauth["timeout"], f"{name}.oauth.timeout")
    tools = config.get("tools", {})
    if tools is None:
        tools = {}
    if not isinstance(tools, dict):
        raise TypeError(f"MCP tools must be an object: {name}")
    for key in ("include", "exclude"):
        value = tools.get(key)
        if value is not None and not (isinstance(value, str) or isinstance(value, list) and all(isinstance(item, str) for item in value)):
            raise TypeError(f"MCP tools.{key} must be a string or string list: {name}")
    for key in ("resources", "prompts"):
        if key in tools and not isinstance(tools[key], bool):
            raise TypeError(f"MCP tools.{key} must be boolean: {name}")
    sampling = config.get("sampling", {})
    if not isinstance(sampling, dict) or not isinstance(sampling.get("enabled", True), bool):
        raise TypeError(f"MCP sampling must be an object with a boolean enabled flag: {name}")
    for key in ("max_rpm", "max_tokens_cap", "max_tool_rounds"):
        if key in sampling:
            _positive(sampling[key], f"{name}.sampling.{key}", integer=True, zero=key == "max_tool_rounds")
    if "timeout" in sampling:
        _positive(sampling["timeout"], f"{name}.sampling.timeout")
    allowed = sampling.get("allowed_models", [])
    if not isinstance(allowed, list) or not all(isinstance(item, str) for item in allowed):
        raise TypeError(f"MCP allowed_models must be a string list: {name}")
    if "model" in sampling and not isinstance(sampling["model"], str):
        raise TypeError(f"MCP sampling.model must be a string: {name}")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate MCP JSON key; use an array for same-name servers")
    return result


def _validate_servers(
    raw: dict[str, Any], character_name: str | None,
) -> tuple[dict[str, MCPServerSpec], dict[str, str], dict[str, str]]:
    """Validate ownership per group, then connection options per instance."""
    valid: dict[str, MCPServerSpec] = {}
    invalid: dict[str, str] = {}
    visible: dict[str, str] = {}
    for name, value in raw.items():
        try:
            specs = MCPServerSpec.expand(name, value)
            keys = [spec.key for spec in specs]
        except (TypeError, ValueError) as error:
            # 归属不明确的错误只写本地诊断，不当成全局项报告。
            logger.error("Invalid MCP ownership for %r: %s", name, error)
            continue
        for key, spec in zip(keys, specs, strict=True):
            if spec.visible_to(character_name):
                visible[key] = name
            try:
                _validate_server(name, spec.config)
            except (TypeError, ValueError) as error:
                invalid[key] = _failure_summary(error)
                logger.error("Invalid MCP server %r for %r: %s", name, spec.agent_name, invalid[key])
                continue
            if spec.config.get("enabled", True):
                valid[key] = spec
    return valid, invalid, visible


class MCPSystem(IMCPSystem):
    def __init__(self) -> None:
        super().__init__(dependencies=(IToolRegistry, IFileSystem))
        self._core: MCPCore | None = None
        self._work: MCPThreadWork | None = None
        self._requests: TaskOwner | None = None
        self._frozen = False
        self._startup_servers: dict[str, MCPServerSpec] | None = None
        self._initial_connection_task: asyncio.Task[None] | None = None
        self._refresh_lock = asyncio.Lock()
        # 校验或连接失败的 server 名称→摘要；跳过而非中止启动。
        self._rejected: dict[str, str] = {}
        self._stop_task: asyncio.Task[None] | None = None
        self._close_task: asyncio.Task[None] | None = None

    @property
    def core(self) -> MCPCore:
        if self._core is None:
            raise LifecycleFailure("MCPCore has not been initialized")
        return self._core

    @property
    def work(self) -> MCPThreadWork:
        if self._work is None:
            raise LifecycleFailure("MCP native work has not been initialized")
        return self._work

    @property
    def requests(self) -> TaskOwner:
        if self._requests is None:
            raise LifecycleFailure("MCP request owner has not been initialized")
        return self._requests

    async def virtual_awake(self) -> None:
        try:
            runtime = self.runtime
            self._core = MCPCore(runtime.context, self.get_system(IToolRegistry), runtime)
            self._requests = TaskOwner(
                "mcp-system", runtime.record_failure, expected_error=_is_expected_mcp_error,
            )
            self._work = MCPThreadWork(
                "mcp-core-work", runtime.record_failure, expected_error=_is_expected_mcp_error,
            )
            self._work.start()
            self._startup_servers, self._rejected, _ = await self.work.run(self._load_config)
        except BaseException as original:
            # 失败 awake 的真实清理由公共准备任务持有，重复等待不重新释放。
            try:
                await self.prepare_failed_startup()
            except BaseException as cleanup:
                raise BaseExceptionGroup("MCP startup and cleanup failed", [original, cleanup])
            raise

    async def virtual_prepare_failed_startup(self) -> None:
        self.close_admission()
        requests = self._requests
        core = self._core
        work = self._work
        if requests is not None and core is not None and work is not None and not work.is_idle:
            await self._close()
            return

        async def stop_requests() -> None:
            if requests is not None:
                await requests.cancel_and_wait(timeout=SYSTEM_QUIESCE_TIMEOUT_SECONDS)

        async def close_core() -> None:
            if core is not None:
                # 工作执行器尚未取得资源时 Core 尚无连接；仍释放其已有资源。
                await asyncio.to_thread(core.shutdown)

        async def close_work() -> None:
            if work is not None:
                await work.close()

        await close_resources((stop_requests, close_core, close_work))

    def _load_config(
        self, character_name: str | None = None,
    ) -> tuple[dict[str, MCPServerSpec], dict[str, str], dict[str, str]]:
        """Read the enabled instances, failures and caller-visible names.

        Document-level problems (unreadable file, broken JSON) and single-entry
        problems are logged and skipped. Only a missing MCP SDK still raises,
        because that is an environment prerequisite for every server rather
        than one server's configuration.
        """
        path_string = self.runtime.context.mcp_config_path
        if not path_string:
            return {}, {}, {}
        path = Path(path_string)
        filesystem = self.get_system(IFileSystem)
        try:
            text = filesystem.read_text(path, encoding="utf-8")
        except FileNotFoundError:
            filesystem.mkdir(path.parent, parents=True, exist_ok=True)
            with filesystem.open_text(path, "x", encoding="utf-8") as stream:
                stream.write("{}")
            text = "{}"
        except OSError as error:
            logger.error(
                "MCP configuration '%s' is unreadable and MCP stays disabled: %s",
                path, _failure_summary(error),
            )
            return {}, {}, {}
        try:
            document = json.loads(text, object_pairs_hook=_unique_object)
        except ValueError as error:
            logger.error(
                "MCP configuration '%s' is not valid JSON and MCP stays disabled: %s",
                path, _failure_summary(error),
            )
            return {}, {}, {}
        if not isinstance(document, dict):
            logger.error(
                "MCP configuration '%s' must contain a JSON object; MCP stays disabled", path,
            )
            return {}, {}, {}
        config, rejected, visible = _validate_servers(document, character_name)
        if config and not _MCP_AVAILABLE:
            raise ImportError("MCP SDK is required by enabled MCP servers")
        return config, rejected, visible

    @contextmanager
    def _admission(self) -> Iterator[None]:
        with self.runtime.admission():
            if self._frozen:
                raise ApplicationStoppingError("MCPSystem admission is closed")
            yield

    def activate(self) -> None:
        with self._admission():
            servers = self._startup_servers
            if servers is None:
                raise LifecycleFailure("MCPSystem activation requires a pending startup configuration")
            self._startup_servers = None
            if servers:
                self._initial_connection_task = self.requests.create(
                    self._connect_initial_servers(servers), name="mcp-initial-connections",
                )

    async def _connect_initial_servers(self, servers: dict[str, MCPServerSpec]) -> None:
        with self._admission():
            pass
        await self.work.run(lambda: self.core.register(servers))

    async def refresh(self, *, character_name: str) -> dict[str, Any]:
        async def run() -> dict[str, Any]:
            async with self._refresh_lock:
                return await self._refresh(character_name)

        return await self.requests.run_request(run, name="mcp-refresh", admission=self._admission)

    async def _refresh(self, character_name: str) -> dict[str, Any]:
        initial = self._initial_connection_task
        if initial is not None:
            # 先结算启动配置；取消刷新不能取消首次连接，也不能让旧配置覆盖刷新。
            await asyncio.shield(initial)
        config, self._rejected, visible = await self.work.run(partial(self._load_config, character_name))
        with self._admission():
            pass
        with self.core.lock:
            previous = {
                key: server.toolset.server_name for key, server in self.core.servers.items()
                if server.toolset.is_visible_to(character_name)
            }
        if self.core.mcp_loop is not None or config:
            result = await self.work.run(lambda: self.core.refresh(config))
        else:
            result = {"refreshed": True, "added": [], "removed": [], "failed": []}
        # 先按实例过滤，再还原公开名；同名的其他角色不会贡献状态或错误。
        # 对外错误沿用配置名，不把内部连接键当作可加载的服务器名。
        status = []
        for entry in self.status():
            key = entry["name"]
            if key not in visible:
                continue
            public_entry = {**entry, "name": visible[key]}
            if entry.get("error") and key != visible[key]:
                public_entry["error"] = entry["error"].replace(key, visible[key])
            status.append(public_entry)
        return {
            "refreshed": result["refreshed"],
            "added": [visible[key] for key in result["added"] if key in visible],
            "removed": [previous[key] for key in result["removed"] if key in previous],
            "failed": [visible[key] for key in (*result["failed"], *self._rejected) if key in visible],
            "cleanup_pending": [previous[key] for key in result.get("cleanup_pending", []) if key in previous],
            "status": status,
            "errors": {entry["name"]: entry["error"] for entry in status if entry.get("error")},
        }

    def status(self) -> list[dict[str, Any]]:
        """Report connected servers plus the ones skipped at config/connect time."""
        status = self.core.status()
        with self.core.lock:
            skipped = {**self._rejected, **self.core.server_failures}
        reported = {entry["name"] for entry in status}
        for name, error in skipped.items():
            if name in reported:
                continue
            status.append({
                "name": name,
                "transport": "",
                "tools": 0,
                "connected": False,
                "error": error,
            })
        return status

    def close_admission(self) -> None:
        self._frozen = True
        if self._core is not None:
            self._core.close_admission()

    def _observe_cleanup(
        self,
        task: asyncio.Task[None],
        *,
        on_failure: Callable[[BaseException], None],
        ) -> None:
        if task.cancelled():
            on_failure(LifecycleFailure("MCPSystem cleanup was cancelled"))
        elif (error := task.exception()) is not None:
            on_failure(error)

    async def stop_calls(self) -> None:
        self.close_admission()
        if self._stop_task is None:
            on_failure = self.runtime.record_failure
            self._stop_task = asyncio.create_task(self._stop(), name="mcp-system-stop")
            self._stop_task.add_done_callback(partial(self._observe_cleanup, on_failure=on_failure))
        await asyncio.shield(self._stop_task)

    async def _stop(self) -> None:
        await close_resources((
            lambda: self.requests.cancel_and_wait(timeout=SYSTEM_QUIESCE_TIMEOUT_SECONDS),
            lambda: self.work.run(self.core.stop_calls),
            self.work.wait_idle,
        ))

    async def _close(self) -> None:
        if self._close_task is None:
            on_failure = self.runtime.record_failure
            self._close_task = asyncio.create_task(self._shutdown(), name="mcp-system-close")
            self._close_task.add_done_callback(partial(self._observe_cleanup, on_failure=on_failure))
        await asyncio.shield(self._close_task)

    async def _shutdown(self) -> None:
        await close_resources((
            self.stop_calls,
            lambda: self.work.run(self.core.shutdown),
            self.work.close,
        ))

    async def virtual_prepare_shutdown(self) -> None:
        self.close_admission()
        await self._close()
