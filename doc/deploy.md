# 部署上线（MVP）

目标：把服务稳定跑在公网 HTTPS 域名下，支持自动重启、数据库备份和健康检查。

## 1. 准备服务器

- Linux（示例以 Ubuntu 22.04 为准），安装 `python3`、`nginx`、`certbot`
- 把仓库放到 `/opt/openCoursesServer`，`data/courses_catalog.db` 一并上传
- 建议单独建 `www-data` 用户运行服务，`data/` 目录归它所有

```bash
sudo mkdir -p /opt/openCoursesServer
sudo chown -R www-data:www-data /opt/openCoursesServer
sudo -u www-data python3 -m venv /opt/openCoursesServer/.venv
```

> 项目运行时不依赖第三方 Python 包；`.venv` 只是为了固定解释器路径，测试也只用到标准库。

## 2. 配置 `.env`

最少需要：

```ini
BILIBILI_SESSDATA=...
YOUTUBE_API_KEY=...
OPENROUTER_API_KEY=sk-or-v1-...

# 域名与对外地址（A2A Card / MCP 配置里会用到）
SITE_PUBLIC_URL=https://openeduserver.kamaday.me
MCP_PUBLIC_URL=https://openeduserver.kamaday.me/ai-mcp/streamable/mcp

# 申请接入邮件（不配则申请只入库、不发信）
SMTP_HOST=smtp.qq.com
SMTP_PORT=465
SMTP_USER=you@example.com
SMTP_PASSWORD=授权码
SMTP_FROM=you@example.com
APPLY_NOTIFY_EMAIL=admin@example.com

# 管理员邮箱（逗号分隔），登录后账户页出现「申请审核」
ADMIN_EMAILS=admin@example.com

# 匿名接口限流（可选，默认值见 config.example.py）
RATE_LIMIT_AGENT_PER_HOUR=20
RATE_LIMIT_SEARCH_PER_MIN=120
```

## 3. systemd

```bash
sudo cp deploy/guozhen.service /etc/systemd/system/guozhen.service
# 按实际路径/用户修改 WorkingDirectory、User、ExecStart
sudo systemctl daemon-reload
sudo systemctl enable --now guozhen
sudo systemctl status guozhen
journalctl -u guozhen -f
```

服务只监听 `127.0.0.1:8000`，对外由 nginx 转发。

## 4. nginx + HTTPS

```bash
sudo cp deploy/nginx.conf.example /etc/nginx/sites-available/guozhen.conf
sudo ln -s /etc/nginx/sites-available/guozhen.conf /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d openeduserver.kamaday.me
```

**必须**转发 `X-Forwarded-Proto` 和 `X-Forwarded-Host`，否则 A2A Card / MCP 配置里的地址会退化成 `http://`。

### 4.1 接入 Cloudflare（可选，推荐海外访问）

1. DNS 添加 `A` 记录指向服务器 IP，**开启代理（橙色云）**。
2. SSL/TLS 模式设为 **Full (strict)**；回源证书用 Cloudflare 控制台生成的 **Origin Certificate**（15 年有效，不用续期），配置见 `deploy/nginx.conf.example`。
3. 建议加两条 Cache Rule：
   - **Bypass cache**：`/api/*`、`/ai-mcp/*`、`/a2a*`、`/account*`
   - 其余 HTML/JS/CSS 保持 `no-cache`，由源站协商缓存
4. 关闭 Rocket Loader、Email Obfuscation（会改写页面脚本）。
5. **限流依赖真实 IP**：Cloudflare 会带 `CF-Connecting-IP`，应用只在本机回环连接时信任该头（`TRUSTED_PROXY_IPS`，默认 `127.0.0.1,::1`）。如果前面还有一层代理，需把它的出口 IP 加进这个变量，否则所有请求会共用同一个限流桶。
6. Cloudflare 代理单请求上限约 **100 秒**，超时返回 524。Agent 调模型可能接近该上限，若经常 524，把 Agent 改成异步任务或给该路径单独放宽超时（企业版可调）。
7. 不想暴露源站端口时，可改用 **Cloudflare Tunnel**：服务器跑 `cloudflared`，nginx 只监听 `127.0.0.1`，无需公网 IP 和证书。

