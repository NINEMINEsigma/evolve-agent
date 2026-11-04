/**
 * 写入 / 热切换动态端点。
 *
 *   node tools/set-endpoint.mjs http://127.0.0.1:8765/dynamic/<session_id>/<agent>/wps-inbox
 *   node tools/set-endpoint.mjs --show          # 只看当前值
 *
 * 走运行中控制面的 POST /api/endpoint,写回 .runtime/session.json;
 * relay 每次投递前会重读(3 秒缓存),所以不需要重启服务。
 */
import { getEndpoint, setEndpoint } from './_client.mjs';

const args = process.argv.slice(2);

if (args.includes('--show') || args.length === 0) {
  try {
    const data = await getEndpoint();
    console.log(`当前动态端点: ${data.url || '(未配置)'}`);
  } catch (err) {
    console.error('读取失败:', err.message);
    console.error('提示:控制面没起来时可直接写 .runtime/session.json 的 endpointUrl,下次启动生效。');
    process.exit(1);
  }
  process.exit(0);
}

const url = args[0];
if (!/^https?:\/\//i.test(url)) {
  console.error('用法: node tools/set-endpoint.mjs <http(s)://.../dynamic/...>');
  process.exit(2);
}

try {
  const data = await setEndpoint(url);
  console.log(JSON.stringify({ ok: true, url: data.url, updated_via: data.updated_via ?? 'control-plane' }, null, 2));
  console.log('relay 会在 3 秒内使用新端点,无需重启。');
} catch (err) {
  console.error('设置失败:', err.message);
  process.exit(1);
}
