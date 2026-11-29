# 果真Server · 真实公开课数据开放平台

聚合 B站、YouTube、网易公开课等平台的公开课字幕，支持按关键词检索字幕内容，命中后直接跳转到视频对应播放进度。

- **搜索结果跳到原平台学习**，本项目只做索引
- **字幕与视频进度一一对应**，B站/YouTube 点击时间戳直接定位

---

## 快速复现（本地运行）

```bash
git clone https://github.com/你的用户名/openCoursesServer.git
cd openCoursesServer

# 配置登录凭据（见下方说明）
cp .env.example .env
# 编辑 .env，填入 BILIBILI_SESSDATA 和 YOUTUBE_API_KEY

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

> `.env` 已在 `.gitignore` 中，不会被提交。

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
```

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

每行一条字幕，贡献者可以手工编写。课程分类、类型、收费状态和平台评分是可选元数据：

```json
{"course":{"platform":"平台名","title":"课程标题","url":"https://...","category":"数学与统计","subcategory":"线性代数","tags":["矩阵","特征值"],"course_type":"课程","access_type":"free","rating":{"value":4.8,"scale":5,"count":126,"source":"课程平台","checked_at":"2026-11-24"}},"video_id":"唯一ID","start_ms":18780,"end_ms":24270,"text":"字幕文字","source_url":""}
```

课程学习内容需付费才能访问时，不收录。导入时将 `course.access_type` 设为 `paid` 会拒绝该行；不确定时使用 `unknown`，确认免费时使用 `free`。VTT/SRT 转换器默认写入 `unknown`；确认免费后使用 `--access-type free`。`unknown` 课程会暂存，但不会出现在课程或字幕搜索及覆盖统计中。`course.rating` 可省略；如填写，`value` 与 `scale` 必须同时提供，且满足 `0 <= value <= scale`。只记录平台评分汇总，不导入用户评论原文。课程目录和收录标准草案见 [doc/mvp_course_taxonomy_draft.md](doc/mvp_course_taxonomy_draft.md)。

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

### 账号与 API key

网页右上角可注册或登录邮箱账号。登录会设置 30 天的 HttpOnly 会话 Cookie；注册不需要审核。每个账号最多创建 10 个 API key。完整 key 只在创建时显示一次，可在账户面板查看用量并撤销。

```text
POST /api/auth/register   {"email":"you@example.com","password":"至少 8 位","name":"昵称"}
POST /api/auth/login      {"email":"you@example.com","password":"至少 8 位"}
GET  /api/account         登录后使用会话 Cookie
POST /api/account/keys    登录后使用会话 Cookie
POST /api/account/keys/<key-id>/revoke   撤销 key
```

登录后的浏览器请求使用会话 Cookie；调用公开数据 API 时携带 `Authorization: Bearer <API key>` 会计入个人月度用量并受额度限制。未携带 API key 的匿名浏览仍可使用公开搜索。个人免费 key 每月额度取自 `PLAN_FREE_PERSONAL`。撤销后的 key 立即失效。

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

---

## 估算

| 规模 | 字幕条数 | 数据库大小 |
|------|---------|----------|
| 当前（22门B站课） | ~43万条 | ~127 MB |
| 100 门 | ~200万条 | ~580 MB |
| 500 门 | ~1000万条 | ~2.9 GB |
