/**
 * 对账(audit)—— 把平台历史和本地流水比一遍,找出真正该收到却没收到的消息。
 *
 *   node tools/audit.mjs <chat_id> [条数=50] [--since ISO/毫秒] [--p2p] [--all]
 *
 * 为什么需要它:
 *   落盘先于过滤只能兜住「事件到了但被规则挡掉」;
 *   兜不住「事件根本没到」——比如发完立刻撤回的消息,平台既不推 create 也可能不推 recall,
 *   应用这边完全静默。对账是唯一能发现这类漏收的手段。
 *
 * 判读分三类,只有第三类才算问题:
 *   ① 内容已清空(content=null)     → 已撤回,平台不推事件属正常
 *   ② 没 @ 机器人 + 群聊 + mention 规则 → 按规则本来就不投递,正常
 *   ③ 其余(含 @ 了却没收到、p2p 没收到)→ 真漏收,要查连接与订阅
 *
 * 默认只对账「本地流水最早那条之后」的消息,避免把 relay 启动前的历史全算成漏收。
 */
import { config } from '../src/config.js';
import { formatTime } from '../src/format.js';
import { readRecords, readRecalled } from '../src/store.js';
import { listMessages } from '../src/wps.js';

const argv = process.argv.slice(2);
function opt(name, fallback = null) {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 && argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[i + 1] : fallback;
}

const positional = argv.filter((a, i) => !a.startsWith('--') && !(i > 0 && argv[i - 1].startsWith('--')));
const realChatId = positional[0];
const count = Number(positional[1] || 50);
const assumeP2p = argv.includes('--p2p');
const showAll = argv.includes('--all');

if (!realChatId) {
  console.error('用法: node tools/audit.mjs <chat_id> [条数=50] [--since ISO/毫秒] [--p2p] [--all]');
  process.exit(2);
}

/** 机器人自己发的消息(平台不向应用推送) */
function isOwn(msg) {
  const s = msg.sender || {};
  if (s.app_id && s.app_id === config.appId) return true;
  if (config.botIdentityId && s.id === config.botIdentityId) return true;
  return s.type === 'sp' && !s.app_id;
}

/** 撤回后平台把 content 置为 null */
function isRecalledMsg(msg) {
  return msg?.content === null || msg?.content === undefined;
}

/** 历史消息里是否 @ 了机器人(与 dispatch.isBotMentioned 同口径) */
function mentionsBot(msg) {
  const ms = msg.mentions || [];
  return ms.some((m) => m?.type === 'all' || m?.identity?.type === 'sp' || m?.identity?.id === config.appId);
}

function toMs(t) {
  if (!t) return 0;
  return t > 1e11 ? t : t * 1000;
}

async function main() {
  const all = [];
  let pageToken = '';
  for (let page = 0; page < 40; page += 1) {
    const data = await listMessages(realChatId, { pageSize: 50, pageToken });
    all.push(...(data.items || []));
    pageToken = data.next_page_token || '';
    if (!pageToken) break;
  }
  let platform = all.slice(-Math.max(count, 1));

  const chatRecords = readRecords().filter((r) => r.chat_id === realChatId);
  const local = new Set(chatRecords.map((r) => r.msg_id));
  const recalled = readRecalled();

  // 起点:显式 --since > 本地流水最早一条 > 不过滤
  const localTimes = chatRecords.map((r) => toMs(r.send_time)).filter(Boolean);
  const sinceArg = opt('since');
  const cutoff = sinceArg ? (Number(sinceArg) || Date.parse(sinceArg)) : localTimes.length ? Math.min(...localTimes) : 0;
  if (cutoff) {
    platform = platform.filter((m) => toMs(m.ctime) >= cutoff);
  }

  // 会话类型:优先用本地流水里记过的
  const chatType = assumeP2p ? 'p2p' : (chatRecords[0]?.chat_type ?? 'group');

  console.log(`会话 ${realChatId}(${chatType})`);
  console.log(`  平台拉到 ${all.length} 条,取最近 ${platform.length} 条参与对账`);
  console.log(`  本地流水 ${local.size} 条,本地撤回登记 ${Object.keys(recalled).length} 条`);
  console.log(`  对账起点 ${cutoff ? formatTime(cutoff) : '(不限,含 relay 启动前的历史)'}`);

  const recalledList = [];
  const byRule = [];
  const realMiss = [];

  for (const m of platform) {
    if (isOwn(m)) continue;
    if (local.has(m.id)) continue;
    if (isRecalledMsg(m)) {
      recalledList.push(m);
    } else if (chatType !== 'p2p' && config.groupFilter === 'mention' && !mentionsBot(m)) {
      byRule.push(m);
    } else {
      realMiss.push(m);
    }
  }

  const brief = (m) => {
    const preview = (m.content?.text?.content ?? '').replace(/<at\b[^>]*>(.*?)<\/at>/g, '$1').slice(0, 40);
    return `${formatTime(m.ctime)} ${m.sender?.id} ${m.id}${preview ? `  ${preview}` : ''}`;
  };

  if (showAll && recalledList.length) {
    console.log(`\n  ① 已撤回 ${recalledList.length} 条(内容已清空,平台不推事件属正常):`);
    for (const m of recalledList) console.log(`     · ${brief(m)}`);
  }
  if (showAll && byRule.length) {
    console.log(`\n  ② 未 @ 机器人 ${byRule.length} 条(按 mention 规则本就不投递,正常):`);
    for (const m of byRule) console.log(`     · ${brief(m)}`);
  }

  if (realMiss.length === 0) {
    console.log('');
    console.log(
      `  ✅ 没有真漏收 —— 已撤回 ${recalledList.length} 条、按规则不投 ${byRule.length} 条,都不是问题`
    );
    process.exit(0);
  }

  console.log(`\n  ③ ⚠ 真漏收 ${realMiss.length} 条(该收到却没收到):`);
  for (const m of realMiss) console.log(`     · ${brief(m)}`);
  console.log('');
  console.log('  处理:检查长连接是否掉线、事件订阅是否生效;必要时 node tools/boot.mjs 重启重连。');
  process.exit(1);
}

main().catch((err) => {
  console.error('对账失败:', err.message);
  process.exit(1);
});
