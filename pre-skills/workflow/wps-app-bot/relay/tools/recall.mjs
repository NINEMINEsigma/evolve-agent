/**
 * 撤回消息(可以撤回机器人自己发出的消息)。
 *
 *   node tools/recall.mjs <chat_id> <message_id>
 *   node tools/recall.mjs --seq <n>            # 从本地流水里取第 n 条
 *
 * 用途:
 *   - 发错内容/发错会话时自己收回
 *   - 处理完的临时提示消息(如「正在处理」)可以撤掉,不留在群里
 *
 * 注意:撤回后消息在历史里仍存在,但 content 变成 null —— 判读「已撤回」就看这个。
 */
import { recallMessage } from './_client.mjs';

const argv = process.argv.slice(2);
const seqIdx = argv.indexOf('--seq');
const seq = seqIdx >= 0 ? Number(argv[seqIdx + 1]) : null;
const positional = argv.filter((a, i) => !a.startsWith('--') && !(i > 0 && argv[i - 1] === '--seq'));
const [chatId, messageId] = positional;

if (!seq && (!chatId || !messageId)) {
  console.error('用法: node tools/recall.mjs <chat_id> <message_id>');
  console.error('      node tools/recall.mjs --seq <流水序号>');
  process.exit(2);
}

try {
  const data = await recallMessage({
    ...(seq ? { seq } : { chatId, messageId }),
  });
  console.log(JSON.stringify({ ok: true, ...data }, null, 2));
} catch (err) {
  console.error('撤回失败:', err.message);
  process.exit(1);
}
