import { Client, Dispatcher } from 'open-event-sdk';
import { config } from './config.js';
import { handleEvent } from './dispatch.js';
import { currentEndpoint, replayPending } from './dynamic.js';
import { startHttpServer } from './http-server.js';
import { addRecalled, countRecords, readPending } from './store.js';

/**
 * WPS 协作应用机器人 relay
 *
 * 数据流:
 *   WPS 长连接事件 → dispatch(过滤/幂等/落盘) → 动态端点 POST → Agent 会话里的系统消息
 *                                              ↘ 失败进 state/pending.json,定时补投
 *   Agent → tools/reply.mjs / send.mjs → 本地控制面 → WPS 开放 API → 群/用户
 *
 * log/inbox.jsonl 仍是完整流水,
 * tools/wait-once.mjs 可以挂在同一份流水上做降级唤醒。
 */

/** 兼容 SDK 不同版本的事件数据形态(parsedData 已解析 / data 为字符串或对象) */
function extractEventData(event) {
  const raw = event?.parsedData ?? event?.data;
  if (!raw) return null;
  if (typeof raw === 'string') {
    try {
      return JSON.parse(raw);
    } catch {
      return null;
    }
  }
  return raw;
}

/**
 * 从撤回事件体里尽量抠出被撤回的消息 ID。
 * 官方文档只给了事件名(kso.app_chat.message.recall),业务体字段未文档化,
 * 因此这里用「宽松解析」:能认出多少算多少,认不出就只记事件本身。
 */
function extractRecallIds(data) {
  const ids = new Set();
  const push = (v) => {
    if (typeof v === 'string' && v.trim()) ids.add(v.trim());
  };
  push(data?.message?.id);
  push(data?.msg_id);
  push(data?.message_id);
  for (const m of data?.messages || []) push(m?.id ?? m?.message_id);
  for (const id of data?.message_ids || []) push(id);
  return [...ids];
}

const dispatcher = new Dispatcher()
  .registerFunc('kso.app_chat.message.create', (event) => {
    const data = extractEventData(event);
    if (!data) {
      console.warn('[event] 收到无法解析的消息事件,已跳过:', JSON.stringify(event).slice(0, 500));
      return;
    }
    const result = handleEvent(data);
    if (result.skipped) {
      // 过滤掉的都留一行痕迹,便于确认「消息为什么没来」
      console.log(
        `[event] 跳过(${result.skipped}) chat=${data.chat?.id} sender=${data.sender?.id} msg=${data.message?.id}`
      );
      return;
    }
    const r = result.record;
    if (r.skipped) {
      console.log(
        `[event] seq=${r.seq} 已落盘但过滤(${r.skipped}) chat=${r.chat_id} from=${r.sender_id} ` +
          `msg=${r.msg_id} —— 补收: node tools/inbox.mjs --deliver ${r.seq}`
      );
      return;
    }
    console.log(
      `[event] seq=${r.seq} 收到消息 chat=${r.chat_id}(${r.chat_type}) from=${r.sender_id} type=${r.msg_type}`
    );
  })
  // 消息撤回:只记录「哪条被撤回」,不删除流水(流水是审计底稿),展示时标注
  .registerFunc('kso.app_chat.message.recall', (event) => {
    const data = extractEventData(event);
    if (!data) {
      console.warn('[event] 收到无法解析的撤回事件:', JSON.stringify(event).slice(0, 500));
      return;
    }
    const ids = extractRecallIds(data);
    const added = addRecalled(ids, {
      chat_id: data.chat?.id ?? null,
      operator: data.sender?.id ?? data.operator?.id ?? null,
    });
    console.log(
      `[event] 消息撤回 chat=${data.chat?.id} msg=${ids.join(',') || '(未识别)'} 新记录 ${added} 条`
    );
  })
  .registerFallbackFunc((event) => {
    console.log(`[event] 未处理的事件: ${event?.eventCode ?? 'unknown'}`);
  });

const client = new Client({
  appId: config.appId,
  appSecret: config.appSecret,
  dispatcher,
  endpoint: config.eventEndpoint,
  autoReconnect: true,
});

// ---- 待补投队列:定时重试,直到投递成功(端点恢复后自动补齐,不需要人工介入)----
let replaying = false;
let pendingTimer = null;

function startPendingLoop() {
  pendingTimer = setInterval(async () => {
    if (replaying) return;
    const pending = readPending();
    const count = Object.keys(pending).length;
    if (count === 0) return;
    replaying = true;
    try {
      const result = await replayPending();
      console.log(`[pending] 补投完成: 共 ${result.total} 条,成功 ${result.ok},失败 ${result.failed}`);
    } catch (err) {
      console.error('[pending] 补投异常:', err?.message || err);
    } finally {
      replaying = false;
    }
  }, config.pendingRetryIntervalMs);
}

function stop() {
  if (pendingTimer) clearInterval(pendingTimer);
  try {
    client.stop();
  } catch {
    /* 已停止 */
  }
}

async function main() {
  await startHttpServer();

  console.log(`[config] app_id=${config.appId} group_filter=${config.groupFilter} ignore_self=${config.ignoreSelf}`);
  console.log(`[config] 已收流水 ${countRecords()} 条,待补投 ${Object.keys(readPending()).length} 条`);
  const endpoint = currentEndpoint();
  if (endpoint) {
    console.log(`[config] 动态端点: ${endpoint}`);
  } else {
    console.warn('[config] 尚未配置动态端点 —— 消息只会落盘,不会唤醒 Agent。');
    console.warn('[config] 处理完注册后执行: node tools/set-endpoint.mjs <动态端点 URL>');
  }

  startPendingLoop();

  console.log(`[ws] 正在建立事件长连接: ${config.eventEndpoint}`);
  // start() 阻塞到连接关闭;不 await,由 HTTP server 维持事件循环
  client.start().catch((err) => {
    console.error('[ws] 长连接发生不可恢复错误:', err?.message || err);
    if (/auth|401|403/i.test(String(err?.message))) {
      console.error('[ws] 请检查 WPS_APP_ID / WPS_APP_SECRET 是否正确,以及事件订阅方式是否已选「长连接」');
    }
    process.exit(1);
  });
}

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => {
    console.log(`收到 ${signal},正在关闭…`);
    stop();
    process.exit(0);
  });
}

main().catch((err) => {
  console.error('[fatal] 启动失败:', err?.message || err);
  process.exit(1);
});
