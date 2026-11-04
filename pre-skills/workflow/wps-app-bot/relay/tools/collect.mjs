/**
 * 收集器(wait & collect)—— 用于「一堆人闲聊式提问、陆续有人补充」的场景。
 *
 * 语义:从现在(或指定 seq 之后)开始,盯住某个会话,等到「一段时间没有新消息」或
 *      总超时,把这一串消息一次性输出。这样 agent 可以等补充齐了,用**一条回复**合并回应,
 *      而不是被每条补充都触发一次单独回复、把对话刷成一排。
 *
 *   node tools/collect.mjs <chat_id> [总等待秒数=3] [--quiet 1] [--since <seq>] [--json]
 *
 *   chat_id      会话 ID;传 all 或不传则不按会话过滤
 *   --quiet      连续多少秒无新消息就判定「说完了」提前返回(默认 1 秒,追求不卡顿)
 *
 * 说明:不必靠长等待来「等补充」。agent 调工具本身就有耗时,这段时间到达的新消息
 *      会由动态端点作为系统消息嵌进工具链,所以本脚本只负责「快速抓一把当前积压」,
 *      默认总等待 3 秒即可,长了纯属浪费。
 *   --since      从指定 seq 之后开始收(默认从当前最新位置往后收)
 *   --json       原样输出记录数组
 *
 * 只读不写:不推进任何游标、不投递、不影响 relay。
 */
import { maxSeq, readRecords } from '../src/store.js';
import { formatTime } from '../src/format.js';
import { loadEnv } from '../src/env.js';

loadEnv();

const argv = process.argv.slice(2);
function opt(name, fallback) {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 && argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[i + 1] : fallback;
}

const positional = argv.filter((a, i) => !a.startsWith('--') && !(i > 0 && argv[i - 1].startsWith('--')));
const chatArg = positional[0] || 'all';
const chatId = chatArg === 'all' ? null : chatArg;
const totalMs = Number(positional[1] || 3) * 1000;
const quietMs = Number(opt('quiet', 1)) * 1000;
const asJson = argv.includes('--json');

let cursor = opt('since', null) !== null ? Number(opt('since')) : maxSeq();
const collected = [];
const startedAt = Date.now();
let lastAddAt = Date.now();

console.log(
  `[collect] 监听 ${chatId ?? '全部会话'} —— 最多等 ${totalMs / 1000}s,静默 ${quietMs / 1000}s 即返回(起点 seq>${cursor})`
);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

while (true) {
  const fresh = readRecords({ sinceSeq: cursor }).filter(
    (r) => !r.skipped && (!chatId || r.chat_id === chatId)
  );
  if (fresh.length > 0) {
    for (const r of fresh) collected.push(r);
    cursor = fresh[fresh.length - 1].seq;
    lastAddAt = Date.now();
  }

  const quiet = collected.length > 0 && Date.now() - lastAddAt >= quietMs;
  const timeout = Date.now() - startedAt >= totalMs;
  if (quiet || timeout) break;
  await sleep(400);
}

if (asJson) {
  console.log(JSON.stringify(collected, null, 2));
  process.exit(collected.length > 0 ? 0 : 3);
}

if (collected.length === 0) {
  console.log('[collect] 这段时间没有新消息。');
  process.exit(3);
}

const senders = [...new Set(collected.map((r) => r.sender_id))];
const first = collected[0];

console.log(`[collect] 收到 ${collected.length} 条,来自 ${senders.length} 个发送者,耗时 ${Date.now() - startedAt}ms\n`);
for (const r of collected) {
  console.log(`#${r.seq} ${formatTime(r.send_time)} from=${r.sender_id}`);
  console.log(`  ${(r.text ?? '(无文本正文)').replace(/\n/g, '\n  ')}`);
}

console.log('\n--- 建议:用一条回复合并回应 ---');
console.log(`  node tools/reply.mjs ${first.chat_id} ${first.msg_id} "…"` +
  senders.map((s) => ` --at ${s}:<显示名>`).join(''));
console.log('  (引用最早那条作为主消息;正文里 @ 到所有补充者,一条答完,不用逐条刷)');
