# Contributing Guide

**English** | [中文](CONTRIBUTING.md)

Thanks for helping complete the open course index. Please read this file and the
[course catalog and inclusion criteria](doc/mvp_course_taxonomy_draft.md) before contributing.

## 1. What you can contribute

| Way | Best for | Entry point |
|-----|----------|-------------|
| Recommend a course | No coding needed, just a course name / BV ID | [Recommend course issue](.github/ISSUE_TEMPLATE/recommend_course.md) |
| Add a BV ID | Comfortable editing text files and opening PRs | Edit `courses_list.txt` |
| Submit subtitle JSONL | You have `.vtt` / `.srt` files or YouTube subtitles | "Subtitle JSONL" below |
| Fix categories / scripts / pages | Developers | Open a PR directly |

## 2. Inclusion criteria

- **Free courses only**: courses whose learning content requires payment are not included;
  paid certificates, textbooks, or other optional services do not disqualify a course.
- **Uncertain paid status**: mark it `unknown` for now, and change it to `free` once verified;
  `unknown` courses never appear in public search.
- **Never download or host videos**: only course metadata and authorized subtitle segments are stored.
- **Platform rules come first**: if a platform has not authorized bulk collection, do not submit
  data obtained by bypassing login, anti-bot measures, or paywalls.
- **Use the existing catalog**: top-level / second-level subjects must come from the
  [subject catalog](doc/mvp_course_taxonomy_draft.md). If unsure, leave it empty so `taxonomy.py`
  can classify it — do not force it into an unrelated category.
- **Deduplication**: different semesters / versions / languages of the same course are only
  included separately when the content really differs, and the title or tags must say so.
- **Timestamps**: `start_ms` / `end_ms` are integer milliseconds with `end_ms >= start_ms`;
  do not submit subtitles without valid timestamps.

## 3. Subtitle JSONL format

One subtitle per line. Minimal example:

```json
{"course":{"platform":"B站公开课","title":"线性代数","url":"https://www.bilibili.com/video/BV1xx411c7mQ","access_type":"free"},"video_id":"BV1xx411c7mQ-123456","start_ms":18780,"end_ms":24270,"text":"字幕文字","source_url":""}
```

For multi-part Bilibili courses, also include the part info so a search hit can jump to the right
part:

```json
{"course":{"platform":"B站公开课","title":"数据结构","url":"https://www.bilibili.com/video/BV1nJ411V7bd","access_type":"free"},"video_id":"BV1nJ411V7bd-141713718","page_index":12,"part_title":"第12讲 栈","start_ms":65000,"end_ms":70000,"text":"栈和队列","source_url":""}
```

Fields:

| Field | Required | Notes |
|-------|----------|-------|
| `course.platform` / `course.title` / `course.url` | Yes | Course metadata |
| `course.access_type` | Yes | `free` / `paid` / `unknown`; `paid` is rejected on import |
| `course.category` / `subcategory` | No | Must use names from the subject catalog |
| `course.tags` / `course_type` / `course.rating` | No | See "JSONL format" in the README |
| `video_id` | No | Unique video / part ID; different parts of one course must differ |
| `page_index` | No | Bilibili part number starting at 1; must be paired with `video_id` |
| `part_title` | No | Bilibili part title |
| `start_ms` / `end_ms` | Yes | Integer milliseconds |
| `text` | Yes | Subtitle text |
| `source_url` | No | Subtitle source |

Generating and importing:

```bash
# Bilibili export (does not write to the database)
python3 scripts/ingest_bilibili.py --bvids BV1xx411c7mQ --export my_subtitles.jsonl

# VTT / SRT conversion
python3 scripts/converters/vtt_to_jsonl.py --file lecture.vtt \
    --platform "Coursera" --title "机器学习" --url "https://..." \
    --output my_subtitles.jsonl

# Import locally and check
python3 scripts/ingest.py --captions my_subtitles.jsonl
python3 scripts/ingest.py --courses course_metadata.jsonl
```

Do not commit `data/`, the database, `.env`, export artifacts, or the generated
`workers/guozhen-api/public/`.

## 4. Local checks

Run at least these before opening a PR:

```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
node --check app.js && node --check account.js
node --test workers/guozhen-api/test/worker.test.mjs
python3 tests/e2e_smoke.py
```

When you touch ingestion scripts, also state:

- the platform used and how it is authorized;
- how many courses were added / changed;
- subtitle row count, timestamp range, and whether multi-part mappings are included;
- whether you ran `python3 scripts/reclassify.py` or `python3 scripts/dedupe_subtitles.py`.

## 5. PR conventions

- Use Conventional Commits: `feat:` / `fix:` / `docs:` / `chore:`.
- One PR does one thing; do not mix in unrelated formatting or data files.
- Describe in the PR: what changed, why, how you verified it, and which modules are affected.
- For course data, include the course link and spot-check results (at least one subtitle hit plus
  the resulting jump target).
- When adding public endpoints, fields, or database columns, update the README / `doc/` and tests.
- Never push directly to the main branch, and never commit secrets, cookies, tokens, or user
  personal data.

## 6. Reporting data issues

If you find a wrong course, a dead link, misaligned subtitles, or a bad category, open an issue
with:

- the course link / BV ID;
- the timestamp or screenshot showing the problem;
- the expected category or the correct link.

Maintainers fix it during the next sync; mention a maintainer directly for urgent problems.
