import crypto from 'node:crypto';
import http from 'node:http';
import { config } from './config.js';
import { currentEndpoint, deliver, replayPending } from './dynamic.js';
import { addRecalled, findRecord, readPending, readRecords, countRecords } from './store.js';
import { patchRuntime } from './runtime.js';
import { recallMessage, replyMessage, sendMessage, WpsApiError } from './wps.js';

/**
 * 本地控制面(默认 127.0.0.1:8080),全部 /api/* 需要 X-Api-Token。
 *
 *   POST /api/reply     引用回复某条消息(仅 text / rich_text / image)
 *   POST /api/send      主动发送到会话或用户
 *   GET  /api/endpoint  查看当前动态端点
 *   POST /api/endpoint  热切换动态端点(写回 .runtime/session.json,3 秒内生效)
 *   GET  /api/inbox     读消息流水(?limit=10&since=0)
 *   POST /api/replay    重投待补投队列
 *   GET  /healthz       健康检查(免鉴权)
 */

const MAX_BODY = 2 * 1024 * 1024;

function sendJson(res, status, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': Buffer.byteLength(body),
  });
  res.end(body);
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > MAX_BODY) {
        reject(new Error('请求体超过 2MB 限制'));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
    req.on('error', reject);
  });
}

async function readJson(req) {
  const raw = await readBody(req);
  if (!raw.trim()) return {};
  try {
    return JSON.parse(raw);
  } catch {
    throw new Error('请求体不是合法 JSON');
  }
}

