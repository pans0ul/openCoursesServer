# GuozhenServer · Real OpenCourse Data Platform

**English** | [中文](README.md)

Aggregates subtitles from Bilibili, YouTube, and NetEase Open Courses, lets you search inside
subtitle text, and jumps straight to the matching playback position when a subtitle hits.

- **On-site ratings**: signed-in users can rate a course from 1 to 5 stars; shown as "on-site user rating"
- **Search results lead back to the original platform** — this project only indexes
- **Subtitles map one-to-one to playback positions**: clicking a timestamp jumps to the exact
  moment on Bilibili / YouTube
- **API, MCP, and A2A support**

## Project background

AI can quickly produce fluent, convincing answers, but fluency is not the same as truth. Education needs more than information: learners need ways to check sources, return to original materials, and form their own judgments. GuozhenServer uses technology to help learners reach real course materials, rather than letting generated content replace learning and verification.

The platform brings together open-course indexes and searchable subtitles, shows where courses come from, and links subtitle matches to the corresponding playback position whenever possible. This helps learners return to the original course and check the surrounding context. Agent answers also draw on and cite course and subtitle search results; they should be checked against the original materials.

Read the full project statement, ["Education Should Be a Bridge to Reality, Not a Cage of Illusion"](doc/about.md) (Chinese).

> Deeper docs (`doc/deploy.md`, `doc/turso.md`, `doc/release.md`,
> `doc/mvp_course_taxonomy_draft.md`) are currently Chinese-only.

---

## Quick start (local)

```bash
git clone https://github.com/pans0ul/openCoursesServer.git
cd openCoursesServer

# Configure credentials (see below)
cp .env.example .env

# Build the local index; the script prints the service start command when it finishes
bash scripts/bootstrap.sh

# Start the local service
python3 scripts/server.py
# Open http://127.0.0.1:8000
```

---

## Configuration

Copy `.env.example` to `.env` and fill in the values below:

