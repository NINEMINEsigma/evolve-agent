import { loadEnv } from './env.js';
import { resolveToken, resolveEndpoint } from './runtime.js';

// 先加载 .env,后续所有 process.env 读取才拿得到值
loadEnv();

function required(name) {
  const value = process.env[name];
  if (!value) {
    throw new Error(`缺少必填环境变量 ${name} —— 请写进 relay/.env(模板见 .env.example)`);
  }
  return value;
}

function bool(name, fallback) {
  const raw = process.env[name];
  if (raw === undefined || raw === '') return fallback;
  return !['0', 'false', 'no', 'off'].includes(String(raw).toLowerCase());
}

const GROUP_FILTER = (process.env.WPS_GROUP_FILTER || 'mention').toLowerCase();

export const config = {
  // ---- WPS 开放平台应用凭证(AK / SK)----
  appId: required('WPS_APP_ID'),
  appSecret: required('WPS_APP_SECRET'),
  // 企业 ID:@ 人时 mentions[].identity.company_id 实际必传,payload 里取不到时用这里的兜底
  companyId: process.env.WPS_COMPANY_ID || '',

  // ---- 消息过滤 ----
  // mention: 群聊只有 @ 了机器人才投递(默认);all: 群里所有消息都投递。单聊恒投递。
  groupFilter: GROUP_FILTER === 'all' ? 'all' : 'mention',
  // 忽略机器人自己发的消息,防止「发出去的话又被当成用户消息投回来」形成回环
  ignoreSelf: bool('WPS_IGNORE_SELF', true),
  // 机器人在会话内的身份 ID(如实测到的 LOLEOMG)。
  // 消息 mentions[].identity.id 给的是这个身份 ID,不是开放平台 AK;
  // 留空也能靠 identity.type === 'sp' 命中,填上更精确(群里存在多个应用时建议填)。
  botIdentityId: process.env.WPS_BOT_IDENTITY_ID || '',

  // ---- 投递 ----
  // 幂等窗口:同一条 message.id 在此时间内只处理一次
  dedupTtlMin: Number(process.env.DEDUP_TTL_MIN || 60),
  // 单次投递的重试间隔;全部失败后进 state/pending.json,由后台定时补投
  retryDelaysMs: [1000, 3000, 8000],
  pendingRetryIntervalMs: Number(process.env.PENDING_RETRY_INTERVAL_S || 30) * 1000,
  // 单条投递超时
  deliverTimeoutMs: Number(process.env.DELIVER_TIMEOUT_MS || 8000),

  // ---- HTTP ----
  // 本地端点鉴权 token(boot 自动生成)
  apiToken: resolveToken(),
  port: Number(process.env.PORT || 8080),

  // ---- 动态端点 ----
  // 启动时的初始值;运行期以 .runtime/session.json 为准,可用 tools/set-endpoint.mjs 热改
  endpointUrl: resolveEndpoint(),

  // ---- WPS 开放 API ----
  apiBase: (process.env.WPS_API_BASE || 'https://openapi.wps.cn').replace(/\/+$/, ''),
  eventEndpoint: process.env.WPS_EVENT_ENDPOINT || 'wss://openapi.wps.cn/v7/event/ws',
};
