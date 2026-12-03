#!/usr/bin/env python3
"""回填 YouTube 课程缺失的字幕（yt-dlp → subtitles + subtitle_search）。

只处理本地库里 `platform='YouTube'` 且还没有任何字幕记录的课程。中文课程优先
`zh-Hans`、英文课程优先 `en-orig`，没有人工字幕时用自动字幕；YouTube 限流
（HTTP 429）会指数退避重试。

用法：
    python3 scripts/backfill_youtube_subtitles.py --dry-run
    python3 scripts/backfill_youtube_subtitles.py --limit 3
    python3 scripts/backfill_youtube_subtitles.py --course-id <课程ID>
    python3 scripts/backfill_youtube_subtitles.py --force   # 已有字幕也重抓

依赖：系统 PATH 中可用的 `yt-dlp`。
"""

import argparse
import json
import re
import sqlite3
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "courses_catalog.db"

# 优先级从高到低。英文课程优先英文原声字幕，中文课程优先中文字幕，
# 避免把机翻中文当成原文；最多回退三次，控制 YouTube 的请求频率。
LANG_PRIORITY_CJK = ("zh-Hans", "zh-Hant", "en")
LANG_PRIORITY_EN = ("en-orig", "en", "zh-Hans")

VIDEO_ID_RE = re.compile(r"[?&]v=([A-Za-z0-9_-]{11})")
CJK_RE = re.compile(r"[\u3400-\u9fff]")


def video_id_from_url(url):
    match = VIDEO_ID_RE.search(url or "")
    return match.group(1) if match else ""


def select_courses(db, course_id="", limit=0, force=False):
    sql = """
        SELECT c.id, c.title, c.url
        FROM courses c
        WHERE c.platform='YouTube'
    """
    args = []
    if course_id:
        sql += " AND c.id=?"
        args.append(course_id)
    if not force:
        sql += """ AND NOT EXISTS (
            SELECT 1 FROM subtitles s WHERE s.course_id=c.id
        )"""
    sql += " ORDER BY c.title"
    if limit:
        sql += " LIMIT ?"
        args.append(limit)
    return db.execute(sql, args).fetchall()


def language_priority(title):
    return LANG_PRIORITY_CJK if CJK_RE.search(title or "") else LANG_PRIORITY_EN


def run_ytdlp(url, workdir, langs, retry_wait=30):
    """下载 json3 字幕；遇到 429 时退避重试，返回 yt-dlp 输出。"""
    command = [
        "yt-dlp",
        "--skip-download",
        "--no-warnings",
        "--no-progress",
        "--retries", "3",
        "--socket-timeout", "30",
        "--ignore-no-formats-error",
        "--extractor-args", "youtube:player_client=android",
        "--sleep-requests", "1",
        "--sleep-subtitles", "1",
        "--sub-format", "json3",
        "--sub-langs", ",".join(langs),
        "--write-subs", "--write-auto-subs",
        "-o", str(Path(workdir) / "%(id)s.%(ext)s"),
        url,
    ]
    output = ""
    for attempt in range(4):
        process = subprocess.run(command, capture_output=True, text=True, timeout=240)
        output = (process.stdout or "") + (process.stderr or "")
        if "429" not in output and "Too Many Requests" not in output:
            break
        if attempt == 3:
            break
        wait = retry_wait * (2 ** attempt)
        print(f"      YouTube 限流，{wait} 秒后重试…")
        time.sleep(wait)
    return output


def pick_subtitle_file(workdir, video_id, langs):
    for language in langs:
        candidate = Path(workdir) / f"{video_id}.{language}.json3"
        if candidate.is_file():
            return candidate
    return None


def fetch_subtitle(url, workdir, video_id, langs, retry_wait):
    """按优先级逐个尝试语言，命中即停，避免一次下载多个翻译版本。"""
    output = ""
    for language in langs:
        output = run_ytdlp(url, workdir, [language], retry_wait)
        subtitle_file = pick_subtitle_file(workdir, video_id, [language])
        if subtitle_file is not None:
            return subtitle_file, output
    return None, output


def parse_json3(path):
    """把 YouTube json3 字幕转成 [{text,start_ms,end_ms}]，跳过滚动换行事件。"""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    segments = []
    previous = None
    for event in payload.get("events") or []:
        segs = event.get("segs")
        if not segs:
            continue
        text = "".join(seg.get("utf8", "") for seg in segs)
        text = re.sub(r"\s+", " ", text).strip()
        if not text or text == previous:
            continue
        start_ms = int(event.get("tStartMs") or 0)
        duration_ms = int(event.get("dDurationMs") or 0)
        if start_ms < 0:
            continue
        end_ms = start_ms + max(duration_ms, 0)
        if end_ms <= start_ms:
            end_ms = start_ms + 1000
        segments.append({"text": text, "start_ms": start_ms, "end_ms": end_ms})
        previous = text
    return segments


