"""代码进化编排器 — 验证 fork 并在通过时登记调用级进化意图。

此模块由 ``EvolveCode`` 工具 handler 在 LLM 已将
进化源码写入 fork: 命名空间后调用。

流程：
    1. 验证 fork: 中所有 .py 文件（语法 + 可选编译检查）
    2. 如果通过 → 在本次 ToolContext 上登记进化意图
    3. 所属 Loop 在工具结果提交并立即刷盘该 History 成功后请求进化关闭；
       编排器（run.py）捕获退出码 -1，执行 slow→fast 交换，重启
"""

from __future__ import annotations

import logging

from abstract.tools.registry import tool_result, tool_error
from evolve.validator import validate_directory, summary
from interface.filesystem import IFileSystem
from interface.sandbox import ISandbox
from system.templates import read_template
from typing import Any, TYPE_CHECKING
from entity.constant import SUBPROCESS_TIMEOUT_DEFAULT

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext

logger = logging.getLogger(__name__)


def finalize_evolution(
    sandbox: ISandbox,
    ctx: ToolContext,
    *,
    deep: bool = True,
    compile_timeout: int = SUBPROCESS_TIMEOUT_DEFAULT
    ) -> dict:
    """验证 fork 目录；通过后仅在本次工具调用上登记进化意图。

    实际的关闭请求由所属 Loop 在本工具结果提交并立即刷盘该 History 成功后发出；
    本函数不直接操作任何运行器或全局退出状态。

    - 成功：``{"evolved": true, "validation": {"valid": true, ...}}``
      （Loop 在刷盘成功后请求进化关闭，由编排器执行 slow→fast 交换）
    - 失败：``{"evolved": false, "validation": {"valid": false, ...}}``
      （LLM 可以修复问题后重试）

    *deep=True* 在语法检查之外还运行 py_compile 检查。
    *compile_timeout* 是每个文件的 py_compile 子进程超时时间。

    仅在 'fast' 模式下可用。在 'fallback' 模式下返回错误而不退出。
    """
    # 将 fork: 解析为磁盘上的真实路径
    fork_resolved: Any
    try:
        fork_resolved = sandbox.resolve_read("fork:")
    except Exception as exc:
        return tool_error(f"Cannot resolve fork: namespace: {exc}", evolved=False)

    from system.application import Application

    fork_dir: Any = fork_resolved.real
    filesystem = Application.current().get_system(IFileSystem)
    if not filesystem.is_dir(fork_dir):
        return tool_error(f"Fork directory does not exist: {fork_dir}", evolved=False)

    logger.info("Validating evolved code in %s (deep=%s)", fork_dir, deep)

    # ---- 1. 验证所有 .py 文件 ----
    results: list[dict] = validate_directory(fork_dir, deep=deep, timeout=compile_timeout)
    report: dict = summary(results)

    if not report["valid"]:
        logger.warning(
            "Evolution validation FAILED: %d/%d files have errors",
            report["errors"], report["total"],
        )
        return tool_result(
            evolved=False,
            validation=report,
            _note=read_template("evolve/evolution_failed_hint.txt"),
        )

    # ---- 2. 验证通过 — 登记调用级进化意图，由 Loop 保存后请求关闭 ----
    logger.info(
        "Evolution validation PASSED (%d files ok). Requesting evolution.",
        report["total"],
    )
    ctx.request_evolution()

    return tool_result(
        evolved=True,
        validation=report,
        message=read_template("evolve/evolution_success_message.txt").replace("{{n}}", str(report["total"])),
    )
