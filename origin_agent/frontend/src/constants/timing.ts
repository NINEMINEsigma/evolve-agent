/** 超时/间隔常量 (ms) */
export const TIMING = {
  TOOLTIP_HIDE_DELAY:    80,      // tooltip 延迟隐藏
  CONTEXT_TOOLTIP_HIDE_DELAY: 250, // 上下文浮层允许鼠标跨越宿主间隙的隐藏延迟（毫秒）
  WS_KEEPALIVE:          20_000,  // WebSocket keepalive 间隔
  WS_RECONNECT_BASE:     1_000,   // WebSocket 重连延迟基数
  WS_MAX_RECONNECT_DELAY: 30_000, // WebSocket 最大重连延迟
  WS_MAX_RECONNECT_TRIES: 10,     // WebSocket 最大重连次数
  CRITICAL_REQUEST_TIMEOUT: 15_000, // 会话预检与 History 关键请求硬截止
  TASK_POLL_INTERVAL:    3_000,   // 后台任务轮询
  SESSION_INDEX_POLL_INTERVAL: 3_000, // 全局主会话列表和标签同步间隔（请求结算后）
  MAIN_SESSION_ACTIVITY_POLL_INTERVAL: 1_000, // 主会话活动快照轮询
  SESSION_FILE_CHANGES_POLL_INTERVAL: 3_000, // 文件修改摘要串行轮询间隔
  LOCK_POLL_INTERVAL:    3_000,   // agentspace 旧锁轮询（兼容常量，编辑器已改用 SSE）
  AGENTSPACE_EVENT_RECONNECT_NOTICE: 3_000, // SSE 中断状态提示延迟
  CRON_TICK:             1_000,   // 定时任务倒计时 tick
  CRON_WINDOW:           60_000,  // 定时任务倒计时显示窗口
  COPY_RESET_DELAY:      2_000,   // 复制成功状态复位
  DIAGNOSTICS_TICK:      500,     // 诊断 tick
  SPLASH_MIN_DISPLAY:    800,     // 启动屏最小显示
  SPLASH_MAX_DISPLAY:    3_000,   // 启动屏最大显示
  SPLASH_FADE_DELAY:     500,     // 启动屏淡出
  RECV_STALL_ACTIVE:     2_000,   // 接收停滞阈值（活跃）
  RECV_STALL_INACTIVE:   30_000,  // 接收停滞阈值（非活跃）
  PONG_STALL:            35_000,  // Pong 停滞阈值
  EDGE_DRAWER_CLOSE:     400,     // 边缘抽屉关闭延迟
  EDGE_DRAWER_PEEK:      250,     // 边缘抽屉 peek 延迟
  INPUT_DEBOUNCE:        180,     // 输入防抖
  CHARACTER_AVATAR_REFRESH_DEBOUNCE: 1_000, // 角色头像映射事件去抖重拉
  SESSION_VARIABLES_REFRESH_DEBOUNCE: 1_000, // 会话变量池文件事件去抖重拉
  SESSION_TAB_CAPABILITIES_REFRESH_DEBOUNCE: 1_000, // 会话 Tab 能力探测事件去抖
  CHARACTER_PROFILES_REFRESH_DEBOUNCE: 1_000, // 角色档案事件去抖重拉
  MENU_SCROLL_DEBOUNCE:  150,     // 菜单滚动防抖
  USER_SCROLL_INTENT_WINDOW: 200,  // 用户滚动意图有效窗口（ms）
  SMOOTH_SCROLL_FALLBACK:   800,  // scrollend 不可用时的平滑滚动保护回退时间（ms）
} as const;
