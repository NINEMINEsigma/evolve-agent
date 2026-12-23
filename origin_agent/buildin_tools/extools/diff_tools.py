"""Diff 工具集 — 多维度代码对比。

每个对比维度以独立工具对象声明；核心差异算法由 ``_compare_dirs()`` 统一实现。
模块导出顶层 ``TOOLSET``（``BaseToolSet``），由 ToolDiscoverySystem 显式发现并注册。

工具清单
========
=============== =================================== =================
工具名          左侧                                右侧
=============== =================================== =================
diff_origin_fast origin_agent/                       fast_agent_space/
diff_fast_fork   fast_agent_space/                   fork（slow 目录）
=============== =================================== =================

路径推导
=======
- fast root：业务调用时解析 ``__file__``，上溯 3 层得到 fast_agent_space/
- origin root：从 fast 上溯到项目根 → origin_agent/
- fork root：通过 sandbox resolve("fork:", READ) 获取
"""

from __future__ import annotations

from interface.filesystem import IFileSystem
from interface.sandbox import ISandbox

import difflib
import fnmatch
import logging
from pathlib import Path
from typing import Any, Dict, List, Tuple

from abstract.tools.tool import (
    TypedTool,
    BaseToolSet,
    TypedToolExecution,
    ToolHandlerResult,
    tool_error,
    tool_result,
)
from system.sandbox import Access
from util.tool_results import output_from_data

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 路径推导
# ---------------------------------------------------------------------------
# <project_root>/
#   origin_agent/
#   workspace/
#     fast_agent_space/   ← 当前运行副本（本文件所在）
#       buildin_tools/extools/diff_tools.py
#     slow_agent_space/   ← 进化目标目录（fork）

def _resolve_fast_root() -> Path:
    """保留原源码路径基准，将磁盘解析推迟到业务调用期。"""
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    return filesystem.resolve(Path(__file__)).parent.parent.parent


def _resolve_fork_root() -> Path | None:
    """通过 sandbox 获取 fork（slow）目录的绝对路径。"""
    from system.application import Application
    r = Application.current().get_system(ISandbox).resolve("fork:", Access.READ)
    return r.real


# ---------------------------------------------------------------------------
# 跳过规则
# ---------------------------------------------------------------------------

_SKIP_DIRS: frozenset[str] = frozenset({
    "__pycache__", ".git", ".svn",
    "node_modules", ".pnpm-store",
    "dist", ".vite", ".cache",
    ".mypy_cache", ".pytest_cache",
    ".ruff_cache",
})

_SKIP_EXT: frozenset[str] = frozenset({
    ".pyc", ".pyo", ".pyd",
    ".so", ".dll", ".dylib",
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg", ".webp",
    ".woff", ".woff2", ".ttf", ".eot",
    ".mp4", ".avi", ".mov",
    ".zip", ".tar", ".gz", ".whl",
    ".lock",
})

_MAX_DIFF_SIZE_CHARS: int = 50000


def _should_skip(rel_path_str: str) -> bool:
    parts = rel_path_str.replace("\\", "/").split("/")
    if any(p in _SKIP_DIRS for p in parts):
        return True
    ext = Path(rel_path_str).suffix.lower()
    if ext in _SKIP_EXT:
        return True
    if "frontend/dist" in rel_path_str.replace("\\", "/"):
        return True
    if "frontend/node_modules" in rel_path_str.replace("\\", "/"):
        return True
    return False


def _is_text_file(path: Path) -> bool:
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    try:
        filesystem.read_bytes(path)
        filesystem.read_text(path, encoding="utf-8")
        return True
    except (UnicodeDecodeError, ValueError, OSError):
        return False


# ---------------------------------------------------------------------------
# 文件收集
# ---------------------------------------------------------------------------

def _collect_files(root: Path) -> dict[str, Path]:
    from system.application import Application

    files: dict[str, Path] = {}
    filesystem = Application.current().get_system(IFileSystem)
    if not filesystem.is_dir(root):
        return files
    for f in filesystem.rglob(root, "*"):
        if not filesystem.is_file(f):
            continue
        rel = str(f.relative_to(root))
        if _should_skip(rel):
            continue
        if not _is_text_file(f):
            continue
        files[rel] = f
    return files


