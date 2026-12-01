# guozhen-api · Cloudflare Worker

把「果真Server」的**只读公开接口**放到 Cloudflare 边缘，数据来自 Turso（libSQL）。
Worker 不依赖任何 npm 运行时包，只用 Workers 内置的 `fetch` 调 Turso
的 `/v2/pipeline` HTTP 接口。

## 已实现

| 路径 | 说明 |
| --- | --- |
| `GET /api/health` | 课程数、字幕数、来源状态 |
| `GET /api/search` | 课程搜索（`q` / `category` / `platform` / `limit`） |
| `GET /api/search_subtitles` | 字幕搜索（`q` / `limit`） |
| 其他路径 | 静态页面（`index.html`、`app.js`、`logos/` 等） |

未迁移：登录注册、API Key、站内评分、Agent、课程申请、MCP/A2A。
这些仍由 `scripts/server.py` 处理（见 `doc/turso.md` 的迁移边界）。

## 线上实例

```text
https://guozhen-api.pans0ul.workers.dev
```

`/api/health` 的 `capabilities` 只声明 `search` / `search_subtitles`；
账户、评分、MCP、A2A 仍由 `scripts/server.py` 提供。

## 本地开发

```bash
cd workers/guozhen-api
npm install                 # 只装 wrangler
npm run build:assets        # 复制站点静态文件到 public/

# .dev.vars 已在 .gitignore 里，不要把 token 提交
printf 'TURSO_URL=https://xxx.turso.io\nTURSO_TOKEN=xxx\n' > .dev.vars
chmod 600 .dev.vars
npx wrangler dev --port 8787
```

已用真实 Turso（新加坡 region）验证：`/api/health` 返回 217 门课 / 1,588,155 条字幕，
`/api/search?q=线性代数` 与 `/api/search_subtitles?q=特征值` 均正常返回中文结果。

`public/` 是生成物，已被 `.gitignore` 忽略；不要手工往里放文件，
需要新增公开静态资源时改 `scripts/build_worker_assets.py` 的白名单。

## 部署

```bash
cd workers/guozhen-api
npx wrangler login
npx wrangler secret put TURSO_URL
npx wrangler secret put TURSO_TOKEN
npm run deploy
```

首次部署后可在 Cloudflare 控制台绑定自定义域名，
并把 `workers.dev` 域名按需关闭。

## 行为说明

- 搜索按 `limit` 截断到 1–500，与 Python 端一致。
- 查询长度 ≥ 3 时走 FTS5 `MATCH`（trigram），更短的词退回 `LIKE` / `instr`，
  避免 trigram 对 1–2 字词无结果。
- 单次请求内多条 SQL 合并成一个 pipeline，减少 Turso 往返。
- 限流是**单实例内存**计数，只能挡住明显的刷接口；精确额度仍以源站账户体系为准。
- Turso 未配置或查询失败时返回 `503 {"error":"索引服务暂不可用"}`，不返回 HTML。

## 为什么不在 Worker 里做登录

密码哈希使用 PBKDF2-SHA256 310,000 次迭代，远超 Workers 免费档的 10ms CPU 限制。
迁移账户体系前需要先换更轻的哈希参数或改用 Workers 付费档，属于独立改动。
