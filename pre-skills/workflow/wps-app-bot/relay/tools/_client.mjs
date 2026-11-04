import { RUNTIME_FILE } from '../src/paths.js';
import { patchRuntime, readRuntime } from '../src/runtime.js';
import { loadEnv } from '../src/env.js';

// 让所有 tools 脚本都能读到 .env(WPS_COMPANY_ID 等),不必各自记得加载
loadEnv();

export class RelayNotStarted extends Error {
  constructor() {
    super(`未找到 ${RUNTIME_FILE} —— 服务还没启动,请先运行 node tools/boot.mjs`);
    this.name = 'RelayNotStarted';
  }
}

/** 读取本次启动的运行时状态(端口、token、端点、PID) */
export function loadSession() {
  const state = readRuntime();
  if (!state?.token) throw new RelayNotStarted();
  return state;
}

export function apiToken() {
  return loadSession().token;
}

function baseUrl() {
  return `http://127.0.0.1:${loadSession().port}`;
}

async function call(path, { method = 'POST', body } = {}) {
  const res = await fetch(`${baseUrl()}${path}`, {
    method,
    headers: {
      'Content-Type': 'application/json',
      'X-Api-Token': apiToken(),
    },
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  });
  const json = await res.json().catch(() => null);
  if (!res.ok || json?.code !== 0) {
    const detail = json ? `code=${json.code} msg=${json.msg}` : `HTTP ${res.status}`;
    throw new Error(`调用 ${path} 失败: ${detail}`);
  }
  return json.data;
}

/** 引用回复某条消息(仅 text / rich_text / image) */
export function reply({ chatId, messageId, text, content, msgType, mentions }) {
  return call('/api/reply', {
    body: {
      chat_id: chatId,
      message_id: messageId,
      ...(text !== undefined ? { text } : {}),
      ...(content !== undefined ? { content } : {}),
      ...(msgType !== undefined ? { msg_type: msgType } : {}),
      ...(mentions !== undefined ? { mentions } : {}),
    },
  });
}

/** 主动发送到会话或用户(支持全部消息类型) */
export function sendTo({ receiverId, receiverType = 'chat', partnerId, text, content, msgType, mentions }) {
  return call('/api/send', {
    body: {
      receiver_id: receiverId,
      receiver_type: receiverType,
      ...(partnerId ? { partner_id: partnerId } : {}),
      ...(text !== undefined ? { text } : {}),
      ...(content !== undefined ? { content } : {}),
      ...(msgType !== undefined ? { msg_type: msgType } : {}),
      ...(mentions !== undefined ? { mentions } : {}),
    },
  });
}

/** 健康检查 */
export function health() {
  return fetch(`${baseUrl()}/healthz`).then((res) => res.json());
}

/** 当前动态端点 */
export function getEndpoint() {
  return call('/api/endpoint', { method: 'GET' });
}

/**
 * 切换动态端点:优先走运行中的控制面(立即生效);
 * 控制面没起来时退回直接写 .runtime/session.json(3 秒内热生效)。
 */
export async function setEndpoint(url) {
  try {
    return await call('/api/endpoint', { body: { url } });
  } catch (err) {
    if (err instanceof RelayNotStarted || /ECONNREFUSED|fetch failed/.test(String(err.message))) {
      patchRuntime({ endpointUrl: url, endpointUpdatedAt: new Date().toISOString() });
      return { url, updated_via: 'runtime-file' };
    }
    throw err;
  }
}

/** 重投待补投队列 */
export function replay(seq) {
  return call('/api/replay', { body: seq ? { seq } : {} });
}

/** 强制投递流水里某条记录(用于补收当时被过滤掉的消息) */
export function deliverRecord(seq) {
  return call('/api/deliver', { body: { seq } });
}

/** 撤回消息:传 chatId+messageId,或只传 seq(从流水里取) */
export function recallMessage({ chatId, messageId, seq }) {
  return call('/api/recall', {
    body: {
      ...(chatId ? { chat_id: chatId } : {}),
      ...(messageId ? { message_id: messageId } : {}),
      ...(seq ? { seq } : {}),
    },
  });
}

/** 读消息流水 */
export function inbox({ limit = 10, since = 0 } = {}) {
  return call(`/api/inbox?limit=${limit}&since=${since}`, { method: 'GET' });
}

/**
 * 把「一条回复 @ 多个人」的写法组装成消息体。
 *
 * atSpecs 形如 ["B0jVWkl:揭英飙", "DEpd5jW"] —— 冒号前是 user_id,冒号后是显示名(可省,省则用 id)。
 * 返回 { text }(没 @ 人)或 { content, mentions }(有 @ 人)。
 * @ 人时 identity.company_id 必传,取 .env 的 WPS_COMPANY_ID。
 */
export function buildAt({ text, atSpecs = [] }) {
  const specs = atSpecs.filter(Boolean);
  if (specs.length === 0) return { text };

  const companyId = process.env.WPS_COMPANY_ID || '';
  if (!companyId) {
    throw new Error('--at 需要 WPS_COMPANY_ID —— 请在 .env 里配置企业 ID');
  }

  const parsed = specs.map((spec, index) => {
    const sep = spec.indexOf(':');
    const id = sep > 0 ? spec.slice(0, sep) : spec;
    const name = sep > 0 ? spec.slice(sep + 1) : spec;
    return { index, id, name };
  });

  const prefix = parsed.map((p) => `<at id="${p.index}">${p.name}</at>`).join(' ');
  return {
    content: { text: { content: `${prefix} ${text}` } },
    mentions: parsed.map((p) => ({
      id: String(p.index),
      type: 'user',
      identity: { id: p.id, type: 'user', company_id: companyId },
    })),
  };
}
