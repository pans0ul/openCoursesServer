# 迁移到 Cloudflare Workers + Turso

目标：页面和只读 API 跑在 Cloudflare 边缘，课程与字幕数据放 Turso（libSQL），
绕开 D1 免费档「单库 500MB」的限制（当前库 514MB）。

## 1. 为什么不是 D1

| | D1 免费档 | Turso 免费档 |
| --- | --- | --- |
| 单库容量 | 500MB | 5GB |
| 行读 | 500 万/天 | 5 亿/月 |
| 行写 | 10 万/天 | 1000 万/月 |
| FTS5 | 支持 | 支持，trigram 已实测可用 |

当前 `subtitles` 有 1,627,148 行。一次全表 `LIKE`/`instr` 查询就会消耗 162 万行读，
按 D1 的 500 万行/天只够查 3 次；按 Turso 的 5 亿行/月也只够查 300 次。
所以边缘版**必须避免扫描字幕表**，只用 FTS5 索引检索（见第 7 节）。

## 2. 建库

```bash
# 安装 CLI（macOS/Linux）
curl -sSfL https://get.tur.so/install.sh | bash

turso auth login

# 选离主要用户最近的 region；具体可选值以 `turso db create --help` 为准
turso db create guozhen --location aws-us-east-1

turso db show guozhen --url          # 得到 libsql://... 或 https://...
turso db tokens create guozhen       # 得到 token，只显示一次（过期参数以 --help 为准）
```

2026-12-01 实测：`aws-ap-southeast-1`（新加坡），SQLite 3.47.0，`tokenize='trigram'` 正常。

工作目录记下两个值：

```bash
export TURSO_URL="https://guozhen-<org>.turso.io"
export TURSO_TOKEN="eyJ..."
```

如果 `turso db show` 给的是 `libsql://guozhen-<org>.turso.io`，
把协议换成 `https://` 即可。

> Worker 里请使用 `https://` 地址（`libsql://` 是给客户端 SDK 用的，
> 直接拼 `/v2/pipeline` 需要 HTTP 端点）。

## 3. 导出

```bash
python3 scripts/export_for_turso.py --out data/turso
```

2026-12-01 实测产物：3,359 个文件 / 193.2 MB（字幕 3,177 片 + FTS 重建 176 片），耗时约 10 秒。

产物：

- `00-schema.sql`：从本地 `sqlite_master` 读出的表 / 索引 / FTS5 定义
- `10-users.sql` … `80-access_applications.sql`：按表分片，每条 INSERT 500 行
- `90-fts-*.sql`：按 rowid 区间重建 `subtitle_search`

不导出的内容：

- `user_sessions`：迁移后重新登录，避免把线上会话带到新库
- FTS5 影子表（`subtitle_search_data/_idx/_content/_docsize/_config`）：
  由 `90-fts-*.sql` 从 `subtitles` 重建

先本地验证（不连网）：

```bash
python3 scripts/turso_import.py --dir data/turso --dry-run
```

## 4. 导入

```bash
export TURSO_URL="https://guozhen-<org>.turso.io"
export TURSO_TOKEN="eyJ..."

python3 scripts/turso_import.py --dir data/turso --batch 10
```

`TURSO_URL` 不设时会自动读取 `TURSO_LIBSQL_URL` 并把 `libsql://` 换成 `https://`。

跨境单条往返约 1 秒，`--batch 10` 把 10 条语句合并到一个 `/v2/pipeline` 请求，
首次导入时 1,588,155 行 + FTS 重建实际耗时约 25 分钟。`--batch` 默认 20，
请求体过大被拒时降到 10 或 5。

特性：

- 只走 Turso HTTP `/v2/pipeline`，不需要 CLI 或 SDK
- 进度写入 `data/turso/.progress.json`，中断后重跑会续传
- 429/5xx 指数退避重试；`UNIQUE constraint failed` 视为已写入
- 想从头重来：`--no-resume`

写入量估算：字幕 1,627,148 行 + FTS 重建 1,627,148 行 ≈ 326 万行，
占免费额度 1000 万行/月的一部分。重复迁移同一个库会重复计费，
建议每次新建空库再导入。

导入完成后抽查：

```bash
turso db shell guozhen "SELECT count(*) FROM courses;"
turso db shell guozhen "SELECT count(*) FROM subtitles;"
turso db shell guozhen "SELECT count(*) FROM subtitle_search;"
turso db shell guozhen \
  "SELECT count(*) FROM subtitle_search WHERE subtitle_search MATCH '\"线性代数\"';"
```

## 5. 部署 Worker

