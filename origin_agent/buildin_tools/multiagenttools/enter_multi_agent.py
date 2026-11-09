"""
将当前主会话切换到多 Agent 协作模式。

进入后所有动态发现且有效的角色自动参与协作，无需手动注册 agents 列表。
所有活跃子 Agent 将被停止，multiagent 工具集将被禁用。
此后所有用户消息均由 MultiAgentLoop 处理：所有参与 Agent 共享同一份对话历史，
每条用户消息触发一轮串行级联响应：初始响应者组成队列逐个执行，
每个 Agent 完成后可通过 response_characters 动态指定后续响应者，
级联持续直到队列清空或达到最大深度。
可通过 ExitMultiAgent 退出回普通模式。
"""

from __future__ import annotations

from interface.filesystem import IFileSystem
from interface.llm_profile_store import ILLMProfileStore
from interface.sandbox import ISandbox
from interface.session_manager import ISessionManager
from interface.subagent_orchestrator import ISubAgentOrchestrator

import logging
from typing import Any

from abstract.tools.tool import (
    TypedTool, BaseToolSet, TypedToolExecution, ToolHandlerResult, ToolPostprocessEffect,
    tool_result,
)
from entity.puretype import CharacterProfile, EnterMultiAgentState, Loop, Role, ToolAvailability, ToolDangerLevel
from util.tool_results import error_output, output_from_data
from entity.constant import SYSTEM_CHARACTER_NAME
from entity.messages import CharacterConversationMessage
from entry.parent_agent_loop import ParentAgentLoop
from system.paths import get_templates_dir
from entry.multi_agent_loop import MultiAgentLoop

logger = logging.getLogger(__name__)


async def _prepare_enter_multi_agent(execution: TypedToolExecution[EnterMultiAgentState]) -> ToolHandlerResult[EnterMultiAgentState]:
    """进入多 Agent 协作模式。

    预期参数:
        agents: list[str] — 可选，参与协作的 Agent 角色名列表。
                  缺省时自动使用全部动态发现且有效的子Agent。
    """
    args = execution.arguments
    session_id = execution.context.session_id
    app = execution.context.app

    # 获取当前 ParentAgentLoop
    _parent_loop = app.get_system(ISessionManager).get_loop(session_id)
    if _parent_loop is None:
        return ToolHandlerResult[EnterMultiAgentState](output=error_output(f"No active loop found for session {session_id}"))
    elif isinstance(_parent_loop.loop, ParentAgentLoop):
        parent_loop = _parent_loop.loop
    else:
        return ToolHandlerResult[EnterMultiAgentState](output=error_output(f"loop is not {ParentAgentLoop.__name__}"))

    if parent_loop.loop_type is Loop.colloquy:
        return ToolHandlerResult[EnterMultiAgentState](
            output=error_output("Colloquy sessions cannot enter multi-agent mode"),
        )

    main_agent_name = parent_loop.current_character_agent

    # 动态扫描角色档案。无参进入过滤无效/重名角色；显式名称严格校验。
    from subagent.profile import CharacterProfileResolver
    resolver = CharacterProfileResolver(app.get_system(ISandbox), app.get_system(ILLMProfileStore))
    all_profiles = resolver.discover()
    explicit_agents: list[str] = args.get("agents") or []
    profiles: dict[str, CharacterProfile] = {}

    if explicit_agents:
        agents = list(explicit_agents)
        for name in agents:
            if name == main_agent_name:
                continue
            try:
                profiles[name] = resolver.require(name)
            except Exception as exc:
                return ToolHandlerResult[EnterMultiAgentState](output=error_output(str(exc), name=name))
    else:
        agents = []
        for profile in all_profiles:
            if profile.error is not None:
                logger.warning(
                    "Skipping unavailable character profile '%s': %s",
                    profile.name,
                    profile.error,
                )
                continue
            if profile.name in profiles:
                logger.warning(
                    "Skipping duplicate character name '%s' in multi-agent mode",
                    profile.name,
                )
                continue
            profiles[profile.name] = profile
            agents.append(profile.name)
        if not agents:
            return ToolHandlerResult[EnterMultiAgentState](output=error_output("No available sub-agents found in character directories"))

    # 将主Agent自身加入参与者列表。
    if main_agent_name not in agents:
        agents.insert(0, main_agent_name)

    # 加载多 Agent 系统提示词模板
    template_path = get_templates_dir() / "multiagent" / "multi_agent_system_prompt.txt"
    with app.get_system(IFileSystem).open_text(template_path, "r", encoding="utf-8") as f:
        system_prompt_template = f.read()

    from buildin_tools.multiagenttools.profile_builder import build_agent_profiles

    agent_profiles = build_agent_profiles(
        agents=agents,
        main_agent_name=main_agent_name,
        system_prompt_template=system_prompt_template,
        profiles=profiles,
        profile_store=app.get_system(ILLMProfileStore),
        session_id=session_id,
        skip_missing_subagent=False,
    )

    # 只准备模型档案；关闭子Agent、创建目标Loop和替换都在提交后的after执行。
    return ToolHandlerResult[EnterMultiAgentState](
        output=output_from_data(tool_result(
            success=True,
            mode="multi_agent",
            agents=agents,
            message=f"Session {session_id} switched to multi-agent mode with agents: {', '.join(agents)}",
        )),
        state=EnterMultiAgentState(agent_profiles=agent_profiles, main_agent_name=main_agent_name),
    )


