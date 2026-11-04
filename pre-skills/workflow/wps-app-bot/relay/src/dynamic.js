import { config } from './config.js';
import { resolveEndpoint } from './runtime.js';
import { formatForAgent } from './format.js';
import { clearPending, findRecord, markPending, readPending } from './store.js';

/**
 * 动态端点投递器。
 *
 * 数据流:relay → 落盘(防丢) → POST 到 /dynamic/{session}/{agent}/{name}。
 * 每条消息一次独立 POST,网关把它们各自变成一条系统消息,
 * 因此在 agent 处理上一条时到达的消息不会消失 —— 天然全双工。
 *
 * 投递失败不会丢消息:先进 state/pending.json,后台每 N 秒补投,也可手工 replay。
 */

let cachedEndpoint = '';
let cachedAt = 0;
const ENDPOINT_CACHE_MS = 3000; // 让 tools/set-endpoint.mjs 的热改在 3 秒内生效

/** 当前生效的动态端点(带短缓存,支持运行期热切换) */
export function currentEndpoint() {
  const now = Date.now();
  if (now - cachedAt > ENDPOINT_CACHE_MS) {
    cachedEndpoint = resolveEndpoint();
    cachedAt = now;
  }
  return cachedEndpoint;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** 单次 POST。返回 { ok, fatal, error } */
async function postOnce(url, record) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), config.deliverTimeoutMs);
  try {
    const res = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Wps-Event': 'kso.app_chat.message.create',
        'X-Wps-Seq': String(record.seq),
      },
      body: JSON.stringify({ message: formatForAgent(record) }),
      signal: controller.signal,
    });

    if (res.ok) return { ok: true };

    const detail = await res.text().catch(() => '');
    // 404 = 端点不存在(没注册或会话重启后失效);400 = 端点参数被拒。重试无意义。
    const fatal = res.status === 404 || res.status === 400;
    return {
      ok: false,
      fatal,
      error: `HTTP ${res.status} ${detail.slice(0, 160)}`.trim(),
    };
  } catch (err) {
    const error = err?.name === 'AbortError'
      ? `投递超时(${config.deliverTimeoutMs}ms)`
      : `投递异常: ${err?.message || err}`;
    return { ok: false, fatal: false, error };
  } finally {
    clearTimeout(timer);
  }
}

/**
 * 投递一条记录:带退避重试;最终失败进待补投队列。
 * 返回 { ok, error }
 */
export async function deliver(record) {
  const url = currentEndpoint();
  if (!url) {
    const error = '未配置动态端点(先 RegisterDynamicEndpoint 再 node tools/set-endpoint.mjs <url>)';
    markPending(record, error);
    console.warn(`[deliver] seq=${record.seq} 跳过投递:${error}`);
    return { ok: false, error };
  }

  const delays = config.retryDelaysMs;
  let lastError = '';
  for (let attempt = 0; attempt <= delays.length; attempt += 1) {
    const result = await postOnce(url, record);
    if (result.ok) {
      clearPending(record.seq);
      console.log(`[deliver] seq=${record.seq} msg=${record.msg_id} → 已投递(${url})`);
      return { ok: true };
    }
    lastError = result.error;
    if (result.fatal) {
      markPending(record, lastError);
      console.error(`[deliver] seq=${record.seq} 投递被端点拒绝,不重试:${lastError}`);
      return { ok: false, error: lastError };
    }
    if (attempt < delays.length) {
      console.warn(`[deliver] seq=${record.seq} 第 ${attempt + 1} 次投递失败:${lastError},${delays[attempt]}ms 后重试`);
      await sleep(delays[attempt]);
    }
  }

  markPending(record, lastError);
  console.error(`[deliver] seq=${record.seq} 投递最终失败,已进待补投队列:${lastError}`);
  return { ok: false, error: lastError };
}

/** 补投队列里所有待投消息(relay 定时调用 / tools/inbox.mjs --replay 调用) */
export async function replayPending({ only = null } = {}) {
  const map = readPending();
  const entries = Object.values(map);
  const targets = only === null ? entries : entries.filter((e) => Number(e.seq) === Number(only));
  const result = { total: targets.length, ok: 0, failed: 0, dropped: 0 };

  for (const entry of targets) {
    const record = findRecord(entry.seq);
    if (!record) {
      clearPending(entry.seq); // 流水里已经找不到这条,标记作废
      result.dropped += 1;
      continue;
    }
    const outcome = await deliver(record);
    if (outcome.ok) result.ok += 1;
    else result.failed += 1;
  }
  return result;
}
