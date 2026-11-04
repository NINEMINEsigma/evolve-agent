/**
 * 消息格式转换:WPS 事件体 → 给人/agent 读的文本。
 */

function pad(n) {
  return String(n).padStart(2, '0');
}

/**
 * 时间戳格式化。
 * 实测:事件里的 send_time 与历史消息的 ctime 都是毫秒级(文档写秒级),按量级兼容两者。
 */
export function formatTime(t) {
  if (!t) return '-';
  const ms = t > 1e11 ? t : t * 1000;
  const d = new Date(ms);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

/** 富文本元素 → 纯文本 */
function richTextToPlain(elements) {
  const parts = [];
  for (const el of elements || []) {
    const text = el?.text_content?.text ?? el?.alt_text;
    if (text) parts.push(text);
    if (el?.type === 'image' || el?.image_content) parts.push('[图片]');
  }
  return parts.join(' ').trim();
}

/**
 * 提取纯文本正文(text / rich_text),`<at>` 标签只保留显示名。
 * 其他类型返回 undefined(调用方可回退到消息类型提示)。
 */
export function extractPlainText(message) {
  if (!message?.content) return undefined;
  if (message.type === 'text') {
    const raw = message.content?.text?.content;
    if (typeof raw !== 'string') return undefined;
    return raw.replace(/<at\b[^>]*>(.*?)<\/at>/g, '$1').trim();
  }
  if (message.type === 'rich_text') {
    const plain = richTextToPlain(message.content?.rich_text?.elements);
    return plain || undefined;
  }
  return undefined;
}

/**
 * 组装投递到动态端点的正文。
 * 头部是机器可读的键值(chat/msg/from/seq),Agent 拿到就能直接引用回复;
 * 尾部给出可复制执行的回复命令。
 */
export function formatForAgent(record) {
  const burstTag = record.burst > 1 ? ` burst=${record.burst}/${record.burst_window_s}s` : '';
  const head = [
    '[WPS]',
    `seq=${record.seq}`,
    `chat=${record.chat_id}(${record.chat_type})`,
    `msg=${record.msg_id}`,
    `from=${record.sender_id}`,
    record.quote_msg_id ? `quote=${record.quote_msg_id}` : '',
    `at=${formatTime(record.send_time)}${burstTag}`,
  ]
    .filter(Boolean)
    .join(' ');

  const lines = [head];
  if (record.msg_type !== 'text' && record.msg_type !== 'rich_text') {
    lines.push(`(${record.msg_type} 消息,无文本正文)`);
  }
  lines.push(record.text ?? '(空正文)');

  // 连续对话/多人补充信号:提示可以先收集再合并回复
  if (record.burst > 1) {
    lines.push(
      `↳ 同会话 ${record.burst_window_s}s 内第 ${record.burst} 条,参与人 ${(record.burst_senders || []).join(',')}` +
        ` —— 若多人正在闲聊式提问并陆续补充,可先 node tools/collect.mjs ${record.chat_id} 3 抓一把,再用一条回复合并`
    );
  }

  lines.push('---');
  lines.push(`单条引用回复: node tools/reply.mjs ${record.chat_id} ${record.msg_id} "…"`);
  lines.push(`补齐上下文(群聊未 @ 我的历史): node tools/context.mjs ${record.chat_id} 20`);
  return lines.join('\n');
}
