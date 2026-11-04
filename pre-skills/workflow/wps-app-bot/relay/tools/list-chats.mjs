/**
 * 列出应用可见的会话(chat),按关键词过滤。拿 chat_id 必备。
 *
 *   node tools/list-chats.mjs [关键词]
 */
import { listChats } from '../src/wps.js';

const keyword = process.argv[2] || '';

async function main() {
  const items = [];
  let pageToken = '';
  do {
    const data = await listChats({ pageSize: 100, pageToken });
    items.push(...(data.items || []));
    pageToken = data.next_page_token || '';
  } while (pageToken && items.length < 1000);

  console.log(`共 ${items.length} 个会话`);
  const matched = keyword ? items.filter((c) => (c.name || '').includes(keyword)) : items;
  for (const c of matched) {
    console.log(`${c.status === 'active' ? '' : '[已解散] '}${c.type}\t${c.id}\t${c.name}`);
  }
  if (keyword && matched.length === 0) {
    console.log(`没有找到名字包含「${keyword}」的会话`);
  }
}

main().catch((err) => {
  console.error('获取会话列表失败:', err.message);
  process.exit(1);
});
