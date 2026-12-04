# guozhen-api · Cloudflare Worker

把「果真Server」的公开检索、Agent 问答、OAuth 登录、站内评分与接入申请放到
Cloudflare 边缘，数据来自 Turso（libSQL）。Worker 不依赖任何 npm 运行时包，
只用 Workers 内置的 `fetch` 调 Turso 的 `/v2/pipeline`、OpenRouter 和 OAuth 提供方。

## 已实现

| 路径 | 说明 |
| --- | --- |
| `GET /api/health` | 课程数、字幕数、来源状态 |
| `GET /api/search` | 课程搜索（`q` / `category` / `platform` / `limit`） |
| `GET /api/search_subtitles` | 字幕搜索（`q` / `limit`） |
| `POST /api/agent` | Agent 问答（`message` / `conversation_id`），Turso 检索 + OpenRouter |
| `GET /api/auth/providers` | 已配置的登录方式（不查库，供登录卡片决定显示 OAuth 还是邮箱表单） |
| `GET /api/auth/github/start` | GitHub OAuth 登录入口（302 到 GitHub） |
| `GET /api/auth/github/callback` | GitHub 回调，换 token → 建会话 → 302 回 `/account` |
| `GET /api/auth/google/start` · `callback` | Google 登录（未配置密钥时返回 503） |
| `POST /api/auth/email/start` | 发送邮箱验证码（`email`），库里只存哈希 |
| `POST /api/auth/email/verify` | 校验验证码（`email` / `code`）并签发会话 |
| `POST /api/auth/logout` | 退出登录，删除会话行 |
| `GET /api/account` | 当前用户、额度与 API Key 列表 |
| `POST /api/account/keys` | 创建 API Key（`name`），返回一次性明文 |
| `POST /api/account/keys/<id>/revoke` | 撤销 API Key（需登录，仅限本人） |
| `POST /api/account/keys/<id>/mcp` | 设置该 Key 可用的 MCP 能力 |
| `GET /api/account/usage` | 近 N 天调用统计（`days`，1–90，默认 30） |
| `GET /api/admin/applications` | 管理员查看接入申请与状态计数（`status` 可选） |
| `POST /api/admin/applications/<id>` | 管理员通过/驳回申请（`approved` / `rejected`，可用 `plan` 覆盖套餐）并通知申请人 |
| `POST /ai-mcp/streamable/mcp` | MCP Streamable HTTP（JSON-RPC 2.0，`x-api-key`） |
| `GET /.well-known/agent.json` · `agent-card.json` | A2A Agent 名片（公开） |
| `POST /a2a` | A2A JSON-RPC `message/send`（`x-api-key`） |
| `POST /a2a/tasks/send` | 旧版 A2A Task 端点（`x-api-key`） |
| `POST /api/courses/<id>/rating` | 站内评分 1–5（需登录） |
| `POST /api/apply` | 接入申请，写入 `access_applications` |
| 其他路径 | 静态页面（`index.html`、`app.js`、`logos/` 等） |

字幕检索结果额外返回 `video_url` / `page_index` / `part_title`：B站多分P课程的
`video_url` 会带 `?p=分P序号`，客户端可直接把时间戳拼到该链接。`course_videos`
表由 `scripts/backfill_bilibili_parts.py` 生成、`scripts/sync_video_parts_turso.py`
同步；发布顺序见 `doc/release.md`。

前端使用的接口已全部迁移。源站仍保留几个前端未调用的只读接口
（`/api/taxonomy`、`/api/coverage`、`/api/plans`、`/api/admin/summary`），
以及密码注册/登录（边缘版用 OAuth + 邮箱验证码替代）。

### 登录设计

- OAuth 走服务端换 token：`client_secret` 只存在 Worker，浏览器看不到。
- 第三方 `access_token` **不落库**，只用来读一次用户资料。
- 会话 token 随机 32 字节，库里只存 SHA-256（`user_sessions.token_hash`）。
- 老用户按**已验证邮箱**自动绑定（`users.email` 大小写不敏感匹配）。
- 邮箱验证码：6 位数字、10 分钟有效、最多 5 次尝试、同一邮箱 60 秒冷却；
  库里只存 `SHA-256(pepper:email:code)`，用后即标记 `consumed_at`。
- 多个 `Set-Cookie` 必须逐条 append；逗号拼进一个头会被浏览器整条丢弃（登录后又回登录页）。
- 第三方身份存 `oauth_identities(provider, subject, user_id, ...)`。

### MCP 与 A2A

- MCP 采用**无状态** Streamable HTTP：不签发 `Mcp-Session-Id`，每个请求都校验
  `x-api-key`；客户端即使带上旧 session 头也会被忽略。
- 8 个工具与源站一致：`search_courses` / `search_subtitles` / `get_course` /
  `get_taxonomy` / `get_coverage` / `list_platforms` / `recommend_courses` /
  `ask_course_agent`，且需在账户页为 Key 单独开通。
- 计费：`initialize` / `tools/list` / 通知记 `mcp_protocol`；`tools/call` 扣 1 次额度并记 `mcp`。
- 字幕检索要求 ≥3 个字符：边缘版只有 trigram 索引，1–2 字会退化成 162 万行扫描，
  因此直接返回工具错误（源站会走 `instr`）。
- A2A 只支持 `streaming: false` 的即时任务；`POST /a2a` 与 `/a2a/tasks/send` 都需要
  `x-api-key`，调用计入 `api` 用量。

### 套餐与额度

个人/企业的区分落在 `users.plan` / `users.account_type`，额度、QPS、Key 上限
统一由 `src/plans.js` 决定：