| Variable | Purpose | How to get it |
|----------|---------|---------------|
| `BILIBILI_SESSDATA` | Bilibili session used to fetch subtitles | Sign in to bilibili.com → F12 → Application → Cookies → copy the `SESSDATA` value |
| `YOUTUBE_API_KEY` | YouTube search and playlists | [console.cloud.google.com](https://console.cloud.google.com) → enable YouTube Data API v3 → create an API key |
| `OPENROUTER_API_KEY` | Agent Q&A (optional) | [openrouter.ai](https://openrouter.ai) → create an API key; without it the Agent only returns a hint |
| `OPENROUTER_FALLBACK_MODELS` | Fallback models retried in order on 429/5xx | Comma-separated model IDs |
| `SITE_PUBLIC_URL` | Site root used by the A2A Card | e.g. `https://openeduserver.kamaday.me`; empty means infer from the request Host |
| `MCP_PUBLIC_URL` | Service URL shown to MCP clients | e.g. `https://openeduserver.kamaday.me/ai-mcp/streamable/mcp` |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_FROM` | Notification mail for access applications | Your mail provider's SMTP settings (QQ/163 require an app password) |
| `APPLY_NOTIFY_EMAIL` | Admin mailbox that receives new application notices | Your email |
| `ADMIN_EMAILS` | Admin emails (comma-separated) | Their accounts see the "Application review" panel after signing in |
| `RATE_LIMIT_AGENT_PER_HOUR` and friends | Per-IP limits for anonymous endpoints | Defaults: Agent 20/hour, search 120/minute, login 30/10 minutes, apply 5/hour |

> `.env` is listed in `.gitignore` and is never committed. Full deployment steps are in
> [doc/deploy.md](doc/deploy.md) (Chinese).

---

## Routine sync

```bash
# Sync NetEase Open Courses / Cloud Classroom catalog metadata
python3 scripts/ingest.py

# Batch-fetch Bilibili subtitles from courses_list.txt
python3 scripts/ingest_bilibili.py --bvids $(grep -v '^\s*#' courses_list.txt | awk '{print $1}' | tr '\n' ' ')

# Fetch by keyword
python3 scripts/ingest_bilibili.py --search "机器学习 公开课" --max 20
python3 scripts/ingest_bilibili.py --bvids BV1xxxx BV1yyyy   # specific BV IDs

# Refresh views/likes/comments for videos already indexed
python3 scripts/ingest_youtube.py --refresh-stats
python3 scripts/ingest_bilibili.py --refresh-stats

# Backfill Bilibili part mappings for an existing database (new ingests write this automatically)
python3 scripts/backfill_bilibili_parts.py

# Check whether Bilibili courses were removed or their parts changed, then update availability
python3 scripts/check_bilibili_availability.py --dry-run
python3 scripts/check_bilibili_availability.py
python3 scripts/sync_video_parts_turso.py        # sync availability and part mappings to Turso

# Backfill missing YouTube subtitles with yt-dlp (repeatable; only courses without subtitles)
python3 scripts/backfill_youtube_subtitles.py --dry-run
python3 scripts/backfill_youtube_subtitles.py

# Incrementally sync new subtitles to Turso (only courses with mismatched counts)
python3 scripts/sync_youtube_subtitles_turso.py --dry-run
python3 scripts/sync_youtube_subtitles_turso.py
```

Search hits include a `video_url`: for multi-part Bilibili courses it carries
`?p=<part number>` automatically, so a timestamp click lands on the right part. When no mapping
exists, it falls back to the course root URL.

`check_bilibili_availability.py` marks courses that were removed (`missing`) or restricted
(`private`), as well as parts that disappeared. Course and subtitle search skip those results
automatically, but subtitles are never deleted.

YouTube public statistics need refreshing at least every 30 days; those numbers are shown per
video and are never summed across videos. Course stars only show real platform ratings and their
source; they are never derived from view or like counts.

### AI subtitles for authorized audio

When a platform has no usable subtitles, you can run Whisper transcription on a local audio file
you are authorized to use. This flow never downloads video or audio; generated subtitles are
marked as AI transcripts and keep their timestamps. YouTube audio/video must not be downloaded or
cached without YouTube's written approval — use audio supplied by the creator, explicitly
licensed, or otherwise permitted by the platform.

Install the local transcription dependency and `ffmpeg`, look up the course ID from the course
API, then run:

```bash
pip install openai-whisper
python3 scripts/transcribe_audio.py \
    --audio authorized_lecture.mp3 \
    --course-id <course-id> \
    --video-id <original-platform-video-id> \
    --language zh \
    --model small
```

Only import transcripts for courses confirmed free; paid courses and courses with unknown
paid status are rejected.

---

## How to contribute

Full data standards, JSONL fields, check commands, and PR conventions are in
[CONTRIBUTING.en.md](CONTRIBUTING.en.md) (or [CONTRIBUTING.md](CONTRIBUTING.md) in Chinese).

### Option 1: Recommend a course (no setup)

[File an issue](../../issues/new?template=recommend_course.md) with the course name and BV ID;
maintainers import it periodically.

### Option 2: Submit a PR adding a BV ID (recommended)

1. Fork this repository
2. Edit `courses_list.txt` and add the BV ID plus course name:
   ```
   BV1xxxxxxxxxxxx  # Course name (subject)
   ```
3. Open a pull request

### Option 3: Contribute subtitle JSONL (any platform)

Useful when you have `.vtt` / `.srt` files or want to contribute YouTube subtitles.

**Export JSONL from Bilibili (without writing to the database):**
```bash
python3 scripts/ingest_bilibili.py --bvids BV1xxxx --export my_subtitles.jsonl
```

**Convert VTT files:**
```bash
python3 scripts/converters/vtt_to_jsonl.py \
    --file lecture1.vtt lecture2.vtt \
    --platform "Coursera" \
    --title "机器学习" \
    --url "https://www.coursera.org/learn/machine-learning" \
    --output my_subtitles.jsonl
```

**Convert SRT files:**
```bash
python3 scripts/converters/srt_to_jsonl.py \
    --file lecture1.srt \
    --platform "学堂在线" \
    --title "概率论与数理统计" \
    --url "https://www.xuetangx.com/course/..." \
    --output my_subtitles.jsonl
```

**Export YouTube subtitles (requires a dependency):**
```bash
pip install youtube-transcript-api

# Single video
python3 scripts/converters/youtube_to_jsonl.py --video-id J7DzL2_Na80 --output my_subtitles.jsonl

# Playlist (requires YOUTUBE_API_KEY)
python3 scripts/converters/youtube_to_jsonl.py --playlist PLxxxxxx --output my_subtitles.jsonl

# Keyword search
python3 scripts/converters/youtube_to_jsonl.py --search "MIT linear algebra" --max 10 --output my_subtitles.jsonl
```

The generated `.jsonl` can be committed in a PR or imported locally:
```bash
python3 scripts/ingest.py --captions my_subtitles.jsonl
```

If you only have course metadata (for example a platform-provided rating summary), you can import
JSONL with one course record per line:
```json
{"course":{"platform":"PlatformName","title":"Course title","url":"https://...","access_type":"free","rating":{"value":4.8,"scale":5,"count":126,"source":"course page","checked_at":"2026-11-24"}}}
```
```bash
python3 scripts/ingest.py --courses course_metadata.jsonl
```

---

## JSONL format

One subtitle per line; contributors can write these by hand. Course category, type, paid status,
and platform rating are optional metadata:

```json
{"course":{"platform":"PlatformName","title":"Course title","url":"https://...","category":"数学与统计","subcategory":"线性代数","tags":["矩阵","特征值"],"course_type":"课程","access_type":"free","rating":{"value":4.8,"scale":5,"count":126,"source":"course platform","checked_at":"2026-11-24"}},"video_id":"unique-id","start_ms":18780,"end_ms":24270,"text":"subtitle text","source_url":""}
```

Courses that require payment to access their learning content are not indexed. Setting
`course.access_type` to `paid` makes the importer reject that line; use `unknown` when unsure and
`free` once confirmed free. The VTT/SRT converters write `unknown` by default — pass
`--access-type free` after confirming. `unknown` courses are stored but excluded from course and
subtitle search and from coverage stats. `course.rating` is optional; when present, `value` and
`scale` must both be provided and satisfy `0 <= value <= scale`. Only platform rating summaries are
recorded; user review text is never imported. For the course catalog and inclusion criteria draft,
see [doc/mvp_course_taxonomy_draft.md](doc/mvp_course_taxonomy_draft.md) (Chinese).

| Field | Type | Notes |
|-------|------|-------|
| `course.platform` | string | Platform name, e.g. `B站公开课`, `YouTube`, `Coursera` |
| `course.title` | string | Course title |
| `course.url` | string | Course page URL (used for links) |
| `course.category` / `course.subcategory` | string | Top-level and second-level subject; inferred from the title when omitted |
| `course.tags` | string array | Optional topic tags |
| `course.course_type` | string | Optional type, e.g. `课程`, `讲座`, `系列讲座` |
| `course.access_type` | `free` / `paid` / `unknown` | Paid status of the course content; paid courses are rejected |
| `course.rating` | object | Optional rating summary: `value`, `scale`, `count`, `source`, `checked_at` |
| `video_id` | string | Video identifier (different parts of the same course need different IDs) |
| `page_index` | integer | Bilibili part number, starting at 1; used together with `video_id` |
| `part_title` | string | Bilibili part title, shown for display and jump verification |
| `start_ms` | integer | Subtitle start time (milliseconds) |
| `end_ms` | integer | Subtitle end time (milliseconds) |
| `text` | string | Subtitle text |
| `source_url` | string | Where the subtitle came from (may be empty) |

---

## API

The service runs at `http://127.0.0.1:8000` by default.

| Endpoint | Description |
|----------|-------------|
| `GET /api/health` | Course count, subtitle count, source status |
| `GET /api/search?q=keyword&category=计算机` | Course search |
| `GET /api/search_subtitles?q=keyword&limit=20` | Full-text subtitle search, returns timestamps |
| `POST /api/agent` | Agent Q&A: retrieves courses and subtitles, then answers with an LLM, returning citations |
| `GET /api/taxonomy` | Top-level and second-level subject catalog |
| `GET /api/coverage` | Per-subject counts of free courses, searchable-subtitle courses, and rated courses |
| `GET /api/plans` | Access plan list |
| `POST /api/courses/<id>/rating` | On-site rating (signed in, 1-5 stars, one vote per user per course) |
| `GET /.well-known/agent.json` | A2A Agent Card (8 skills, plus an `agent-card.json` alias) |
| `POST /a2a` | A2A JSON-RPC (`message/send`, header `x-api-key`) |
| `POST /a2a/tasks/send` | A2A legacy REST entry (kept for compatibility) |
| `POST /ai-mcp/streamable/mcp` | Standard MCP (Streamable HTTP / JSON-RPC 2.0, `x-api-key`) |

Subtitle search results include `video_url`, `page_index`, and `part_title`. For multi-part
Bilibili courses, `video_url` automatically carries `?p=<part number>`, so a client can append a
time parameter and land on the right position; without a part mapping, `video_url` falls back to
the course root URL.

### Accounts and API keys

You can register or sign in with an email account from the top-right corner. Signing in sets a
30-day HttpOnly session cookie; registration needs no review. Each account can create up to 10 API
keys. The full key is shown only once at creation; the account panel shows usage and lets you
revoke keys.

```text
POST /api/auth/register   {"email":"you@example.com","password":"at least 8 chars","name":"nickname"}
POST /api/auth/login      {"email":"you@example.com","password":"at least 8 chars"}
GET  /api/account         uses the session cookie
POST /api/account/keys    uses the session cookie
POST /api/account/keys/<key-id>/revoke   revoke a key
POST /api/account/keys/<key-id>/mcp      enable MCP {"capabilities":["search_courses", ...]}
GET  /api/account/usage?days=30          usage stats
GET  /api/admin/applications             admin: list applications
POST /api/admin/applications/<id>        admin: decide {"status":"approved"}
```

Browser requests use the session cookie after signing in. Public data API calls that send
`Authorization: Bearer <API key>` count toward the account's monthly usage and quota. Anonymous
browsing without a key still works for public search (rate-limited per IP). Monthly quota is per
account (1000 calls/month by default, shared by all keys); QPS is limited per key. Revoked keys
stop working immediately.

MCP and A2A share the same key: enable MCP for a key in "API Key management" on the account page,
then point the client at `/ai-mcp/streamable/mcp`; tools are discovered automatically via
`tools/list`.

Application review: with `ADMIN_EMAILS` configured in `.env`, admins see "Application review" on
the account page and can approve or reject directly (an email goes to the applicant when SMTP is
configured). On submit, the system immediately sends a receipt to the applicant and a new
application notice to `APPLY_NOTIFY_EMAIL` (falling back to `ADMIN_EMAILS` on the edge build).

---

## Partnership and support

The project is currently online thanks to Cloudflare and Turso, using their free tiers. This has
made the service possible, but latency and the overall experience remain limited. For resource
needs, collaboration options, boundaries, and contact details, see:

- [Partnership and Resource Needs (English)](doc/partnership.en.md)
- [合作与资源需求（中文）](doc/partnership.md)

Prefer a GitHub issue titled with `[合作]` or the site's "Apply for access" form.

---

## Deployment

Two options:

- **Own server (full features)**: nginx + systemd; origin code and corpus are synced manually, see `doc/deploy.md`
- **Cloudflare Workers + Turso (search + Agent + accounts)**: search, Agent Q&A, OAuth login,
  ratings, and applications run at the edge with data in Turso; live at
  `https://openeduserver.kamaday.me` — deployed automatically by GitHub Actions, see
  `doc/turso.md` and `workers/guozhen-api/README.md`

Every push to `main` runs: full tests → Turso backup → schema migration → asset build →
Worker deploy → public health check. Initial setup and troubleshooting are in
[doc/deploy.md](doc/deploy.md) section 6.

> ⚠️ Do not enable Cloudflare's Git integration (Workers Builds) on the same Worker. It
> deploys an extra assets-only version after each push, which can wipe Worker secrets and
> conflict with GitHub Actions.

Pre-release checks, database migration order, rollback, and monitoring are in
[doc/release.md](doc/release.md) (Chinese).

> The origin static server only exposes site pages and `logos/`; `.env`, `config.py`, the database,
> and source code are never downloadable.

---

## Data source status

| Platform | Status | Notes |
|----------|--------|-------|
| Bilibili Open Courses | ✅ Integrated | Needs `BILIBILI_SESSDATA`; run `scripts/ingest_bilibili.py` |
| YouTube | ✅ Integrated | Needs `YOUTUBE_API_KEY`; run `scripts/ingest_youtube.py` or `scripts/converters/youtube_to_jsonl.py` |
| NetEase Open Courses | ✅ Metadata integrated | Public catalog, no subtitles |
| Chinese University MOOC | ⚠️ Awaiting authorization | Requires platform-issued `ICOURSE_APP_ID` / `ICOURSE_APP_SECRET` |
| XuetangX | ⚠️ Awaiting authorization | Subtitles require platform authorization |
| Coursera / TED etc. | 🔧 Manual import | Use `scripts/converters/vtt_to_jsonl.py` or `scripts/converters/srt_to_jsonl.py` |

Current database (`data/courses_catalog.db`), measured:

| Metric | Value |
|---|---|
| Free courses | 217 (Bilibili 56 / YouTube 81 / NetEase 80) |
| Subtitle segments | 1,627,148 (136 courses have subtitles) |
| Database size | ~514 MB |
| Unclassified courses | 0 |

---
