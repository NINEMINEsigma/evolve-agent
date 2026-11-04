/**
 * 按 user_id 批量查询用户信息(把消息里的 sender_id 变成人名)。
 *   POST /v7/users/batch_read — 权限要求 kso.contact.read
 *
 *   node tools/get-user.mjs <user_id> [user_id2 ...]
 */
import { getUsers } from '../src/wps.js';

const userIds = process.argv.slice(2).filter((a) => !a.startsWith('--'));

if (userIds.length === 0) {
  console.error('用法: node tools/get-user.mjs <user_id> [user_id2 ...]');
  process.exit(2);
}

async function main() {
  const data = await getUsers(userIds);
  const items = data.items || [];
  if (items.length === 0) {
    console.log('没有查到用户(可能是 ID 不对,或应用没有 kso.contact.read 权限)。');
  }
  for (const u of items) {
    const dept = u.depts?.length ? `  dept=${u.depts.map((d) => d.name).join('/')}` : '';
    console.log(`id=${u.id}  user_name=${u.user_name}  status=${u.status}  role=${u.role}${u.title ? `  title=${u.title}` : ''}${dept}`);
  }
}

main().catch((err) => {
  console.error('查询失败:', err.message);
  process.exit(1);
});
