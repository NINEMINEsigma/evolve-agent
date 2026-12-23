"""ToolExecutor — 统一工具调用执行器。

封装单个工具调用的完整流程：取消检查、parse error 处理、审批、
registry 分发、异常转换、前端事件推送和 UI 事件路由。

审批流程直接复用 ``system.approval.executor.execute_with_approval``。
"""

from __future__ import annotations

from interface.runtime_system import IRuntimeSystem
from interface.sandbox import ISandbox
from interface.tool_registry import IToolRegistry

import asyncio
import logging
import time
from typing import Any, Awaitable

from entity.puretype import (
    JSONObject,
    ApprovalOutcome,
    ToolCallOutput,
    ToolCallRequest,
    LLMProfile,
    MainSessionActivityPhase,
)
from entity.gentype import RefWrapper
from entity.constant import (
    RUN_SCRIPT_NAME, TOOL_INTERNAL_ARG_KEYS, TOOL_TASK_CANCEL_CLEANUP_TIMEOUT,
    DREAM_MEMORY_REVIEW_TOOL_NAMES, ApplicationState,
)
from entity.puretype import PreparedScript, ScriptRequest, ToolDangerLevel
from entity.puretype_after import ToolOutput
from entity.history_type import EmbeddedUserMessage
from entry.base_agent_loop import ToolContext, IMainSessionLoop
from entry.tool_post_dispatch import PreparedToolResult, ToolPostprocessor, prepare_tool_result
from abstract.tools.tool import ToolExecution
from entity.error import ApplicationStoppingError, LifecycleFailure, ToolInterrupted, SessionGoalsRequestError
from interface.session_manager import ISessionManager

from system.lifecycle import (
    contains_lifecycle_failure,
    requires_lifecycle_propagation,
)
from entry.tool_pairing import interrupted_tool_result as _interrupted_result
from util.tool_results import error_output, output_from_data
from collections.abc import Callable
from util.time_format import format_unix_milliseconds

logger = logging.getLogger(__name__)


async def _prepare_script_for_review(ctx: ToolContext, request: ScriptRequest) -> PreparedScript:
    from uuid import uuid4
    from buildin_tools.tools._script_files import prepare_script, script_path

    execution_id = uuid4().hex
    paths = [(script_path(request, execution_id), False)]
    with ctx.agentspace_access(
        paths, lock_only_paths=() if request.cwd is None else ((request.cwd, True),),
    ):
        pass
    sandbox = ctx.app.get_system(ISandbox)
    # 保留真实读取任务直到线程返回，取消等待不让读取越过调用的资源交接。
    worker = asyncio.create_task(asyncio.to_thread(
        prepare_script, request, sandbox, execution_id=execution_id,
    ), name=f"script-prepare-{execution_id}")
    try:
        return await asyncio.shield(worker)
    except asyncio.CancelledError:
        while not worker.done():
            try:
                await asyncio.wait({worker})
            except asyncio.CancelledError:
                continue
        if not worker.cancelled():
            error = worker.exception()
            if error is not None and requires_lifecycle_propagation(error):
                raise error
        raise


def _script_review_args(prepared: PreparedScript) -> dict[str, Any]:
    request = prepared.request
    if request.code is not None:
        operation = "create" if prepared.original is None else "overwrite"
    else:
        operation = "modify" if request.edits else "rerun"
    return {
        "operation": operation,
        "path": prepared.script_path,
        "language": request.language,
        "interpreter": "Shell PATH python" if request.shell_id else "Instance Python",
        "shell_id": request.shell_id,
        "cwd": request.cwd,
        "args": list(request.args),
        "wait_ms": request.wait_ms,
        "timeout_ms": request.timeout_ms,
        "edits": [edit.model_dump(mode="json") for edit in request.edits],
        "final_source": prepared.content.decode("utf-8"),
    }


