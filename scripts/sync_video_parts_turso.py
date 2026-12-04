#!/usr/bin/env python3
"""把本地 B站分P映射与可用性同步到 Turso（幂等，不重导整库）。

先运行 `scripts/backfill_bilibili_parts.py` 或
`scripts/check_bilibili_availability.py` 更新本地数据，再执行本脚本。

同步内容：
- `courses.availability` / `availability_checked_at` / `availability_detail`
- `course_videos` 全部分P（含 `available` 标记）
- `sources.bilibili` 的可用性摘要（仅当所有 B站课程都检查过）

用法：
    python3 scripts/sync_video_parts_turso.py
    python3 scripts/sync_video_parts_turso.py --dry-run
    python3 scripts/sync_video_parts_turso.py --course-id <课程ID>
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

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS course_videos (
    course_id TEXT NOT NULL,
    video_id TEXT NOT NULL,
    page_index INTEGER NOT NULL DEFAULT 1,
    part_title TEXT DEFAULT '',
    available INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (course_id, video_id),
    FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
)
"""

CREATE_INDEX_SQL = "CREATE INDEX IF NOT EXISTS course_videos_course ON course_videos(course_id)"

UPSERT_SQL = """
INSERT INTO course_videos(course_id,video_id,page_index,part_title,available)
VALUES(?,?,?,?,?)
ON CONFLICT(course_id,video_id) DO UPDATE SET
    page_index=excluded.page_index, part_title=excluded.part_title,
    available=excluded.available
"""

COURSE_UPDATE = """
UPDATE courses SET availability=?,availability_checked_at=?,availability_detail=?
WHERE id=?
"""

SOURCE_UPDATE = """
UPDATE sources SET detail=?,last_sync=? WHERE id='bilibili'
"""

COURSE_COLUMNS = {
    "availability": "TEXT DEFAULT 'unknown'",
    "availability_checked_at": "TEXT DEFAULT ''",
    "availability_detail": "TEXT DEFAULT ''",
}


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


def pipeline(url, token, statements, timeout=120, retries=3):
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


