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
    History_Type_Version, ModTextBlock_Type_Version, LEGACY_HISTORY_VERSION,
    LLMProfileData_Type_Version,
    LEGACY_LLM_PROFILE_DATA_TYPE_VERSION,
    AgentConfig_Type_Version,
    SessionApprovalModeState_Type_Version,
    SessionFileChanges_Type_Version,
    AgentLoopSettings_Type_Version,
)
from entity.messages import History, ModTextBlock
from entity.puretype.llm import LLMProfileData
from entity.puretype.agent import AgentConfig
from entity.puretype.agent_settings import AgentLoopSettingsData
from entity.puretype.approval import SessionApprovalModeState
from entity.puretype.session_file_changes import (
    SessionFileChangesData, SessionFileChangeEntry, SessionFileChangeActor,
)

# Type → 稳定名（保存时使用）
typespace: dict[Type, str] = {
    ModTextBlock: f"{ModTextBlock_Type_Version}::ModTextBlock",
    AgentLoopSettingsData: f"{AgentLoopSettings_Type_Version}::AgentLoopSettingsData",
    SessionFileChangesData: f"{SessionFileChanges_Type_Version}::SessionFileChangesData",
    SessionFileChangeEntry: f"{SessionFileChanges_Type_Version}::SessionFileChangeEntry",
    SessionFileChangeActor: f"{SessionFileChanges_Type_Version}::SessionFileChangeActor",
    History: f"{History_Type_Version}::{History.__name__}",
    LLMProfileData: f"{LLMProfileData_Type_Version}::{LLMProfileData.__name__}",
    AgentConfig: f"{AgentConfig_Type_Version}::{AgentConfig.__name__}",
    SessionApprovalModeState: (
        f"{SessionApprovalModeState_Type_Version}::{SessionApprovalModeState.__name__}"
    ),
}

# 稳定名 → Type（加载时使用）
namespace: dict[str, Type] = {
    f"{LEGACY_HISTORY_VERSION}::History": History,
    f"{ModTextBlock_Type_Version}::ModTextBlock": ModTextBlock,
    f"{AgentLoopSettings_Type_Version}::AgentLoopSettingsData": AgentLoopSettingsData,
    f"{SessionFileChanges_Type_Version}::SessionFileChangesData": SessionFileChangesData,
    f"{SessionFileChanges_Type_Version}::SessionFileChangeEntry": SessionFileChangeEntry,
    f"{SessionFileChanges_Type_Version}::SessionFileChangeActor": SessionFileChangeActor,
    f"{History_Type_Version}::{History.__name__}": History,
    f"{LLMProfileData_Type_Version}::{LLMProfileData.__name__}": LLMProfileData,
    f"{LEGACY_LLM_PROFILE_DATA_TYPE_VERSION}::LLMProfileData": LLMProfileData,
    f"{AgentConfig_Type_Version}::{AgentConfig.__name__}": AgentConfig,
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
