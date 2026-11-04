/**
 * 查看消息流水 / 补齐漏掉的消息。
 *
 *   node tools/inbox.mjs                 最近 10 条(含被过滤的)
 *   node tools/inbox.mjs --limit 30
 *   node tools/inbox.mjs --since 42      只看 seq > 42
 *   node tools/inbox.mjs --pending       只看投递失败、还在等补投的
 *   node tools/inbox.mjs --skipped       只看当时被过滤规则挡掉的
 *   node tools/inbox.mjs --replay        请求 relay 立即重投全部待补投
 *   node tools/inbox.mjs --deliver 7     强制把 seq=7 投给 agent(补收被过滤的消息)
 *   node tools/inbox.mjs --json          原样输出
 *
 * 这是「不吞消息」的兜底入口:即使动态端点一度不可用、或过滤规则判断有偏差,
 * 消息也一定在 log/inbox.jsonl 里,用本工具就能捞回来。
 */
import { readPending, readRecalled, readRecords, countRecords } from '../src/store.js';
import { formatTime } from '../src/format.js';
import { deliverRecord, replay } from './_client.mjs';

const argv = process.argv.slice(2);
function opt(name, fallback) {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 && argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[i + 1] : fallback;
}
const asJson = argv.includes('--json');
const onlyPending = argv.includes('--pending');
const onlySkipped = argv.includes('--skipped');
const doReplay = argv.includes('--replay');
const deliverSeq = opt('deliver', null);
const limit = Number(opt('limit', 10));
const sinceSeq = Number(opt('since', 0));

if (doReplay) {
  try {
    const result = await replay();
    console.log(JSON.stringify({ ok: true, ...result }, null, 2));
  } catch (err) {
    console.error('触发补投失败:', err.message);
    console.error('提示:relay 没在运行时,先 node tools/boot.mjs。');
    process.exit(1);
  }
  process.exit(0);
}

if (deliverSeq !== null) {
  try {
    const data = await deliverRecord(Number(deliverSeq));
    console.log(JSON.stringify({ ok: true, ...data }, null, 2));
  } catch (err) {
    console.error('强制投递失败:', err.message);
    process.exit(1);
  }
  process.exit(0);
}

const pending = readPending();
const recalled = readRecalled();
let records = readRecords({ sinceSeq, limit: onlyPending || onlySkipped ? 0 : limit });
if (onlyPending) records = records.filter((r) => pending[String(r.seq)]);
if (onlySkipped) records = records.filter((r) => r.skipped);

if (asJson) {
  console.log(JSON.stringify({ total: countRecords(), pending: Object.keys(pending).length, items: records }, null, 2));
  process.exit(0);
}

const skippedCount = readRecords().filter((r) => r.skipped).length;
console.log(`流水共 ${countRecords()} 条(其中被过滤 ${skippedCount} 条),待补投 ${Object.keys(pending).length} 条`);
if (records.length === 0) {
  console.log(onlyPending ? '没有待补投的消息。' : onlySkipped ? '没有被过滤的消息。' : '没有符合条件的消息。');
  process.exit(0);
}

for (const r of records) {
  const pendingEntry = pending[String(r.seq)];
  let state;
  if (recalled[r.msg_id]) state = '✖ 已撤回(消息已失效)';
  else if (r.skipped) state = `⊘ 已过滤(${r.skipped})`;
  else if (pendingEntry) state = `⚠ 待补投(${pendingEntry.last_error})`;
  else state = '✓ 已投递';

  console.log('');
  console.log(`#${r.seq} ${formatTime(r.send_time)} ${state}`);
  console.log(`  chat=${r.chat_id}(${r.chat_type}) msg=${r.msg_id} from=${r.sender_id} type=${r.msg_type}`);
  if (r.mentions?.length) {
    console.log(`  mentions=${r.mentions.map((m) => `${m.identity_type || m.type}:${m.identity_id || '-'}`).join(',')}`);
  }
  console.log(`  ${(r.text ?? '(无文本正文)').replace(/\n/g, '\n  ')}`);
  console.log(`  回复: node tools/reply.mjs ${r.chat_id} ${r.msg_id} "…"`);
  if (r.skipped) console.log(`  补收: node tools/inbox.mjs --deliver ${r.seq}`);
}