```bash
cd workers/guozhen-api
npm install                     # 只装 wrangler
npx wrangler login              # 或在 CI 里用 CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID

npx wrangler secret put TURSO_URL
npx wrangler secret put TURSO_TOKEN
npx wrangler secret put OPENROUTER_API_KEY

npm run deploy                  # 会先把静态文件复制到 public/
```

验收：

```bash
curl -s https://guozhen-api.<subdomain>.workers.dev/api/health | jq
curl -s 'https://guozhen-api.<subdomain>.workers.dev/api/search?q=线性代数&limit=3' | jq '.count'
curl -s 'https://guozhen-api.<subdomain>.workers.dev/api/search_subtitles?q=特征值&limit=3' | jq
```

`/api/health` 返回 `runtime: "cloudflare-workers"` 才说明命中的是新 Worker。

### 已部署实例（2026-12-01）

```text
https://guozhen-api.pans0ul.workers.dev
```

线上验收结果：

| 接口 | 结果 |
| --- | --- |
| `/api/health` | 217 门课 / 1,627,148 条字幕 / 5 个来源 |
| `/api/search?q=线性代数` | 命中课程正常，带字幕片段数与引用 |
| `/api/search_subtitles?q=特征值` | 0.6s，返回时间戳和课程名 |
| `POST /api/agent`（`国学入门课程`） | 约 3–4s，按检索结果回答，无结果时明确说暂未收录 |
| `/`、`/about`、`/account`、`/logos/*` | 200 |
| `/.env`、`/config.py`、`/api/account` | 404 |

Worker 的 `/api/health` 不再返回 `mcp_endpoint` / `a2a_endpoint`，
改为 `capabilities: ["search", "search_subtitles", "agent"]`，避免客户端误连未迁移接口。

Agent 的模型在 `wrangler.jsonc` 的 `vars` 里配置，当前用
`nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free`（OpenRouter 免费模型），
备用 `particle-ai/particle-1:free` 与 `nvidia/nemotron-3-ultra-550b-a55b:free`。
Baidu 的免费模型 `baidu/ernie-5.5-flash-preview:free` 上游 TPM 限流严重，不作为默认。

> 国内网络直连 `api.cloudflare.com` 会超时，部署时需让 wrangler 走代理；
> 也可以改用 `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID`，避免浏览器授权。

## 6. 域名与回源

两条路线，按迁移进度选：

**A. 全量切边缘（搜索 + Agent）**

- Cloudflare 控制台 → Workers → 绑定域名
- 静态页面、`/api/search*`、`/api/health`、`/api/agent` 由 Worker 提供
- 账户、评分、申请等写接口暂不可用

**B. 逐步切换（推荐先跑这段）**

- 主域名仍指向源站 nginx
- 在 nginx 里只把只读接口反代到 Worker：

```nginx
location ~ ^/api/(search|search_subtitles|health)$ {
    proxy_pass https://guozhen-api.<subdomain>.workers.dev;
    proxy_set_header Host guozhen-api.<subdomain>.workers.dev;
    proxy_set_header CF-Connecting-IP $remote_addr;
}
```

确认搜索正常后再迁页面，出问题直接删掉这段 location 即可回退。

## 7. 中文检索与额度

`subtitle_search` 使用 `tokenize='trigram'`，所以：

- **3 个字符以上**才能走 `MATCH`；Worker 对 1–2 字查询直接返回
  `{"results":[],"hint":"字幕检索至少需要 3 个字符"}`
- 课程搜索不再 `LEFT JOIN subtitles`，改为「课程字段 LIKE + FTS 命中的课程 id」，
  避免每次搜索扫 162 万行
- 本地 `scripts/server.py` 仍保留 `instr` 短词查询，两者行为不完全一致

trigram 已实测可用：

| 查询 | 结果 |
| --- | --- |
| `count(*) FROM courses` | 217 |
| `count(*) FROM subtitles` | 1,627,148 |
| `count(*) FROM subtitle_search` | 1,627,148 |
| `MATCH '"线性代数"'` | 173 |
| `MATCH '"特征值"'` | 1,763 |

本地 `wrangler dev` 连真实 Turso 验证过 `/api/health`、`/api/search`、
`/api/search_subtitles`、`/api/agent`、`/api/account`、评分、申请和静态页。若换 region 或换服务商后出现
`no such tokenizer: trigram`，边缘化方案需要退回源站，或把 FTS 换成外部搜索引擎。

## 8. 已迁移 / 未迁移

已在 Worker 实现：`/api/health`、`/api/search`、`/api/search_subtitles`、
`/api/agent`、OAuth 登录（GitHub / Google）、邮箱验证码、`/api/account`、
API Key 创建 / 撤销 / MCP 能力开通、使用统计 `/api/account/usage`、站内评分、
`/api/apply`、申请审核 `/api/admin/applications`、MCP `/ai-mcp/streamable/mcp`、
A2A `/a2a` 与 Agent 名片。前端使用的接口已全部在边缘。

