/**
 * 补齐上下文(context)—— 拉平台历史,只输出「本地流水里没有」的那部分。
 *
 *   node tools/context.mjs <chat_id> [条数=20] [--json] [--all]
 *
 * 为什么需要它:
 *   群聊里没 @ 应用的消息平台不推 create 事件,所以这部分历史天然不会进流水。
 *   不必为此改推送策略,用时补一把即可:
 *     · 收到某条消息后「顺便」补上下文(投递正文里已给出这条命令)
 *     · 或按需定时轮询(见 SKILL.md「群聊漏掉的历史怎么拿」)
 *
 * 输出说明:
 *   [已撤回]  → 平台把 content 清空了,只能知道「这里曾有消息」
 *   其他      → 完整内容,可直接当上下文使用
 *   自己发的  → 跳过(平台不推送自己的消息)
 */
import { config } from '../src/config.js';
import { formatTime } from '../src/format.js';
import { readRecords } from '../src/store.js';
import { listMessages } from '../src/wps.js';

const argv = process.argv.slice(2);
const positional = argv.filter((a, i) => !a.startsWith('--') && !(i > 0 && argv[i - 1].startsWith('--')));
const chatId = positional[0];
const count = Number(positional[1] || 20);
const asJson = argv.includes('--json');
const showAll = argv.includes('--all');

if (!chatId) {
  console.error('用法: node tools/context.mjs <chat_id> [条数=20] [--json] [--all]');
  process.exit(2);
}

/** 机器人自己发的(平台不推送) */
function isOwn(msg) {
  const s = msg.sender || {};
  if (s.app_id && s.app_id === config.appId) return true;
  if (config.botIdentityId && s.id === config.botIdentityId) return true;
  return s.type === 'sp' && !s.app_id;
}

function isRecalledMsg(msg) {
  return msg?.content === null || msg?.content === undefined;
}

/** 历史消息 → 一行可读文本 */
function renderContent(msg) {
  if (isRecalledMsg(msg)) return '[已撤回]';
  const c = msg.content || {};
  if (msg.type === 'text') {
    return (c.text?.content ?? '').replace(/<at\b[^>]*>(.*?)<\/at>/g, '$1').trim();
  }
  if (msg.type === 'rich_text') {
    return (c.rich_text?.elements || [])
      .map((el) => el?.text_content?.text ?? el?.alt_text ?? '')
      .join(' ')
      .trim();
  }
  if (msg.type === 'image') return '[图片]';
  if (msg.type === 'file') return `[文件] ${c.file?.name ?? ''}`.trim();
  return `[${msg.type}]`;
}

async function main() {
  const all = [];
  let pageToken = '';
  for (let page = 0; page < 40; page += 1) {
    const data = await listMessages(chatId, { pageSize: 50, pageToken });
    all.push(...(data.items || []));
    pageToken = data.next_page_token || '';
    if (!pageToken) break;
  }
  const platform = all.slice(-Math.max(count, 1));

  const local = new Set(readRecords().filter((r) => r.chat_id === chatId).map((r) => r.msg_id));

  const missing = platform.filter((m) => !isOwn(m) && (showAll || !local.has(m.id)));

  if (asJson) {
    console.log(JSON.stringify(missing, null, 2));
    process.exit(missing.length > 0 ? 0 : 3);
  }

  console.log(`会话 ${chatId}:平台最近 ${platform.length} 条,其中 ${missing.length} 条本地没有`);
  if (missing.length === 0) {
    console.log('本地流水已覆盖这些历史,无需补齐。');
    process.exit(3);
  }

  console.log('');
  for (const m of missing) {
    const who = m.sender?.id ?? '-';
    console.log(`${formatTime(m.ctime)}  ${who}  ${renderContent(m)}`);
  }
  console.log('');
  console.log('以上是平台有、本地流水没有的历史(未 @ 应用的消息平台不推送,属正常)。');
  console.log(`如需回复其中某条,用它的 message_id: node tools/tail-chat.mjs ${chatId} ${count} --json`);
}

main().catch((err) => {
  console.error('补齐上下文失败:', err.message);
  process.exit(1);
});
