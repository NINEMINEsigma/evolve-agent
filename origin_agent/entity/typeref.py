"""easysave 类型稳定名映射注册表。

为关键持久化类型分配版本化稳定名（format: "{version}::{ClassName}"），
使未来类名变更或模块移动后旧文件仍可通过 namespace 别名加载。

typespace（Type→稳定名）用于保存时写出稳定名；
namespace（稳定名→Type + 旧格式别名→Type）用于加载时反查类型。
make_config() 封装 EasySaveConfig 构造，供所有 easysave 调用点使用。
"""
from __future__ import annotations

from pathlib import Path
from typing import Type

from easysave import EasySaveConfig

from entity.constant import (
    LLMProfileData_Type_Version,
    LEGACY_LLM_PROFILE_DATA_TYPE_VERSION,
    LEGACY_LLM_PROFILE_DATA_V2_1_TYPE_VERSION,
    SessionApprovalModeState_Type_Version,
    SessionFileChanges_Type_Version,
    AgentLoopSettings_Type_Version,
    SESSION_GOALS_TYPE_VERSION, SESSION_GOAL_TRANSFER_TYPE_VERSION,
    SESSION_CONTEXT_LIMIT_TYPE_VERSION,
)
from entity.history_type import WRITE_NAMES
from entity.history_type.registry import read_namespace
from entity.puretype.llm import LLMProfileData
from entity.puretype.agent_settings import AgentLoopSettingsData
from entity.puretype.context_limit import ContextLimitMode, SessionContextLimitData
from entity.puretype.approval import SessionApprovalModeState
from entity.puretype.session_goals import (
    TodoStatus, GoalStatus, GoalJournalKind, GoalTransferState,
    SessionTodoItem, GoalTodoSnapshot, SessionGoalRecord, GoalJournalEntry,
    SessionGoalsData, GoalTransferDeletionAuthorization, GoalTransferRecord,
)
from entity.puretype.session_file_changes import (
    SessionFileChangesData, SessionFileChangeEntry, SessionFileChangeActor,
)

# Type → 稳定名（保存时使用）
typespace: dict[Type, str] = {
    **WRITE_NAMES,
    ContextLimitMode: f"{SESSION_CONTEXT_LIMIT_TYPE_VERSION}::ContextLimitMode",
    SessionContextLimitData: f"{SESSION_CONTEXT_LIMIT_TYPE_VERSION}::SessionContextLimitData",
    TodoStatus: f"{SESSION_GOALS_TYPE_VERSION}::TodoStatus",
    GoalStatus: f"{SESSION_GOALS_TYPE_VERSION}::GoalStatus",
    GoalJournalKind: f"{SESSION_GOALS_TYPE_VERSION}::GoalJournalKind",
    SessionTodoItem: f"{SESSION_GOALS_TYPE_VERSION}::SessionTodoItem",
    GoalTodoSnapshot: f"{SESSION_GOALS_TYPE_VERSION}::GoalTodoSnapshot",
    SessionGoalRecord: f"{SESSION_GOALS_TYPE_VERSION}::SessionGoalRecord",
    GoalJournalEntry: f"{SESSION_GOALS_TYPE_VERSION}::GoalJournalEntry",
    SessionGoalsData: f"{SESSION_GOALS_TYPE_VERSION}::SessionGoalsData",
    GoalTransferState: f"{SESSION_GOAL_TRANSFER_TYPE_VERSION}::GoalTransferState",
    GoalTransferDeletionAuthorization: f"{SESSION_GOAL_TRANSFER_TYPE_VERSION}::GoalTransferDeletionAuthorization",
    GoalTransferRecord: f"{SESSION_GOAL_TRANSFER_TYPE_VERSION}::GoalTransferRecord",
    AgentLoopSettingsData: f"{AgentLoopSettings_Type_Version}::AgentLoopSettingsData",
    SessionFileChangesData: f"{SessionFileChanges_Type_Version}::SessionFileChangesData",
    SessionFileChangeEntry: f"{SessionFileChanges_Type_Version}::SessionFileChangeEntry",
    SessionFileChangeActor: f"{SessionFileChanges_Type_Version}::SessionFileChangeActor",
    LLMProfileData: f"{LLMProfileData_Type_Version}::{LLMProfileData.__name__}",
    SessionApprovalModeState: (
        f"{SessionApprovalModeState_Type_Version}::{SessionApprovalModeState.__name__}"
    ),
}

# 稳定名 → Type（加载时使用）
namespace: dict[str, Type] = {
    **{token: cls for cls, token in WRITE_NAMES.items()},
    f"{SESSION_CONTEXT_LIMIT_TYPE_VERSION}::ContextLimitMode": ContextLimitMode,
    f"{SESSION_CONTEXT_LIMIT_TYPE_VERSION}::SessionContextLimitData": SessionContextLimitData,
    f"{SESSION_GOALS_TYPE_VERSION}::TodoStatus": TodoStatus,
    f"{SESSION_GOALS_TYPE_VERSION}::GoalStatus": GoalStatus,
    f"{SESSION_GOALS_TYPE_VERSION}::GoalJournalKind": GoalJournalKind,
    f"{SESSION_GOALS_TYPE_VERSION}::SessionTodoItem": SessionTodoItem,
    f"{SESSION_GOALS_TYPE_VERSION}::GoalTodoSnapshot": GoalTodoSnapshot,
    f"{SESSION_GOALS_TYPE_VERSION}::SessionGoalRecord": SessionGoalRecord,
    f"{SESSION_GOALS_TYPE_VERSION}::GoalJournalEntry": GoalJournalEntry,
    f"{SESSION_GOALS_TYPE_VERSION}::SessionGoalsData": SessionGoalsData,
    f"{SESSION_GOAL_TRANSFER_TYPE_VERSION}::GoalTransferState": GoalTransferState,
    f"{SESSION_GOAL_TRANSFER_TYPE_VERSION}::GoalTransferDeletionAuthorization": GoalTransferDeletionAuthorization,
    f"{SESSION_GOAL_TRANSFER_TYPE_VERSION}::GoalTransferRecord": GoalTransferRecord,
    f"{AgentLoopSettings_Type_Version}::AgentLoopSettingsData": AgentLoopSettingsData,
    f"{SessionFileChanges_Type_Version}::SessionFileChangesData": SessionFileChangesData,
    f"{SessionFileChanges_Type_Version}::SessionFileChangeEntry": SessionFileChangeEntry,
    f"{SessionFileChanges_Type_Version}::SessionFileChangeActor": SessionFileChangeActor,
    f"{LLMProfileData_Type_Version}::{LLMProfileData.__name__}": LLMProfileData,
    f"{LEGACY_LLM_PROFILE_DATA_TYPE_VERSION}::LLMProfileData": LLMProfileData,
    f"{LEGACY_LLM_PROFILE_DATA_V2_1_TYPE_VERSION}::LLMProfileData": LLMProfileData,
    f"{SessionApprovalModeState_Type_Version}::{SessionApprovalModeState.__name__}": (
        SessionApprovalModeState
    ),
}


def make_config(path: str | Path) -> EasySaveConfig:
    """构造带有项目类型映射的 EasySaveConfig。"""
    return EasySaveConfig(
        path=str(path),
        typespace=typespace,
        namespace=namespace,
    )


def make_history_read_config(path: str | Path, stored_key: str) -> EasySaveConfig:
    """Decode each History version into its own shape without changing save mappings."""
    return EasySaveConfig(
        path=str(path), typespace=typespace, namespace=namespace | read_namespace(stored_key),
    )