# ---------------------------------------------------------------------------
# 核心对比引擎
# ---------------------------------------------------------------------------

def _compare_dirs(
    left_root: Path,
    right_root: Path,
    left_label: str,
    right_label: str,
    path_filter: str,
    pattern: str,
    context_lines: int,
    max_files: int
    ) -> dict:
    """对比两个目录的文件并返回 unified diff 结果。

    参数
    ----
    left / right : 两个被比较的目录根路径
    left_label / right_label : diff 头中显示的名称（如 "origin_agent"）
    path_filter : 子串过滤，只对比路径包含此串的文件
    pattern : glob 模式过滤
    context_lines : diff 上下文行数
    max_files : 最多返回差异文件数
    """
    from system.application import Application

    filesystem = Application.current().get_system(IFileSystem)
    left_files: dict[str, Path] = _collect_files(left_root)
    right_files: dict[str, Path] = _collect_files(right_root)

    all_paths: list[str] = sorted(set(left_files) | set(right_files))
    if path_filter:
        all_paths = [p for p in all_paths if path_filter in p.replace("\\", "/")]
    if pattern:
        all_paths = [p for p in all_paths if fnmatch.fnmatch(p, pattern)]

    stats: dict[str, int] = {
        "total_left": len(left_files),
        "total_right": len(right_files),
        "same": 0,
        "modified": 0,
        "missing_in_right": 0,
        "new_in_right": 0,
        "skipped_max": 0,
    }

    diffs: list[dict[str, Any]] = []

    for rel_path in all_paths:
        if len(diffs) >= max_files:
            stats["skipped_max"] = len(all_paths) - all_paths.index(rel_path)
            break

        left_file: Path | None = left_files.get(rel_path)
        right_file: Path | None = right_files.get(rel_path)

        if left_file is not None and right_file is None:
            stats["missing_in_right"] += 1
            diffs.append({"file": rel_path, "status": "missing_in_right"})
            continue

        if left_file is None and right_file is not None:
            stats["new_in_right"] += 1
            diffs.append({"file": rel_path, "status": "new_in_right"})
            continue

        # Both exist
        try:
            left_text: str = filesystem.read_text(left_file, encoding="utf-8")
            right_text: str = filesystem.read_text(right_file, encoding="utf-8")
        except Exception as exc:
            logger.warning("Failed to read file for diff %s: %s", rel_path, exc, exc_info=True)
            diffs.append({"file": rel_path, "status": "error", "error": str(exc)})
            continue

        if left_text == right_text:
            stats["same"] += 1
            continue

        stats["modified"] += 1

        diff_lines: list[str] = list(difflib.unified_diff(
            left_text.splitlines(keepends=True),
            right_text.splitlines(keepends=True),
            fromfile=f"{left_label}/{rel_path}",
            tofile=f"{right_label}/{rel_path}",
            n=context_lines,
        ))
        diff_text: str = "".join(diff_lines)

        if len(diff_text) > _MAX_DIFF_SIZE_CHARS:
            diff_text = diff_text[:_MAX_DIFF_SIZE_CHARS]
            diff_text += f"\n\n... (truncated, {_MAX_DIFF_SIZE_CHARS} chars max)"

        diffs.append({
            "file": rel_path,
            "status": "modified",
            "diff": diff_text,
        })

    return tool_result(
        stats=stats,
        left_path=str(left_root),
        right_path=str(right_root),
        diffs=diffs,
    )


# ---------------------------------------------------------------------------
# Handler: diff_origin_fast
# ---------------------------------------------------------------------------

def _handle_diff_origin_fast(args: dict[str, Any]) -> dict:
    from system.application import Application

    fast_root = _resolve_fast_root()
    origin_root = fast_root.parent.parent / "origin_agent"
    filesystem = Application.current().get_system(IFileSystem)
    if not filesystem.is_dir(origin_root):
        return tool_error(f"origin_agent not found: {origin_root}")
    if not filesystem.is_dir(fast_root):
        return tool_error(f"fast_agent not found: {fast_root}")

    return _compare_dirs(
        left_root=origin_root,
        right_root=fast_root,
        left_label="origin_agent",
        right_label="fast_agent",
        path_filter=str(args.get("path", "")).strip(),
        pattern=str(args.get("pattern", "")).strip(),
        context_lines=int(args.get("context_lines", 3)),
        max_files=int(args.get("max_files", 50)),
    )


