/**
 * 降级唤醒器(wake-once)—— 动态端点不可用时的备用通道。
 *
 * 用途:盯着 log/inbox.jsonl,一旦出现本次游标之后的新记录就打印并以 0 退出,
 *      宿主据此唤醒 agent。超时以 3 退出,重新挂一次即可。
 *
 *   node tools/wait-once.mjs [超时秒数,默认 1800] [--reset]
 *   --reset   忽略已存游标,从当前最新位置重新开始等
 *
 * 游标落盘(state/wait-cursor.json):重启后从上次游标继续,
 * 启动瞬间先把积压的记录吐出来 —— 不会漏。
 *
 * 退出码:0 收到新消息 / 3 超时 / 1 出错
 */
import fs from 'node:fs';
import { INBOX_LOG, STATE_DIR, WAIT_CURSOR_FILE } from '../src/paths.js';
import { readRecords } from '../src/store.js';

const argv = process.argv.slice(2);
const timeoutArg = argv.find((a) => /^\d+$/.test(a));
const TIMEOUT_MS = Number(timeoutArg || 1800) * 1000;
const RESET = argv.includes('--reset');
const POLL_MS = 400;

function readCursor() {
  try {
    return Number(JSON.parse(fs.readFileSync(WAIT_CURSOR_FILE, 'utf8')).seq) || 0;
  } catch {
    return 0;
  }
}

function writeCursor(seq) {
  fs.mkdirSync(STATE_DIR, { recursive: true });
  fs.writeFileSync(WAIT_CURSOR_FILE, JSON.stringify({ seq, at: new Date().toISOString() }), 'utf8');
}

function emit(records) {
  for (const r of records) {
    console.log(JSON.stringify({
      seq: r.seq,
      at: r.received_at,
      chat_id: r.chat_id,
      chat_type: r.chat_type,
      msg_id: r.msg_id,
      sender_id: r.sender_id,
      msg_type: r.msg_type,
      text: r.text,
    }));
  }
}

let cursor;
if (RESET) {
  const latest = readRecords({ limit: 1 });
  cursor = latest.length ? latest[0].seq : 0;
  writeCursor(cursor);
  console.log(`[wait] 已重置游标到 seq=${cursor}`);
} else {
  cursor = readCursor();
  if (cursor === 0) {
    // 首次使用:只等「从现在起」的新消息,不把历史一次性倒出来
    const latest = readRecords({ limit: 1 });
    cursor = latest.length ? latest[0].seq : 0;
    writeCursor(cursor);
  }
}

console.log(`[wait] 监听 ${INBOX_LOG} —— 从 seq>${cursor} 开始等(超时 ${TIMEOUT_MS / 1000}s)`);

const startedAt = Date.now();

function tick() {
  let fresh;
  try {
    // 被过滤规则挡掉的记录只落盘、不唤醒(否则群里任何闲聊都会叫醒 agent)
    fresh = readRecords({ sinceSeq: cursor }).filter((r) => !r.skipped);
  } catch (err) {
    console.error('[wait] 读流水失败:', err.message);
    process.exit(1);
  }

  if (fresh.length > 0) {
    // 一次到达多条时全部输出,绝不只取第一条
    cursor = fresh[fresh.length - 1].seq;
    writeCursor(cursor);
    console.log(`[wait] 收到 ${fresh.length} 条新记录`);
    emit(fresh);
    process.exit(0);
  }

  if (Date.now() - startedAt > TIMEOUT_MS) {
    console.log('[wait] 超时,期间没有新消息');
    process.exit(3);
  }
  setTimeout(tick, POLL_MS);
}

tick();