def fetch(url, token, sql):
    body = {
        "requests": [
            {"type": "execute", "stmt": {"sql": sql, "args": []}},
            {"type": "close"},
        ]
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.load(response)
    result = payload["results"][0]
    if result.get("type") == "error":
        raise RuntimeError(result["error"]["message"])
    data = result["response"]["result"]
    columns = [column["name"] for column in data["cols"]]
    return [dict(zip(columns, [cell.get("value") for cell in row])) for row in data["rows"]]


def ensure_remote_columns(url, token):
    """补齐 Turso 上新增的可用性字段（SQLite ADD COLUMN 不支持 IF NOT EXISTS）。

    结构本身由 migrations/turso/0004_video_parts.sql 管理；这里保留同样的补列，
    是为了让单独运行本脚本同步数据时不依赖迁移是否已经执行。
    """
    course_columns = {row["name"] for row in fetch(url, token, "PRAGMA table_info(courses)")}
    for name, definition in COURSE_COLUMNS.items():
        if name not in course_columns:
            pipeline(url, token, [(f"ALTER TABLE courses ADD COLUMN {name} {definition}", [])])
            print(f"已添加 courses.{name}")
    video_columns = {row["name"] for row in fetch(url, token, "PRAGMA table_info(course_videos)")}
    if "available" not in video_columns:
        pipeline(url, token, [
            ("ALTER TABLE course_videos ADD COLUMN available INTEGER NOT NULL DEFAULT 1", [])])
        print("已添加 course_videos.available")


def ensure_local_columns(db_path):
    db = sqlite3.connect(db_path)
    try:
        course_columns = [row[1] for row in db.execute("PRAGMA table_info(courses)")]
        for name, definition in COURSE_COLUMNS.items():
            if name not in course_columns:
                db.execute(f"ALTER TABLE courses ADD COLUMN {name} {definition}")
        video_columns = [row[1] for row in db.execute("PRAGMA table_info(course_videos)")]
        if "available" not in video_columns:
            db.execute("ALTER TABLE course_videos ADD COLUMN available INTEGER NOT NULL DEFAULT 1")
        db.commit()
    finally:
        db.close()


def local_rows(db_path, course_id=""):
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    try:
        sql = """SELECT course_id,video_id,page_index,part_title,COALESCE(available,1) AS available
                 FROM course_videos"""
        args = []
        if course_id:
            sql += " WHERE course_id=?"
            args.append(course_id)
        return db.execute(sql, args).fetchall()
    finally:
        db.close()


def local_course_states(db_path, course_id=""):
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    try:
        sql = """SELECT id,COALESCE(availability,'unknown') AS availability,
                        COALESCE(availability_checked_at,'') AS availability_checked_at,
                        COALESCE(availability_detail,'') AS availability_detail
                 FROM courses
                 WHERE platform='B站公开课' AND availability_checked_at!=''"""
        args = []
        if course_id:
            sql += " AND id=?"
            args.append(course_id)
        return db.execute(sql, args).fetchall()
    finally:
        db.close()


def local_source_detail(db_path):
    db = sqlite3.connect(db_path)
    try:
        videos, segments = db.execute(
            """SELECT count(DISTINCT s.course_id),count(*)
               FROM subtitles s JOIN courses c ON c.id=s.course_id
               WHERE c.platform='B站公开课'"""
        ).fetchone()
        total = db.execute(
            "SELECT count(*) FROM courses WHERE platform='B站公开课'").fetchone()[0]
        checked = db.execute(
            """SELECT count(*) FROM courses WHERE platform='B站公开课'
               AND availability_checked_at!=''""").fetchone()[0]
        available = db.execute(
            """SELECT count(*) FROM courses WHERE platform='B站公开课'
               AND COALESCE(availability,'unknown')='ok'""").fetchone()[0]
        inactive = db.execute(
            """SELECT count(*) FROM courses WHERE platform='B站公开课'
               AND COALESCE(availability,'unknown') IN ('missing','private')""").fetchone()[0]
    finally:
        db.close()
    detail = f"已索引 {videos} 个视频，{segments} 条字幕"
    if total and checked == total:
        detail += f"；可用 {available} 门，失效 {inactive} 门"
    return detail


def main():
    parser = argparse.ArgumentParser(description="同步 B站分P映射与可用性到 Turso")
    parser.add_argument("--db", default=str(ROOT / "data" / "courses_catalog.db"))
    parser.add_argument("--course-id", default="", help="只同步指定课程")
    parser.add_argument("--batch", type=int, default=100, help="每个请求包含的分P条数")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    ensure_local_columns(args.db)
    rows = local_rows(args.db, args.course_id)
    states = local_course_states(args.db, args.course_id)
    if not rows and not states:
        print("本地没有 course_videos 记录或可用性结果，请先运行 "
              "scripts/backfill_bilibili_parts.py / scripts/check_bilibili_availability.py")
        return 1

    env = load_env()
    base = (os.environ.get("TURSO_URL") or os.environ.get("TURSO_LIBSQL_URL")
            or env.get("TURSO_LIBSQL_URL") or env.get("TURSO_URL") or "").strip()
    token = token_from_env(env)
    if not base or not token:
        print("缺少 TURSO_LIBSQL_URL / TURSO_URL 与 TURSO_TOKEN", file=sys.stderr)
        return 1
    url = base.replace("libsql://", "https://").rstrip("/") + "/v2/pipeline"

    inactive = sum(1 for state in states if state["availability"] in ("missing", "private"))
    detail = local_source_detail(args.db)
    print(f"待同步 {len(states):,} 门课程可用性、{len(rows):,} 条分P映射"
          f"（其中失效课程 {inactive} 门）")
    if args.dry_run:
        for state in states[:5]:
            print("  ", dict(state))
        for row in rows[:5]:
            print("  ", dict(row))
        print(f"来源摘要：{detail}")
        print("dry-run：未写入 Turso")
        return 0

    pipeline(url, token, [(CREATE_SQL, []), (CREATE_INDEX_SQL, [])])
    ensure_remote_columns(url, token)

    for start in range(0, len(states), 50):
        chunk = states[start:start + 50]
        pipeline(url, token, [
            (COURSE_UPDATE, [state["availability"], state["availability_checked_at"],
                             state["availability_detail"], state["id"]])
            for state in chunk
        ])

    batch = []
    written = 0
    for row in rows:
        batch.append((UPSERT_SQL, [row["course_id"], row["video_id"],
                                   int(row["page_index"]), row["part_title"] or "",
                                   int(row["available"] or 1)]))
        if len(batch) >= max(1, args.batch):
            pipeline(url, token, batch)
            written += len(batch)
            batch = []
    if batch:
        pipeline(url, token, batch)
        written += len(batch)

    pipeline(url, token, [(SOURCE_UPDATE, [
        detail, datetime.now(timezone.utc).isoformat()])])

    print(f"已同步 {len(states):,} 门课程可用性、{written:,} 条分P映射到 Turso")
    print(f"来源摘要：{detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
