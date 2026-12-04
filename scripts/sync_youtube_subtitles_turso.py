#!/usr/bin/env python3
"""把本地 YouTube 字幕同步到 Turso（按课程幂等替换，不重导整库）。

先运行 `scripts/backfill_youtube_subtitles.py` 生成本地字幕，再执行本脚本。
只同步本地与 Turso 字幕条数不一致的课程，重复执行不会重复写入。

用法：
    python3 scripts/sync_youtube_subtitles_turso.py --dry-run
    python3 scripts/sync_youtube_subtitles_turso.py
    python3 scripts/sync_youtube_subtitles_turso.py --course-id <课程ID>
"""

import argparse
import http.client
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.turso_credentials import token_from_env  # noqa: E402
DEFAULT_DB = ROOT / "data" / "courses_catalog.db"

DELETE_SUBTITLES = "DELETE FROM subtitles WHERE course_id=?"
DELETE_SEARCH = "DELETE FROM subtitle_search WHERE course_id=?"
INSERT_SUBTITLES = """INSERT INTO subtitles(
    id,course_id,video_id,text,start_ms,end_ms,source_url,transcript_type,transcript_model
) VALUES"""
INSERT_SEARCH = """INSERT INTO subtitle_search(rowid,text,course_id,video_id,start_ms,end_ms)
VALUES"""
UPSERT_SOURCE = """INSERT INTO sources(id,label,status,last_sync,detail) VALUES('youtube','YouTube','live',?,?)
ON CONFLICT(id) DO UPDATE SET status='live',last_sync=excluded.last_sync,detail=excluded.detail"""


def load_env():
    env = {}
    path = ROOT / ".env"
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def to_arg(value):
    if value is None:
        return {"type": "null"}
    if isinstance(value, int):
        return {"type": "integer", "value": str(value)}
    return {"type": "text", "value": str(value)}


