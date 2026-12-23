"""ApprovalExecutor — 统一审批执行器。

提供纯函数 `execute_with_approval`，封装 dangerous/write 判断、白名单检查、
脱手/正常两种审批模式、拒绝结果构建和 allow_always 加白名单；统一主会话与
子 Agent 路径共用同一实现。
"""

from __future__ import annotations

from interface.tool_registry import IToolRegistry

import json
import logging
from typing import TYPE_CHECKING

from entity.puretype import ApprovalOutcome, ApprovalMode, ApprovalResult, ToolDangerLevel
from system.approval.handsfree import get_approval_mode, is_handsfree_mode
from system.approval.core import build_denied_tool_result, request_user_confirm
from system.approval.allowlist import add_allowed as add_tool_allowlist_entry
from system.approval.allowlist import is_allowed as is_tool_allowlisted
from system.approval.policy import needs_approval as _policy_needs_approval, MAIN_SESSION_POLICY

if TYPE_CHECKING:
    from interface.agent_interaction import IAgentInteraction

logger = logging.getLogger(__name__)


def _build_approval_content(tool_name: str, approval_args: dict) -> str:
    """构建审批请求的描述文本。"""
    params = json.dumps(approval_args, ensure_ascii=False)
    return f"Tool: {tool_name}\nParameters: {params}"


def _needs_approval(tool_name: str, session_id: str) -> bool:
    """判断工具是否需要审批（主会话策略）。

    委托到 needs_approval，使用 MAIN_SESSION_POLICY：
    - dangerous 级别始终需要
    - write 级别仅在脱手模式下需要
    - safe 直接执行
    """
    from system.application import Application
    tool_registry = Application.current().get_system(IToolRegistry)
    danger_level: ToolDangerLevel = tool_registry.get_danger_level(tool_name)
    approval_mode = get_approval_mode(session_id)
    return _policy_needs_approval(MAIN_SESSION_POLICY, danger_level, approval_mode)


async def execute_with_approval(
    tool_name: str,
    args: dict,
    session_id: str,
    *,
    interaction: "IAgentInteraction",
    review_args: dict | None = None,
    ) -> ApprovalOutcome:
    """统一的工具审批流程。

    封装 dangerous/write 判断、白名单检查、脱手/正常两种审批模式、
    拒绝结果构建和 allow_always 加白名单的全部逻辑。

    Args:
        tool_name: 工具名称。
        args: 工具参数 dict（审批通过后会原地修改，加入 _pre_approved / _approval_action）。
        session_id: 会话 ID。
        review_args: 服务端准备的完整审批材料，仅用于展示与白名单匹配。
        interaction: IAgentInteraction 实例，用于手动模式通过前端请求审批。

    Returns:
        ApprovalOutcome:
            - denied=True 时，deny_result 包含错误信息，调用方应跳过工具分发。
            - denied=False 时，args 已被原地修改（_pre_approved / _approval_action），调用方继续分发。
    """
    # YOLO 模式：所有工具直接自动批准，无例外
    if get_approval_mode(session_id) == ApprovalMode.YOLO:
        args["_pre_approved"] = True
        args["_approval_action"] = "allow_once"
        return ApprovalOutcome(denied=False, approved_args=args)

    # 不需要审批的工具：直接放行
    if not _needs_approval(tool_name, session_id):
        return ApprovalOutcome(denied=False, approved_args=args)

    # 构建审批用参数（去除内部 _session_id）
    material = args if review_args is None else review_args
    approval_args = {k: v for k, v in material.items() if k != "_session_id"}

    # 获取 danger_level 用于 critical 级别特殊处理
    from system.application import Application
    tool_registry = Application.current().get_system(IToolRegistry)
    danger_level: ToolDangerLevel = tool_registry.get_danger_level(tool_name)

    # critical 级别：始终需要审批，跳过 allowlist 检查
    if danger_level != ToolDangerLevel.critical:
        # 白名单检查：匹配则跳过审批，直接允许
        if is_tool_allowlisted(tool_name, approval_args):
            args["_pre_approved"] = True
            args["_approval_action"] = "allow_once"
            return ApprovalOutcome(denied=False, approved_args=args)

    # 请求审批
    handsfree = is_handsfree_mode(session_id)
    approval: ApprovalResult

    if handsfree and danger_level != ToolDangerLevel.critical:
        # 脱手模式（非 critical）：通过项目级审批 Profile 自动审批
        approval = await request_user_confirm(
            session_id, tool_name, approval_args,
            reason=str(args.get("reason", "")),
            content=_build_approval_content(tool_name, approval_args),
            interaction=interaction,
        )
    else:
        # 正常模式 或 critical 级别：通过注入的交互接口请求前端用户审批
        approval = await interaction.request_approval(
            tool_name=tool_name,
            args=approval_args,
            reason=str(args.get("reason", "")),
            content=_build_approval_content(tool_name, approval_args),
            session_id=session_id,
        )

    # 拒绝
    if approval.action == "deny":
        return ApprovalOutcome(
            denied=True,
            infrastructure_failure=approval.infrastructure_failure,
            deny_result=build_denied_tool_result(approval),
            approved_args=args,
        )

    # 允许：非脱手模式的 allow_always 加入白名单（critical 级别除外）
    if approval.action == "allow_always" and not handsfree and danger_level != ToolDangerLevel.critical:
        add_tool_allowlist_entry(tool_name, approval_args)

    args["_pre_approved"] = True
    args["_approval_action"] = approval.action
    return ApprovalOutcome(denied=False, approved_args=args)
