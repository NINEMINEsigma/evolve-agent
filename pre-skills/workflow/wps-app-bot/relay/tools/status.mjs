/**
 * 查看服务状态:进程、健康检查、动态端点、流水与补投队列、最近消息。
 *
 *   node tools/status.mjs
 *   node tools/status.mjs --log 40    附带 relay 日志最后 40 行
 */
import fs from 'node:fs';
import path from 'node:path';
import { LOG_DIR, RUNTIME_FILE } from '../src/paths.js';
import { isAlive, readRuntime } from '../src/runtime.js';
import { countRecords, readPending, readRecords } from '../src/store.js';
import { formatTime } from '../src/format.js';

const argv = process.argv.slice(2);
const logLines = Number(argv[argv.indexOf('--log') + 1]) || 0;

function tail(file, n) {
  if (n <= 0) return [];
  try {
    return fs.readFileSync(file, 'utf8').split('\n').filter(Boolean).slice(-n);
  } catch {
    return ['(日志文件还不存在)'];
  }
}

const state = readRuntime();
if (!state) {
  console.log(`没有 ${RUNTIME_FILE} —— 服务未通过 tools/boot.mjs 启动。`);
  process.exit(0);
}

const pid = state.pids?.relay;
console.log(`启动时间   ${state.startedAt}`);
console.log(`relay      http://127.0.0.1:${state.port}   pid=${pid} ${isAlive(pid) ? '运行中' : '已停止'}`);
console.log(`动态端点   ${state.endpointUrl || '(未配置)'}`);
console.log(`token      ${state.token.slice(0, 8)}…(完整值见 ${RUNTIME_FILE})`);

try {
  const res = await fetch(`http://127.0.0.1:${state.port}/healthz`, { signal: AbortSignal.timeout(2000) });
  console.log(`健康检查   ${JSON.stringify(await res.json())}`);
} catch (err) {
  console.log(`健康检查   失败: ${err.message}`);
}

const pending = readPending();
console.log(`消息流水   共 ${countRecords()} 条,待补投 ${Object.keys(pending).length} 条`);
if (Object.keys(pending).length > 0) {
  for (const entry of Object.values(pending)) {
    console.log(`  ⚠ seq=${entry.seq} msg=${entry.msg_id} 失败 ${entry.attempts} 次:${entry.last_error}`);
  }
  console.log('  补投: node tools/inbox.mjs --replay');
}

const recent = readRecords({ limit: 3 });
if (recent.length > 0) {
  console.log('\n最近 3 条消息:');
  for (const r of recent) {
    const flag = pending[String(r.seq)] ? '⚠' : '✓';
    console.log(`  ${flag} #${r.seq} ${formatTime(r.send_time)} chat=${r.chat_id} from=${r.sender_id} ${String(r.text ?? '(非文本)').slice(0, 60)}`);
  }
}

if (logLines > 0) {
  console.log(`\nrelay 日志最后 ${logLines} 行:`);
  for (const line of tail(path.join(LOG_DIR, 'relay.log'), logLines)) console.log(`  ${line}`);
}