# ---------------------------------------------------------------------------
# Handler: diff_fast_fork
# ---------------------------------------------------------------------------

_FORK_ROOT_CACHE: Path | None = None


def _get_fork_root() -> Path | None:
    global _FORK_ROOT_CACHE
    if _FORK_ROOT_CACHE is None:
        _FORK_ROOT_CACHE = _resolve_fork_root()
    return _FORK_ROOT_CACHE


def _handle_diff_fast_fork(args: dict[str, Any]) -> dict:
    from system.application import Application

    fast_root = _resolve_fast_root()
    filesystem = Application.current().get_system(IFileSystem)
    if not filesystem.is_dir(fast_root):
        return tool_error(f"fast_agent not found: {fast_root}")

    fork_root: Path | None = _get_fork_root()
    if fork_root is None:
        return tool_error(
            "fork (slow) directory not found. "
            "The sandbox or slow_agent_space is not available in this mode.",
        )

    if not filesystem.is_dir(fork_root):
        return tool_error(f"fork directory not found: {fork_root}")

    return _compare_dirs(
        left_root=fast_root,
        right_root=fork_root,
        left_label="fast_agent",
        right_label="fork",
        path_filter=str(args.get("path", "")).strip(),
        pattern=str(args.get("pattern", "")).strip(),
        context_lines=int(args.get("context_lines", 3)),
        max_files=int(args.get("max_files", 50)),
    )


# ---------------------------------------------------------------------------
# 通用 schema 定义
# ---------------------------------------------------------------------------

_COMMON_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {
            "type": "string",
            # 可选路径过滤子串。只对比路径中包含此字符串的文件。
            # 例如传入 'tools/' 只对比 tools 目录下的文件。
            "description": """Optional path filter substring. Only compare files whose path contains this string. E.g. 'tools/' to compare files under the tools directory.""",
        },
        "pattern": {
            "type": "string",
            # 可选 glob 模式过滤。例如 '*.py' 只比较 Python 文件，
            # '**/filesystem.py' 匹配所有 filesystem.py。
            "description": """Optional glob pattern filter. E.g. '*.py' for Python files only, '**/filesystem.py' to match all filesystem.py.""",
        },
        "context_lines": {
            "type": "integer",
            # unified diff 上下文行数（默认 3）。
            "description": """Number of unified diff context lines (default 3).""",
            "default": 3,
        },
        "max_files": {
            "type": "integer",
            # 最多返回多少个有差异的文件结果（默认 50）。
            "description": """Max number of differing file results to return (default 50).""",
            "default": 50,
        },
    },
}


# ---------------------------------------------------------------------------
# Tool object declaration
# ---------------------------------------------------------------------------

_DIFF_ORIGIN_FAST_SCHEMA = {
            # 比较原始源码仓库 origin_agent/ 与当前运行副本 fast_agent_space/ 之间的代码差异。
            #
            # ## 前置条件
            # 无。
            #
            # ## 调用效果
            # 以 origin_agent 为基准，fast_agent_space 为运行副本，生成 unified diff。
            # 可用于查看运行版本与原始源码的偏离程度。
            # 支持 path 子串过滤、pattern glob 过滤、context_lines 上下文行数、max_files 最大返回文件数。
            #
            # ## 返回
            # ```json
            # {"stats": {"total_left": 100, "total_right": 100, "same": 90, "modified": 5, "missing_in_right": 3, "new_in_right": 2, "skipped_max": 0}, "left_path": "...", "right_path": "...", "diffs": [{"file": "...", "status": "modified", "diff": "..."}]}
            # ```
            #
            # ## 何时使用
            # - 检查运行版本相比原始源码有哪些改动。
            # - 多次进化后查看累积差异。
            #
            # ## 副作用/注意
            # - 纯查询，不会修改任何文件。
            # - 只对比文本文件，跳过二进制和构建产物。
            "description": """Compare code differences between the original source repo (origin_agent/) and the currently running fast repo (fast_agent_space/).

## Prerequisites
None.

## Effect
Generates a unified diff with origin_agent as the baseline and fast_agent_space as the runtime copy. Useful for reviewing how much the running version has deviated from the original source. Supports path substring filtering, glob pattern filtering, context_lines, and max_files.

## Returns
```json
{"stats": {"total_left": 100, "total_right": 100, "same": 90, "modified": 5, "missing_in_right": 3, "new_in_right": 2, "skipped_max": 0}, "left_path": "...", "right_path": "...", "diffs": [{"file": "...", "status": "modified", "diff": "..."}]}
```

## When to Use
- Check what changes the running version has compared to the original source.
- Review accumulated divergence after multiple evolutions.

## Side Effects / Notes
- Read-only query; does not modify any files.
- Only text files are compared; binaries and build artifacts are skipped.""",
            "parameters": _COMMON_SCHEMA,
}