def pipeline(url, token, statements, timeout=180, retries=4):
    body = {
        "requests": [
            {"type": "execute", "stmt": {"sql": sql, "args": [to_arg(v) for v in args]}}
            for sql, args in statements
        ] + [{"type": "close"}],
    }
    data = json.dumps(body).encode()
    payload = None
    for attempt in range(retries):
        request = urllib.request.Request(
            url,
            data=data,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.load(response)
            break
        except (urllib.error.URLError, http.client.RemoteDisconnected,
                ConnectionError, TimeoutError, OSError) as error:
            if attempt == retries - 1:
                raise
            wait = 5 * (2 ** attempt)
            print(f"      连接中断（{error}），{wait} 秒后重试…")
            time.sleep(wait)
    for result in payload.get("results") or []:
        if result.get("type") == "error":
            raise RuntimeError(result["error"]["message"])


def local_courses(db, course_id=""):
    sql = """SELECT c.id, COUNT(s.id) AS segments
             FROM courses c JOIN subtitles s ON s.course_id=c.id
             WHERE c.platform='YouTube'"""
    args = []
    if course_id:
        sql += " AND c.id=?"
        args.append(course_id)
    sql += " GROUP BY c.id ORDER BY c.id"
    return db.execute(sql, args).fetchall()


def turso_counts(url, token, course_ids):
    if not course_ids:
        return {}
    placeholders = ",".join("?" for _ in course_ids)
    statements = [(
        f"SELECT course_id,COUNT(*) AS segments FROM subtitles WHERE course_id IN ({placeholders}) GROUP BY course_id",
        list(course_ids),
    )]
    body = {
        "requests": [
            {"type": "execute", "stmt": {"sql": sql, "args": [to_arg(v) for v in args]}}
            for sql, args in statements
        ] + [{"type": "close"}],
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        payload = json.load(response)
    result = payload["results"][0]
    if result.get("type") == "error":
        raise RuntimeError(result["error"]["message"])
    data = result["response"]["result"]
    columns = [column["name"] for column in data["cols"]]
    course_index = columns.index("course_id")
    count_index = columns.index("segments")
    return {
        row[course_index].get("value"): int(row[count_index].get("value") or 0)
        for row in data["rows"]
    }


def local_rows(db, course_id):
    return db.execute(
        """SELECT id,video_id,text,start_ms,end_ms,source_url,transcript_type,transcript_model
           FROM subtitles WHERE course_id=? ORDER BY start_ms""",
        (course_id,),
    ).fetchall()


def build_inserts(course_id, rows):
    """生成多行 INSERT，减少 Turso 往返次数；每行字幕同时写 subtitles 和 FTS。"""
    subtitle_sql = INSERT_SUBTITLES + ",".join("(?,?,?,?,?,?,?,?,?)" for _ in rows)
    search_sql = INSERT_SEARCH + ",".join("(?,?,?,?,?,?)" for _ in rows)
    subtitle_args = []
    search_args = []
    for row in rows:
        subtitle_args.extend([
            int(row["id"]), course_id, row["video_id"] or "", row["text"],
            int(row["start_ms"] or 0), int(row["end_ms"] or 0), row["source_url"] or "",
            row["transcript_type"] or "platform", row["transcript_model"] or "",
        ])
        search_args.extend([
            int(row["id"]), row["text"], course_id, row["video_id"] or "",
            int(row["start_ms"] or 0), int(row["end_ms"] or 0),
        ])
    return [(subtitle_sql, subtitle_args), (search_sql, search_args)]


def sync_course(url, token, db, course_id, batch):
    rows = local_rows(db, course_id)
    pipeline(url, token, [(DELETE_SUBTITLES, [course_id]), (DELETE_SEARCH, [course_id])])
    written = 0
    size = max(1, batch)
    for start in range(0, len(rows), size):
        chunk = rows[start:start + size]
        pipeline(url, token, build_inserts(course_id, chunk))
        written += len(chunk)
    return written


def main():
    parser = argparse.ArgumentParser(description="同步 YouTube 字幕到 Turso")
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--course-id", default="", help="只同步指定课程")
    parser.add_argument("--batch", type=int, default=50, help="每个 INSERT 包含的字幕行数")
    parser.add_argument("--force", action="store_true", help="即使条数一致也重新同步")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    db = sqlite3.connect(args.db)
    db.row_factory = sqlite3.Row
    courses = local_courses(db, args.course_id)
    if not courses:
        print("本地没有 YouTube 字幕，请先运行 scripts/backfill_youtube_subtitles.py")
        return 1

    env = load_env()
    base = (os.environ.get("TURSO_URL") or os.environ.get("TURSO_LIBSQL_URL")
            or env.get("TURSO_LIBSQL_URL") or env.get("TURSO_URL") or "").strip()
    token = token_from_env(env)
    if not base or not token:
        print("缺少 TURSO_LIBSQL_URL / TURSO_URL 与 TURSO_TOKEN", file=sys.stderr)
        return 1
    url = base.replace("libsql://", "https://").rstrip("/") + "/v2/pipeline"

    ids = [course["id"] for course in courses]
    remote = turso_counts(url, token, ids)
    matched = {course["id"] for course in courses
               if remote.get(course["id"], 0) == int(course["segments"] or 0)}
    pending = courses if args.force else [
        course for course in courses if course["id"] not in matched
    ]

    print(f"本地 {len(courses)} 门课程，Turso 已有 {len(matched)} 门，待同步 {len(pending)} 门")
    if args.dry_run:
        for course in pending[:10]:
            print(f"  {course['id']}  本地 {course['segments']} 条，Turso {remote.get(course['id'], 0)} 条")
        print("dry-run：未写入 Turso")
        return 0

    total = 0
    for index, course in enumerate(pending, start=1):
        written = sync_course(url, token, db, course["id"], max(2, args.batch))
        total += written
        print(f"  [{index}/{len(pending)}] {course['id']}  {written:,} 条")

    stats = db.execute(
        """SELECT COUNT(DISTINCT s.course_id) AS videos, COUNT(*) AS segments
           FROM subtitles s JOIN courses c ON c.id=s.course_id
           WHERE c.platform='YouTube'"""
    ).fetchone()
    detail = f"已索引 {stats['videos']} 个视频，{stats['segments']} 条字幕"
    pipeline(url, token, [(UPSERT_SOURCE, [datetime.now(timezone.utc).isoformat(), detail])])
    db.close()

    print(f"已同步 {total:,} 条字幕（{len(pending)} 门课程）到 Turso；{detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
