/**
 * 通用 HTTP 请求接收器(调试用 webhook catcher)。
 *
 * 用途:验证 relay 之外的转发链路、接手任何外部系统的 POST,或临时充当动态端点的替身。
 *
 *   node tools/catch-http.mjs [端口,默认 9000]
 *
 * 特性:任意方法/任意路径均回 200(challenge 验证会原样回显),请求写入 log/request.log(JSONL)。
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import { LOG_DIR, WEBHOOK_LOG } from '../src/paths.js';

const PORT = Number(process.argv[2] || process.env.PORT || 9000);
fs.mkdirSync(LOG_DIR, { recursive: true });

function appendLog(record) {
  fs.appendFile(WEBHOOK_LOG, `${JSON.stringify(record)}\n`, (err) => {
    if (err) console.error('[catch] 写日志失败:', err.message);
  });
}

const server = http.createServer((req, res) => {
  const chunks = [];
  req.on('data', (c) => chunks.push(c));
  req.on('end', () => {
    const body = Buffer.concat(chunks).toString('utf8');
    const record = {
      received_at: new Date().toISOString(),
      method: req.method,
      url: req.url,
      headers: req.headers,
      body,
    };

    appendLog(record);
    console.log(
      `[catch] ${record.received_at} ${req.method} ${req.url} body=${body.slice(0, 200)}${body.length > 200 ? '…' : ''}`
    );

    let payload = '';
    if (record.headers['content-type']?.includes('application/json')) {
      try {
        const parsed = JSON.parse(body || '{}');
        if (typeof parsed.challenge === 'string') {
          payload = JSON.stringify({ challenge: parsed.challenge });
        }
      } catch {
        /* 非 JSON,忽略 */
      }
    }
    res.writeHead(200, {
      'Content-Type': payload ? 'application/json; charset=utf-8' : 'text/plain; charset=utf-8',
    });
    res.end(payload || 'ok');
  });
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`[catch] 已启动: http://127.0.0.1:${PORT}`);
  console.log(`[catch] 任意方法/路径均返回 200;记录写入 ${WEBHOOK_LOG}`);
});

// 避免未使用告警的意图标记:crypto 预留给后续验签扩展
void crypto;
