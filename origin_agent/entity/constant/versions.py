"""easysave 类型稳定名版本常量。"""

from .base import History_Version

# ============================================================================
# easysave 类型稳定名版本
# ============================================================================
# 与 ES key 常量（如 History_Version）不同，这些版本号用于构造 easysave
# type_token 的稳定名格式 "{version}::{ClassName}"，使类名变更或模块移动
# 后旧文件仍可通过 namespace 别名加载。命名以 _Type_Version 结尾避免与
# ES key 常量混淆。

History_Type_Version = History_Version  # History 根稳定名使用写盘版本。
ToolResultMessage_Type_Version = "v3"  # 正式工具正文、元信息与嵌入消息。
StructuredDataBlock_Type_Version = "v3"  # 结构化 JSON 数据块稳定名。
EmbeddedUserMessage_Type_Version = "v3"  # 工具结果内嵌入用户消息稳定名。
ToolCallMeta_Type_Version = "v1"  # 调用元信息字段未变，仅登记稳定名。
ModTextBlock_Type_Version = "v1"  # 含正文和加载来源的正式消息块。
LLMProfileData_Type_Version = "v2.2"  # 含 SDK 初始化选项的 Profile 根稳定名。
LEGACY_LLM_PROFILE_DATA_V2_1_TYPE_VERSION = "v2.1"  # 含 Read 媒体路由策略的旧根稳定名。
LEGACY_LLM_PROFILE_DATA_TYPE_VERSION = "v2"  # 旧 Profile 根稳定名，只读兼容。
SessionApprovalModeState_Type_Version = "v1"
AgentLoopSettings_Type_Version = "v1"  # 全局工具循环配置根对象的稳定类型版本。
SessionFileChanges_Type_Version = "v1"  # 会话文件操作聚合根、条目和作者的稳定类型版本。