class EnterMultiAgentTool(TypedTool[EnterMultiAgentState]):
    def __init__(self) -> None:
        super().__init__(
        state_type=EnterMultiAgentState,
        name="EnterMultiAgent",
        toolset="multiagent",
        availability=ToolAvailability.MAIN,
        danger_level=ToolDangerLevel.safe,
        schema={
            # 将当前主会话切换到多 Agent 协作模式。
            #
            # ## 功能
            # 把当前活跃主会话从 ParentAgentLoop 切换到 MultiAgentLoop。
            # 进入后所有已注册子 Agent 自动全部参与协作，共享同一份对话历史。
            # 用户每条消息触发一轮串行级联响应：
            # 初始 response_characters 组成队列，Agent 逐个执行，每个完成后可通过
            # response_characters 动态指定后续响应者（已在队列中则移到队首，不在则加到队尾），
            # 级联持续直到队列清空或达到最大深度。
            # 可通过 ExitMultiAgent 退出回普通模式。
            #
            # ## 前置条件
            # - 仅有活跃的主会话可以调用；子 Agent 会话不支持。
            # - 至少有一个有效的动态角色档案。
            #
            # ## 调用效果
            # - 所有活跃子 Agent 将被停止并清理。
            # - multiagent 工具集（run_subagent、chat_subagent 等）将被禁用。
            # - 此后所有用户消息由 MultiAgentLoop 处理：所有 Agent 共享同一 History，
            #   每条消息触发一轮串行级联响应：Agent 按队列逐个执行，
            #   通过 visible_characters 控制消息可见性，通过 response_characters 动态指定后续响应的 Agent。
            # - 级联按轮次进行，直到没有 Agent 指定下一响应者，或达到最大深度限制。
            #
            # ## 返回
            # ```json
            # { "success": true, "mode": "multi_agent", "agents": ["...", "..."], "message": "..." }
            # ```
            #
            # ## 何时使用
            # - 用户明确要求进入多 Agent 协作模式时。
            # - 已有至少一个已注册子 Agent，无需手动指定列表。
            #
            # ## 副作用 / 注意
            # - 当前会话的 loop 从 ParentAgentLoop 替换为 MultiAgentLoop。
            # - 所有活跃子 Agent 被停止并清理。
            # - multiagent 工具集被禁用。
            # - 主 Agent 会被无条件加入参与者列表。
            # - 可通过 ExitMultiAgent 退出回普通模式。
            # - 工具结果提交后切换，旧执行段收尾后由新模式主Agent自动接续。
            # - 本工具为批次末项；新模式接续仍可正常调用工具并指定级联响应者。
            #
            # ## 用户侧控制
            # - 用户每次发送消息时可从前端指定 visible_characters（消息对哪些 Agent 可见）
            #   和 response_characters（哪些 Agent 需要响应此消息）。
            # - 未指定时默认对所有 Agent 可见、所有 Agent 参与响应。
            # - 指定 @response(none) 或空列表时该消息不触发任何 Agent 响应。
            # - 因此并非每条消息都会触发全体级联——级联的参与者由用户指定的 response_characters 决定。
            "description": """Switch the current main session to multi-agent collaboration mode.

## Prerequisites
- Only an active main session can call this; sub-agent sessions are not supported.
- At least one valid dynamically discovered character profile must exist.

## Effect
- All active sub-agents will be stopped and cleaned up.
- The multiagent toolset (run_subagent, chat_subagent, etc.) will be disabled.
- From then on, all user messages are handled by MultiAgentLoop. All valid dynamically discovered character profiles automatically participate and share the same conversation history.
- Each user message triggers one round of serial cascading responses: the initial `response_characters` form a queue, agents execute one at a time, each waiting for the previous to fully complete before starting.
- Every agent reply may use `response_characters` to dynamically adjust the queue — agents already queued are moved to the front, new agents are appended to the back, self-nomination is ignored.
- The cascade continues until the queue is empty or the maximum depth (len(agents) * cascade_depth) is reached.
- Use `ExitMultiAgent` to switch back to normal mode.

## Returns
```json
{ "success": true, "mode": "multi_agent", "agents": ["...", "..."], "message": "..." }
```

## When to Use
- When the user explicitly asks to enter multi-agent collaboration mode.
- When at least one sub-agent is registered; no need to manually specify the agent list.

## Side Effects / Notes
- The session loop is replaced from ParentAgentLoop to MultiAgentLoop.
- All active sub-agents are stopped and cleaned up.
- The multiagent toolset is disabled.
- The main agent is always forcibly included in the participant list.
- Use `ExitMultiAgent` to exit back to normal mode.
- The mode switches after the tool result is committed. The old execution segment then finishes cleanup, and the main Agent automatically continues from the committed history in multi-agent mode without another user message.
- This tool ends the accepted tool batch; later calls in the same batch are discarded. The continued main Agent may use tools normally and nominate other participants through response_characters.

## User-Side Controls
- When sending each message, the user can specify `visible_characters` (which agents can see the message) and `response_characters` (which agents should respond) from the frontend.
- If not specified, the message is visible to all agents and all agents participate in the cascade.
- Specifying `@response(none)` or an empty list means no agent responds to that message.
- Therefore, not every message triggers a full cascade — the participants are determined by the user-specified `response_characters`.""",
            "parameters": {
                "type": "object",
                "properties": {
                    "agents": {
                        "type": "array",
                        "items": { "type": "string" },
                        "description": "Optional list of dynamically discovered character names to participate. If omitted, all valid character profiles are included.",
                    }
                },
            },
        },
        is_async=True,
        accepts_following_calls=False,
    )

    async def handle(self, execution: TypedToolExecution[EnterMultiAgentState]) -> ToolHandlerResult[EnterMultiAgentState]:
        return await _prepare_enter_multi_agent(execution)

    async def after_handle(self, execution: TypedToolExecution[EnterMultiAgentState]) -> ToolPostprocessEffect:
        state = execution.state
        if state is None:
            return ToolPostprocessEffect()

        context = execution.context
        parent_loop = context.loop
        if not isinstance(parent_loop, ParentAgentLoop):
            raise TypeError("Entering multi-Agent mode requires the original parent Loop")
        app = context.app
        manager = app.get_system(ISessionManager)
        current = manager.get_loop(context.session_id)
        if current is None or current.loop is not parent_loop:
            raise RuntimeError("Session Loop changed during multi-Agent preparation")
        await app.get_system(ISubAgentOrchestrator).shutdown(context.session_id)
        multi_loop = MultiAgentLoop(
            app=app, session_id=context.session_id, history=parent_loop.history,
            agents=state.agent_profiles, sink=parent_loop.get_sink(),
            main_agent_name=state.main_agent_name, main_profile=parent_loop.active_llm_profile,
            main_identity=parent_loop.main_agent_identity,
            history_store_dir=parent_loop.history_store_dir,
        )
        multi_loop.load_toolsets(list(parent_loop.get_loaded_toolsets()))
        await manager.replace_loop(context.session_id, multi_loop, continue_reply=True)
        return ToolPostprocessEffect(loop_replaced=True, stop_current_round=True)


TOOLSET = BaseToolSet(name="multiagent", tools=(EnterMultiAgentTool(),))
