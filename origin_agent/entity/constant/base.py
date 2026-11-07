"""基础版本、角色、目录和持久化文件常量。"""

# ============================================================================
# 版本定义
# ============================================================================

History_Version = "v3"
LEGACY_HISTORY_VERSION = "v1"  # v1 历史只读兼容，正常保存只更新 v3。
LEGACY_HISTORY_V2_VERSION = "v2"  # v2 历史只读兼容，旧 key 保留冻结快照。


# ============================================================================
# 用户与主agent的角色名定义
# ============================================================================

SYSTEM_CHARACTER_NAME: str = "system"
USER_CHARACTER_NAME: str = "end-user"
# 主Agent默认角色名：SOUL.md.meta 未配置 [character_name] 时的回退值。
DEFAULT_MAIN_AGENT_CHARACTER_NAME: str = "main-agent"
# 向后兼容别名，等价于 DEFAULT_MAIN_AGENT_CHARACTER_NAME。
MAIN_AGENT_CHARACTER_NAME: str = DEFAULT_MAIN_AGENT_CHARACTER_NAME
# 使用时用于在列表字段指代所有agents
ALL_AGENTS_CHARACTER_REF_NAME: str = "all-agents"


# ============================================================================
# 自定义插件目录
# ============================================================================

CUSTOM_TOOLS_DIR: str = "custom_tools"


# ============================================================================
# 内部文件位置
# ============================================================================

# 工具 allowlist 持久化文件名 — 存放于 workspace/ 下，用于记录用户始终允许的工具调用
TOOL_ALLOWLIST_FILENAME: str = "tool_allowlist.json"

# 会话存储目录名（位于 workspace/ 下）
SESSIONS_DIR_NAME: str = "sessions"

# easysave 会话索引的 namespace key
SESSION_EASYSAVE_KEY: str = "_sessions"
