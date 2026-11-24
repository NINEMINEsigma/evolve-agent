"""Prompt 模板加载器。

从 agent 根目录下的 ``templates/`` 读取分层 ``.txt`` 模板。
模板在运行时根据 agent 模式（fast / fallback）和可用子系统
（tools、memory）组合。

目录布局::

    templates/
      base.txt          — 始终包含
      modes/
        fast.txt        — fast 模式附加
        fallback.txt    — fallback 模式附加
      tools.txt         — 工具使用说明（Stage 4+）
"""

from __future__ import annotations

from interface.llm_profile_store import ILLMProfileStore
from interface.filesystem import IFileSystem
from interface.modality_capability_system import IModalityCapabilitySystem
from interface.sandbox import ISandbox

import json
import logging
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

from system.paths import find_repo_root
from system.templates import read_template
from system.context import RuntimeContext
from entity.constant import STATIC_FILE_HTTP_PREFIX, DOWNLOADS_HTTP_PREFIX
from entity.puretype import SystemInfo, ToolAvailability, LLMProfile
from entity.puretype.soul import MainAgentIdentity, SoulFileSelection
from system.soul import resolve_soul_files


def _read_gene() -> str:
    """从项目根目录读取不可变的 GENE.md。"""
    return _read_if_exists(find_repo_root() / "GENE.md")


def _read_soul(selection: SoulFileSelection) -> str:
    """从 agentspace 目录读取可编辑的 SOUL 文件。"""
    return _read_if_exists(selection.soul_path)


def _platform_info() -> str:
    """检测运行时平台并返回描述该平台的 prompt 块。

    返回一个简短段落，告知 LLM 运行在哪个操作系统上、
    正确的 Python 二进制名称以及如何调用 shell 命令。
    """
    is_win: bool = sys.platform.startswith("win")
    is_mac: bool = sys.platform == "darwin"

    if is_win:
        return (
            "Running on **Windows**. Python is ``python`` (not ``python3``).\n"
            "For Windows built-in commands use ``cmd /c <command>``."
        )
    if is_mac:
        return (
            "Running on **macOS**. Python is ``python3``.\n"
            "Use standard Unix shell commands."
        )
    return (
        "Running on **Linux**. Python is ``python3``.\n"
        "Use standard Unix shell commands."
    )


def _mcp_ws_path(ctx: RuntimeContext) -> str:
    """将 ``mcp_config_path`` 转为 ``ws:`` 相对路径供系统提示词注入。

    配置文件位于 agentspace 下，返回如 ``ws:mcp_config.json``。
    路径未设置或无法计算时回退为 ``ws:mcp_config.json``。
    """
    fallback = "ws:mcp_config.json"
    if not ctx.mcp_config_path:
        return fallback
    try:
        rel = Path(ctx.mcp_config_path).relative_to(ctx.agentspace)
        return f"ws:{rel.as_posix()}"
    except ValueError:
        return fallback


def _system_info() -> SystemInfo:
    """收集宿主系统信息，单项失败时回退为空串。"""
    import getpass
    import socket
    import platform

    try:
        user = getpass.getuser()
    except Exception:
        user = ""
    try:
        host = socket.gethostname()
    except Exception:
        host = ""
    try:
        os_info = platform.platform()
    except Exception:
        os_info = ""
    return SystemInfo(user_name=user, host_name=host, os_info=os_info)


def _read_if_exists(path: Path) -> str:
    """返回文件内容的去空白字符串，缺失时返回 ''。"""
    from system.application import Application
    filesystem = Application.current().get_system(IFileSystem)
    if not filesystem.is_file(path):
        return ""
    try:
        return filesystem.read_text(path, encoding="utf-8").strip()
    except OSError as exc:
        logger.warning("Failed to read template %s: %s", path, exc)
        return ""


