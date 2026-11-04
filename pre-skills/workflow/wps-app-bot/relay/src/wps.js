import crypto from 'node:crypto';
import { config } from './config.js';

/**
 * WPS 开放 API 客户端:access_token 缓存 + KSO-1 签名 + 统一错误码处理。
 * 官方文档摘录见 skill 的 references/docs/02-WPS365应用开发/。
 */

let cachedToken = null;
let tokenExpiresAt = 0;
let inflight = null;
// 提前 5 分钟刷新,避免边界失效
const REFRESH_AHEAD_MS = 5 * 60 * 1000;

async function fetchAccessToken() {
  const body = new URLSearchParams({
    grant_type: 'client_credentials',
    client_id: config.appId,
    client_secret: config.appSecret,
  });

  const res = await fetch(`${config.apiBase}/oauth2/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body,
  });

  const data = await res.json().catch(() => null);
  if (!res.ok || !data?.access_token) {
    throw new Error(`获取 access_token 失败: HTTP ${res.status} ${JSON.stringify(data)}`);
  }

  tokenExpiresAt = Date.now() + (data.expires_in || 7200) * 1000;
  return data.access_token;
}

export async function getAccessToken() {
  if (cachedToken && Date.now() < tokenExpiresAt - REFRESH_AHEAD_MS) {
    return cachedToken;
  }
  // 单飞:并发请求时只发起一次取 token
  if (!inflight) {
    inflight = fetchAccessToken()
      .then((token) => {
        cachedToken = token;
        return token;
      })
      .finally(() => {
        inflight = null;
      });
  }
  return inflight;
}

/** sha256(body) 的十六进制值;空请求体返回空字符串 */
function sha256Hex(bodyStr) {
  if (!bodyStr || bodyStr.length === 0) return '';
  return crypto.createHash('sha256').update(bodyStr, 'utf8').digest('hex');
}

/**
 * KSO-1 签名:
 * signature = HMAC-SHA256("KSO-1" + Method + RequestURI + ContentType + KsoDate + sha256(body), SK)
 */
function buildKso1Headers(method, requestUri, bodyStr) {
  const contentType = 'application/json';
  const ksoDate = new Date().toUTCString(); // RFC1123 格式
  const signContent = 'KSO-1' + method + requestUri + contentType + ksoDate + sha256Hex(bodyStr);
  const signature = crypto
    .createHmac('sha256', config.appSecret)
    .update(signContent, 'utf8')
    .digest('hex');

  return {
    'Content-Type': contentType,
    'X-Kso-Id-Type': 'internal',
    'X-Kso-Date': ksoDate,
    'X-Kso-Authorization': `KSO-1 ${config.appId}:${signature}`,
  };
}

export class WpsApiError extends Error {
  constructor(code, msg, httpStatus) {
    super(`WPS API 错误 code=${code} http=${httpStatus} msg=${msg}`);
    this.name = 'WpsApiError';
    this.code = code;
    this.httpStatus = httpStatus;
  }
}

/** 调用 WPS 开放 API,统一处理鉴权头、签名与错误码 */
async function callWpsApi(method, requestUri, bodyObj) {
  const accessToken = await getAccessToken();
  const hasBody = method !== 'GET' && method !== 'HEAD';
  const bodyStr = hasBody ? JSON.stringify(bodyObj ?? {}) : '';
  const headers = {
    ...buildKso1Headers(method, requestUri, bodyStr),
    Authorization: `Bearer ${accessToken}`,
  };

  const res = await fetch(`${config.apiBase}${requestUri}`, {
    method,
    headers,
    ...(hasBody ? { body: bodyStr } : {}),
  });
  const data = await res.json().catch(() => null);

  if (!res.ok || !data || data.code !== 0) {
    throw new WpsApiError(data?.code ?? -1, data?.msg || `HTTP ${res.status}`, res.status);
  }
  return data.data;
}

/** 供脚本/扩展直接调任意开放 API */
export function requestWpsApi(method, requestUri, bodyObj) {
  return callWpsApi(method, requestUri, bodyObj ?? {});
}

/**
 * 发送消息:POST /v7/messages/create
 * body: { type, content, receiver: { receiver_id, type, partner_id? }, mentions? }
 */
export async function sendMessage(payload) {
  return callWpsApi('POST', '/v7/messages/create', payload);
}

/**
 * 回复消息(引用某条消息):POST /v7/chats/{chat_id}/messages/{message_id}/reply
 * 注意:仅支持回复 text / rich_text / image 类型,内容 ≤ 5000 字符
 */
export async function replyMessage(chatId, messageId, payload) {
  const uri = `/v7/chats/${encodeURIComponent(chatId)}/messages/${encodeURIComponent(messageId)}/reply`;
  return callWpsApi('POST', uri, payload);
}

/** 列会话:GET /v7/chats */
export function listChats({ pageSize = 100, pageToken = '' } = {}) {
  const query = `page_size=${pageSize}${pageToken ? `&page_token=${encodeURIComponent(pageToken)}` : ''}`;
  return callWpsApi('GET', `/v7/chats?${query}`);
}

/**
 * 撤回消息:POST /v7/chats/{chat_id}/messages/{message_id}/recall
 * 实测可用(2026-11-05),能撤回机器人自己发出的消息。
 * 撤回效果:该消息在历史里仍然存在,但 content 变为 null。
 */
export async function recallMessage(chatId, messageId) {
  const uri = `/v7/chats/${encodeURIComponent(chatId)}/messages/${encodeURIComponent(messageId)}/recall`;
  return callWpsApi('POST', uri, {});
}

/** 会话历史消息:GET /v7/chats/{chat_id}/messages(实测不支持 order 参数,默认升序) */
export function listMessages(chatId, { pageSize = 50, pageToken = '' } = {}) {
  const query = `page_size=${pageSize}${pageToken ? `&page_token=${encodeURIComponent(pageToken)}` : ''}`;
  return callWpsApi('GET', `/v7/chats/${encodeURIComponent(chatId)}/messages?${query}`);
}

/** 按用户 ID 批量查人(需要 kso.contact.read 权限;没权限会报错,但不影响收发消息) */
export function getUsers(userIds) {
  return callWpsApi('POST', '/v7/users/batch_read', {
    user_ids: userIds,
    status: ['active', 'notactive', 'disabled'],
    with_dept: true,
  });
}
