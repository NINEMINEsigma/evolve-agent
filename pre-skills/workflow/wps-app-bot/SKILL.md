---
name: wps-app-bot
description: 接入 WPS 协作「应用机器人」让 agent 收发消息：开放平台配置（自建应用 AK/SK、可见范围、chat_message 权限、事件长连接订阅）、access_token 与 KSO-1 签名、接收消息事件处理、发送/回复消息与 at 人、历史消息拉取，并内置可直接运行的 relay 服务。relay 通过「动态端点」把每条消息即时投递到 agent 会话，实现全双工收发且不会同时多条消息被吞；辅以消息流水与待补投队列做丢消息兜底。用于把 WPS 协作聊天接到自建 Agent/AI 服务，或排查机器人收不到消息、签名失败、发送报错、多条消息只处理了一条。
---

# 接入 WPS 协作应用机器人

## Summary

把 WPS 协作里的「应用机器人」接到 agent 上，只有三件事要打通：**认证**（企业自建应用 AK/SK → access_token → KSO-1 签名）、**收消息**（事件订阅长连接）、**发消息**（`/v7/messages/create` 发送、`/v7/chats/{chat_id}/messages/{message_id}/reply` 引用回复）。

本 skill 提供两部分资产：

- `references/docs/`：官方文档精选摘录（20 篇，离线可查）；
- `relay/`：把上面三件事全部实现好、可直接运行的 Node 服务。

## 何时使用

- 要把 WPS 协作聊天接进自建 Agent / AI 服务 / 业务系统；
- 机器人收不到消息、签名报 `401000001`、发送报 `400000002` / `400413001`；
- 需要在 WPS 群里发送/回复消息、@ 某人、拉取会话历史；
- **多条消息同时到达时只有一条被处理**，或 agent 回复时新消息丢失。

## 一、接入形态与开放平台配置

### 1.1 先选接入形态

| 形态 | 收消息方式 | 需要公网 IP | 适用 |
|---|---|---|---|
| **应用机器人 + 事件长连接**（推荐） | WebSocket 订阅事件 | 不需要 | 自建 Agent、内网服务、本地调试 |
| webhook 机器人 | 平台回调 HTTPS 地址 | 需要 | 已有公网网关、想靠平台重试兜底 |
| 值班机器人 | 平台侧配置值班表 | 视形态 | 只做值班提醒，不接业务逻辑 |

除已有公网入口，一律走**应用机器人 + 长连接**。`relay/` 即为该形态。

### 1.2 建应用、拿凭证

控制台「应用信息」页取 **App ID（AK）** 与 **App Secret（SK）**。见 `references/docs/02-WPS365应用开发/应用信息/获取应用信息.md`。

### 1.3 权限：三个 scope，app 与 user 各开一份

| 功能（控制台名称） | scope | 用途 | 权限类型 | 等级 |
|---|---|---|---|---|
| 查询和管理会话 | `kso.chat.readwrite` | 列出会话/群、拿 `chat_id`、进群出群信息 | **app** + **user** | 普通 |
| 查询和管理会话消息 | `kso.chat_message.readwrite` | 收发消息、读会话历史 | **app** + **user** | 普通 |
| 查询通讯录信息 | `kso.contact.read` | 把 `sender_id` 换成人名、查成员信息 | **app** + **user** | 普通 |

三句话记住这套权限够干什么：**收发消息**（chat_message）、**读历史**（chat_message + chat）、**查名字**（contact）。

几个容易混淆的点：

- 控制台里同一个 scope 会分两行，权限类型分别是 `app`（应用授权）与 `user`（用户授权），**两行都要开通**；
- 官方 API 文档写作 `app:kso.chat_message.readwrite` / `user:kso.chat_message.readwrite`，前缀就是这里的「权限类型」，指同一个 scope；
- 授权状态「已开通」、权限等级「普通」即满足机器人的全部需要，用不到「敏感」等级。

### 1.4 事件订阅（订阅方式必须选「长连接」）

| 事件（控制台名称） | 事件码 | 所需权限 | 建议 |
|---|---|---|---|
| 机器人接收消息 | `kso.app_chat.message.create` | 应用授权-查询和管理会话消息 | **必订** |
| 会话消息撤回 | `kso.app_chat.message.recall` | 应用授权-查询和管理会话消息 | 建议订 |

`relay/` 对两个事件都有处理：

- `create` → 过滤/幂等/落盘/投递（数据流见下节）；
- `recall` → 已注册处理函数：宽松解析事件体（官方只给事件名，业务体未文档化），把被撤回的消息 ID 记进 `state/recalled.json`，`inbox.mjs` 标 **✖ 已撤回**，不删流水（流水是审计底稿）。

