/**
 * 引用回复一条消息(走本地控制面 POST /api/reply)。
 *
 *   node tools/reply.mjs <chat_id> <message_id> <文本…>
 *   node tools/reply.mjs <chat_id> <message_id> <文本…> --at <user_id>:<显示名> [--at ...]
 *
 * 例:
 *   node tools/reply.mjs 100760673 q7IwSkCZHpiBfqSOC8io "收到,正在处理"
 *   node tools/reply.mjs 100760673 q7IwSkCZHpiBfqSOC8io "汇总一下三位的补充:……" \
 *     --at B0jVWkl:揭英飙 --at DEpd5jW:小鱼
 *
 * 用法建议:
 *   - 一对一提问 → 逐条引用回复(本脚本)
 *   - 多人闲聊式提问、陆续补充 → 先 node tools/collect.mjs 等齐,再用本脚本一条答完(可 --at 多人)
 *
 * token 由 tools/_client.mjs 从 .runtime/session.json 自动读取。
 */
import { buildAt, reply } from './_client.mjs';

const argv = process.argv.slice(2);

const atSpecs = [];
for (let i = 0; i < argv.length; i += 1) {
  if (argv[i] === '--at' && argv[i + 1]) {
    atSpecs.push(argv[i + 1]);
    i += 1;
  }
}
const positional = argv.filter((a, i) => !a.startsWith('--') && !(i > 0 && argv[i - 1] === '--at'));

const [chatId, messageId, ...rest] = positional;
const text = rest.join(' ');

if (!chatId || !messageId || !text) {
  console.error('用法: node tools/reply.mjs <chat_id> <message_id> <文本…> [--at <user_id>:<显示名> ...]');
  process.exit(2);
}

try {
  const payload = buildAt({ text, atSpecs });
  const data = payload.content
    ? await reply({ chatId, messageId, msgType: 'text', content: payload.content, mentions: payload.mentions })
    : await reply({ chatId, messageId, text });
  console.log(JSON.stringify({
    ok: true,
    message_id: data?.message_id,
    quote_msg_id: data?.quote_msg_id,
    at: atSpecs.length ? atSpecs.map((s) => s.split(':')[0]) : undefined,
  }, null, 2));
} catch (err) {
  console.error('回复失败:', err.message);
  process.exit(1);
}
