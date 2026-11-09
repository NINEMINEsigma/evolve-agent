# wps-app-bot-relay

WPS 协作应用机器人 relay。长连接收消息 → **动态端点投递**(全双工、不吞消息)→ 本地控制面回话。

## 快速开始

```bash
npm install
copy .env.example .env        # 填 WPS_APP_ID / WPS_APP_SECRET / WPS_COMPANY_ID
node tools/probe.mjs          # 先自检 AK/SK 与权限
node tools/boot.mjs --endpoint <动态端点 URL>
node tools/probe.mjs --test-endpoint   # 验证投递链路
```

动态端点 URL 形如 `http://127.0.0.1:8765/dynamic/<session_id>/<agent>/wps-inbox`,
由 Agent 侧的 `RegisterDynamicEndpoint` 生成。直接使用返回的已编码地址，中文路径无需再次编码，并阅读 `absolute_url_note`。`0.0.0.0`是监听地址；此时返回的`127.0.0.1`绝对地址仅供Gateway同机relay使用，异机relay应改用服务器实际IP或域名与返回的编码路径组合。浏览器组件使用相对`url`。

HTTP 202只说明目标输入已入队，不证明已经消费/回复。目标可在自己的工具链、现有级联步骤开始前或空闲轮次接收，其他Agent不会代收。不要因目标繁忙重复补投已202的消息；422表示内容校验失败，404表示注册不存在，409表示目标不可用。端点换了不用重启:

```bash
node tools/set-endpoint.mjs <新 URL>
```

## 命令一览

| 命令 | 作用 |
|---|---|
| `node tools/boot.mjs [--port 8080] [--endpoint URL]` | 拉起 relay,token 写入 `.runtime/session.json` |
| `node tools/stop.mjs` | 停止 relay,作废本次 token |
| `node tools/status.mjs [--log 40]` | 进程/健康/端点/流水/最近消息 |
| `node tools/probe.mjs [--test-endpoint]` | 自检 token → 会话 → 订阅 → 投递 |
| `node tools/set-endpoint.mjs <URL>` | 热切换动态端点(3 秒生效) |
| `node tools/inbox.mjs [--pending] [--replay] [--since N]` | 看流水 / 捞漏掉的消息 |
| `node tools/reply.mjs <chat_id> <message_id> "文本"` | 引用回复 |
| `node tools/recall.mjs <chat_id> <message_id>` / `--seq <n>` | 撤回消息（可撤回自己发的） |
| `node tools/audit.mjs <chat_id> [条数] [--all]` | 对账：平台历史 vs 本地流水，找真漏收 |
| `node tools/send.mjs <receiver_id> "文本" [--user]` | 主动发送 |
| `node tools/send-at.mjs <chat_id> <user_id> <显示名> "文本"` | 群里 @ 人 |
| `node tools/tail-chat.mjs <chat_id> [条数]` | 拉会话历史 |
| `node tools/list-chats.mjs [关键词]` | 列会话,拿 chat_id |
| `node tools/get-user.mjs <user_id>` | 把 sender_id 变成人名 |
| `node tools/wait-once.mjs [秒数] [--reset]` | 降级唤醒器(盯流水,有新消息就退出 0) |
| `node tools/catch-http.mjs [端口]` | 调试用 webhook 收包器 |

## 目录

```
src/     paths env config runtime wps store format dynamic dispatch http-server index
tools/   见上表
log/     relay.log  inbox.jsonl(消息流水)  request.log(调试收包)
state/   seq.json(序号) pending.json(待补投) wait-cursor.json(降级游标)
.runtime/session.json  token / 端口 / 端点 / PID
```
