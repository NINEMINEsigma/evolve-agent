/**
 * 一键启动 relay。
 *
 *   node tools/boot.mjs                                  # 用 .env / 上次记录里的动态端点
 *   node tools/boot.mjs --endpoint http://127.0.0.1:8765/dynamic/<sid>/<agent>/wps-inbox
 *   node tools/boot.mjs --port 8080
 *
 * 做的事:
 *   1. 校验 .env 的 WPS_APP_ID / WPS_APP_SECRET
 *   2. 停掉上一轮由本工具拉起的 relay
 *   3. 生成本次启动的 API_TOKEN(48 位 hex)并写入 .runtime/session.json
 *   4. 以「脱离父进程」的方式拉起 relay,日志写 log/relay.log
 *   5. 等健康检查通过,打印 READY 摘要与下一步
 *
 * 本脚本不再拉起收件箱进程 —— 收件箱已由动态端点取代。
 */
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { loadEnv } from '../src/env.js';
import { ROOT, LOG_DIR, RUNTIME_FILE } from '../src/paths.js';
import { isAlive, readRuntime, writeRuntime } from '../src/runtime.js';

const argv = process.argv.slice(2);
function arg(name, fallback) {
  const i = argv.indexOf(`--${name}`);
  return i >= 0 && argv[i + 1] ? argv[i + 1] : fallback;
}

loadEnv();

const relayPort = Number(arg('port', process.env.PORT || 8080));
const endpointArg = arg('endpoint', '');

function fail(message, hint) {
  console.error(`✘ ${message}`);
  if (hint) console.error(`  → ${hint}`);
  process.exit(1);
}

async function healthy(port) {
  try {
    const res = await fetch(`http://127.0.0.1:${port}/healthz`, { signal: AbortSignal.timeout(1500) });
    return res.ok;
  } catch {
    return false;
  }
}

async function main() {
  // ---- 1. 依赖与凭证 ----
  if (!fs.existsSync(path.join(ROOT, 'node_modules', 'open-event-sdk'))) {
    fail('依赖未安装', `先在 relay 目录执行 npm install(当前目录 ${ROOT})`);
  }

  const missing = ['WPS_APP_ID', 'WPS_APP_SECRET'].filter((k) => !process.env[k]);
  if (missing.length) {
    fail(
      `.env 缺少 ${missing.join(', ')}`,
      `从 WPS 开放平台「应用信息」页取 AK/SK,填进 ${path.join(ROOT, '.env')}(模板见 .env.example)`
    );
  }

  // ---- 2. 清理上一轮 ----
  const previous = readRuntime();
  for (const [name, pid] of Object.entries(previous?.pids ?? {})) {
    if (isAlive(pid)) {
      try {
        process.kill(pid);
        console.log(`· 已停止上一轮的 ${name}(pid ${pid})`);
      } catch {
        console.warn(`· 无法停止上一轮的 ${name}(pid ${pid}),可能权限不足`);
      }
    }
  }

  if (await healthy(relayPort)) {
    fail(
      `端口 ${relayPort} 上已有服务在响应`,
      '若是上一轮本服务,先 node tools/stop.mjs;若是别的进程,换 --port 或先停掉它'
    );
  }

  // ---- 3. token + 端点落盘 ----
  const token = crypto.randomBytes(24).toString('hex');
  const endpointUrl = endpointArg || previous?.endpointUrl || process.env.DYNAMIC_ENDPOINT_URL || '';
  const state = {
    token,
    port: relayPort,
    endpointUrl,
    startedAt: new Date().toISOString(),
    pids: {},
  };
  writeRuntime(state);
  fs.mkdirSync(LOG_DIR, { recursive: true });

  // ---- 4. 拉起 relay(脱离父进程)----
  const out = fs.openSync(path.join(LOG_DIR, 'relay.log'), 'a');
  const child = spawn(process.execPath, ['src/index.js'], {
    cwd: ROOT,
    detached: true,
    windowsHide: true,
    stdio: ['ignore', out, out],
    env: {
      ...process.env,
      API_TOKEN: token,
      PORT: String(relayPort),
      ...(endpointUrl ? { DYNAMIC_ENDPOINT_URL: endpointUrl } : {}),
    },
  });
  child.unref();
  state.pids.relay = child.pid;
  writeRuntime(state);
  console.log(`· 已拉起 relay(pid ${child.pid}),日志 log/relay.log`);

  // ---- 5. 等健康检查 ----
  const deadline = Date.now() + 20_000;
  let up = false;
  while (Date.now() < deadline) {
    if (await healthy(relayPort)) {
      up = true;
      break;
    }
    await new Promise((r) => setTimeout(r, 300));
  }
  if (!up) {
    fail(
      'relay 20 秒内没有通过健康检查',
      `看 ${path.join(LOG_DIR, 'relay.log')} 的报错;常见原因是凭证错误、端口占用或依赖缺失`
    );
  }

  // ---- 6. READY ----
  console.log('');
  console.log('READY');
  console.log(`  API_TOKEN   ${token}`);
  console.log(`  TOKEN_FILE  ${RUNTIME_FILE}`);
  console.log(`  RELAY       http://127.0.0.1:${relayPort}(POST /api/reply、/api/send;GET /healthz)`);
  console.log(`  ENDPOINT    ${endpointUrl || '(未配置 —— 消息只落盘,不唤醒 Agent)'}`);
  console.log(`  LOGS        ${LOG_DIR}`);
  console.log('');

  if (!endpointUrl) {
    console.log('下一步:先注册动态端点,再把 URL 写进来(3 秒内热生效,不用重启):');
    console.log('  node tools/set-endpoint.mjs http://127.0.0.1:8765/dynamic/<session_id>/<agent>/wps-inbox');
  } else {
    console.log('下一步:让对端给机器人发一条消息,验证是否出现在会话里。');
    console.log('  node tools/status.mjs          查看状态与最近消息');
    console.log('  node tools/inbox.mjs --pending 查看补投队列');
  }
  console.log('  停止服务:node tools/stop.mjs');
}

main().catch((err) => {
  console.error('启动失败:', err?.message || err);
  process.exit(1);
});