> 中国大陆访问不走 Cloudflare 境内节点，晚高峰可能抖动；面向境内用户建议源站放香港/新加坡，或改用备案服务器。

## 5. 验收

```bash
curl -fsS https://openeduserver.kamaday.me/api/health | python3 -m json.tool
```

期望看到：

```json
{
  "ok": true,
  "version": "1.7.0",
  "started_at": "...",
  "account_quota_monthly": 1000,
  "email_configured": true
}
```

再检查：

- `https://<域名>/`、`/about`、`/account` 正常
- 注册账号 → 创建 Key → 开通 MCP → 用客户端连接 `/ai-mcp/streamable/mcp`
- 提交一次「申请接入」，确认申请人邮箱和管理员邮箱都收到信

## 6. GitHub Actions 自动部署（Worker + Turso 结构）

`.github/workflows/deploy.yml` 在推送 `main` 后执行：

```text
跑完整测试
  → 检查 Turso 凭据（缺密钥直接失败，不会带旧结构上线）
  → 备份 Turso（schema + 小表，跳过字幕）→ 上传 artifact，保留 14 天
  → migrate_turso.py --status / --dry-run（事务内试跑后回滚）
  → migrate_turso.py --apply（记台账）
  → npm ci
  → npm run build:assets（复制根目录静态页到 workers/guozhen-api/public）
  → npx wrangler deploy
  → 可选公网 /api/health 检查
```

迁移放在部署之前：新代码如果依赖新列，结构必须先到位。迁移只做“加表 / 加列”，
旧 Worker 也能在新结构上运行，所以迁移成功但部署失败时线上不会坏。

源站 Python 服务和课程/字幕语料同步**仍为手工操作**，不在这个 workflow 中。

在仓库 **Settings → Secrets and variables → Actions** 配置（放在
`openCoursesServer` environment 下或仓库级都可以，deploy job 已声明该 environment）：

| 类型 | 名称 | 说明 |
|---|---|---|
| Secret | `CLOUDFLARE_API_TOKEN` | Cloudflare API Token，至少需要 Workers Scripts 编辑权限 |
| Secret | `TURSO_LIBSQL_URL` | Turso 数据库地址，如 `libsql://xxx.turso.io` |
| Secret | `TURSO_TOKEN` | Turso 访问令牌；缺这个 secret 时部署会中止 |
| Variable | `CLOUDFLARE_ACCOUNT_ID` | Cloudflare Account ID；deploy job 直接使用，未配置时部署会失败 |
| Variable | `SITE_HOST` | 公网域名，用于发布后健康检查；可留空 |

Worker 的运行时密钥（`TURSO_URL`、`TURSO_TOKEN`、`OPENROUTER_API_KEY`、OAuth、邮件等）继续用 `wrangler secret put` 或 Cloudflare 控制台维护，`wrangler deploy` 不会覆盖它们。

> ⚠️ 不要在同一 Worker 上同时启用 Cloudflare 的 Git 自动部署（Workers Builds）。
> 它会在 push 后额外部署一次，可能只上传 `public/` 静态资源（assets-only），
> 导致 Worker 没有 `fetch` handler 并清空 secrets，与 GitHub Actions 冲突。
> 使用本 workflow 时，请在 Dashboard → Workers & Pages → `guozhen-api`
> → Settings → Builds 断开 Git 仓库。

手工发布仍可执行：

```bash
cd workers/guozhen-api
npm ci
npm run build:assets
npx wrangler deploy
```

### 6.1 源站 Python 与语料仍手工同步

源站代码没有接入自动部署。更新时手工同步并重启：