_DIFF_FAST_FORK_SCHEMA = {
            # 比较当前运行副本 fast_agent_space/ 与 fork 目录 slow_agent_space/ 之间的代码差异。
            #
            # ## 前置条件
            # fork（slow_agent_space）目录必须可用。
            #
            # ## 调用效果
            # 生成 fast_agent_space 与 fork 之间的 unified diff。
            # 在向 fork 写入进化代码后，可用此工具审查即将交换的改动。
            # 如果两者完全相同，则无需调用 evolve_code。
            # 支持 path 子串过滤、pattern glob 过滤、context_lines 上下文行数、max_files 最大返回文件数。
            #
            # ## 返回
            # ```json
            # {"stats": {...}, "left_path": "...", "right_path": "...", "diffs": [{"file": "...", "status": "modified", "diff": "..."}]}
            # ```
            #
            # ## 何时使用
            # - 在调用 evolve_code 前审查 fork 中的改动。
            # - 确认是否有实际差异需要进化。
            #
            # ## 副作用/注意
            # - 纯查询，不会修改任何文件。
            # - 只对比文本文件，跳过二进制和构建产物。
            "description": """Compare code differences between the currently running fast repo (fast_agent_space/) and the fork directory (slow_agent_space/, the evolution target).

## Prerequisites
The fork (slow_agent_space) directory must be available.

## Effect
Generates a unified diff between fast_agent_space and fork. After writing evolved code to fork, use this tool to review changes that are about to be swapped. If they are identical, there is no need to call EvolveCode. Supports path substring filtering, glob pattern filtering, context_lines, and max_files.

## Returns
```json
{"stats": {...}, "left_path": "...", "right_path": "...", "diffs": [{"file": "...", "status": "modified", "diff": "..."}]}
```

## When to Use
- Review changes in fork before calling evolve_code.
- Confirm whether there is any actual difference that requires evolution.

## Side Effects / Notes
- Read-only query; does not modify any files.
- Only text files are compared; binaries and build artifacts are skipped.""",
            "parameters": _COMMON_SCHEMA,
}


class DiffOriginFastTool(TypedTool[None]):
    """比较 origin_agent/（基准） 与 fast_agent_space/（运行副本）的代码差异。"""

    def __init__(self) -> None:
        super().__init__(
            state_type=type(None),
            name="DiffOriginFast",
            toolset="extools",
            schema=_DIFF_ORIGIN_FAST_SCHEMA,
        )

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        """比较 origin_agent 与 fast_agent_space。复用模块级无状态 handler。"""
        return ToolHandlerResult[None](output=output_from_data(_handle_diff_origin_fast(execution.arguments)))


class DiffFastForkTool(TypedTool[None]):
    """比较 fast_agent_space/（运行副本） 与 fork（slow 目录）的代码差异。"""

    def __init__(self) -> None:
        super().__init__(
            state_type=type(None),
            name="DiffFastFork",
            toolset="extools",
            schema=_DIFF_FAST_FORK_SCHEMA,
        )

    def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        """比较 fast_agent_space 与 fork。复用模块级无状态 handler。"""
        return ToolHandlerResult[None](output=output_from_data(_handle_diff_fast_fork(execution.arguments)))


TOOLSET = BaseToolSet(
    name="extools",
    tools=(
        DiffOriginFastTool(),
        DiffFastForkTool(),
    ),
)