| 套餐 | 额度/月 | QPS | Key 上限 |
| --- | --- | --- | --- |
| `personal_free` 个人免费版 | 1,000 | 2 | 10 |
| `enterprise_free` 企业免费版 | 10,000 | 10 | 50 |
| `enterprise_pro` 企业专业版 | 100,000 | 20 | 100 |
| `enterprise_scale` 企业旗舰版 | 1,000,000 | 50 | 500 |

- 所有 Key 共享账号额度；`quota_monthly` / `qps` 在创建 Key 与审批升级时写入。
- 管理员通过申请时会按申请套餐（或请求里的 `plan` 覆盖）更新账号和现有 Key。
- 先申请、后注册的用户，首次登录时 `users.js` 会自动补发已通过的套餐。
- 公开接口（`/api/search`、`/api/search_subtitles`、`/api/agent`）仍可匿名调用；
  带 `Authorization: Bearer gzs_...` 时校验 Key、QPS 与额度，并写一条 `usage_events`。

## 线上实例

```text
https://guozhen-api.pans0ul.workers.dev
```

`/api/health` 的 `capabilities` 为 `search` / `search_subtitles` / `agent` /
`account` / `rating` / `apply` / `api_keys` / `usage` / `mcp` / `a2a` / `admin`
（配置邮箱后多一个 `email_login`），`oauth_providers` 列出已配置的第三方登录方式。

## 本地开发

```bash
cd workers/guozhen-api
npm install                 # 只装 wrangler
npm run build:assets        # 复制站点静态文件到 public/

# .dev.vars 已在 .gitignore 里，不要把 token 提交
printf 'TURSO_URL=https://xxx.turso.io\nTURSO_TOKEN=xxx\nOPENROUTER_API_KEY=xxx\n' > .dev.vars
chmod 600 .dev.vars
npx wrangler dev --port 8787
```

已用真实 Turso（新加坡 region）验证：`/api/health` 返回 217 门课 / 1,627,148 条字幕，
`/api/search?q=线性代数`、`/api/search_subtitles?q=特征值` 和 `/api/agent` 均正常。
Agent 实测（`nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free`）单轮约 3–5 秒。

`public/` 是生成物，已被 `.gitignore` 忽略；不要手工往里放文件，
需要新增公开静态资源时改 `scripts/build_worker_assets.py` 的白名单。

## 部署

日常发布走仓库根目录的 GitHub Actions：push `main` 会跑测试 → 备份/迁移 Turso →
`npm run build:assets` → `wrangler deploy` → 公网健康检查。下面的 secrets 只需首次配置或轮换时执行。

> ⚠️ 不要在同一 Worker 上连接 Cloudflare 的 Git 自动部署（Workers Builds）。
> 它会在 push 后额外部署一次 assets-only 版本，可能清空 secrets，与 GitHub Actions 冲突。

```bash
cd workers/guozhen-api
npx wrangler login
npx wrangler secret put TURSO_URL
npx wrangler secret put TURSO_TOKEN
npx wrangler secret put OPENROUTER_API_KEY
# 管理员邮箱（逗号分隔；只有这些邮箱能看到「申请审核」面板）
npx wrangler secret put ADMIN_EMAILS
# 邮箱验证码 / 申请回执（不配则 /api/auth/email/* 返回 503，申请只入库不发信）
npx wrangler secret put EMAIL_API_KEY
npx wrangler secret put EMAIL_FROM
# 新申请通知地址（逗号分隔；不配时退回 ADMIN_EMAILS）
npx wrangler secret put APPLY_NOTIFY_EMAIL
# 可选：EMAIL_PROVIDER=brevo、LOGIN_CODE_PEPPER
npx wrangler secret put GITHUB_OAUTH_CLIENT_ID
npx wrangler secret put GITHUB_OAUTH_CLIENT_SECRET
# Google 登录（已配置；不配则 /api/auth/google/start 返回 503）
npx wrangler secret put GOOGLE_OAUTH_CLIENT_ID
npx wrangler secret put GOOGLE_OAUTH_CLIENT_SECRET
npm run deploy
```

首次部署后可在 Cloudflare 控制台绑定自定义域名，
并把 `workers.dev` 域名按需关闭。

## 行为说明

- `POST /api/apply` 入库后立即给申请人发回执，并给 `APPLY_NOTIFY_EMAIL`
  （未配置时退回 `ADMIN_EMAILS`）发新申请通知；发信失败不影响入库。
- 搜索按 `limit` 截断到 1–500，与 Python 端一致。
- 查询长度 ≥ 3 时走 FTS5 `MATCH`（trigram），更短的词退回 `LIKE` / `instr`，
  避免 trigram 对 1–2 字词无结果。
- 单次请求内多条 SQL 合并成一个 pipeline，减少 Turso 往返。
- Agent 的 20 次/小时限流和搜索限流都是**单实例内存**计数，只能挡住明显的刷接口；
  Worker 多实例/多地区时不是全局精确值。
- Agent 会话上下文编码在 `conversation_id` 里（最近 8 条消息），不依赖服务端存储。
- 模型与 provider 在 `wrangler.jsonc` 的 `vars` 里配置，`OPENROUTER_API_KEY` 用 secret。
- Turso 未配置或查询失败时返回 `503 {"error":"索引服务暂不可用"}`，不返回 HTML。

## 为什么不在 Worker 里做登录

密码哈希使用 PBKDF2-SHA256 310,000 次迭代，远超 Workers 免费档的 10ms CPU 限制。
迁移账户体系前需要先换更轻的哈希参数或改用 Workers 付费档，属于独立改动。