function authorized(req) {
  if (!config.apiToken) {
    console.warn('[http] 未配置 API_TOKEN,控制面处于无鉴权状态,请仅用于本地调试');
    return true;
  }
  const token = req.headers['x-api-token'] || '';
  const a = Buffer.from(String(token));
  const b = Buffer.from(config.apiToken);
  // 常量时间比较,防时序侧信道
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

/**
 * 归一化发送体:
 *   简写 { text: "你好" }                        => type=text
 *   显式 { msg_type: "card", content: {...} }
 */
function normalizeBody(body) {
  const type = body.msg_type || body.type || 'text';
  if (body.content) {
    return { type, content: body.content, mentions: body.mentions };
  }
  if (typeof body.text === 'string' && body.text.length > 0) {
    return { type: 'text', content: { text: { content: body.text } }, mentions: body.mentions };
  }
  return null;
}

function resError(res, err) {
  if (err instanceof WpsApiError) {
    // 透传 WPS 错误码,便于排查(会话不存在、用户不在会话内、company_id 缺失等)
    const status = err.httpStatus >= 400 && err.httpStatus < 600 ? err.httpStatus : 400;
    return sendJson(res, status, { code: err.code, msg: err.message });
  }
  console.error('[http] 处理失败:', err?.message || err);
  return sendJson(res, 500, { code: 500, msg: err?.message || 'internal error' });
}

// ---- 业务处理 ----

async function handleReply(req, res) {
  const body = await readJson(req);
  const { chat_id: chatId, message_id: messageId } = body;
  if (!chatId || !messageId) {
    return sendJson(res, 400, { code: 400, msg: '缺少必填字段 chat_id / message_id' });
  }
  const payload = normalizeBody(body);
  if (!payload) {
    return sendJson(res, 400, { code: 400, msg: '消息内容缺失:请传 text(简写)或 content(显式结构)' });
  }
  if (!['text', 'rich_text', 'image'].includes(payload.type)) {
    return sendJson(res, 400, { code: 400, msg: '回复消息仅支持 text / rich_text / image 类型' });
  }

  const data = await replyMessage(chatId, messageId, payload);
  console.log(`[http] 已回复: chat=${chatId} quote=${messageId} => ${data?.message_id}`);
  return sendJson(res, 200, { code: 0, msg: 'success', data });
}

async function handleSend(req, res) {
  const body = await readJson(req);
  const receiverType = body.receiver_type || 'chat';
  const receiverId = body.receiver_id;
  if (!receiverId) {
    return sendJson(res, 400, { code: 400, msg: '缺少必填字段 receiver_id' });
  }
  const payload = normalizeBody(body);
  if (!payload) {
    return sendJson(res, 400, { code: 400, msg: '消息内容缺失:请传 text(简写)或 content(显式结构)' });
  }

  const data = await sendMessage({
    type: payload.type,
    content: payload.content,
    ...(payload.mentions ? { mentions: payload.mentions } : {}),
    receiver: {
      receiver_id: receiverId,
      type: receiverType,
      ...(body.partner_id ? { partner_id: body.partner_id } : {}),
    },
  });
  console.log(`[http] 已发送: receiver(${receiverType})=${receiverId} => ${data?.message_id}`);
  return sendJson(res, 200, { code: 0, msg: 'success', data });
}

async function handleSetEndpoint(req, res) {
  const body = await readJson(req);
  const url = String(body.url ?? '').trim();
  if (!url) {
    return sendJson(res, 400, { code: 400, msg: '缺少 url' });
  }
  if (!/^https?:\/\//i.test(url)) {
    return sendJson(res, 400, { code: 400, msg: 'url 必须是 http(s):// 开头' });
  }
  patchRuntime({ endpointUrl: url, endpointUpdatedAt: new Date().toISOString() });
  console.log(`[http] 动态端点已切换为 ${url}`);
  return sendJson(res, 200, { code: 0, msg: 'success', data: { url } });
}

/**
 * 撤回消息(可以撤回机器人自己发出的消息)。
 * body: { chat_id, message_id } 或 { seq }(从本地流水里取那条)
 * 撤回成功后本地也登记到 state/recalled.json,这样即使没收到 recall 事件也能标注。
 */
async function handleRecall(req, res) {
  const body = await readJson(req);
  let chatId = body.chat_id;
  let messageId = body.message_id;

  if ((!chatId || !messageId) && body.seq) {
    const record = findRecord(Number(body.seq));
    if (!record) {
      return sendJson(res, 404, { code: 404, msg: `流水里没有 seq=${body.seq}` });
    }
    chatId = chatId || record.chat_id;
    messageId = messageId || record.msg_id;
  }

  if (!chatId || !messageId) {
    return sendJson(res, 400, { code: 400, msg: '缺少 chat_id / message_id(或 seq)' });
  }

  const data = await recallMessage(chatId, messageId);
  addRecalled([messageId], { chat_id: chatId, by: 'self', via: 'api' });
  console.log(`[http] 已撤回: chat=${chatId} msg=${messageId}`);
  return sendJson(res, 200, { code: 0, msg: 'success', data: data ?? { chat_id: chatId, message_id: messageId } });
}

async function handleReplay(req, res) {
  const body = await readJson(req);
  const result = await replayPending({ only: body.seq ?? null });
  return sendJson(res, 200, { code: 0, msg: 'success', data: result });
}

/**
 * 强制投递流水里的一条记录(忽略 skipped 标记)。
 * 用于「当时被过滤规则挡掉、现在想补收」的场景。
 */
async function handleDeliver(req, res) {
  const body = await readJson(req);
  const seq = Number(body.seq);
  if (!seq) {
    return sendJson(res, 400, { code: 400, msg: '缺少 seq' });
  }
  const record = findRecord(seq);
  if (!record) {
    return sendJson(res, 404, { code: 404, msg: `流水里没有 seq=${seq}` });
  }
  const outcome = await deliver(record);
  return sendJson(res, outcome.ok ? 200 : 502, {
    code: outcome.ok ? 0 : 502,
    msg: outcome.ok ? 'success' : outcome.error,
    data: { seq, msg_id: record.msg_id, ok: outcome.ok },
  });
}

function handleInbox(req, res, url) {
  const limit = Number(url.searchParams.get('limit') || 10);
  const since = Number(url.searchParams.get('since') || 0);
  const records = readRecords({ sinceSeq: since, limit });
  return sendJson(res, 200, {
    code: 0,
    msg: 'success',
    data: {
      total: countRecords(),
      pending: Object.keys(readPending()).length,
      items: records.map((r) => ({
        seq: r.seq,
        at: r.received_at,
        chat_id: r.chat_id,
        chat_type: r.chat_type,
        msg_id: r.msg_id,
        sender_id: r.sender_id,
        msg_type: r.msg_type,
        text: r.text,
        skipped: r.skipped ?? null,
      })),
    },
  });
}

// ---- 路由 ----

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1');
  const route = `${req.method} ${url.pathname}`;

  try {
    if (url.pathname === '/healthz') {
      return sendJson(res, 200, {
        code: 0,
        msg: 'ok',
        data: {
          app_id: config.appId,
          port: config.port,
          endpoint: currentEndpoint() || null,
          group_filter: config.groupFilter,
          inbox_total: countRecords(),
          pending: Object.keys(readPending()).length,
          uptime_s: Math.round(process.uptime()),
        },
      });
    }

    if (url.pathname.startsWith('/api/')) {
      if (!authorized(req)) {
        return sendJson(res, 401, { code: 401, msg: 'invalid or missing X-Api-Token' });
      }
      switch (route) {
        case 'POST /api/reply':
          return await handleReply(req, res);
        case 'POST /api/send':
          return await handleSend(req, res);
        case 'POST /api/endpoint':
          return await handleSetEndpoint(req, res);
        case 'GET /api/endpoint':
          return sendJson(res, 200, { code: 0, msg: 'success', data: { url: currentEndpoint() || null } });
        case 'POST /api/replay':
          return await handleReplay(req, res);
        case 'POST /api/recall':
          return await handleRecall(req, res);
        case 'POST /api/deliver':
          return await handleDeliver(req, res);
        case 'GET /api/inbox':
          return handleInbox(req, res, url);
        default:
          return sendJson(res, 404, { code: 404, msg: `未知接口: ${route}` });
      }
    }

    return sendJson(res, 404, { code: 404, msg: `未知路径: ${req.url}` });
  } catch (err) {
    return resError(res, err);
  }
});

export function startHttpServer() {
  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(config.port, '127.0.0.1', () => {
      console.log(`[http] 控制面已启动: http://127.0.0.1:${config.port}`);
      console.log('[http]   POST /api/reply    引用回复');
      console.log('[http]   POST /api/send     主动发送');
      console.log('[http]   POST /api/endpoint 热切换动态端点');
      console.log('[http]   GET  /api/inbox    读消息流水');
      console.log('[http]   POST /api/replay   重投待补投队列');
      console.log('[http]   GET  /healthz      健康检查');
      resolve(server);
    });
  });
}

export { server };