def store_segments(db, course_id, video_id, segments, source_url):
    # 和 B 站入库保持一致：FTS 行复用 subtitles 的 rowid，保证一一对应。
    old = [row[0] for row in db.execute(
        "SELECT rowid FROM subtitles WHERE course_id=? AND video_id=?", (course_id, video_id))]
    if old:
        marks = ",".join("?" for _ in old)
        db.execute(f"DELETE FROM subtitle_search WHERE rowid IN ({marks})", old)
        db.execute(f"DELETE FROM subtitles WHERE rowid IN ({marks})", old)
    for item in segments:
        cursor = db.execute(
            """INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms,source_url)
               VALUES(?,?,?,?,?,?)""",
            (course_id, video_id, item["text"], item["start_ms"], item["end_ms"], source_url),
        )
        db.execute(
            """INSERT INTO subtitle_search(rowid,text,course_id,video_id,start_ms,end_ms)
               VALUES(?,?,?,?,?,?)""",
            (cursor.lastrowid, item["text"], course_id, video_id,
             item["start_ms"], item["end_ms"]),
        )
    db.commit()


def refresh_source(db):
    row = db.execute(
        """SELECT COUNT(DISTINCT s.course_id) AS videos, COUNT(*) AS segments
           FROM subtitles s JOIN courses c ON c.id=s.course_id
           WHERE c.platform='YouTube'"""
    ).fetchone()
    now = datetime.now(timezone.utc).isoformat()
    detail = f"已索引 {row['videos']} 个视频，{row['segments']} 条字幕"
    db.execute(
        """INSERT INTO sources(id,label,status,last_sync,detail) VALUES('youtube','YouTube','live',?,?)
           ON CONFLICT(id) DO UPDATE SET status='live',last_sync=excluded.last_sync,detail=excluded.detail""",
        (now, detail),
    )
    db.commit()
    return detail


def main():
    parser = argparse.ArgumentParser(description="回填 YouTube 缺失字幕")
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--course-id", default="", help="只处理指定课程 ID")
    parser.add_argument("--limit", type=int, default=0, help="最多处理几门（0 = 全部）")
    parser.add_argument("--force", action="store_true", help="已有字幕也重新抓取")
    parser.add_argument("--dry-run", action="store_true", help="只列出待处理课程")
    parser.add_argument("--sleep", type=float, default=2.0, help="每门课程之间的等待秒数")
    parser.add_argument("--retry-wait", type=float, default=30.0, help="遇到 429 时的首次退避秒数")
    args = parser.parse_args()

    db = sqlite3.connect(args.db)
    db.row_factory = sqlite3.Row
    courses = select_courses(db, args.course_id, args.limit, args.force)

    if not courses:
        print("没有需要回填的 YouTube 课程。")
        return 0

    print(f"待回填 {len(courses)} 门 YouTube 课程")
    if args.dry_run:
        for course in courses:
            print(f"  {course['id']}  {video_id_from_url(course['url'])}  {course['title'][:50]}")
        print("dry-run：未抓取、未写库")
        return 0

    added_courses = added_segments = 0
    failures = []
    with tempfile.TemporaryDirectory(prefix="yt-subs-") as workdir:
        for index, course in enumerate(courses, start=1):
            video_id = video_id_from_url(course["url"])
            label = f"[{index}/{len(courses)}] {course['title'][:40]}"
            if not video_id:
                print(f"{label}  跳过：URL 里没有 video id")
                failures.append((course["id"], "no video id"))
                continue

            course_dir = Path(workdir) / course["id"]
            course_dir.mkdir(parents=True, exist_ok=True)
            langs = language_priority(course["title"])
            subtitle_file, output = fetch_subtitle(
                course["url"], course_dir, video_id, langs, args.retry_wait)
            if subtitle_file is None:
                reason = "no subtitles"
                if "429" in output or "Too Many Requests" in output:
                    reason = "youtube rate limited"
                elif "Sign in to confirm" in output or "bot" in output.lower():
                    reason = "youtube blocked the request"
                print(f"{label}  无可用字幕（{reason}）")
                failures.append((course["id"], reason))
                time.sleep(args.sleep)
                continue

            try:
                segments = parse_json3(subtitle_file)
            except (ValueError, OSError) as error:
                print(f"{label}  解析失败：{error}")
                failures.append((course["id"], f"parse error: {error}"))
                time.sleep(args.sleep)
                continue

            if not segments:
                print(f"{label}  字幕文件为空")
                failures.append((course["id"], "empty subtitle file"))
                time.sleep(args.sleep)
                continue

            store_segments(db, course["id"], video_id, segments, course["url"])
            added_courses += 1
            added_segments += len(segments)
            print(f"{label}  +{len(segments)} 条  ({subtitle_file.name})")
            time.sleep(args.sleep)

    detail = refresh_source(db)
    db.close()

    print(f"\n完成：{added_courses} 门课程，{added_segments:,} 条字幕；来源统计：{detail}")
    if failures:
        print(f"失败 {len(failures)} 门：")
        for course_id, reason in failures:
            print(f"  - {course_id}: {reason}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
