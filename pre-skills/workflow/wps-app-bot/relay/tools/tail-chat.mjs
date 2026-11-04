/**
 * 拉取指定会话的历史消息(主动查看,不依赖事件订阅)。
 *   GET /v7/chats/{chat_id}/messages
 *
 *   node tools/tail-chat.mjs <chat_id> [条数,默认 20]
 *   node tools/tail-chat.mjs <chat_id> <条数> --json
 *
 * 实测两个与文档不符的地方(脚本已处理):
 *   1) order=asc|desc 会被平台按整型解析,报 400000002 —— 不能传;
 *   2) 不传 order 时实际按时间升序(最旧在前)返回,与文档的「默认降序」相反,
 *      想拿最新消息必须沿 next_page_token 翻到末页再取尾部。
 */
import { listMessages } from '../src/wps.js';
import { formatTime } from '../src/format.js';

const chatId = process.argv[2];
const count = Number(process.argv[3] || 20);
const rawJson = process.argv.includes('--json');

if (!chatId) {
  console.error('用法: node tools/tail-chat.mjs <chat_id> [条数] [--json]');
  process.exit(2);
}

function renderContent(msg) {
  // 撤回后平台返回 content: null(消息本体仍在,只清空内容)
  if (msg?.content === null || msg?.content === undefined) return '[已撤回]';
  const c = msg.content;
  if (msg.type === 'text') return c.text?.content ?? '[空正文]';
  if (msg.type === 'rich_text') {
    return (c.rich_text?.elements || []).map((el) => el?.text_content?.text ?? el?.alt_text ?? '').join(' ');
  }
  if (msg.type === 'image') return '[图片]';
  if (msg.type === 'file') return `[文件] ${c.file?.name ?? ''}`.trim();
  return `[${msg.type}]`;
}

async function main() {
  // 实测两个与文档不符的地方(脚本已处理):
  //   1) order=asc|desc 会被平台当整型解析,报 400000002 —— 不能传;
  //   2) 不传 order 时实际按时间**升序(最旧在前)**返回,想拿最新消息必须沿 next_page_token 翻到末页。
  // 因此 page_size 固定用 50 翻页(不要用 count 当 page_size,否则页数不够会停在中间,
  // 拿到的「最新」其实是第 50 条),最后再截尾部 count 条。
  const pageSize = 50;
  const all = [];
  let pageToken = '';
  for (let page = 0; page < 40; page += 1) {
    const data = await listMessages(chatId, { pageSize, pageToken });
    all.push(...(data.items || []));
    pageToken = data.next_page_token || '';
    if (!pageToken) break;
  }

  const items = all.slice(-Math.max(count, 1));

  if (rawJson) {
    console.log(JSON.stringify(items, null, 2));
    return;
  }

  console.log(`会话 ${chatId} 最近 ${items.length} 条消息(共拉到 ${all.length} 条):`);
  for (const m of items) {
    const who = m.sender?.id ?? '-';
    const tags = [m.quote_msg_id ? `reply->${m.quote_msg_id}` : '', (m.mentions || []).length ? `@${(m.mentions || []).length}` : '']
      .filter(Boolean)
      .join(' ');
    console.log(`${formatTime(m.ctime)}  ${who}  ${renderContent(m)}${tags ? `  ${tags}` : ''}  [${m.id}]`);
  }
}

main().catch((err) => {
  console.error('拉取会话消息失败:', err.message);
  process.exit(1);
});
