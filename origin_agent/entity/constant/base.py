"""基础版本、角色、目录和持久化文件常量。"""

# ============================================================================
# 版本定义
# ============================================================================

HISTORY_A1V1_KEY = "A1V1"  # 使用通用有序回复内容的历史。
History_Version = HISTORY_A1V1_KEY
LEGACY_HISTORY_V6_KEY = "v6"  # A1V1 启用正式名称前写入的 key，仅用于读取。
LEGACY_HISTORY_V5_VERSION = "v5"  # 用协议快照派生正文和推理的历史。
LEGACY_HISTORY_V4_VERSION = "v4"  # 独立保存显示文本和原生回放项的历史。
LEGACY_HISTORY_V3_VERSION = "v3"  # 无 Responses 输出项的正式消息图。
LEGACY_HISTORY_VERSION = "v1"  # v1 历史只读兼容。
LEGACY_HISTORY_V2_VERSION = "v2"  # v2 历史只读兼容，旧 key 保留冻结快照。
# History 读取优先级，从当前格式到最早的可迁移格式。
HISTORY_READ_KEYS = (History_Version, LEGACY_HISTORY_V6_KEY, LEGACY_HISTORY_V5_VERSION, LEGACY_HISTORY_V4_VERSION, LEGACY_HISTORY_V3_VERSION, LEGACY_HISTORY_V2_VERSION, LEGACY_HISTORY_VERSION)


# ============================================================================
# 用户与主agent的角色名定义
# ============================================================================

SYSTEM_CHARACTER_NAME: str = "system"
USER_CHARACTER_NAME: str = "end-user"
# 主Agent默认角色名：所选SOUL同级元数据未配置 [character_name] 时的回退值。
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
