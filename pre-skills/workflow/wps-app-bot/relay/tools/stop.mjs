/**
 * 停止服务:按 .runtime/session.json 记录的 PID 结束 relay。
 *
 *   node tools/stop.mjs
 */
import { LOG_DIR, RUNTIME_FILE } from '../src/paths.js';
import { clearRuntime, isAlive, readRuntime } from '../src/runtime.js';

const state = readRuntime();
if (!state) {
  console.log('没有运行时状态文件,说明服务没有通过 boot.mjs 启动过。');
  process.exit(0);
}

let stopped = 0;
for (const [name, pid] of Object.entries(state.pids ?? {})) {
  if (!isAlive(pid)) {
    console.log(`· ${name}(pid ${pid})已不在运行`);
    continue;
  }
  try {
    process.kill(pid);
    stopped += 1;
    console.log(`✔ 已停止 ${name}(pid ${pid})`);
  } catch (err) {
    console.error(`✘ 停止 ${name}(pid ${pid})失败:${err.message}`);
  }
}

clearRuntime();
console.log(`已清理 ${RUNTIME_FILE}。本次启动的 API_TOKEN 随之作废,下次启动重新生成。`);
console.log(`消息流水与待补投队列保留在 ${LOG_DIR} 与 state/,重启后继续可用。`);
process.exit(stopped > 0 ? 0 : 0);
