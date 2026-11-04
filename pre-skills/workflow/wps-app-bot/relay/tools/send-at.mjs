/**
 * 在群里 @ 某人(演示/直接可用)。
 *
 *   node tools/send-at.mjs [chat_id] [user_id] [显示名] [文本…]
 *
 * ⚠️ 实测坑:mentions[].identity.company_id 官方文档标为可选,实际必传,
 *    缺失会报 400000002 parse companyId: strconv.ParseInt: parsing "": invalid syntax。
 *    company_id 优先取 .env 的 WPS_COMPANY_ID(转发 payload 顶层也有同名字段)。
 */
import { sendTo } from './_client.mjs';

const argv = process.argv.slice(2);
const [chatId, userId, name, ...rest] = argv;
const text = rest.join(' ') || '这是一条 at 人演示消息';
const companyId = process.env.WPS_COMPANY_ID || '';

if (!chatId || !userId || !name) {
  console.error('用法: node tools/send-at.mjs <chat_id> <user_id> <显示名> [文本…]');
  console.error('提示:先在 .env 里配 WPS_COMPANY_ID,否则平台会报 companyId 解析失败。');
  process.exit(2);
}
if (!companyId) {
  console.error('缺少 WPS_COMPANY_ID —— @ 人时必须带上企业 ID,请写进 .env。');
  process.exit(2);
}

try {
  const data = await sendTo({
    receiverId: chatId,
    receiverType: 'chat',
    msgType: 'text',
    content: {
      text: {
        // 正文里的 <at id="0"> 与 mentions[].id = "0" 通过索引配对
        content: `<at id="0">${name}</at> ${text}`,
      },
    },
    mentions: [
      {
        id: '0',
        type: 'user',
        identity: { id: userId, type: 'user', company_id: companyId },
      },
    ],
  });
  console.log(JSON.stringify({ ok: true, message_id: data?.message_id }, null, 2));
} catch (err) {
  console.error('发送失败:', err.message);
  process.exit(1);
}
