# 果真Server · 真实公开课数据开放平台

**中文** | [English](README.en.md)

聚合 B站、YouTube、网易等国内外公开课平台的真实教育数据开放平台，支持按关键词检索字幕内容，命中后直接跳转到视频对应播放进度。

- **站内评分**：登录用户可给课程打 1-5 星，按“站内用户评分”来源展示
- **搜索结果跳到原平台学习**，本项目只做索引
- **字幕与视频进度一一对应**，点击时间戳直接定位
- **支持API,MCP,A2A接口**


## 项目背景

AI 能快速生成流畅、看似可信的答案，但流畅不等于真实。教育需要的不只是信息，更需要能够查证来源、回到真实材料并形成独立判断的过程。果真Server希望用技术帮助学习者接近真实课程内容，而不是用生成内容取代学习和验证。

因此，平台聚合公开课索引与字幕检索，展示课程来源，并尽可能将字幕命中定位到原视频的播放进度，方便学习者回到原课程核对上下文。Agent 问答也以站内课程和字幕检索结果作为参考并提供引用；

项目理念详见[《教育应是通往真实的桥，而非幻觉的笼》](doc/about.md)。

---

## 快速复现（本地运行）

```bash
git clone https://github.com/pans0ul/openCoursesServer.git
cd openCoursesServer

# 配置登录凭据（见下方说明）
cp .env.example .env

# 一键构建索引 + 启动
bash scripts/bootstrap.sh
python3 scripts/server.py
# 访问 http://127.0.0.1:8000
```

---

## 配置说明

复制 `.env.example` 为 `.env`，填入以下值：

