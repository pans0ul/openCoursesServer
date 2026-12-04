# 发布与运维清单

适用于边缘版（Cloudflare Workers + Turso）和源站（Python + systemd）。
原则：**先备份、再迁移、后发代码；每一步都能验证和回退。**

## 一、发布前

```bash
# 1. 工作区干净，改动已提交
git status --short

# 2. 全量测试
python3 -m unittest discover -s tests -p "test_*.py" -v
node --check app.js && node --check account.js
node --test workers/guozhen-api/test/worker.test.mjs
python3 tests/e2e_smoke.py

# 3. 版本号同步
grep SERVER_VERSION workers/guozhen-api/src/version.js
grep '"version"' workers/guozhen-api/package.json
```

版本号需同时修改 `workers/guozhen-api/src/version.js` 与
`workers/guozhen-api/package.json`，并更新 `doc/dev_log.md`。

## 二、数据库迁移（按需）

### 1. 备份 Turso

```bash
# 默认备份 schema + 账户/课程/申请等小表，跳过 160 万+ 行字幕
python3 scripts/backup_turso.py

# 完整备份（较慢，字幕也会导出）
python3 scripts/backup_turso.py --include-subtitles
```

备份输出在 `data/backups/turso-<时间>/`，已在 `.gitignore` 中，不要提交。
安装了 Turso CLI 时也可以：`turso db shell <database-name> .dump > backup.sql`。

### 2. 结构迁移

迁移文件在 `migrations/turso/`，按 4 位版本号顺序执行，执行记录写入
`schema_migrations` 台账表：

```bash
python3 scripts/migrate_turso.py --status    # 看已应用版本与待执行版本
python3 scripts/migrate_turso.py --dry-run   # 在事务里试跑后回滚，不改线上库
python3 scripts/migrate_turso.py --apply     # 执行并记台账
```

每个版本在**一个事务**里执行，任意一条语句失败就整体回滚，不会留下半成品。
已存在的 `ADD COLUMN` 会自动跳过（SQLite 不支持 `ADD COLUMN IF NOT EXISTS`），
所以旧库、新库都能用同一份迁移文件。

> `--dry-run` 是真的执行后回滚，所以语句本身的耗时与正式执行相同：
> 加列是元数据操作，很快；删列或重建表会整表重写，试运行同样会占用写锁。

现有版本：

| 版本 | 内容 |
|---|---|
| `0001_plans.sql` | `users.account_type` / `users.plan` / `access_applications.user_id` |
| `0002_oauth.sql` | `oauth_identities` 表 |
| `0003_email_login.sql` | `login_codes` 表 |
| `0004_video_parts.sql` | `course_videos` 表 + `courses.availability*` |

规则：

- 只新增迁移文件，不修改已应用的迁移。迁移器会用 checksum 校验并拒绝执行被改过的历史版本。
- 新增列/表直接写进新版本；删除列或改名拆成多个版本（先加新列、代码双写、再删旧列）。
- 迁移器读 `TURSO_LIBSQL_URL` / `TURSO_URL` 与 `TURSO_TOKEN` 环境变量，没有时回退到 `.env`。

历史脚本 `migrate_plans_turso.py` / `migrate_oauth_turso.py` /
`migrate_email_login_turso.py` 已被 `0001`~`0003` 取代，保留仅为兼容旧文档。

新增 `course_videos`（B站分P映射）时：

```bash
python3 scripts/backfill_bilibili_parts.py        # 先补本地映射
python3 scripts/sync_video_parts_turso.py         # 再同步到 Turso（upsert 数据）
```

B站课程可用性检测（schema v4，`courses.availability` 与 `course_videos.available`）：

```bash
python3 scripts/check_bilibili_availability.py --dry-run   # 只检测不写库
python3 scripts/check_bilibili_availability.py             # 本地落库
python3 scripts/sync_video_parts_turso.py                  # 同步可用性和分P
```

必须先同步 Turso 再发布 Worker：Worker 的检索会过滤 `missing` / `private`
课程和 `available=0` 的分P，缺列时查询会直接报错。

### 3. 验证结构

```bash
python3 scripts/migrate_turso.py --dry-run      # 应输出“没有待执行的迁移”
python3 scripts/sync_video_parts_turso.py --dry-run
```

迁移只加表 / 加列，不删除数据；执行前仍要确认备份可用。

## 三、部署 Worker

推送 `main` 后，`.github/workflows/deploy.yml` 会在测试通过后依次执行：
检查 Turso 凭据 → 备份 Turso → `migrate_turso.py --dry-run` → `--apply`
→ `npm run build:assets` → `npx wrangler deploy` → 公网健康检查。

