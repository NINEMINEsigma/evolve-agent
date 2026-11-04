import { config } from './config.js';
import { extractPlainText } from './format.js';
import { appendRecord, nextSeq } from './store.js';
import { deliver } from './dynamic.js';

/**
 * 事件分发:识别 → 幂等 → 落盘 → 投递。
 *
 * 设计原则:**落盘先于过滤**。
 * 被过滤的消息也写进流水,标 `skipped` 原因——即使过滤规则误判
 * (例如 @ 的 identity.id 不是应用 ID),消息也留有痕迹,
 * 可用 tools/inbox.mjs --skipped 查看、--deliver <seq> 强制补投。
 *
 * 唯一不落盘的是机器人自己发出的消息:每次回复都会触发一次事件,落盘会把真消息淹没。
 */

const DEDUP_TTL_MS = config.dedupTtlMin * 60 * 1000;
const seen = new Map(); // message_id -> expireAt

// ---- 连发/多人补充信号 ----
// 同一会话在 BURST_WINDOW_MS 内接连到达的消息计为一次「连续对话」。
// 投递时把 burst 次数与参与人一起带出去,agent 据此判断:
//   单点求助(burst=1、单人)  → 逐条引用回复
//   多人闲聊式提问(burst>1、多人) → 等补充齐了用一条回复合并
const BURST_WINDOW_MS = 15_000;
const recentByChat = new Map(); // chat_id -> [{ at, sender }]

function trackBurst(chatId, senderId) {
  const now = Date.now();
  const kept = (recentByChat.get(chatId) || []).filter((e) => now - e.at <= BURST_WINDOW_MS);
  kept.push({ at: now, sender: senderId || '?' });
  recentByChat.set(chatId, kept);

  if (recentByChat.size > 500) {
    for (const [id, list] of recentByChat) {
      if (!list.length || now - list[list.length - 1].at > BURST_WINDOW_MS) recentByChat.delete(id);
    }
  }

  return {
    burst: kept.length,
    burst_senders: [...new Set(kept.map((e) => e.sender))],
    burst_window_s: Math.round(BURST_WINDOW_MS / 1000),
  };
}

function isDuplicate(messageId) {
  if (!messageId) return false;
  const now = Date.now();

  if (seen.size > 10000) {
    for (const [id, expireAt] of seen) {
      if (expireAt < now) seen.delete(id);
    }
  }

  if (seen.has(messageId) && seen.get(messageId) > now) return true;
  seen.set(messageId, now + DEDUP_TTL_MS);
  return false;
}

/**
 * 群聊消息是否 @ 到了机器人。
 *
 * 实测(2026-11-05):mentions[].identity 里
 *   id   = 机器人在会话内的身份 ID(如 LOLEOMG),**不是**开放平台的 AK;
 *   type = 'sp'(服务主体/应用),而 mentions[].type 才是 'user'。
 * 因此按 identity.type === 'sp' 判定最可靠,再兼容 AK 与显式配置的身份 ID。
 * @所有人(mentions[].type === 'all')同样命中。
 */
export function isBotMentioned(message) {
  const mentions = message?.mentions || [];
  return mentions.some((m) => {
    if (m?.type === 'all') return true;
    const id = m?.identity?.id;
    const type = m?.identity?.type;
    if (type === 'sp') return true;
    if (id && id === config.appId) return true;
    if (id && config.botIdentityId && id === config.botIdentityId) return true;
    return false;
  });
}

/** 是否是机器人自己发出的消息(身份 ID 或应用 ID 命中都算) */
function isSelf(sender) {
  if (!sender) return false;
  if (sender.id && sender.id === config.appId) return true;
  if (sender.id && config.botIdentityId && sender.id === config.botIdentityId) return true;
  if (sender.app_id && sender.app_id === config.appId) return true;
  return sender.type === 'app' && !sender.id;
}

/** 判断这条消息需不需要投递给 agent;返回 null 表示需要 */
function skipReason(chat, message) {
  if (chat.type !== 'p2p' && config.groupFilter === 'mention' && !isBotMentioned(message)) {
    return 'group-no-mention';
  }
  return null;
}

/**
 * 处理一条「接收消息」事件(data 为解密后的业务事件体)。
 * 返回 { record } 或 { skipped: 原因 }
 */
export function handleEvent(data) {
  const chat = data?.chat;
  const message = data?.message;
  if (!chat?.id || !message?.id) {
    return { skipped: 'malformed' };
  }
  const sender = data.sender || {};

  if (config.ignoreSelf && isSelf(sender)) {
    return { skipped: 'self' };
  }

  if (isDuplicate(message.id)) {
    return { skipped: 'duplicate' };
  }

  const skipped = skipReason(chat, message);
  const burst = trackBurst(chat.id, sender.id);

  const record = {
    seq: nextSeq(),
    received_at: new Date().toISOString(),
    msg_id: message.id,
    chat_id: chat.id,
    chat_type: chat.type,
    sender_id: sender.id ?? '',
    sender_type: sender.type ?? '',
    company_id: data.company_id ?? config.companyId ?? '',
    send_time: data.send_time ?? null,
    msg_type: message.type ?? '',
    text: extractPlainText(message) ?? null,
    quote_msg_id: message.quote_msg_id ?? null,
    mentions: (message.mentions || []).map((m) => ({
      id: m?.id,
      type: m?.type,
      identity_id: m?.identity?.id,
      identity_type: m?.identity?.type,
    })),
    content: message.content ?? null,
    // null = 已投递;字符串 = 被过滤的原因(仅落盘,不投递)
    skipped,
    // 连发/多人补充信号(见 trackBurst)
    ...burst,
  };

  appendRecord(record);

  if (!skipped) {
    // 异步投递,不阻塞事件 ACK(平台要求 3 秒内响应)
    deliver(record).catch((err) => {
      console.error(`[dispatch] seq=${record.seq} 投递过程异常:`, err?.message || err);
    });
  }

  return { record };
}
