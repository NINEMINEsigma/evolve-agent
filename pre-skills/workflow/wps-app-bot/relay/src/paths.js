import path from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * 统一路径定义(全部相对 relay 目录,不硬编码绝对路径)。
 *
 *   relay/            ← ROOT
 *     .env            WPS 凭证与配置
 *     .runtime/       每次启动生成的 token / 端点 / PID(session.json)
 *     log/            relay.log、inbox.jsonl(消息流水)、request.log(调试收包)
 *     state/          pending.json(待补投)、seq.json(序号)、wait-cursor.json(降级等待游标)
 */
export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

export const RUNTIME_DIR = path.join(ROOT, '.runtime');
export const RUNTIME_FILE = path.join(RUNTIME_DIR, 'session.json');

export const LOG_DIR = path.join(ROOT, 'log');
export const INBOX_LOG = path.join(LOG_DIR, 'inbox.jsonl');
export const WEBHOOK_LOG = path.join(LOG_DIR, 'request.log');

export const STATE_DIR = path.join(ROOT, 'state');
export const PENDING_FILE = path.join(STATE_DIR, 'pending.json');
export const SEQ_FILE = path.join(STATE_DIR, 'seq.json');
export const WAIT_CURSOR_FILE = path.join(STATE_DIR, 'wait-cursor.json');
export const RECALLED_FILE = path.join(STATE_DIR, 'recalled.json');