```bash
rsync -az --delete \
  --exclude '.git/' --exclude '.venv/' --exclude 'data/' \
  --exclude '.env' --exclude 'config.py' \
  --exclude '__pycache__/' --exclude '*.pyc' \
  ./ deploy@<host>:/opt/openCoursesServer/

ssh deploy@<host> 'sudo systemctl restart guozhen'
```

语料库约 400MB+，**不进 git、不走 CI**，在本地生成后手工同步：

```bash
# 停服务 → 同步 → 启动，避免写入过程中替换文件
ssh deploy@<host> 'sudo systemctl stop guozhen'
rsync -avz --progress data/courses_catalog.db deploy@<host>:/opt/openCoursesServer/data/
ssh deploy@<host> 'rm -f /opt/openCoursesServer/data/courses_catalog.db-wal /opt/openCoursesServer/data/courses_catalog.db-shm && sudo systemctl start guozhen'
```

同步后确认 `/api/health` 里的 `subtitle_segments` 已更新。

## 7. 备份

在线备份（不锁库，使用 SQLite backup API）：

```bash
python3 scripts/backup_db.py --keep 14
```

建议 crontab：

```cron
17 3 * * * cd /opt/openCoursesServer && python3 scripts/backup_db.py --keep 14 >> /var/log/guozhen-backup.log 2>&1
```

恢复：停服务 → 用备份文件覆盖 `data/courses_catalog.db` → 删除同名的 `-wal`/`-shm` 文件 → 启动。

## 8. 常见问题

| 现象 | 原因 / 处理 |
|---|---|
| `database is locked` | 已开启 WAL + `busy_timeout=15000`；仍有问题检查是否有两个服务进程同时写同一个库 |
| 页面图标/样式不更新 | 静态资源已设 `no-cache`，浏览器会协商缓存；HTML 里的图标带 `?v=` 版本号 |
| `email_configured: false` | `.env` 里 SMTP 没配或没重启服务 |
| A2A Card 地址是 http | nginx 没转发 `X-Forwarded-Proto`，或 `SITE_PUBLIC_URL` 没配 |
| 429 | 匿名接口按 IP 限流（Agent 20/小时、搜索 120/分钟、登录 30/10 分钟、申请 5/小时）；API Key 另有 QPS 与月额度 |
| 上线后全站共用一份限流额度 | 反向代理没传真实 IP。应用只信任本机回环来的 `CF-Connecting-IP` / `X-Real-IP`；多级代理时把上游出口 IP 加进 `TRUSTED_PROXY_IPS` |
| Cloudflare 524 | 源站处理超过约 100 秒。检查 Agent 模型调用耗时，或改用异步任务 |
| Cloudflare 下 A2A/MCP 地址是 http | SSL 模式不是 Full(strict)，或 nginx 没转发 `X-Forwarded-Proto` |
| CI 备份报 `Invalid header value b'***'` | `TURSO_TOKEN` secret 里混入了换行、空格或控制字符；相关脚本会自动清洗，仍失败时重新写入 secret |
| push 后 `/api/*` 全 404 或 503 | 检查 Cloudflare Workers Builds 是否仍连着 Git 仓库；assets-only 自动部署会覆盖 Worker 并清空 secrets |

## 9. 边缘化（Cloudflare Workers + Turso）

如果 D1 的 500MB 单库上限不够用，可以保持源站不动，先把只读搜索切到
Workers + Turso，页面和其他接口仍走本机：

- Worker 代码：`workers/guozhen-api/`
- 建库、导出、导入、上线步骤：`doc/turso.md`

建议先按 `doc/turso.md` 第 6 节的路线 B，只把 `/api/search`、`/api/search_subtitles`、
`/api/health` 反代到 Worker，确认中文检索和额度消耗正常后再考虑迁页面。

源站静态服务已启用白名单（只允许站点页面与 `logos/`），
`/.env`、`/config.py`、`data/`、`scripts/` 等不会再被下载；nginx 配置里也有对应的兜底 deny。
