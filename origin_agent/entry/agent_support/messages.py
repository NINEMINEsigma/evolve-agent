"""AgentLoop 消息构建辅助工具。"""

from __future__ import annotations

from interface.filesystem import IFileSystem
from interface.sandbox import ISandbox
from interface.tool_registry import IToolRegistry

import importlib.util
import logging
import sys
import types
from inspect import iscoroutinefunction
from pathlib import Path
from typing import * # type: ignore

from system.prompt import build_system_prompt
from entity.puretype import Role, ToolAvailability, LLMProfile, MainAgentIdentity, MessageHookDefinition
from entity.messages import History, BaseMessage, CharacterSystemMessage, CharacterConversationMessage

if TYPE_CHECKING:
    from system.context import RuntimeContext

logger = logging.getLogger(__name__)


def load_message_hooks(hooks_dir: Path, logger: logging.Logger) -> list[MessageHookDefinition]:
    """加载 custom_hooks 中的消息扩展 hook。

    hooks_dir 由调用方从 Sandbox.get_base(Namespace.CUSTOM_HOOKS) 获取。
    """
    from system.application import Application

    hooks: list[MessageHookDefinition] = []
    logger.info("Loading message hooks from %s", hooks_dir)
    filesystem = Application.current().get_system(IFileSystem)
    if not filesystem.is_dir(hooks_dir):
        logger.info("Hooks directory does not exist: %s", hooks_dir)
        return hooks

    # 创建/复用 custom_hooks 父包，使子模块处于隔离命名空间，
    # 便于 easysave 通过 importlib.import_module 恢复其中定义的类。
    parent_pkg = sys.modules.get("custom_hooks")
    if parent_pkg is None:
        parent_pkg = types.ModuleType("custom_hooks")
        parent_pkg.__path__ = [str(hooks_dir)]
        sys.modules["custom_hooks"] = parent_pkg

    for fpath in sorted(filesystem.glob(hooks_dir, "*.py")):
        if fpath.name.startswith("_"):
            continue
        try:
            module_name = f"custom_hooks.{fpath.stem}"
            spec = importlib.util.spec_from_file_location(module_name, fpath)
            if spec is None or spec.loader is None:
                continue
            mod = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = mod
            spec.loader.exec_module(mod)
            # 外部钩子的可选导出只在动态发现边界探测；后续固定字段显式访问声明模型。
            if (
                hasattr(mod, "hook_tag_name")
                and (hasattr(mod, "hook_message") or hasattr(mod, "hook_fixator"))
            ):
                tag_fn = mod.hook_tag_name
                msg_fn = mod.hook_message if hasattr(mod, "hook_message") else None
                fixator_fn = mod.hook_fixator if hasattr(mod, "hook_fixator") else None
                if callable(tag_fn) and (callable(msg_fn) or callable(fixator_fn)):
                    system_prompt_fn = None
                    if hasattr(mod, "hook_system_prompt"):
                        system_prompt_fn = mod.hook_system_prompt
                        if not callable(system_prompt_fn) or iscoroutinefunction(system_prompt_fn):
                            raise TypeError(f"{fpath.name}: hook_system_prompt must be a synchronous callable")
                    hooks.append(MessageHookDefinition(
                        source_name=fpath.name,
                        tag_fn=tag_fn,
                        msg_fn=msg_fn if callable(msg_fn) else None,
                        fixator_fn=fixator_fn if callable(fixator_fn) else None,
                        system_prompt_fn=system_prompt_fn,
                    ))
                    logger.info("Loaded message hook: %s", fpath.name)
                else:
                    logger.info("Skipping %s: hook attributes are not callable", fpath.name)
            else:
                logger.info("Skipping %s: missing hook_tag_name or hook_message/hook_fixator", fpath.name)
        except Exception:
            logger.error("Failed to load message hook %s", fpath, exc_info=True)
    logger.info("Total message hooks loaded: %d", len(hooks))
    return hooks


