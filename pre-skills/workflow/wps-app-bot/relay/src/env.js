import fs from 'node:fs';
import path from 'node:path';
import { ROOT } from './paths.js';

/**
 * 极简 .env 解析(不引入 dotenv 依赖)。
 *
 * 规则:
 *  - `KEY=VALUE`,以 # 开头视为注释
 *  - 值两侧的成对单/双引号会被去掉,行尾 \r 会被裁掉
 *  - 已存在于 process.env 的键不覆盖(显式传环境变量优先)
 */
export function loadEnv(file = path.join(ROOT, '.env')) {
  let text;
  try {
    text = fs.readFileSync(file, 'utf8');
  } catch (err) {
    if (err.code === 'ENOENT') return {};
    throw err;
  }

  const parsed = {};
  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) continue;
    const eq = line.indexOf('=');
    if (eq <= 0) continue;
    const key = line.slice(0, eq).trim();
    if (!key) continue;
    let value = line.slice(eq + 1).trim();
    const quoted =
      (value.startsWith('"') && value.endsWith('"') && value.length >= 2) ||
      (value.startsWith("'") && value.endsWith("'") && value.length >= 2);
    if (quoted) value = value.slice(1, -1);
    parsed[key] = value;
    if (process.env[key] === undefined) process.env[key] = value;
  }
  return parsed;
}
