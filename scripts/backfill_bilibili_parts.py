#!/usr/bin/env python3
"""补齐已收录 B站课程的分P映射（幂等）。

搜索字幕命中后要跳到正确的分P，`course_videos` 需要记录
`video_id`（BV号-cid）对应的 `page_index` 与 `part_title`。
旧库没有这些数据时运行本脚本；重新抓取字幕时 `ingest_bilibili.py`
会自动写入。

用法：
    python3 scripts/backfill_bilibili_parts.py
    python3 scripts/backfill_bilibili_parts.py --bvid BV1nJ411V7bd
    python3 scripts/backfill_bilibili_parts.py --dry-run
"""

import argparse
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import scripts.server as server
from scripts.ingest_bilibili import make_session, video_info


def bilibili_courses(db):
    rows = db.execute(
        "SELECT id,url FROM courses WHERE platform='B站公开课' ORDER BY id").fetchall()
    courses = []
    for row in rows:
        match = re.search(r"/video/(BV[0-9A-Za-z]+)", row["url"] or "")
        if match:
            courses.append((row["id"], match.group(1)))
    return courses


def main():
    parser = argparse.ArgumentParser(description="补齐 B站分P映射")
    parser.add_argument("--bvid", action="append", help="只处理指定 BV 号，可重复")
    parser.add_argument("--dry-run", action="store_true", help="只打印，不写数据库")
    args = parser.parse_args()

    wanted = {bvid for bvid in (args.bvid or [])}
    session = make_session()
    updated_courses = updated_parts = failed = 0

    with server.connect() as db:
        courses = bilibili_courses(db)
        for course_id, bvid in courses:
            if wanted and bvid not in wanted:
                continue
            try:
                info = video_info(session, bvid)
                if not info:
                    print(f"  跳过 {bvid}：获取视频信息失败")
                    failed += 1
                    continue
                _title, _owner, _category, _cover_url, pages, _statistics = info
                if args.dry_run:
                    print(f"  [dry-run] {bvid}  {len(pages)}P")
                else:
                    db.execute("DELETE FROM course_videos WHERE course_id=?", (course_id,))
                    store_parts(db, course_id, bvid, pages)
                    db.commit()
                updated_courses += 1
                updated_parts += len(pages)
                print(f"  ✓ {bvid}  {len(pages)}P")
            except Exception as exc:
                print(f"  失败 {bvid}: {type(exc).__name__}: {exc}")
                failed += 1
            time.sleep(0.6)

    if args.dry_run:
        print(f"\n完成（dry-run）：{updated_courses} 门课程，{updated_parts} 个分P")
    else:
        print(f"\n完成：{updated_courses} 门课程，{updated_parts} 个分P，失败 {failed} 个")
    return 1 if failed else 0


def store_parts(db, course_id, bvid, pages):
    for page_index, page_cid, part_title in pages:
        db.execute("""
            INSERT INTO course_videos(course_id,video_id,page_index,part_title,available)
            VALUES(?,?,?,?,1)
            ON CONFLICT(course_id,video_id) DO UPDATE SET
                page_index=excluded.page_index, part_title=excluded.part_title,
                available=1
        """, (course_id, f"{bvid}-{page_cid}", page_index, part_title))


if __name__ == "__main__":
    raise SystemExit(main())