async def cancel_tool_wait(
    task: asyncio.Future[Any],
    pending: set[asyncio.Future[Any]],
    on_failure: Callable[[BaseException], None]
    ) -> None:
    """解除工具等待；短窗口只约束调用方响应，不替代 System 的清理截止。"""
    if task not in pending:
        pending.add(task)
        was_running = not task.done()

        def observe(done: asyncio.Future[Any]) -> None:
            pending.discard(done)
            if done.cancelled():
                return
            error = done.exception()
            if error is None:
                return
            if contains_lifecycle_failure(error):
                on_failure(error)
                return
            normal_stop = isinstance(error, (ApplicationStoppingError, asyncio.CancelledError))
            if isinstance(error, BaseExceptionGroup):
                _, remaining = error.split((ApplicationStoppingError, asyncio.CancelledError))
                normal_stop = remaining is None
            if was_running and not normal_stop:
                failure = LifecycleFailure("Tool request wrapper failed during cancellation")
                failure.__cause__ = error
                on_failure(failure)

        task.add_done_callback(observe)
        if not task.done():
            if not isinstance(task, asyncio.Task) or not task.cancelling():
                task.cancel()
    done, _ = await asyncio.wait({task}, timeout=TOOL_TASK_CANCEL_CLEANUP_TIMEOUT)
    # 超过短窗口仍保留强引用。真实 handler 的十秒清理由所属 TaskOwner
    # 负责，不在一秒时将正常用户中断误报为整个应用失败。
    if done and not task.cancelled():
        error = task.exception()
        if error is not None and requires_lifecycle_propagation(error):
            raise error


