#!/usr/bin/env python3
"""清理重复字幕，并同步删除对应的 FTS5 索引行。

重复定义：同一 course_id + video_id + start_ms + text 只保留 rowid 最小的一条。
历史数据里 subtitles 与 subtitle_search 的 rowid 一一对应（同一顺序插入），
脚本会先校验这一前提，不成立时直接退出，避免删错索引。

用法：
    python3 scripts/dedupe_subtitles.py --dry-run
    python3 scripts/dedupe_subtitles.py
"""

import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    import config as cfg
    DB_PATH = cfg.DB_PATH
except ImportError:
    import os
    DB_PATH = Path(os.environ.get("OPENCOURSESSERVER_DB", ROOT / "data" / "courses_catalog.db"))

BATCH = 5000

DUP_SQL = """
    SELECT rowid FROM subtitles
    WHERE rowid NOT IN (
        SELECT min(rowid) FROM subtitles
        GROUP BY course_id, video_id, start_ms, text
    )
"""


def rowids_aligned(db, sample=20000):
    """校验 FTS 与 subtitles 的 rowid 是否一一对应。"""
    queries = [
        ("head", f"SELECT count(*), sum(CASE WHEN f.text=s.text AND f.course_id=s.course_id THEN 1 ELSE 0 END) "
                 f"FROM subtitles s JOIN subtitle_search f ON f.rowid=s.rowid WHERE s.rowid<={sample}"),
        ("tail", "SELECT count(*), sum(CASE WHEN f.text=s.text AND f.course_id=s.course_id THEN 1 ELSE 0 END) "
                 "FROM subtitles s JOIN subtitle_search f ON f.rowid=s.rowid "
                 "WHERE s.rowid > (SELECT max(rowid)-{} FROM subtitles)".format(sample)),
    ]
    for name, sql in queries:
        total, matched = db.execute(sql).fetchone()
        if total != matched:
            raise SystemExit(f"rowid 未对齐（{name}: {matched}/{total}），已中止")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(DB_PATH))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    db = sqlite3.connect(args.db, timeout=60)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=60000")

    before = db.execute("SELECT count(*) FROM subtitles").fetchone()[0]
    duplicates = db.execute(f"SELECT count(*) FROM ({DUP_SQL})").fetchone()[0]
    print(f"字幕总数：{before:,} · 重复行：{duplicates:,} · 去重后：{before - duplicates:,}")
    if not duplicates:
        return
    if args.dry_run:
        print("dry-run：未做修改")
        return

    rowids_aligned(db)

    db.execute("CREATE TEMP TABLE dup_rowids(rowid INTEGER PRIMARY KEY)")
    db.execute(f"INSERT INTO dup_rowids {DUP_SQL}")
    db.commit()

    removed = 0
    while True:
        rows = [row[0] for row in db.execute(f"SELECT rowid FROM dup_rowids LIMIT {BATCH}")]
        if not rows:
            break
        marks = ",".join("?" for _ in rows)
        db.execute(f"DELETE FROM subtitle_search WHERE rowid IN ({marks})", rows)
        db.execute(f"DELETE FROM subtitles WHERE rowid IN ({marks})", rows)
        db.execute(f"DELETE FROM dup_rowids WHERE rowid IN ({marks})", rows)
        db.commit()
        removed += len(rows)
        print(f"  已删除 {removed:,}/{duplicates:,}", end="\r")

    remaining = db.execute("SELECT count(*) FROM subtitles").fetchone()[0]
    fts_total = db.execute("SELECT count(*) FROM subtitle_search").fetchone()[0]
    print(f"\n完成：字幕 {before:,} → {remaining:,}，FTS {fts_total:,}")

    if remaining != fts_total:
        raise SystemExit("字幕与 FTS 行数不一致，请用备份恢复后重试")

    # 刷新来源统计
    for source_id, platform in (("bilibili", "B站公开课"), ("youtube", "YouTube")):
        indexed = db.execute(
            "SELECT count(DISTINCT s.course_id) FROM subtitles s JOIN courses c ON c.id=s.course_id "
            "WHERE c.platform=?", (platform,)).fetchone()[0]
        subs = db.execute(
            "SELECT count(*) FROM subtitles s JOIN courses c ON c.id=s.course_id WHERE c.platform=?",
            (platform,)).fetchone()[0]
        if indexed:
            db.execute("UPDATE sources SET detail=?, last_sync=? WHERE id=?",
                       (f"已索引 {indexed} 个视频，{subs} 条字幕",
                        datetime.now(timezone.utc).isoformat(), source_id))
    db.commit()
    print(db.execute("PRAGMA quick_check").fetchone()[0])


if __name__ == "__main__":
    main()