源站仍保留、但前端未调用的接口：`/api/taxonomy`、`/api/coverage`、
`/api/plans`、`/api/admin/summary`，以及密码注册/登录（边缘版用 OAuth +
邮箱验证码替代）。

申请审核的邮件通知复用 Resend/Brevo 的 HTTP API（Workers 不能 SMTP），
未配置 `EMAIL_API_KEY` / `EMAIL_FROM` 时只更新状态、不发信。

套餐（个人/企业）由 `users.plan` 决定，边缘版按 `src/plans.js` 执行额度、QPS
与 Key 上限；审批通过时写回账号和现有 Key。源站仍沿用个人免费额度，
套餐限制目前只在 Worker 生效。
MCP 采用无状态 Streamable HTTP（不签发 session），每个请求独立用 `x-api-key`
鉴权，因此不再需要长连接状态存储；A2A 同样只支持非流式任务。

字幕检索在边缘版要求 ≥3 个字符：只有 trigram 索引，1–2 字会退化为 162 万行扫描，
直接返回工具错误，避免打光 Turso 免费额度（源站走 `instr` 全表匹配）。

账户为什么能迁移：密码哈希是 PBKDF2-SHA256 310,000 次迭代（本机实测约 174ms），
远超 Workers 免费档 10ms CPU；改用 OAuth 后服务端只做一次 SHA-256 会话校验，
CPU 开销可以忽略，也不需要改动老用户的密码哈希。

Turso 结构统一由 `migrations/turso/` + `python3 scripts/migrate_turso.py` 管理：
`0001` 套餐字段（`users.account_type` / `users.plan` / `access_applications.user_id`）、
`0002` OAuth 身份表、`0003` 邮箱验证码表、`0004` 分P映射与可用性字段。
每个版本在一个事务里执行，已应用版本记录在 `schema_migrations` 台账表，
重复运行会自动跳过。日常用 `--dry-run` 验证、`--apply` 执行。

旧的 `migrate_plans_turso.py` / `migrate_oauth_turso.py` /
`migrate_email_login_turso.py` 已被上述版本取代，保留仅为兼容旧文档。

B站分P映射表 `course_videos(course_id,video_id,page_index,part_title)`：
旧库先跑 `python3 scripts/backfill_bilibili_parts.py` 补本地映射，
再跑 `python3 scripts/sync_video_parts_turso.py` 建表并同步到 Turso（幂等）。
新抓取 B站字幕时 `ingest_bilibili.py` 会自动写入。搜索返回的 `video_url`
会带 `?p=分P序号`，避免多分P课程跳到第 1 P。

B站可用性字段（schema v4）：`courses.availability` 取 `unknown` / `ok` /
`missing` / `private`，`courses.availability_checked_at` 与 `availability_detail`
记录检查时间与原因；`course_videos.available=0` 表示该分P已从 B站消失。
`python3 scripts/check_bilibili_availability.py` 只写本地库，
`python3 scripts/sync_video_parts_turso.py` 会给 Turso 补列并同步课程状态与分P映射。
`missing` / `private` 课程和 `available=0` 的分P不会进入 Worker 搜索结果，
但字幕与分P记录都保留，课程恢复后重新检测即可恢复检索。

YouTube 字幕回填：`python3 scripts/backfill_youtube_subtitles.py` 用 `yt-dlp`
拉取缺失课程的 `en-orig` / `zh-Hans` 字幕（只处理没有字幕的课程，可重复执行）；
再跑 `python3 scripts/sync_youtube_subtitles_turso.py`，按课程幂等替换 Turso
里的字幕行，只同步本地与线上条数不一致的课程，不重导整库。

## 9. 数据更新

改完源站数据库后的同步顺序：

1. `python3 scripts/backup_db.py` 备份
2. 重新导出：`python3 scripts/export_for_turso.py --out data/turso`
3. 新建一个 Turso 库（避免 UNIQUE 冲突与重复计费）
4. 导入 → 更新 Worker 的 `TURSO_URL` 与 `TURSO_TOKEN`
5. `/api/health` 核对课程数与字幕数

## 10. 安全说明

- Worker 只读取数据库，token 用 `wrangler secret` 保存，不进仓库
- 导出文件含 `users` / `user_api_keys`（密码与 key 均为哈希），
  `data/turso/` 已被 `.gitignore` 覆盖，不要提交
- 源站静态服务已改为白名单，`/.env`、`/config.py`、数据库、源码不再可下载