class ToolExecutor:
    """执行单个工具调用，处理审批、分发和事件推送。

    由 IMainSessionLoop 持有，每个 tool_call 调用一次 ``execute()``。
    """

    def __init__(self, loop: IMainSessionLoop) -> None:
        self._loop = loop
        self._tool_stats: dict[str, dict[str, int]] = {}
        self._turn_counter: RefWrapper[int] | None = None
        self._cancel_cleanup_tasks: set[asyncio.Future[Any]] = set()
        self._runtime = loop.loop.app.get_system(IRuntimeSystem)
        self.postprocessor = ToolPostprocessor(loop.loop)

    # -- 公开 API ----------------------------------------------------------

    def get_tool_stats(self) -> dict[str, dict[str, int]]:
        return {name: dict(stats) for name, stats in self._tool_stats.items()}

    def set_turn_counter(self, counter: RefWrapper[int] | None) -> None:
        """注入或清除工具循环计数器引用。

        当计数器非 None 且执行的工具标记了 resets_turn_counter=True 时，
        execute() 会在工具成功执行后将计数器归零。
        """
        self._turn_counter = counter

    async def _cancel_child_task(
        self,
        task: asyncio.Future[Any],
        phase: str
        ) -> None:
        """复用取消交接；迟到回调使用预先持有的 Runtime，不重新查架构。"""
        await cancel_tool_wait(task, self._cancel_cleanup_tasks, self._runtime.record_failure)

    async def _await_or_cancel(
        self,
        coro: Awaitable[Any],
        phase: str
        ) -> Any:
        """等待工具协程完成，或在主会话中断时有界取消它。"""
        task = asyncio.ensure_future(coro)
        interrupt_wait = asyncio.ensure_future(self._loop.loop.cancel_event.wait())
        try:
            done, _ = await asyncio.wait(
                {task, interrupt_wait},
                return_when=asyncio.FIRST_COMPLETED,
            )
        except asyncio.CancelledError:
            await self._cancel_child_task(task, phase)
            raise
        finally:
            interrupt_wait.cancel()

        if task in done and not task.cancelled():
            try:
                return task.result()
            except BaseException as exc:
                if requires_lifecycle_propagation(exc) or not isinstance(exc, Exception):
                    raise
                # handler 异常通常已由 async_dispatch 转为错误结果；此处兜底。
                return {"error": f"{type(exc).__name__}: {exc}"}

        await self._cancel_child_task(task, phase)
        raise ToolInterrupted(phase)

    def _tool_result_reminders(
        self,
        *,
        session_id: str,
        character_name: str,
        llm_profile: LLMProfile | None,
        tool_name: str,
        tool_call_id: str,
    ) -> tuple[EmbeddedUserMessage, ...]:
        """Attach Loop-owned tool-result listener reminders to this result."""
        return self._loop.loop.collect_tool_result_reminders(
            session_id=session_id,
            character_name=character_name,
            llm_profile=llm_profile,
            tool_name=tool_name,
            tool_call_id=tool_call_id,
        )

    async def execute(
        self,
        tc: ToolCallRequest,
        session_id: str,
        *,
        round_id: str,
        character_name: str | None = None,
        llm_profile: LLMProfile | None = None,
        activity_id: str,
        stream_id: str
        ) -> PreparedToolResult:
        """执行单个工具调用，只准备结果；调用方保存后再发送通知。

        Args:
            tc: 工具调用描述。
            session_id: 当前会话 ID。
            round_id: 当前 Agent 回复轮次的唯一 ID。
            character_name: 发起此工具调用的角色名；
                多 Agent 级联时由当前执行参与者传入对应 Agent 名称，
                默认回退到 loop.current_character_agent。
            llm_profile: 本次请求已经固定的完整配置；None明确表示未提供，
                不在工具执行期间重新读取主会话选择。
        """
        from entity.constant import LOG_PREVIEW_CHARS, TOOL_RESULT_LOG_ARGUMENT_CHARS
        from entry.dream_memory import observe_agentspace_access, observe_tool_call
        from buildin_tools.tools.filesystem._access import validate_dream_memory_review_call
        from system.approval import execute_with_approval
        from system.application import Application

        char_name = character_name or self._loop.current_character_agent
        tool_registry = Application.current().get_system(IToolRegistry)
        if not activity_id or not stream_id:
            raise LifecycleFailure("Tool execution requires non-empty activity_id and stream_id")

        # -- 记录申请时间（审批流程之前） --
        start_mono: float = time.monotonic()
        application_time_ms: int = int(time.time() * 1000)
        application_time: str = format_unix_milliseconds(application_time_ms)

        def prepare_early(result: JSONObject) -> PreparedToolResult:
            return prepare_tool_result(
                output_from_data(result), tool_name=tc.name, application_time=application_time,
                application_time_ms=application_time_ms, approval_duration_ms=0,
                invocation_start_offset_ms=0, invocation_duration_ms=0, end_time_offset_ms=0,
                session_id=session_id, tool_call_id=tc.id, character_name=char_name,
                extra_embedded_messages=self._tool_result_reminders(
                    session_id=session_id, character_name=char_name, llm_profile=llm_profile,
                    tool_name=tc.name, tool_call_id=tc.id,
                ),
            )

        args = dict(tc.arguments)

        # 取消检查：中断时返回统一强制中断失败结果（保证与 assistant tool_calls 配对）
        if self._loop.loop.is_interrupted() or self._runtime.state is not ApplicationState.RUNNING:
            return PreparedToolResult(message=_interrupted_result(tc, char_name, "pending"))

        observe_tool_call(self._loop.loop, session_id)
        if tc.dispatch_error is not None:
            await self._loop.loop.publish_output(ToolCallOutput(
                session_id=session_id, tool_name=tc.name, tool_call_id=tc.id,
                args=args, character_name=char_name,
            ))
            return prepare_early({"error": tc.dispatch_error})

        args["_session_id"] = session_id
        goal_guard = None
        initial_tool = tool_registry.get_tool_for_actor(tc.name, char_name)
        if initial_tool is not None and initial_tool.main_agent_only:
            if not self._loop.loop.is_primary_agent(char_name):
                return prepare_early({"error": "Only the main Agent can invoke this tool", "code": "goal_actor_forbidden"})
            try:
                goal_guard = self._loop.loop.app.get_system(ISessionManager).goals.capture_guard(self._loop, round_id)
            except SessionGoalsRequestError as error:
                return prepare_early({"error": str(error), "code": error.code})

        # 厌恶检查：不中断 LLM 生成，但拦截所有工具调用
        if self._loop.loop.is_disgusted():
            logger.info("Tool call '%s' rejected — user disgust active", tc.name)
            # 仍推送 tool_call 和 tool_result 事件到前端（厌恶不抑制事件）
            await self._loop.loop.publish_output(ToolCallOutput(
                session_id=session_id, tool_name=tc.name, tool_call_id=tc.id,
                args=args, character_name=char_name,
            ))
            _disgust_result: JSONObject = {
                "error": "Tool call rejected: the user has expressed strong dissatisfaction (disgust). Stop calling tools and address the user's concerns directly.",
                "_disgusted": True,
            }
            # 统计
            if tc.name not in self._tool_stats:
                self._tool_stats[tc.name] = {"calls": 0, "errors": 0}
            self._tool_stats[tc.name]["calls"] += 1
            self._tool_stats[tc.name]["errors"] += 1
            return prepare_early(_disgust_result)

        # parse error
        if args.get("_parse_error"):
            logger.warning(
                "Tool call '%s' skipped — arguments JSON parse failed. Preview: %s",
                tc.name, args.get("_raw_preview", "")[:LOG_PREVIEW_CHARS],
            )
            _result: JSONObject = {
                "error": (
                    "Tool call parameter parsing failed. Your arguments JSON is incomplete or malformed "
                    "(possibly truncated due to content being too long). Please try: "
                    "1) Split content into multiple writes, "
                    "2) Use PatchEdit for incremental edits, "
                    "3) Or reduce the amount of data written in a single call."
                ),
                "_parse_failed": True,
            }
            return prepare_early(_result)

        logtc_arguments_strs = []
        for k, v in tc.arguments.items():
            logtc_arguments_strs.append(f"{k}={str(v)[:TOOL_RESULT_LOG_ARGUMENT_CHARS]}")
        logger.info("Tool call: %s | %s", tc.name, "\n".join(logtc_arguments_strs))

        # 统计
        if tc.name not in self._tool_stats:
            self._tool_stats[tc.name] = {"calls": 0, "errors": 0}
        self._tool_stats[tc.name]["calls"] += 1

        # 通知前端 tool_call 事件
        if not self._loop.loop.is_dream_memory_reviewing():
            await self._loop.loop.publish_output(ToolCallOutput(
                session_id=session_id, tool_name=tc.name, tool_call_id=tc.id,
                args=args, character_name=char_name,
            ))

        # 工具集加载检查：未加载工具在审批前拦截
        declared_tool = tool_registry.get_tool_for_actor(tc.name, char_name)
        if declared_tool is None:
            self._tool_stats[tc.name]["errors"] += 1
            return prepare_early({"error": f"Unknown tool: {tc.name}"})
        toolset = declared_tool.public_toolset
        if not self._loop.loop.is_toolset_loaded(declared_tool.toolset) and not self._loop.loop.is_dream_memory_reviewing():
            logger.info("Tool %s blocked (toolset '%s' not loaded)", tc.name, toolset)
            self._tool_stats[tc.name]["errors"] += 1
            return prepare_early({
                "error": f"Tool '{tc.name}' belongs to toolset '{toolset}' which is not loaded. Call LoadToolset with the toolset name first.",
                "_toolset_not_loaded": True,
                "_toolset": toolset,
            })

        # 参数规范化为纯操作；RunScript 另需在审批前准备最终源码。
        normalized_args = dict(args)
        ctx: ToolContext | None = None
        review_args: dict[str, Any] | None = None

        def make_context() -> ToolContext:
            return ToolContext(
                loop=self._loop.loop, session_id=session_id, round_id=round_id,
                stream_id=stream_id, character_name=char_name, llm_profile=llm_profile,
                goal_guard=goal_guard,
            )

        try:
            if tc.name == RUN_SCRIPT_NAME:
                if TOOL_INTERNAL_ARG_KEYS.intersection(tc.arguments):
                    return prepare_early({"error": "Reserved script arguments are forbidden"})
                if (declared_tool.danger_level != ToolDangerLevel.dangerous
                        or tc.name not in self._loop.loop.get_effective_visible_tool_names(char_name)):
                    return prepare_early({"error": "RunScript is not available to this actor"})
                normalized_args = declared_tool.ensure_arguments(dict(tc.arguments))
            else:
                normalized_args = declared_tool.ensure_arguments(args)
        except (ValueError, TypeError) as exc:
            return prepare_early({"error": str(exc)})

        if self._loop.loop.is_dream_memory_reviewing():
            if tc.name not in DREAM_MEMORY_REVIEW_TOOL_NAMES:
                return prepare_early({"error": "Memory review only permits Read, Write, PatchEdit, and Delete"})
            try:
                validate_dream_memory_review_call(tc.name, normalized_args)
            except ValueError as exc:
                return prepare_early({"error": str(exc)})

        if toolset == "filesystem":
            paths = [
                (value, False) for key in ("path", "source", "destination")
                if isinstance(value := normalized_args.get(key), str)
            ]
            multiple = normalized_args.get("paths")
            if isinstance(multiple, list):
                paths.extend((value, False) for value in multiple if isinstance(value, str))
            observe_agentspace_access(session_id, paths)

        if tc.name == RUN_SCRIPT_NAME:
            from buildin_tools.tools._script_files import normalize_script
            if declared_tool is None:
                return prepare_early({"error": "RunScript is not registered"})
            ctx = make_context()
            try:
                request = normalize_script(normalized_args)
                prepared = await self._await_or_cancel(_prepare_script_for_review(ctx, request), "approval")
            except (ApplicationStoppingError, ToolInterrupted):
                return PreparedToolResult(message=_interrupted_result(tc, char_name, "approval"))
            except (TypeError, ValueError) as exc:
                return prepare_early({"error": str(exc)})
            if isinstance(prepared, dict):
                return prepare_early(prepared)
            if not isinstance(prepared, PreparedScript):
                raise LifecycleFailure("Invalid script preparation result")
            if self._loop.loop.is_interrupted() or self._runtime.state is not ApplicationState.RUNNING:
                return PreparedToolResult(message=_interrupted_result(tc, char_name, "approval"))
            ctx.prepared_script = prepared
            review_args = _script_review_args(prepared)

        # 审批流程
        if activity_id is not None and not self._loop.loop.is_dream_memory_reviewing():
            self._loop.loop.set_main_session_activity_phase(
                activity_id,
                MainSessionActivityPhase.waiting_approval,
                stream_id=None,
                character_name=char_name,
            )

        approval_start: float = time.monotonic()
        try:
            if self._loop.loop.is_dream_memory_reviewing():
                outcome = ApprovalOutcome(denied=False, approved_args=args)
            else:
                outcome = await self._await_or_cancel(
                    execute_with_approval(
                        tool_name=declared_tool.name,
                        args=args,
                        session_id=session_id,
                        interaction=self._loop.loop.interaction,
                        review_args=review_args,
                    ),
                    "approval",
                )
        except ApplicationStoppingError:
            return PreparedToolResult(message=_interrupted_result(tc, char_name, "approval"))
        except ToolInterrupted as ti:
            return PreparedToolResult(message=_interrupted_result(tc, char_name, ti.phase))
        approval_duration_ms: int = int((time.monotonic() - approval_start) * 1000)
        if activity_id is not None and not self._loop.loop.is_dream_memory_reviewing():
            self._loop.loop.set_main_session_activity_phase(
                activity_id,
                MainSessionActivityPhase.waiting_tool,
                stream_id=None,
                character_name=char_name,
            )

        _skip_dispatch = False
        execution: ToolExecution | None = None
        result: ToolOutput | None = None
        invocation_start: float = time.monotonic()
        invocation_start_offset_ms: int = 0
        invocation_duration_ms: int = 0
        end_time_offset_ms: int = 0
        if outcome.denied:
            result = output_from_data(outcome.deny_result) if outcome.deny_result else error_output("Tool denied")
            _skip_dispatch = True
            end_time_offset_ms = approval_duration_ms

        if not _skip_dispatch:
            invocation_start = time.monotonic()
            invocation_start_offset_ms = int((invocation_start - start_mono) * 1000)

            # dispatch 前再次检查中断（缩短审批返回后→分发前的竞态窗口）
            if self._loop.loop.is_interrupted():
                return PreparedToolResult(message=_interrupted_result(tc, char_name, "pending"))

            if tool_registry.get_tool_for_actor(tc.name, char_name) is not declared_tool:
                logger.warning("Tool %s unavailable after approval, blocking dispatch", tc.name)
                self._tool_stats[tc.name]["errors"] += 1
                result = error_output(f"Unknown tool: {tc.name}")
                end_time_offset_ms = int((time.monotonic() - start_mono) * 1000)
            else:
                try:
                    if ctx is None:
                        ctx = make_context()
                    try:
                        normalized_args.update({
                            key: value for key, value in args.items() if key in TOOL_INTERNAL_ARG_KEYS
                        })
                        execution = declared_tool.create_execution(
                            arguments=normalized_args,
                            context=ctx,
                            tool_call_id=tc.id,
                        )
                        dispatched = await self._await_or_cancel(
                            tool_registry.async_dispatch(execution),
                            "dispatch",
                        )
                        if not isinstance(dispatched, ToolExecution):
                            raise LifecycleFailure("Object tool dispatch did not return an execution result")
                        execution = dispatched
                        dispatched_result = execution.result
                        if dispatched_result is None:
                            raise LifecycleFailure("Object tool dispatch did not return an execution result")
                        result = dispatched_result
                    except ToolInterrupted as ti:
                        # 尽力 kill 子进程（run_command / run_python 登记的 Popen）
                        try:
                            from system.application import Application
                            Application.current().get_system(ISandbox).kill_active(session_id)
                        except Exception:
                            logger.warning(
                                "kill_active failed for session=%s", session_id, exc_info=True,
                            )
                        return PreparedToolResult(message=_interrupted_result(tc, char_name, ti.phase))
                except ApplicationStoppingError:
                    return PreparedToolResult(message=_interrupted_result(tc, char_name, "dispatch"))
                except BaseException as exc:
                    if requires_lifecycle_propagation(exc):
                        raise
                    if not isinstance(exc, Exception):
                        raise
                    logger.exception("Tool %s dispatch error: %s", tc.name, exc)
                    self._tool_stats[tc.name]["errors"] += 1
                    if execution is not None:
                        execution.clear_body_result()
                    result = error_output(f"Tool execution failed: {type(exc).__name__}: {exc}")
                invocation_duration_ms = int((time.monotonic() - invocation_start) * 1000)
                end_time_offset_ms = int((time.monotonic() - start_mono) * 1000)

        if result is None:
            raise LifecycleFailure("Tool execution completed without an output")
        result_msg = prepare_tool_result(
            result,
            tool_name=tc.name,
            application_time=application_time,
            application_time_ms=application_time_ms,
            approval_duration_ms=approval_duration_ms,
            invocation_start_offset_ms=invocation_start_offset_ms,
            invocation_duration_ms=invocation_duration_ms,
            end_time_offset_ms=end_time_offset_ms,
            session_id=session_id,
            tool_call_id=tc.id,
            character_name=char_name,
            input_injector=self._loop.get_tool_input_injector(character_name=char_name),
            execution=execution,
            extra_embedded_messages=self._tool_result_reminders(
                session_id=session_id, character_name=char_name, llm_profile=llm_profile,
                tool_name=tc.name, tool_call_id=tc.id,
            ),
        )

        result_msg.stop_current_round = bool(
            outcome.infrastructure_failure
            and self._loop.loop.app.get_system(ISessionManager).goals.is_running(session_id)
        )

        # 工具成功执行后，检查是否需要重置循环计数器
        # 仅在实际分发（非审批拒绝）时触发，denied 路径不重置
        if self._turn_counter is not None and not _skip_dispatch:
            _entry = tool_registry.get_tool_for_actor(tc.name, char_name)
            if _entry is not None and _entry.resets_turn_counter:
                self._turn_counter.value = 0

        return result_msg