def _call_hook_with_runtime_ctx(
    fn,
    session_id: str,
    workspace: str,
    runtime_ctx: "RuntimeContext | None"
    ):
    """调用 hook 函数，优先传入 runtime_ctx；旧签名不兼容时回退到两参数调用。

    只有参数绑定失败（异常直接抛在调用处，没有更深的帧）才回退，
    避免 hook 内部自身抛出的 TypeError 触发二次执行、重复推进缓存与计时状态。
    """
    try:
        return fn(session_id=session_id, workspace=workspace, runtime_ctx=runtime_ctx)
    except TypeError as exc:
        if exc.__traceback__ is not None and exc.__traceback__.tb_next is not None:
            raise
        return fn(session_id, workspace)


def _collect_hook_parts(
    hooks: list[MessageHookDefinition],
    session_id: str,
    workspace: str,
    runtime_ctx: "RuntimeContext | None" = None
    ) -> tuple[list[str], list[str]]:
    """分别收集 hook_message（非持久化）和 hook_fixator（持久化）的原始片段。"""
    hooks_parts: list[str] = []
    fixator_parts: list[str] = []
    for hook in hooks:
        tag = ""
        try:
            tag = _call_hook_with_runtime_ctx(hook.tag_fn, session_id, workspace, runtime_ctx)
            if not tag:
                continue
            if callable(hook.msg_fn):
                msg = _call_hook_with_runtime_ctx(hook.msg_fn, session_id, workspace, runtime_ctx)
                if msg:
                    hooks_parts.append(f"<|im_{tag}_start|>{msg}<|im_{tag}_end|>")
            if callable(hook.fixator_fn):
                fix = _call_hook_with_runtime_ctx(hook.fixator_fn, session_id, workspace, runtime_ctx)
                if fix:
                    fixator_parts.append(f"<|im_{tag}_fixator_start|>{fix}<|im_{tag}_fixator_end|>")
        except Exception:
            logger.warning("Failed to collect hook context | tag=%s", tag or "<unknown>", exc_info=True)
    return hooks_parts, fixator_parts


def collect_all_hooks_context(
    hooks: list[MessageHookDefinition],
    session_id: str,
    workspace: str,
    runtime_ctx: "RuntimeContext | None" = None
    ) -> tuple[str, str]:
    """一次性收集 custom_hooks 的 hooks_context 和 fixator_context。

    只遍历 hooks 一次，避免重复调用同一个 hook 的 tag_fn 导致状态/计时器紊乱。
    """
    hooks_parts, fixator_parts = _collect_hook_parts(hooks, session_id, workspace, runtime_ctx)
    hooks_context = "\n".join(hooks_parts)
    fixator_context = "\n".join(fixator_parts)
    logger.info(
        "Collected all hooks context | hooks=%d chars, fixator=%d chars",
        len(hooks_context), len(fixator_context),
    )
    return hooks_context, fixator_context


def extend_summary_message_context(
    message: CharacterConversationMessage, *, hooks: list[MessageHookDefinition],
    session_id: str, workspace: str, runtime_ctx: RuntimeContext,
) -> CharacterConversationMessage:
    """为一个新摘要收集一次后缀，保留其正式身份与受众。"""
    hooks_context, fixator_context = collect_all_hooks_context(
        hooks=hooks, session_id=session_id, workspace=workspace, runtime_ctx=runtime_ctx,
    )
    return message.model_copy(update={
        "message_suffix": fixator_context or None,
        "dynamic_message_suffix": hooks_context or None,
    })


def collect_hook_system_prompts(
    hooks: list[MessageHookDefinition],
    session_id: str,
    workspace: str,
    runtime_ctx: RuntimeContext | None = None,
) -> list[str]:
    """Collect hook instructions without invoking message or fixator callbacks."""
    prompts: list[str] = []
    for hook in hooks:
        if hook.system_prompt_fn is None:
            continue
        prompt = _call_hook_with_runtime_ctx(hook.system_prompt_fn, session_id, workspace, runtime_ctx)
        if prompt is None:
            continue
        if not isinstance(prompt, str):
            # 只关闭本次返回的原生协程，不等待或接管外部awaitable/Task。
            if isinstance(prompt, types.CoroutineType):
                prompt.close()
            raise TypeError(f"{hook.source_name}: hook_system_prompt must return str or None")
        prompt = prompt.strip()
        if prompt:
            prompts.append(prompt)
    return prompts


