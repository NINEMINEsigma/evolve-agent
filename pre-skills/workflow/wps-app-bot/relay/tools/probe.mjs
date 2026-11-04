/**
 * 自检:按「能取 token → 能列会话 → 能收到事件 → 能投到动态端点」的顺序逐项验证。
 *
 *   node tools/probe.mjs                 只做检查
 *   node tools/probe.mjs --test-endpoint 额外向动态端点投一条自检消息(验证全双工链路)
 */
import { config } from '../src/config.js';
import { currentEndpoint } from '../src/dynamic.js';
import { countRecords, readPending } from '../src/store.js';
import { formatTime } from '../src/format.js';
import { getAccessToken, listChats } from '../src/wps.js';

const testEndpoint = process.argv.includes('--test-endpoint');
const results = [];

function ok(name, detail = '') {
  results.push({ name, ok: true, detail });
  console.log(`✔ ${name}${detail ? ` —— ${detail}` : ''}`);
}

function bad(name, detail = '') {
  results.push({ name, ok: false, detail });
  console.log(`✘ ${name}${detail ? ` —— ${detail}` : ''}`);
}

async function main() {
  console.log('== 1. 配置 ==');
  if (config.appId.startsWith('AK')) ok('APP_ID 已配置', config.appId);
  else ok('APP_ID 已配置', config.appId);
  ok('APP_SECRET 已配置', `${config.appSecret.slice(0, 4)}…(${config.appSecret.length} 位)`);
  config.companyId ? ok('COMPANY_ID 已配置', config.companyId) : bad('COMPANY_ID 未配置', '@ 人时会报 companyId 解析失败');
  ok('群聊过滤', `${config.groupFilter === 'mention' ? '仅 @ 机器人' : '全部消息'};忽略自己发的消息=${config.ignoreSelf}`);

  console.log('\n== 2. 认证(access_token)==');
  try {
    const token = await getAccessToken();
    ok('access_token 获取成功', `${token.slice(0, 8)}…`);
  } catch (err) {
    bad('access_token 获取失败', err.message);
    console.log('\n结论:AK/SK 不对,后面都不用测了。');
    process.exit(1);
  }

  console.log('\n== 3. 权限(列会话)==');
  try {
    const data = await listChats({ pageSize: 20 });
    const items = data.items || [];
    ok('会话列表可读', `${items.length} 个会话`);
    for (const c of items.slice(0, 10)) {
      console.log(`   · ${c.type}\t${c.id}\t${c.name}`);
    }
    if (items.length === 0) {
      console.log('   提示:单聊要先由用户给机器人发一条消息;群聊要先把机器人拉进群。');
    }
  } catch (err) {
    bad('会话列表读取失败', err.message);
  }

  console.log('\n== 4. 事件订阅(本地流水)==');
  const total = countRecords();
  const recent = countRecords() > 0;
  recent ? ok('流水已有记录', `累计 ${total} 条`) : bad('流水为空', '还没有收到过事件,或事件订阅不是「长连接」');
  const pending = readPending();
  const pendingCount = Object.keys(pending).length;
  pendingCount === 0 ? ok('无待补投消息') : bad('有消息待补投', `${pendingCount} 条,运行 node tools/inbox.mjs --replay`);

  console.log('\n== 5. 动态端点 ==');
  const endpoint = currentEndpoint();
  if (!endpoint) {
    bad('未配置动态端点', '先注册端点再 node tools/set-endpoint.mjs <url>');
  } else {
    ok('端点已配置', endpoint);
    if (testEndpoint) {
      try {
        const res = await fetch(endpoint, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            message: `[WPS] 自检消息(${formatTime(Date.now())}) —— 如果你在会话里看到这条,说明 relay → 动态端点 链路是通的。`,
          }),
        });
        const text = await res.text().catch(() => '');
        res.ok
          ? ok('投递测试成功', `HTTP ${res.status}`)
          : bad('投递测试失败', `HTTP ${res.status} ${text.slice(0, 120)}`);
      } catch (err) {
        bad('投递测试失败', err.message);
      }
    }
  }

  const failed = results.filter((r) => !r.ok).length;
  console.log(`\n结果:${results.length - failed} 项通过,${failed} 项未通过`);
  process.exit(failed > 0 ? 1 : 0);
}

main().catch((err) => {
  console.error('自检异常:', err?.message || err);
  process.exit(1);
});