def build_dynamic_sandbox_spaces_block(sandbox: ISandbox) -> str:
    """构建 fast 模式全局动态沙盒空间的结构化提示词块。"""
    entries = sandbox.list_dynamic_spaces_with_availability()
    if not entries:
        return ""
    template = read_template("dynamic_namespaces.txt")
    if not template:
        return ""
    payload = [
        {
            "namespace": f"{space.name}:",
            "path": space.path,
            "access": "read-only" if space.is_readonly else "read-write",
            "available": available,
            "description": space.description,
        }
        for space, available in entries
    ]
    serialized = json.dumps(payload, ensure_ascii=False, indent=2)
    serialized = (
        serialized
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    return template.replace("{{dynamic_spaces_json}}", serialized)


def build_subagent_catalog_block() -> str:
    """构建当前可运行子Agent的名称、类型和简介目录。"""
    from entity.constant import CHARACTER_DESCRIPTION_FALLBACK
    from subagent.profile import CharacterProfileResolver

    try:
        from system.application import Application

        app = Application.current()
        resolver = CharacterProfileResolver(app.get_system(ISandbox), app.get_system(ILLMProfileStore))
        profiles = resolver.discover()
    except Exception:
        logger.warning("Failed to build sub-agent catalog prompt", exc_info=True)
        return ""

    available_profiles = [
        profile
        for profile in profiles
        if profile.error is None and profile.llm_profile is not None
    ]
    if not available_profiles:
        return ""

    lines = [
        "Available sub-agents (dynamically refreshed; use ListSubAgents for current status):",
        "",
    ]
    for profile in available_profiles:
        lines.append(f"- {profile.name} ({profile.character_type})")
        description = profile.description or CHARACTER_DESCRIPTION_FALLBACK
        for line in description.splitlines() or [CHARACTER_DESCRIPTION_FALLBACK]:
            lines.append(f"  {line}")
    return "\n".join(lines)


def _mode_prompt(mode: str, fix_fork_path: str, fix_log_path: str) -> str:
    template = read_template(f"modes/{mode}.txt")
    return template.replace("{{fix_fork_path}}", fix_fork_path).replace("{{fix_log_path}}", fix_log_path)


def build_system_prompt(
    mode: str = "fast",
    extra_blocks: list[str] | None = None,
    workspace: Path | str = "",
    agentspace: str = "",
    fork_path: str = "",
    fix_fork_path: str = "",
    fix_log_path: str = "",
    tool_availability_scope: ToolAvailability = ToolAvailability.MAIN,
    runtime_ctx: RuntimeContext | None = None, # 运行时配置：注入 base.txt 占位符
    profile: LLMProfile | None = None, # 活跃 LLM 配置（优先于 runtime_ctx 的已删除字段）
    session_id: str = "", # 当前会话 ID，注入 base.txt 的 {{session_id}} 占位符
    loaded_toolsets: set[str] | None = None, # 会话已加载工具集名称集合
    main_identity: MainAgentIdentity | None = None,
    ) -> list[str]:
    """从分层模板组装完整的 system prompt 列表。

    参数
    ----------
    mode:
        ``"fast"`` 或 ``"fallback"`` — 选择模式特定的模板。
    extra_blocks:
        追加在模式段之后的额外节（例如 skill prompt、memory provider 块）。
    workspace:
        workspace 目录路径，用于读取 SOUL 文件。
    fork_path / fix_fork_path / fix_log_path:
        模板文件中 ``{fork_path}`` / ``{fix_fork_path}`` / ``{fix_log_path}``
        占位符的真实路径（通过 .format() 将 ``{{var}}`` 转换后再替换）。
    tool_availability_scope:
        当前 loop 的工具可用性 scope。仅当 scope 包含 ``MAIN`` 位时
        才注入 sub-agent 工具使用说明段落。

    返回
    -------
    list[str]
        组装完成的 system prompt 段落列表，每项为独立 system message。
    """
    blocks: list[str] = []

    # 0. GENE — 不可变的核心身份，始终在最前面
    gene: str = _read_gene()
    if gene:
        blocks.append(gene)

    # 0a. SOUL — 人+AI 共同编辑的个性/风格（agentspace/{soul_file}）
    selection = resolve_soul_files(Path(agentspace) if agentspace else Path(), profile)
    soul_file_name = selection.soul_file
    if main_identity is not None and main_identity.soul_file != soul_file_name:
        raise ValueError("The request SOUL does not match its identity snapshot")
    workspace_path: Path = Path(workspace) if workspace else Path()
    soul: str = _read_soul(selection)
    if soul:
        blocks.append(soul)

    # 1. 基础
    base: str = read_template("base.txt")
    if base:
        base = base.replace(r"{{platform}}", _platform_info())
        base = base.replace(r"{{agentspace}}", agentspace)
        base = base.replace(r"{{fork_path}}", fork_path)
        base = base.replace(r"{{soul_file}}", soul_file_name)
        from entity.constant import DEFAULT_MAIN_AGENT_CHARACTER_NAME, META_FILE_SUFFIX
        meta_file = selection.meta_logical_path or f"{soul_file_name}{META_FILE_SUFFIX}"
        soul_location = selection.meta_logical_path[:-len(META_FILE_SUFFIX)] if selection.meta_logical_path else soul_file_name
        base = base.replace(r"{{soul_path}}", soul_location)
        base = base.replace(r"{{soul_meta_file}}", meta_file)
        base = base.replace(r"{{main_agent_character_name}}", main_identity.character_name if main_identity else DEFAULT_MAIN_AGENT_CHARACTER_NAME)
        base = base.replace(r"{{files_prefix}}", STATIC_FILE_HTTP_PREFIX)
        base = base.replace(r"{{downloads_prefix}}", DOWNLOADS_HTTP_PREFIX)
        # 1b. 运行时配置占位符（缺省兜底 "未配置"）
        if runtime_ctx is not None:
            sys_info = _system_info()
            # LLM 配置占位符从 profile 获取（ctx.llm_* 字段已删除）
            _p = profile
            runtime_values = {
                "{{mode}}": runtime_ctx.mode,
                "{{llm_model}}": _p.model if _p else "",
                "{{llm_base_url}}": _p.base_url if _p else "",
                "{{llm_api_key}}": _p.api_key if _p else "",
                "{{llm_max_context_tokens}}": str(_p.max_context_tokens) if _p else "",
                "{{llm_max_output_tokens}}": str(_p.max_output_tokens) if _p else "",
                "{{llm_reasoning_effort}}": _p.reasoning_effort if _p else "",
                "{{llm_client_name}}": _p.llm_client_name if _p else "",
                "{{git_remotes}}": runtime_ctx.git_remotes,
                "{{user_name}}": sys_info.user_name,
                "{{host_name}}": sys_info.host_name,
                "{{os_info}}": sys_info.os_info,
                "{{mcp_config_path}}": _mcp_ws_path(runtime_ctx),
                "{{gateway_host}}": runtime_ctx.gateway_host,
                "{{gateway_port}}": str(runtime_ctx.gateway_port),
                "{{session_id}}": session_id,
            }
            for k, v in runtime_values.items():
                base = base.replace(k, (v or "未配置").strip())
        blocks.append(base)

    # 1c. 命名空间定义 — 集中描述所有沙盒命名空间（读写 + 只读）
    namespaces: str = read_template("namespaces.txt")
    if namespaces:
        namespaces = namespaces.replace(r"{{fork_path}}", fork_path)
        namespaces = namespaces.replace(r"{{agentspace}}", agentspace)
        blocks.append(namespaces)

    # 2. 模式特定
    mode_block = _mode_prompt(mode, fix_fork_path, fix_log_path)
    if mode_block:
        blocks.append(mode_block)

    # 3. 工具
    tools: str = read_template("tools.txt")
    if tools:
        if runtime_ctx is not None:
            tools = tools.replace("{{gateway_port}}", str(runtime_ctx.gateway_port))
        blocks.append(tools)

    if loaded_toolsets is not None:
        from entry.agent_support.messages import build_toolset_catalog_block
        catalog_block = build_toolset_catalog_block(loaded_toolsets, tool_availability_scope)
        if catalog_block:
            blocks.append(catalog_block)

    if tool_availability_scope & ToolAvailability.MAIN:
        subagent_catalog = build_subagent_catalog_block()
        if subagent_catalog:
            blocks.append(subagent_catalog)

    # 3b. 多模态能力与转发配置 — 有活跃 profile 时注入（只读探测缓存，不触发探测）
    if profile is not None:
        from system.application import Application
        modality_block: str = (
            Application.current()
            .get_system(IModalityCapabilitySystem)
            .build_modality_prompt_block(
                profile,
                Path(agentspace) if agentspace else None,
            )
        )
        if modality_block:
            blocks.append(modality_block)

    # 4. 额外块（skills、memory provider 等）
    if extra_blocks:
        for block in extra_blocks:
            if block and block.strip():
                blocks.append(block.strip())

    return blocks
