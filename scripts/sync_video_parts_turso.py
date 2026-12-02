#!/usr/bin/env python3
"""把本地 `course_videos` 分P映射同步到 Turso（幂等，不重导整库）。

先运行 `scripts/backfill_bilibili_parts.py` 生成本地映射，再执行本脚本。

用法：
    python3 scripts/sync_video_parts_turso.py
    python3 scripts/sync_video_parts_turso.py --dry-run
    python3 scripts/sync_video_parts_turso.py --course-id <课程ID>
"""

import argparse
import json
import os
import sqlite3
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS course_videos (
    course_id TEXT NOT NULL,
    video_id TEXT NOT NULL,
    page_index INTEGER NOT NULL DEFAULT 1,
    part_title TEXT DEFAULT '',
    PRIMARY KEY (course_id, video_id),
    FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
)
"""

CREATE_INDEX_SQL = "CREATE INDEX IF NOT EXISTS course_videos_course ON course_videos(course_id)"

UPSERT_SQL = """
INSERT INTO course_videos(course_id,video_id,page_index,part_title)
VALUES(?,?,?,?)
ON CONFLICT(course_id,video_id) DO UPDATE SET
    page_index=excluded.page_index, part_title=excluded.part_title
"""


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


def pipeline(url, token, statements):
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
    for result in payload.get("results") or []:
        if result.get("type") == "error":
            raise RuntimeError(result["error"]["message"])


def local_rows(db_path, course_id=""):
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    if course_id:
        rows = db.execute(
            "SELECT course_id,video_id,page_index,part_title FROM course_videos WHERE course_id=?",
            (course_id,)).fetchall()
    else:
        rows = db.execute(
            "SELECT course_id,video_id,page_index,part_title FROM course_videos").fetchall()
    db.close()
    return rows


def main():
    parser = argparse.ArgumentParser(description="同步 B站分P映射到 Turso")
    parser.add_argument("--db", default=str(ROOT / "data" / "courses_catalog.db"))
    parser.add_argument("--course-id", default="", help="只同步指定课程")
    parser.add_argument("--batch", type=int, default=20)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    rows = local_rows(args.db, args.course_id)
    if not rows:
        print("本地没有 course_videos 记录，请先运行 scripts/backfill_bilibili_parts.py")
        return 1

    env = load_env()
    base = (os.environ.get("TURSO_URL") or os.environ.get("TURSO_LIBSQL_URL")
            or env.get("TURSO_LIBSQL_URL") or env.get("TURSO_URL") or "").strip()
    token = (os.environ.get("TURSO_TOKEN") or env.get("TURSO_TOKEN") or "").strip()
    if not base or not token:
        print("缺少 TURSO_LIBSQL_URL / TURSO_URL 与 TURSO_TOKEN", file=sys.stderr)
        return 1
    url = base.replace("libsql://", "https://").rstrip("/") + "/v2/pipeline"

    print(f"待同步 {len(rows):,} 条分P映射")
    if args.dry_run:
        for row in rows[:5]:
            print("  ", dict(row))
        print("dry-run：未写入 Turso")
        return 0

    pipeline(url, token, [(CREATE_SQL, []), (CREATE_INDEX_SQL, [])])
    batch = []
    written = 0
    for row in rows:
        batch.append((UPSERT_SQL, [row["course_id"], row["video_id"],
                                   int(row["page_index"]), row["part_title"] or ""]))
        if len(batch) >= max(1, args.batch):
            pipeline(url, token, batch)
            written += len(batch)
            batch = []
    if batch:
        pipeline(url, token, batch)
        written += len(batch)
    print(f"已同步 {written:,} 条分P映射到 Turso")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
