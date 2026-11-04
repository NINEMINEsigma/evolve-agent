/**
 * 主动发送一条消息(走本地控制面 POST /api/send)。
 *
 *   node tools/send.mjs <receiver_id> <文本…> [--user]
 *   node tools/send.mjs <receiver_id> <文本…> --at <user_id>:<显示名> [--at ...]
 *
 *   --user  接收者按用户 ID 发送(默认按会话 ID)
 *   --at    正文里 @ 某人(可重复);不引用任何消息的「合并回复」常用它
 *
 * 例:
 *   node tools/send.mjs 100760673 "构建完成,产物在 dist/"
 *   node tools/send.mjs 100760673 "三位的问题我一起答:……" --at B0jVWkl:揭英飙 --at DEpd5jW:小鱼
 *   node tools/send.mjs B0jVWkl "私聊你一下" --user
 */
import { buildAt, sendTo } from './_client.mjs';

const argv = process.argv.slice(2);

const atSpecs = [];
for (let i = 0; i < argv.length; i += 1) {
  if (argv[i] === '--at' && argv[i + 1]) {
    atSpecs.push(argv[i + 1]);
    i += 1;
  }
}

const receiverType = argv.includes('--user') ? 'user' : 'chat';
const positional = argv.filter(
  (a, i) => !a.startsWith('--') && !(i > 0 && (argv[i - 1] === '--at'))
);
const [receiverId, ...rest] = positional;
const text = rest.join(' ');

if (!receiverId || !text) {
  console.error('用法: node tools/send.mjs <receiver_id> <文本…> [--user] [--at <user_id>:<显示名> ...]');
  process.exit(2);
}

try {
  const payload = buildAt({ text, atSpecs });
  const data = await sendTo({
    receiverId,
    receiverType,
    ...(payload.content
      ? { msgType: 'text', content: payload.content, mentions: payload.mentions }
      : { text }),
  });
  console.log(JSON.stringify({
    ok: true,
    receiver: receiverId,
    receiver_type: receiverType,
    message_id: data?.message_id,
    at: atSpecs.length ? atSpecs.map((s) => s.split(':')[0]) : undefined,
  }, null, 2));
} catch (err) {
  console.error('发送失败:', err.message);
  process.exit(1);
}
