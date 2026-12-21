"""基础版本、角色、目录和持久化文件常量。"""

# ============================================================================
# 版本定义
# ============================================================================

HISTORY_A1V1_KEY = "A1V1"  # 通用有序回复内容，媒体发送规则为布尔值，仅读。
HISTORY_A1V2_KEY = "A1V2"  # 媒体发送规则为三态的正式历史。
History_Version = HISTORY_A1V2_KEY
LEGACY_HISTORY_V3_VERSION = "v3"  # 无 Responses 输出项的正式消息图。
LEGACY_HISTORY_VERSION = "v1"  # v1 历史只读兼容。
LEGACY_HISTORY_V2_VERSION = "v2"  # v2 历史只读兼容，旧 key 保留冻结快照。
# History 读取优先级，从当前格式到最早的可迁移格式。
HISTORY_READ_KEYS = (History_Version, HISTORY_A1V1_KEY, LEGACY_HISTORY_V3_VERSION, LEGACY_HISTORY_V2_VERSION, LEGACY_HISTORY_VERSION)


LEGACY_CONTEXT_EXTENSION_TAG = "legacy_context"  # 仅承载 v1～v3 的旧后缀原文。
CONTEXT_EXTENSION_TAG_PATTERN = r"[A-Za-z_][A-Za-z0-9_-]*"  # 标签按整串匹配。
CONTEXT_EXTENSION_TAG_STORAGE_PREFIX = "tag:"  # 避免标签被 easysave 解释为对象引用。
CONTEXT_EXTENSION_TEXT_STORAGE_PREFIX = "text:"  # 避免正文被 easysave 解释为对象引用。
HISTORY_TEXT_STORAGE_PREFIX = "text:"  # A1V1/A1V2 保存时为可能与 easysave 引用混淆的字符串加一层前缀。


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

# 会话索引格式版本：v2 为版本化对象根，移除 loop_type/agents 并使用
# fixed_builtin / loaded_toolsets_locked / loaded_toolsets 会话字段。
SESSION_INDEX_VERSION: int = 2

# easysave 会话索引的 namespace key
SESSION_EASYSAVE_KEY: str = "_sessions"