def build_agent_system_prompt(
    ctx: RuntimeContext,
    skill_blocks: list[str],
    tool_availability_scope: ToolAvailability = ToolAvailability.MAIN,
    profile: LLMProfile | None = None,
    session_id: str = "",
    loaded_toolsets: set[str] | None = None,
    *, main_identity: "MainAgentIdentity | None" = None,
    ) -> list[str]:
    """构建 Agent 使用的 system prompt 段落列表。"""
    return build_system_prompt(
        mode=ctx.mode,
        extra_blocks=skill_blocks,
        workspace=ctx.workspace,
        agentspace=str(ctx.agentspace),
        fork_path=str(ctx.fork_path),
        fix_fork_path=str(ctx.fix_path) if ctx.fix_path else "",
        fix_log_path=str(ctx.fix_log_path or ""),
        tool_availability_scope=tool_availability_scope,
        runtime_ctx=ctx,
        profile=profile,
        session_id=session_id,
        loaded_toolsets=loaded_toolsets,
        main_identity=main_identity,
    )


def collect_skill_prompts(skills_dir: Path | None = None) -> list[str]:
    """生成 skill 名称和描述清单，避免全量内容注入 system prompt。"""
    blocks: list[str] = []
    try:
        from abstract.skills.loader import list_skills

        if skills_dir is None:
            from system.application import Application
            from entity.constant import Namespace
            skills_dir = Application.current().get_system(ISandbox).get_base(Namespace.SKILLS)

        skills: list[dict] = list_skills(skills_dir=Path(skills_dir))
        if skills:
            lines: list[str] = [
                "Available skills (use RecallSkill to list all or load one):",
                "",
            ]
            for s in skills:
                name: str = s.get("name", "")
                description: str = s.get("description", "")
                line = f"- {name}"
                if description:
                    line += f": {description}"
                lines.append(line)
            blocks.append("\n".join(lines))
        return blocks
    except Exception as e:
        logger.exception("Failed to collect skill prompts: %s", e)
        return []


def build_full_history_messages(
    system_prompts: list[str],
    history: History,
    current_character_agent: str
    ) -> list[BaseMessage]:
    """构建包含 system prompts 和完整历史的消息列表。

    假设调用方已经把 hooks_context 等非持久化内容通过
    history.last_user_message.dynamic_message_suffix 注入；本函数只负责
    system prompt 与 History.get_messages 的拼接。
    """
    messages: list[BaseMessage] = [
        CharacterSystemMessage(role=Role.SYSTEM, character_name=current_character_agent, content=sp) for sp in system_prompts
    ]
    # 发送前强制配对：清理上次中断/异常残留的无配对 tool_calls，避免 LLM 400。
    # 幂等——仅剔除无对应 ToolResultMessage 的 tool_calls，不影响正常配对消息。
    history.remove_unpaired_tool_calls()
    messages.extend(history.get_messages(current_character_agent=current_character_agent))
    return messages


def build_toolset_catalog_block(
    loaded_toolsets: set[str],
    scope: ToolAvailability,
) -> str:
    """构建工具集目录提示词块。

    只包含当前 Loop 至少有一个可见且可用成员的工具集。
    每个工具集一行：名称 [loaded/not loaded]、工具名列表、简短描述。
    """
    from system.application import Application
    tool_registry = Application.current().get_system(IToolRegistry)
    catalog = tool_registry.get_toolset_catalog(scope, loaded_toolsets)
    if not catalog:
        return ""
    lines: list[str] = [
        "Toolsets (use LoadToolset to load a toolset before calling its tools):",
        "",
    ]
    for ts in catalog:
        status = "[loaded]" if ts.loaded else "[not loaded]"
        tools_str = ", ".join(ts.tools)
        line = f"- {ts.name} {status}: {tools_str}"
        if ts.description:
            line += f"\n  {ts.description}"
        lines.append(line)
    return "\n".join(lines)