⚠️ **实测（2026-11-05）：订阅状态显示「已订阅」，但撤回事件并没有推送到长连接**——自己撤回自己的消息、他人撤回消息两种场景，日志里都没收到事件（也没有 fallback 的「未处理事件」）。所以「哪条被撤回了」目前靠两条更可靠的路径：

1. **主动撤回**：`recall.mjs` 撤回成功时自己登记进 `state/recalled.json`；
2. **读历史**：撤回后平台返回 `content: null`，`tail-chat.mjs` 显示 `[已撤回]`。

若后续平台开始推送该事件，处理函数已就绪，不用改代码。

⚠️ 另一种情况：**发完立即撤回、且没 @ 机器人**的消息可能`create` 与 `recall` 两个事件都不推送（实测 2026-11-05），应用侧完全静默、连 `skipped` 记录都不会有。这类消息只能用 `audit.mjs` 对账才能发现，且发现时已无内容可读，属平台行为，不必追。

### 1.5 建立会话

单聊需用户先给机器人发一条消息；群聊需把机器人**拉进群**（`references/docs/02-WPS365应用开发/群组/事件/机器人进群_出群.md`）。

### 1.6 自检顺序

1. 能取到 access_token（凭证正确）
2. 能列出会话（`kso.chat.readwrite` 生效）
3. 用户给机器人发消息、能收到事件（订阅方式与 `chat_message` 权限生效）
4. `probe.mjs` 全绿 —— 上面三项它都会替你验

## 二、动态端点直投：消息怎么进会话

**动态端点直投**：relay 收到每条消息立即 `POST` 到指定会话、指定 Agent 的 HTTP 端点，每次成功接收均登记独立输入。目标 Agent 可在工具结果中接收嵌入消息；若已在级联队列中，轮到它前可先提交输入；否则等待空闲轮次。其他忙碌 Agent 不代收，不保证每次 POST 都形成独立顶层消息。

HTTP 202 和 `queued=true` 仅说明队列已接收，兼容字段 `delivered=true` 也不是目标已消费或已回复的证明。不要因为 Agent 尚忙而重复补投已返回202的消息。非法内容为标准422；端点不存在为结构化404；目标不可用为结构化409。更多通用说明见 DynamicEndpoints mod。

```
WPS 平台 ──长连接事件──▶ relay ──┬─▶ log/inbox.jsonl(流水,防丢)
                                └─▶ POST /dynamic/{session}/{agent}/wps-inbox
                                        └─▶ 目标Agent输入队列（工具内嵌/级联交替/空闲接收）
agent ──tools/reply.mjs──▶ relay 控制面 ──KSO-1 签名──▶ WPS 开放 API ──▶ 群/用户
```

### 五层防吞保障

| 层 | 机制 | 失效场景 |
|---|---|---|
| 1 | 动态端点直投，一条消息一次 POST | 端点 404/会话离线 |
| 2 | 投递失败进 `state/pending.json`，relay 每 30 秒自动补投 | relay 本身停机 |
| 3 | `log/inbox.jsonl` 完整流水 + `tools/inbox.mjs --pending / --replay` | 无（磁盘上的记录永远可捞） |
| 4 | **落盘先于过滤**：被过滤的消息也写进流水并标 `skipped`，`--skipped` 查看、`--deliver <seq>` 补收 | 无（过滤规则写错也能救回来） |
| 5 | **对账 `audit.mjs`**：平台历史 vs 本地流水，区分已撤回/按规则不投/真漏收 | 无（这是唯一能发现「事件根本没到」的手段） |

### 群聊未 @ 的历史：接受缺口，按需补齐

平台不推群内未 @ 应用的消息（见坑清单），这部分历史不要试图用推送去覆盖，两条按需路径即可：

| 方式 | 命令 | 用途 |
|---|---|---|
| **顺便补** | `node tools/context.mjs <chat_id> 20` | 收到某条消息后顺手补该会话上下文；投递正文里已给出这条命令 |
| **定时轮询** | 宿主调度器 / cron 定时跑 `context.mjs` 或 `audit.mjs` | 定期把群历史收进视野，或只做「有没有真漏收」体检 |

分工建议：`audit.mjs` 是体检（只报真漏收，退出码 1 表示有问题），`context.mjs` 是读料（列出本地没有的历史）。两者都会打开放 API，频率别太高。

## 三、部署 relay

`relay/` 是源码模板，运行时建议复制到工作区的程序目录（不要把 `node_modules`、日志、凭证留在 skill 目录里）：

