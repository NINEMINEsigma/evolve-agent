import fs from 'node:fs';
import { LOG_DIR, INBOX_LOG, STATE_DIR, PENDING_FILE, SEQ_FILE, RECALLED_FILE } from './paths.js';

/**
 * 本地存储层:
 *   log/inbox.jsonl   消息流水(追加写,一条一行,永不改写)—— 投递失败的原始依据
 *   state/seq.json    单调递增序号(游标比较用)
 *   state/pending.json 待补投队列(投递失败的消息在这里排队,后台定时重试)
 */

export function ensureDirs() {
  fs.mkdirSync(LOG_DIR, { recursive: true });
  fs.mkdirSync(STATE_DIR, { recursive: true });
}

/** 取下一个序号(+1 落盘)。只有 relay 单进程写,不存在竞争。 */
export function nextSeq() {
  ensureDirs();
  let current = 0;
  try {
    current = Number(JSON.parse(fs.readFileSync(SEQ_FILE, 'utf8')).seq) || 0;
  } catch {
    /* 首次运行 */
  }
  const seq = current + 1;
  fs.writeFileSync(SEQ_FILE, JSON.stringify({ seq }), 'utf8');
  return seq;
}

/** 追加一条消息记录到流水 */
export function appendRecord(record) {
  ensureDirs();
  fs.appendFileSync(INBOX_LOG, `${JSON.stringify(record)}\n`, 'utf8');
}

/**
 * 读流水。
 *   sinceSeq  只返回 seq 更大的记录(游标模式)
 *   limit     只返回最后 N 条
 */
export function readRecords({ sinceSeq = 0, limit = 0 } = {}) {
  let text;
  try {
    text = fs.readFileSync(INBOX_LOG, 'utf8');
  } catch {
    return [];
  }
  const out = [];
  for (const line of text.split('\n')) {
    if (!line.trim()) continue;
    let rec;
    try {
      rec = JSON.parse(line);
    } catch {
      continue; // 半行/损坏行直接跳过,不让一条坏数据卡住整条流水
    }
    if (!rec || typeof rec.seq !== 'number' || rec.seq <= sinceSeq) continue;
    out.push(rec);
  }
  return limit > 0 ? out.slice(-limit) : out;
}

export function countRecords() {
  try {
    return fs.readFileSync(INBOX_LOG, 'utf8').split('\n').filter(Boolean).length;
  } catch {
    return 0;
  }
}

export function maxSeq() {
  const all = readRecords({ limit: 1 });
  return all.length ? all[all.length - 1].seq : 0;
}

export function findRecord(seq) {
  return readRecords().find((r) => r.seq === Number(seq)) ?? null;
}

// ---- 待补投队列 ----

export function readPending() {
  try {
    return JSON.parse(fs.readFileSync(PENDING_FILE, 'utf8')) ?? {};
  } catch {
    return {};
  }
}

function writePending(map) {
  ensureDirs();
  const tmp = `${PENDING_FILE}.tmp`;
  fs.writeFileSync(tmp, `${JSON.stringify(map, null, 2)}\n`, 'utf8');
  fs.renameSync(tmp, PENDING_FILE); // 原子替换,避免半截文件
}

/** 记录一次投递失败 */
export function markPending(record, error) {
  const map = readPending();
  const key = String(record.seq);
  const prev = map[key];
  map[key] = {
    seq: record.seq,
    msg_id: record.msg_id,
    chat_id: record.chat_id,
    chat_type: record.chat_type,
    received_at: record.received_at,
    attempts: (prev?.attempts ?? 0) + 1,
    last_try: new Date().toISOString(),
    last_error: String(error ?? '').slice(0, 300),
  };
  writePending(map);
  return map[key];
}

/** 投递成功后清除待补投标记 */
export function clearPending(seq) {
  const map = readPending();
  const key = String(seq);
  if (!map[key]) return false;
  delete map[key];
  writePending(map);
  return true;
}

// ---- 撤回记录 ----
// 订阅 kso.app_chat.message.recall 后,被撤回的消息不再有效。
// 这里只记录「哪些消息被撤回」,不删除流水(流水是审计底稿),展示时标注即可。

const RECALL_KEEP = 200;

export function readRecalled() {
  try {
    return JSON.parse(fs.readFileSync(RECALLED_FILE, 'utf8')) ?? {};
  } catch {
    return {};
  }
}

/** 记录一批被撤回的消息 ID,返回实际新增的条数 */
export function addRecalled(ids, meta = {}) {
  const fresh = (ids || []).filter(Boolean);
  if (fresh.length === 0) return 0;

  const map = readRecalled();
  const now = new Date().toISOString();
  let added = 0;
  for (const id of fresh) {
    if (map[id]) continue;
    map[id] = { at: now, ...meta };
    added += 1;
  }
  if (added === 0) return 0;

  // 只保留最近 N 条,避免无限增长
  const entries = Object.entries(map).sort((a, b) => String(b[1].at).localeCompare(String(a[1].at)));
  const trimmed = Object.fromEntries(entries.slice(0, RECALL_KEEP));

  ensureDirs();
  const tmp = `${RECALLED_FILE}.tmp`;
  fs.writeFileSync(tmp, `${JSON.stringify(trimmed, null, 2)}\n`, 'utf8');
  fs.renameSync(tmp, RECALLED_FILE);
  return added;
}

export function isRecalled(msgId) {
  if (!msgId) return false;
  return Boolean(readRecalled()[msgId]);
}
