import fs from 'node:fs';
import { RUNTIME_DIR, RUNTIME_FILE } from './paths.js';

/**
 * 运行时状态(`.runtime/session.json`)。
 *
 * 每次 boot 重新生成,保存:token、relay 端口、动态端点 URL、子进程 PID。
 * relay 进程与全部 tools 脚本都从这里读,所以「谁启动的,谁就天然拿得到 token」,
 * 不需要人工在环境变量之间搬运。
 */

export function readRuntime() {
  try {
    return JSON.parse(fs.readFileSync(RUNTIME_FILE, 'utf8'));
  } catch {
    return null;
  }
}

export function writeRuntime(state) {
  fs.mkdirSync(RUNTIME_DIR, { recursive: true });
  fs.writeFileSync(RUNTIME_FILE, `${JSON.stringify(state, null, 2)}\n`, 'utf8');
  return RUNTIME_FILE;
}

/** 局部更新运行时状态(如换动态端点),返回新状态 */
export function patchRuntime(patch) {
  const next = { ...(readRuntime() ?? {}), ...patch };
  writeRuntime(next);
  return next;
}

export function clearRuntime() {
  try {
    fs.unlinkSync(RUNTIME_FILE);
  } catch {
    /* 不存在即已清理 */
  }
}

/**
 * 解析 API_TOKEN,优先级:
 *   1. 环境变量 API_TOKEN(.env 填了就用填的,需要固定 token 时用)
 *   2. .runtime/session.json 的 token(boot 每次启动自动生成)
 *   3. 空字符串 —— http-server 以无鉴权模式运行并持续告警(仅限本地调试)
 */
export function resolveToken() {
  if (process.env.API_TOKEN) return process.env.API_TOKEN;
  return readRuntime()?.token ?? '';
}

/**
 * 解析动态端点 URL,优先级:环境变量 DYNAMIC_ENDPOINT_URL > .runtime/session.json > 空。
 * 为空时 relay 只落盘不投递(相当于只做存档),此时用 tools/inbox.mjs 取消息。
 */
export function resolveEndpoint() {
  const fromEnv = (process.env.DYNAMIC_ENDPOINT_URL || '').trim();
  if (fromEnv) return fromEnv;
  return (readRuntime()?.endpointUrl || '').trim();
}

/** 进程是否仍然存活(用于 boot 判断是否需要先停掉旧实例) */
export function isAlive(pid) {
  if (!pid) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
}