```
relay/  ──复制──▶  ws:programs/wps-bot-relay/
```

```bash
cd <relay 运行目录>
npm install                       # 唯一依赖:open-event-sdk
copy .env.example .env            # 填 WPS_APP_ID / WPS_APP_SECRET / WPS_COMPANY_ID
node tools/probe.mjs              # 自检凭证与权限
```

`.env` 关键项：

| 变量 | 说明 |
|---|---|
| `WPS_APP_ID` / `WPS_APP_SECRET` | 开放平台「应用信息」页的 AK / SK |
| `WPS_COMPANY_ID` | @ 人时必传的企业 ID；取自接收消息事件体顶层 `company_id` |
| `DYNAMIC_ENDPOINT_URL` | 动态端点初始值；后续用 `set-endpoint.mjs` 热改 |
| `WPS_GROUP_FILTER` | `mention`（默认，群里仅 @ 才投递）/ `all`（全投）。**注意：实测平台对群内未 @ 应用的消息根本不推 `create` 事件**，所以 `all` 在群聊里基本拿不到东西，见坑清单 |
| `WPS_IGNORE_SELF` | 默认 `true`，丢弃机器人自己发的消息，防投递回环 |

## 四、接线（五步）

1. **注册动态端点**：Agent 调用 `RegisterDynamicEndpoint`，取得已编码的 `url`、`absolute_url` 和地址作用域说明 `absolute_url_note`。中文名称保留，URL不用再次编码；
2. **写入 relay**：`node tools/set-endpoint.mjs <URL>`（走控制面热生效，3 秒内起效，无需重启）；
3. **启动 relay**：`node tools/boot.mjs --endpoint <URL>`；
4. **验证链路**：`node tools/probe.mjs --test-endpoint` —— 自检消息应出现在会话里；
5. **验证反向**：`node tools/send.mjs <chat_id> "测试"`，或让对端给机器人发消息。

同机 relay 可使用适合本机调用的 `absolute_url`。监听 `0.0.0.0` 时返回的绝对地址使用 `127.0.0.1`，仅供 Gateway 所在机器调用；异机 relay 必须使用服务器实际 IP 或域名与已编码路径组合，不能照抄回环地址。浏览器组件优先使用相对 `url`。

普通进程重启保留仍有效会话的注册；会话旋转或更换 `session_id` 后，应通过 `ListDynamicEndpoints` 取得新URL并更新relay，无需为换URL重启relay。`UnregisterDynamicEndpoint`仅删除当前会话当前Agent自己的名称，其他归属可使用同名端点。

## 五、命令一览

| 命令 | 作用 |
|---|---|
| `node tools/boot.mjs [--port 8080] [--endpoint URL]` | 拉起 relay，token 写入 `.runtime/session.json` |
| `node tools/stop.mjs` | 停止 relay，作废本次 token |
| `node tools/status.mjs [--log 40]` | 进程 / 健康 / 端点 / 流水 / 待补投 / 最近消息 |
| `node tools/probe.mjs [--test-endpoint]` | 自检 token → 会话 → 订阅 → 投递 |
| `node tools/set-endpoint.mjs <URL>` / `--show` | 热切换 / 查看动态端点 |
| `node tools/inbox.mjs [--pending] [--skipped] [--replay] [--deliver <seq>] [--since N] [--json]` | 看流水、捞漏掉/被过滤的消息、触发补投或强制补收 |
| `node tools/audit.mjs <chat_id> [条数] [--since …] [--all]` | **对账**：平台历史 vs 本地流水，区分「已撤回 / 按规则不投 / 真漏收」 |
| `node tools/context.mjs <chat_id> [条数=20] [--json] [--all]` | **补上下文**：只列平台有、本地流水没有的历史（群聊未 @ 的部分） |
| `node tools/reply.mjs <chat_id> <message_id> "文本" [--at id:显示名 …]` | 引用回复（仅 text/rich_text/image，≤5000 字）；`--at` 可一条里 @ 多人 |
| `node tools/send.mjs <receiver_id> "文本" [--user] [--at id:显示名 …]` | 主动发送（默认按会话，`--user` 按用户） |
| `node tools/collect.mjs <chat_id> [秒数=3] [--quiet 1] [--since N]` | 抓一把当前积压的补充：静默 1 秒或超时 3 秒即返回 |
| `node tools/send-at.mjs <chat_id> <user_id> <显示名> "文本"` | 群里 @ 人（单人简写） |
| `node tools/recall.mjs <chat_id> <message_id>` / `--seq <n>` | 撤回消息（可撤回自己发的） |
| `node tools/tail-chat.mjs <chat_id> [条数]` | 拉会话历史（撤回的消息显示 `[已撤回]`） |
| `node tools/list-chats.mjs [关键词]` | 列会话，拿 `chat_id` |
| `node tools/get-user.mjs <user_id>…` | 把 `sender_id` 变成人名（需 `kso.contact.read`） |
| `node tools/wait-once.mjs [秒数] [--reset]` | 降级唤醒器：盯流水，有新记录即退出 0 |
| `node tools/catch-http.mjs [端口]` | 调试用 webhook 收包器 |

