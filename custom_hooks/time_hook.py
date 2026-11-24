"""Explain and record intermittent time hook invocations.

hook_message records invocation times per session under
RuntimeContext.workspace/session_cache/<session_id>/time_hook.json, while
hook_fixator supplies its own collection timestamp as a fixed suffix.
These snapshots are collected only at designated message construction points;
they do not track every conversation message or model request. Suffix fields
follow the existing History storage and visibility rules.

The restart notice uses workspace/flag.json and a hook-file marker shared by
sessions. Both reads tolerate missing files. hook_system_prompt explains these
semantics without reading files, sampling time, or changing either marker.
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from entity.messages import ContextExtensionBlock

logger = logging.getLogger(__name__)

# 进程启动标记文件名（由 __main__.py 写入 workspace 根目录）
_RUNTIME_FLAG_NAME = "flag.json"
# 调用时间缓存目录名（位于 workspace 根目录）
_SESSION_CACHE_DIR_NAME = "session_cache"
# 调用间隔超过该秒数时改用小时和分钟展示，不表示会话中断。
_LONG_GAP_SECONDS = 3600


def hook_system_prompt(session_id: str = "", workspace: str = "", **kwargs) -> str:
    return (
        "Time hook context semantics:\n"
        "<|im_turn_time_start|> reports the interval between the previous recorded "
        "hook_message invocation for the same session and the invocation that produced "
        "that block. It does not measure time since the last conversation or actual "
        "message. A failed cache write may leave an older recorded invocation.\n"
        "<|im_turn_time_fixator_start|> is the machine-local date and time when "
        "hook_fixator was collected. Both blocks are collection snapshots, not a "
        "clock refreshed for every model request. A fixed timestamp can remain in history.\n"
        "Main-session message hooks are collected for standalone frontend user inputs, "
        "explicit regeneration, and newly created compression, rotation, or inheritance "
        "user summaries. Dynamic endpoint deliveries, Cron or other automatic inputs, "
        "inputs embedded in tool results, resume, and tool-loop continuation do not "
        "themselves refresh these blocks. Ordinary sub-agent messages do not "
        "automatically invoke these message hooks.\n"
        "No usable cached invocation time does not establish that this is the first "
        "conversation message. The program-start notice is tracked by hook file across "
        "sessions, not once per conversation; a failed marker write may repeat it.\n"
        "Judge continuity from the visible conversation history. Never infer that the "
        "user was absent or the conversation stopped from a large hook interval alone. "
        "Older wording such as 'This conversation is ... after the last one' refers "
        "to this same invocation interval."
    )


def hook_fixator(**kwargs) -> "ContextExtensionBlock | None":
    from entity.messages import ContextExtensionBlock

    return ContextExtensionBlock.from_text(tag="turn_time", text=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


def _read_runtime_flag(runtime_flag_path: Path) -> dict | None:
    """读取进程启动标记；文件缺失或损坏时返回 None。"""
    try:
        with open(runtime_flag_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        logger.debug("Runtime flag file not found: %s", runtime_flag_path)
        return None
    except (OSError, ValueError):
        logger.warning("Failed to read runtime flag file: %s", runtime_flag_path, exc_info=True)
        return None
    return data if isinstance(data, dict) else None


def _mark_hook_started(runtime_flag_path: Path, runtime_flag: dict) -> None:
    """把本 hook 登记进启动标记；父目录缺失或写入失败只记日志，不影响上下文。"""
    runtime_flag[__file__] = {}
    try:
        runtime_flag_path.parent.mkdir(parents=True, exist_ok=True)
        with open(runtime_flag_path, "w", encoding="utf-8") as f:
            json.dump(runtime_flag, f, ensure_ascii=False)
    except OSError:
        logger.warning("Failed to write runtime flag file: %s", runtime_flag_path, exc_info=True)


def hook_message(session_id: str = "", workspace: str = "", **kwargs) -> "ContextExtensionBlock | None":
    from entity.messages import ContextExtensionBlock

    # 这个cache文件会始终持久化
    cache_path: Path = Path(workspace) / _SESSION_CACHE_DIR_NAME / session_id / "time_hook.json"
    now = datetime.now()
    parts: list[str] = []

    # 这个flag文件会在每次重启程序后都被刷新
    runtime_flag_path: Path = Path(workspace) / _RUNTIME_FLAG_NAME
    runtime_flag = _read_runtime_flag(runtime_flag_path)
    if runtime_flag is not None and __file__ not in runtime_flag:
        parts.append(
            "This hook is being invoked for the first time recorded since the program started. "
            "Check whether background services or sub-conversations need restarting."
        )
        _mark_hook_started(runtime_flag_path, runtime_flag)

    # 读出/写入同会话的hook调用时间缓存。
    last_time: datetime | None = None
    try:
        with open(cache_path, "r", encoding="utf-8") as f:
            cache_data = json.load(f)
        last_time = datetime.fromisoformat(cache_data["last_turn_time"])
    except FileNotFoundError:
        parts.append("No previous invocation time is available for this hook in this session.")
    except (OSError, ValueError, KeyError, TypeError):
        logger.warning("Failed to read turn cache, treated as first turn: %s", cache_path, exc_info=True)
        parts.append("No previous invocation time is available for this hook in this session.")

    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump({"last_turn_time": now.isoformat()}, f, ensure_ascii=False)
    except OSError:
        logger.warning("Failed to write turn cache: %s", cache_path, exc_info=True)

    if last_time is not None:
        interval_seconds = int((now - last_time).total_seconds())
        if interval_seconds > _LONG_GAP_SECONDS:
            hours = interval_seconds // _LONG_GAP_SECONDS
            minutes = (interval_seconds % _LONG_GAP_SECONDS) // 60
            parts.append(
                f"Time since the previous recorded invocation of this hook for this session: {hours}h {minutes}m."
            )
        else:
            parts.append(
                f"Time since the previous recorded invocation of this hook for this session: {interval_seconds} seconds."
            )

    text = " ".join(parts)
    return ContextExtensionBlock.from_text(tag="turn_time", text=text) if text else None
