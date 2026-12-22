"""History 懒持久化与磁盘 I/O 恢复常量。"""

# 主会话脏 History 的统一刷盘周期（秒）
HISTORY_PERSISTENCE_INTERVAL_SECONDS: float = 30.0

# 磁盘 I/O 故障总尝试次数（首次 + 3 次重试）
HISTORY_PERSISTENCE_MAX_ATTEMPTS: int = 4

# 磁盘 I/O 故障每轮重试的固定间隔（秒）
HISTORY_PERSISTENCE_RETRY_DELAY_SECONDS: float = 2.0