投递到会话的消息带机器可读头部，可直接据此回复：

```
[WPS] seq=12 chat=100760673(group) msg=q7IwSk... from=B0jVWkl at=2026-11-05 01:20:33
<正文(已去掉 <at> 标签只留显示名)>
---
引用回复: node tools/reply.mjs 100760673 q7IwSk... "…"
```

## 六、回复策略：何时逐条回，何时合并回

relay 会在投递正文里带 `burst=N/15s` 与参与人列表，这就是判定依据。

| 场景 | 信号 | 做法 |
|---|---|---|
| 一对一提问（p2p，或群里单人 @ 我问一件具体事） | `burst=1`，单个发送者 | **逐条**引用回复：`reply.mjs <chat> <msg> "…"` |
| 多人闲聊式 @ 我并要求回答（讲故事、出方案、要建议），后续陆续有人补充 | `burst>1`，参与人 ≥2 | 先 `collect.mjs <chat> 3` 抓一把已到的补充（**静默 1 秒即返回**），再用**一条**回复：引用最早那条主消息 + `--at` 所有补充者；若我在处理时又有新补充，它们会作为系统消息自动嵌进工具链，直接并进同一条回复即可 |

判定口诀：**「一个问题」逐条回，「一场对话」合并回。**

- 同一个人连发多条、内容互相连贯 → 合并成一条答；
- 不同人各提独立问题 → 逐条答，或一条里分点答，但每个问题都要有明确回应；
- 需要来回追问才能定的事 → 逐条回，保持引用链清楚；
- 群里有人只是附和/闲聊、没在问我 → 不必回，或只在合并回复里带一句。

合并回复的正文要交代归属，别让人不知道在回谁：

```bash
node tools/reply.mjs 100760673 <最早那条 msg_id> \
  "关于时间线(揭英飙):… ;关于主角名字(小鱼):… ;两处我都按你们说的定了。" \
  --at B0jVWkl:揭英飙 --at DEpd5jW:小鱼
```

为什么不无脑逐条：每条补充都单独引用回复会把群刷成一排引用块，人读起来是碎的；一条里按「谁问的 → 答什么」组织，既保留上下文又不吵。

## 七、接口要点

- **access_token**：`POST /oauth2/token`，`grant_type=client_credentials`，有效期 2 小时（成品已做缓存与提前 5 分钟刷新）。
- **KSO-1 签名**：`HMAC-SHA256("KSO-1" + Method + RequestURI + ContentType + KsoDate + sha256(body), SK)`，头为 `X-Kso-Authorization: KSO-1 {AK}:{sig}`、`X-Kso-Date`（RFC1123）、`Authorization: Bearer {token}`。
- **接收消息事件**：topic `kso.app_chat.message`、行为 `create`；`chat.type` 为 `p2p` / `group`；正文在 `message.content.text.content`，需自行去掉 `<at>` 标签。是否 @ 了机器人：看 `mentions[].identity.type === 'sp'`（服务主体/应用）最可靠——`mentions[].identity.id` 实测是**会话内身份 ID**（如 `LOLEOMG`），**不是**开放平台 AK；`mentions[].type` 才是 `user` / `all`。
- **@ 人**：正文写 `<at id="n">显示名</at>`，`mentions[]` 用相同索引 `id` 配对；`identity.company_id` **必传**。
- **回复**：仅支持 `text` / `rich_text` / `image`，内容 ≤ 5000 字符。
- **撤回消息**：`POST /v7/chats/{chat_id}/messages/{message_id}/recall`，**可以撤回机器人自己发出的消息**；撤回后历史里仍保留该消息 ID，但 `content` 变为 `null`。
- 成功响应统一 `{ "code": 0, "msg": "success", "data": {...} }`。

## 八、实测坑清单