需要在仓库配置 `CLOUDFLARE_API_TOKEN`、`TURSO_LIBSQL_URL`、`TURSO_TOKEN`
和 `CLOUDFLARE_ACCOUNT_ID`；缺 Turso 凭据时部署会中止，避免新代码跑在旧结构上。

> ⚠️ 不要在同一 Worker 上连接 Cloudflare 的 Git 自动部署（Workers Builds）。
> 它会在 push 后额外部署一次 assets-only 版本，可能清空 Worker secrets，
> 与 GitHub Actions 冲突。使用自动部署前先到
> Dashboard → Workers & Pages → `guozhen-api` → Settings → Builds 断开 Git 仓库。

`TURSO_TOKEN` 偶尔会带换行、空格或包裹引号；CI 脚本会先清洗再放进请求头。
如果备份步骤仍报 `Invalid header value`，重新写入一次 secret 即可。

手工发布仍可执行：

```bash
python3 scripts/migrate_turso.py --dry-run
python3 scripts/migrate_turso.py --apply

cd workers/guozhen-api
npm run build:assets        # 复制静态页到 public/，禁止手工放文件
npx wrangler deploy
```

> 本机直连 Cloudflare 超时时，可临时切换代理；发布后恢复。

## 四、上线验收

```bash
# 健康检查（脚本会校验 ok / 课程数 / 字幕数 / capabilities）
python3 scripts/check_health.py --url https://openeduserver.kamaday.me

# 核心接口
curl -fsS "https://openeduserver.kamaday.me/api/search?q=线性代数"
curl -fsS "https://openeduserver.kamaday.me/api/search_subtitles?q=特征值"

# MCP 未带 Key 应为 401
curl -s -o /dev/null -w '%{http_code}\n' -X POST \
  https://openeduserver.kamaday.me/ai-mcp/streamable/mcp \
  -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}'

# 页面与法务文件
for path in / /about /account /terms /privacy /robots.txt /sitemap.xml; do
  curl -s -o /dev/null -w "$path %{http_code}\n" "https://openeduserver.kamaday.me$path"
done
```

手工检查：

- 时间戳跳转：选 1 门 B站多分P课程，确认落到正确分P和时间点；
- 可用性：`check_bilibili_availability.py --dry-run` 无异常，失效课程不再出现在搜索结果；
- 申请接入：提交后成功页显示申请编号，不是 `#undefined`；申请人收到回执，
  `APPLY_NOTIFY_EMAIL`（或 `ADMIN_EMAILS`）收到新申请通知；
- 账户：登录、创建 Key、额度与套餐显示正确；
- 法务页 / sitemap / robots 使用正式域名。

## 五、回滚

| 场景 | 操作 |
|------|------|
| Worker 代码问题 | Cloudflare 控制台回滚到上一版本，或 `npx wrangler rollback` |
| 只读数据错误 | 修复本地库后重新导出 / 同步，不改 Worker |
| 结构迁移失败 | 用备份恢复 Turso；先停止写入（暂停 Worker）再恢复 |
| 源站发布失败 | `sudo systemctl restart guozhen` 回到上一提交，检查 `journalctl -u guozhen -f` |

回滚后重新执行「上线验收」，不要只看 200 状态码。

## 六、日常监控

- **可用性**：每 5 分钟检查 `https://openeduserver.kamaday.me/api/health`，
  可用 UptimeRobot 等外部监控，或 cron + 脚本：

  ```cron
  */5 * * * * cd /opt/openCoursesServer && python3 scripts/check_health.py >> /var/log/guozhen-health.log 2>&1 || \
    curl -fsS https://hooks.example.com/alert -d 'guozhen health check failed'
  ```

- **关键指标**：`courses`、`subtitle_segments`、`capabilities`、响应时间；
- **数据库**：每周导出一份 Turso dump，至少保留 4 份：

  ```cron
  0 4 * * 0 turso db shell <database-name> .dump > /backups/turso-$(date +\%F).sql
  ```

  导出后检查文件非空，并定期做一次恢复演练；
- **调用量**：账户页 `/api/account/usage` 与管理员申请列表；
- **证书 / 域名**：Cloudflare 托管证书到期前 30 天确认。

## 七、发布后记录

在 `doc/dev_log.md` 追加：

- 版本号与日期；
- 新增 / 修改的接口、数据表、字段；
- 迁移脚本与执行结果；
- 测试数量（Python / Worker / E2E）；
- 已知问题与回滚点。