| 变量 | 用途 | 获取方式 |
|------|------|---------|
| `BILIBILI_SESSDATA` | B站登录态，用于获取字幕 | 浏览器登录 bilibili.com → F12 → Application → Cookies → 复制 `SESSDATA` 的值 |
| `YOUTUBE_API_KEY` | YouTube 搜索和播放列表 | [console.cloud.google.com](https://console.cloud.google.com) → 启用 YouTube Data API v3 → 创建 API 密钥 |
| `OPENROUTER_API_KEY` | Agent 问答（可选） | [openrouter.ai](https://openrouter.ai) → 创建 API Key；未配置时 Agent 只返回提示 |
| `OPENROUTER_FALLBACK_MODELS` | 主模型 429/5xx 时依次重试的备用模型 | 逗号分隔的模型 ID |
| `SITE_PUBLIC_URL` | A2A Card 使用的站点根地址 | 如 `https://openeduserver.kamaday.me`；留空按请求 Host 推断 |
| `MCP_PUBLIC_URL` | MCP 客户端看到的服务地址 | 如 `https://openeduserver.kamaday.me/ai-mcp/streamable/mcp` |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_FROM` | 申请接入通知邮件 | 邮箱服务商的 SMTP 信息（QQ/163 需授权码） |
| `APPLY_NOTIFY_EMAIL` | 新申请通知的管理员邮箱 | 你的邮箱 |
| `ADMIN_EMAILS` | 管理员邮箱（逗号分隔） | 登录后账户页出现「申请审核」栏目 |
| `RATE_LIMIT_AGENT_PER_HOUR` 等 | 匿名接口按 IP 限流 | 默认：Agent 20/小时、搜索 120/分钟、登录 30/10 分钟、申请 5/小时 |

> `.env` 已在 `.gitignore` 中，不会被提交。完整部署步骤见 [doc/deploy.md](doc/deploy.md)。

---

## 日常同步

```bash
# 同步网易公开课 / 云课堂目录元数据
python3 scripts/ingest.py

# 从 courses_list.txt 批量抓 B站字幕
python3 scripts/ingest_bilibili.py --bvids $(grep -v '^\s*#' courses_list.txt | awk '{print $1}' | tr '\n' ' ')

# 搜索关键词抓取
python3 scripts/ingest_bilibili.py --search "机器学习 公开课" --max 20
python3 scripts/ingest_bilibili.py --bvids BV1xxxx BV1yyyy   # 指定 BV 号

# 刷新已收录视频的播放、点赞、评论数据
python3 scripts/ingest_youtube.py --refresh-stats
python3 scripts/ingest_bilibili.py --refresh-stats

# 旧库补齐 B站分P映射（新抓取会自动写入）
python3 scripts/backfill_bilibili_parts.py

# 检测 B站课程是否下架 / 分P是否变化，并更新可用性标记
python3 scripts/check_bilibili_availability.py --dry-run
python3 scripts/check_bilibili_availability.py
python3 scripts/sync_video_parts_turso.py        # 同步可用性与分P到 Turso

# 回填 YouTube 缺失字幕（yt-dlp，可重复执行；只处理没有字幕的课程）
python3 scripts/backfill_youtube_subtitles.py --dry-run
python3 scripts/backfill_youtube_subtitles.py

# 把新字幕增量同步到 Turso（只同步条数不一致的课程，不重导整库）
python3 scripts/sync_youtube_subtitles_turso.py --dry-run
python3 scripts/sync_youtube_subtitles_turso.py
```

搜索命中会返回 `video_url`：B站多分P课程自动带上 `?p=分P序号`，
点击时间戳可落到正确分P；没有映射时回退到课程根链接。

`check_bilibili_availability.py` 会把已下架（`missing`）和受限（`private`）的课程、
以及已消失的分P标记出来；课程与字幕搜索会自动跳过这些结果，但不会删除字幕。

YouTube 公开统计数据需要至少每 30 天刷新一次；这些数据按单个视频展示，不跨视频汇总。课程星级只展示平台真实评分及其来源，不从播放量或点赞数推算。

### 获准音频的 AI 字幕

平台没有可用字幕时，可以对已获授权的本地音频文件进行 Whisper 转写。此流程不会下载视频或音频；生成的字幕会标记为 AI 转写并保留时间戳。YouTube 音视频不得未经 YouTube 书面批准下载或缓存，须使用创作者提供、明确授权或其他平台允许处理的音频。

安装本地转写依赖并准备 `ffmpeg` 后，先从课程 API 获取课程 ID，再运行：

```bash
pip install openai-whisper
python3 scripts/transcribe_audio.py \
    --audio authorized_lecture.mp3 \
    --course-id <课程ID> \
    --video-id <原平台视频ID> \
    --language zh \
    --model small
```

只允许给已确认免费的课程导入转写字幕；收费或收费状态未知的课程会被拒绝。

---

## 如何贡献

完整的数据标准、JSONL 字段、检查命令和 PR 约定见
[贡献指南（中文）](CONTRIBUTING.md) 或 [Contributing Guide（English）](CONTRIBUTING.en.md)。

### 方式一：推荐课程（零门槛）

[提交一个 Issue](../../issues/new?template=recommend_course.md)，填写课程名和 BV 号，维护者会定期录入。

### 方式二：提交 PR 添加 BV 号（推荐）

1. Fork 本仓库
2. 编辑 `courses_list.txt`，添加 BV 号和课程名：
   ```
   BV1xxxxxxxxxxxx  # 课程名（学科）
   ```
3. 提交 Pull Request

### 方式三：贡献字幕 JSONL（支持任意平台）

适合有字幕文件（`.vtt` / `.srt`）或想贡献 YouTube 字幕的情况。

**B站导出 JSONL（不直接写数据库）：**
```bash
python3 scripts/ingest_bilibili.py --bvids BV1xxxx --export my_subtitles.jsonl
```

**VTT 文件转换：**
```bash
python3 scripts/converters/vtt_to_jsonl.py \
    --file lecture1.vtt lecture2.vtt \
    --platform "Coursera" \
    --title "机器学习" \
    --url "https://www.coursera.org/learn/machine-learning" \
    --output my_subtitles.jsonl
```

**SRT 文件转换：**
```bash
python3 scripts/converters/srt_to_jsonl.py \
    --file lecture1.srt \
    --platform "学堂在线" \
    --title "概率论与数理统计" \
    --url "https://www.xuetangx.com/course/..." \
    --output my_subtitles.jsonl
```

**YouTube 字幕导出（需安装依赖）：**
```bash
pip install youtube-transcript-api

# 单个视频
python3 scripts/converters/youtube_to_jsonl.py --video-id J7DzL2_Na80 --output my_subtitles.jsonl

# 播放列表（需要 YOUTUBE_API_KEY）
python3 scripts/converters/youtube_to_jsonl.py --playlist PLxxxxxx --output my_subtitles.jsonl

# 关键词搜索
python3 scripts/converters/youtube_to_jsonl.py --search "MIT linear algebra" --max 10 --output my_subtitles.jsonl
```

生成的 `.jsonl` 文件可以直接提交到 PR，或本地导入：
```bash
python3 scripts/ingest.py --captions my_subtitles.jsonl
```

只有课程元数据（例如平台提供的评分汇总）时，也可以用每行一条课程记录的 JSONL 导入：
```json
{"course":{"platform":"平台名","title":"课程标题","url":"https://...","access_type":"free","rating":{"value":4.8,"scale":5,"count":126,"source":"课程页","checked_at":"2026-11-24"}}}
```
```bash
python3 scripts/ingest.py --courses course_metadata.jsonl
```

---

## JSONL 格式说明

课程分类、类型、收费状态和平台评分是可选元数据：

```json
{"course":{"platform":"平台名","title":"课程标题","url":"https://...","category":"数学与统计","subcategory":"线性代数","tags":["矩阵","特征值"],"course_type":"课程","access_type":"free","rating":{"value":4.8,"scale":5,"count":126,"source":"课程平台","checked_at":"2026-11-24"}},"video_id":"唯一ID","start_ms":18780,"end_ms":24270,"text":"字幕文字","source_url":""}
```

导入时将 `course.access_type` 设为 `paid` 会拒绝该行；不确定时使用 `unknown`，确认免费时使用 `free`。VTT/SRT 转换器默认写入 `unknown`；确认免费后使用 `--access-type free`。`unknown` 课程会暂存，但不会出现在课程或字幕搜索及覆盖统计中。`course.rating` 可省略；如填写，`value` 与 `scale` 必须同时提供，且满足 `0 <= value <= scale`。只记录平台评分汇总，不导入用户评论原文。课程目录和收录标准草案见 [doc/mvp_course_taxonomy_draft.md](doc/mvp_course_taxonomy_draft.md)。

| 字段 | 类型 | 说明 |
|------|------|------|
| `course.platform` | 字符串 | 平台名，如 `B站公开课`、`YouTube`、`Coursera` |
| `course.title` | 字符串 | 课程标题 |
| `course.url` | 字符串 | 课程页面链接（用于跳转） |
| `course.category` / `course.subcategory` | 字符串 | 一级学科和二级学科；省略时按标题尝试分类 |
| `course.tags` | 字符串数组 | 可选主题标签 |
| `course.course_type` | 字符串 | 可选类型，如 `课程`、`讲座`、`系列讲座` |
| `course.access_type` | `free` / `paid` / `unknown` | 课程内容收费状态；付费课程会被拒绝导入 |
| `course.rating` | 对象 | 可选评分汇总：`value`、`scale`、`count`、`source`、`checked_at` |
| `video_id` | 字符串 | 视频唯一标识（同一课程不同分P用不同 ID） |
| `page_index` | 整数 | B站分P序号，从 1 开始；与 `video_id` 配套 |
| `part_title` | 字符串 | B站分P标题，用于展示和核对跳转落点 |
| `start_ms` | 整数 | 字幕开始时间（毫秒） |
| `end_ms` | 整数 | 字幕结束时间（毫秒） |
| `text` | 字符串 | 字幕文字 |
| `source_url` | 字符串 | 字幕来源地址（可为空） |

---

## 接口文档

服务默认运行在 `http://127.0.0.1:8000`。

| 接口 | 说明 |
|------|------|
| `GET /api/health` | 课程数、字幕数、来源状态 |
| `GET /api/search?q=关键词&category=计算机` | 课程搜索 |
| `GET /api/search_subtitles?q=关键词&limit=20` | 字幕全文搜索，返回时间戳 |
| `POST /api/agent` | Agent 问答：检索站内课程与字幕后由 LLM 回答，返回课程与字幕引用 |
| `GET /api/taxonomy` | 一级和二级学科目录 |
| `GET /api/coverage` | 按学科统计免费课程、可检索字幕课程和有评分课程数量 |
| `GET /api/plans` | 接入套餐列表 |
| `POST /api/courses/<id>/rating` | 站内评分（登录后，1-5 星，每人一课一票） |
| `GET /.well-known/agent.json` | A2A Agent Card（8 个 skills，另有 `agent-card.json` 别名） |
| `POST /a2a` | A2A 标准 JSON-RPC（`message/send`，请求头 `x-api-key`） |
| `POST /a2a/tasks/send` | A2A 遗留 REST 入口（保留兼容） |
| `POST /ai-mcp/streamable/mcp` | 标准 MCP（Streamable HTTP / JSON-RPC 2.0，`x-api-key`） |

字幕检索结果包含 `video_url`、`page_index`、`part_title`。B站多分P课程的
`video_url` 会自动带上 `?p=分P序号`，客户端在链接后追加时间参数即可跳到正确位置；
没有分P映射时 `video_url` 回退为课程根链接。

### 账号与 API key

网页右上角可注册或登录邮箱账号。登录会设置 30 天的 HttpOnly 会话 Cookie；注册不需要审核。每个账号最多创建 10 个 API key。完整 key 只在创建时显示一次，可在账户面板查看用量并撤销。

```text
POST /api/auth/register   {"email":"you@example.com","password":"至少 8 位","name":"昵称"}
POST /api/auth/login      {"email":"you@example.com","password":"至少 8 位"}
GET  /api/account         登录后使用会话 Cookie
POST /api/account/keys    登录后使用会话 Cookie
POST /api/account/keys/<key-id>/revoke   撤销 key
POST /api/account/keys/<key-id>/mcp      开通 MCP 能力 {"capabilities":["search_courses", ...]}
GET  /api/account/usage?days=30          用量统计
GET  /api/admin/applications             管理员查看申请
POST /api/admin/applications/<id>        管理员审批 {"status":"approved"}
```

登录后的浏览器请求使用会话 Cookie；调用公开数据 API 时携带 `Authorization: Bearer <API key>` 会计入个人月度用量并受额度限制。未携带 API key 的匿名浏览仍可使用公开搜索（按 IP 限流）。月度额度按账户计算（默认 1000 次/月，所有 Key 共享），QPS 按 Key 单独限制。撤销后的 key 立即失效。

MCP 与 A2A 使用同一个 Key：在账户页「API Key 管理」里按 Key 开通 MCP 能力，客户端连接 `/ai-mcp/streamable/mcp` 后由 `tools/list` 自动发现工具。

申请审核：在 `.env` 配置 `ADMIN_EMAILS` 后，管理员登录账户页会看到「申请审核」，可直接通过/驳回并（配置 SMTP 时）自动发邮件通知申请人。提交申请时，系统会立即给申请人发确认回执，并给 `APPLY_NOTIFY_EMAIL`（边缘版未配置时退回 `ADMIN_EMAILS`）发新申请通知。

---

## 合作与支持

目前项目提供线上运行的感谢方是cloudflare与turso，使用的是免费额度，因此项目得以上线。但是项目的延时和体验较差。现需要的资源、合作方式、边界和联系方式：

- [合作与资源需求（中文）](doc/partnership.md)
- [Partnership and Resource Needs（English）](doc/partnership.en.md)

优先通过 GitHub Issue（标题以 `[合作]` 开头）或站点「申请接入」联系。

---

## 部署

两种方式，按需要选：

- **自有服务器（完整功能）**：nginx + systemd，源站代码与语料手工同步，见 `doc/deploy.md`
- **Cloudflare Workers + Turso（搜索 + Agent + 账户）**：搜索、Agent 问答、OAuth 登录、
  评分与申请跑边缘，数据放 Turso，线上 `https://openeduserver.kamaday.me`，
  由 GitHub Actions 自动部署，见 `doc/turso.md` 和 `workers/guozhen-api/README.md`

推送 `main` 会自动执行：完整测试 → 备份 Turso → 结构迁移 → 构建静态资源 → 部署 Worker
→ 公网健康检查。首次配置和排障见 [doc/deploy.md](doc/deploy.md) 第 6 节。

> ⚠️ 不要同时启用 Cloudflare 的 Git 自动部署（Workers Builds）。它会在 push 后额外部署
> 一次 assets-only 版本，可能清空 Worker secrets，与 GitHub Actions 冲突。

发布前检查、数据库迁移顺序、回滚和监控见 [doc/release.md](doc/release.md)。

> 源站静态服务只允许站点页面与 `logos/`，`.env`、`config.py`、数据库和源码不会被下载。

---

## 数据来源现状

| 平台 | 状态 | 说明 |
|------|------|------|
| B站公开课 | ✅ 已接入 | 需要 BILIBILI_SESSDATA，运行 `scripts/ingest_bilibili.py` |
| YouTube | ✅ 已接入 | 需要 YOUTUBE_API_KEY，运行 `scripts/ingest_youtube.py` 或 `scripts/converters/youtube_to_jsonl.py` |
| 网易公开课 | ✅ 元数据已接入 | 公开目录，无字幕 |
| 中国大学MOOC | ⚠️ 待授权 | 需平台分配 `ICOURSE_APP_ID` / `ICOURSE_APP_SECRET` |
| 学堂在线 | ⚠️ 待授权 | 字幕需平台授权 |
| Coursera / TED 等 | 🔧 手动导入 | 用 `scripts/converters/vtt_to_jsonl.py` 或 `scripts/converters/srt_to_jsonl.py` |

当前数据库（`data/courses_catalog.db`）实测：

| 指标 | 数值 |
|---|---|
| 免费课程 | 217 门（B站 56 / YouTube 81 / 网易公开课 80） |
| 字幕片段 | 1,627,148 条（136 门课有字幕） |
| 数据库大小 | 约 514 MB |
| 待分类课程 | 0 门 |