| 现象 | 原因与解法 |
|---|---|
| **群聊里没 @ 机器人的消息完全收不到**（连 `skipped` 记录都没有） | 实测（2026-11-05 两次观察）：平台对群内未 @ 应用的消息**不推送 `create` 事件**，应用侧完全静默。所以 `WPS_GROUP_FILTER=all` 在群聊里几乎无效——事件不来，配置再宽也收不到。想拿到群内全部消息只能靠 `audit.mjs` 事后对账（但那时内容可能已被清空），或改走 webhook 机器人形态 |
| **群里明明 @ 了机器人却收不到** | `mentions[].identity.id` 是**会话内身份 ID**（如 `LOLEOMG`），不是应用 AK，拿 AK 比对必然失败；用 `identity.type === 'sp'` 判定，或把身份 ID 填进 `WPS_BOT_IDENTITY_ID` |
| `400000002 parse companyId: strconv.ParseInt: parsing "": invalid syntax` | @ 人时 `mentions[].identity.company_id` 文档标为可选，**实际必传**；从事件体顶层 `company_id` 取 |
| `GET /v7/chats/{id}/messages?order=desc` 报 `strconv.ParseInt: parsing "desc"` | `order` 参数不可用；且不传时实际按**升序**（最旧在前）返回，取最新须沿 `next_page_token` 翻到末页。另：`page_size` 不要跟着「要几条」走——要 1 条却传 `page_size=1`，翻页页数上限一到就停，拿到的「最新」其实是中间那条 |
| 历史消息时间显示成「58812 年」 | 历史消息 `ctime` 与事件里的 `send_time` 实测都是**毫秒**（文档写的是秒级）；按量级兼容 `t > 1e11 ? ms : s` |
| `400413001 会话不存在` | 单聊要用户先给机器人发一条消息；群聊要先把机器人拉进群 |
| 机器人一直在自问自答 | 自己发出的消息也会触发接收事件；必须按 `sender.id == 应用 ID` 丢弃（`WPS_IGNORE_SELF`） |
| 消息静默丢失 | 事件可能重复投递，也可能因下游超时重推；必须按 `message.id` 幂等 |
| 动态端点 404 | 会话重启后 URL 变化（`session_id` 改变）；重新注册并 `set-endpoint.mjs` |
| 中文消息乱码 | Windows 终端编码问题；用 Node 脚本发送，或显式 UTF-8 |
| 图片/文件消息无正文 | 事件只给 `storage_key` 等元数据；成品保留原始 `content` 在流水里，需要时用 `tail-chat.mjs --json` 取详情 |
| 撤回后消息还在历史里、正文为空 | 不是 bug：平台保留消息 ID，把 `content` 置为 `null`。判断「已撤回」就看 `content === null` |
| 订阅了「消息撤回」却收不到事件 | 实测未推送（2026-11-05，自己撤回与他人撤回两种场景都没收到）；靠 `recall.mjs` 主动登记 + `content === null` 兜底 |
| `400000103 ResourceNotFound`（查人） | 消息里的 `sender_id` 可能只是会话内身份 ID，用 `/v7/users/batch_read` 查不到；查人失败不影响收发，直接把 ID 当标识用 |

## 九、自检清单

1. `node tools/probe.mjs` 全绿；
2. `node tools/status.mjs` 显示 relay 运行中、端点非空；
3. `--test-endpoint` 的自检消息出现在会话里；
4. 对端连发 3 条消息，会话里出现 **3 条独立消息**（验证全双工，不是合并成 1 条）；
5. `node tools/inbox.mjs` 三条都在流水里，且标 `✓ 已投递`；
6. `node tools/reply.mjs` 回复其中一条，对端能看到引用回复；
7. 群聊里不带 @ 的闲聊 **不投递**，但会出现在 `inbox.mjs --skipped` 里（默认 `mention` 过滤）；需要全投时改 `WPS_GROUP_FILTER=all`；
8. 群聊里 **@ 机器人** 的消息能收到（最容易踩的坑：`identity.id` 不是应用 AK）；
9. `node tools/audit.mjs <chat_id> 50` 报「没有真漏收」——这是唯一能发现「事件没到达」的手段。

## 十、排障顺序

```bash
node tools/status.mjs --log 40     # 先看进程与日志
node tools/probe.mjs               # 再定位是凭证、权限还是订阅
node tools/inbox.mjs --pending     # 消息到了但没叫醒 → 看补投队列
node tools/inbox.mjs --replay      # 手动补投
```

- **完全没消息**：事件订阅是否选了「长连接」、是否勾选「接收消息」；单聊是否用户先发过消息。
- **有流水但会话没消息**：端点未配置/已失效（`status.mjs` 看端点，`inbox.mjs --pending` 看错误）。
- **能收不能发**：`probe.mjs` 看会话列表是否为空；`400413001` 即会话不存在。
