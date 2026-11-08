"""Agentspace 编辑器的目录、监听和原子写入常量。"""

from .filesystem import FILESYSTEM_INTERNAL_ATOMIC_TMP_SUFFIX

# ============================================================================
# Agentspace 编辑器
# ============================================================================

# 用户可恢复删除的内部垃圾桶布局（均位于 ws: 根目录下）
AGENTSPACE_TRASH_DIR_NAME: str = ".trash"
AGENTSPACE_TRASH_ITEMS_DIR_NAME: str = "items"
AGENTSPACE_TRASH_METADATA_FILENAME: str = "metadata.json"
AGENTSPACE_TRASH_PAYLOAD_NAME: str = "payload"
AGENTSPACE_TRASH_STAGING_PREFIX: str = ".staging-"
AGENTSPACE_TRASH_COMMITTED_FILENAME: str = "COMMITTED"
AGENTSPACE_INTERNAL_DIR_NAME: str = ".agentspace"

# 文件变化监听与 SSE 实时同步
AGENTSPACE_WATCH_DEBOUNCE_MS: int = 120
AGENTSPACE_EVENT_QUEUE_SIZE: int = 256
AGENTSPACE_SSE_HEARTBEAT_SECONDS: float = 15.0
# 聊天 WebSocket agentspace 事件转发：单事件发送超时（秒，慢消费者驱逐）与
# 折叠告警限流时间窗（秒，窗口内只记一条 WARNING 并携带累计 dropped）
AGENTSPACE_WS_SEND_TIMEOUT_SECONDS: float = 20.0
AGENTSPACE_WS_COALESCE_LOG_WINDOW_SECONDS: float = 60.0

# 工作空间内部原子写事务的共享忽略标记；监听器按文件名包含关系过滤，嵌套备份可继承。
AGENTSPACE_ATOMIC_TMP_SUFFIX: str = FILESYSTEM_INTERNAL_ATOMIC_TMP_SUFFIX
# 编辑器恢复冲突命名
AGENTSPACE_RESTORE_SUFFIX: str = ".restored"
AGENTSPACE_RECOVERED_PREFIX: str = "recovered-"
