#!/usr/bin/env python3
"""把本地 SQLite 语料库导出成 Turso（libSQL）可导入的 SQL 分片。

设计要点：
- schema 直接从本地库的 sqlite_master 读取，避免和 server.py 漂移
- FTS5 影子表不导出，改为导入后按 rowid 区间重建，避免直接写 shadow table
- 每个文件里的语句用 sqlite3.complete_statement 可安全切分（文本里可能有换行/分号）

用法：
    python3 scripts/export_for_turso.py --out data/turso
    python3 scripts/export_for_turso.py --out /tmp/turso_sample --max-rows 20000
"""

import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FTS_TABLE = "subtitle_search"
# FTS5 的影子表不能直接写，导入后重建
SHADOW_SUFFIXES = ("_data", "_idx", "_content", "_docsize", "_config")

# 会话不导出：迁移后重新登录即可，避免把线上 session 带到新库
EXCLUDE_TABLES = {"user_sessions"}

# 导出顺序：被引用的表在前
TABLE_ORDER = [
    "users",
    "courses",
    "sources",
    "course_videos",
    "subtitles",
    "course_ratings",
    "user_sessions",
    "user_api_keys",
    "usage_events",
    "access_applications",
]


def quote(value):
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, bytes):
        return "X'" + value.hex() + "'"
    return "'" + str(value).replace("'", "''") + "'"


def read_schema(db):
    """读取建表/索引语句，过滤 FTS 影子表与自动索引。"""
    skip = {FTS_TABLE + suffix for suffix in SHADOW_SUFFIXES}
    rows = db.execute(
        "SELECT type, name, sql FROM sqlite_master "
        "WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' ORDER BY "
        "CASE type WHEN 'table' THEN 0 WHEN 'index' THEN 1 ELSE 2 END, name"
    ).fetchall()
    tables, indexes, others = [], [], []
    for kind, name, sql in rows:
        if name in skip:
            continue
        if kind == "table":
            tables.append(sql)
        elif kind == "index":
            indexes.append(sql)
        else:
            others.append(sql)
    return tables, indexes, others


def table_columns(db, table):
    return [row[1] for row in db.execute(f'PRAGMA table_info("{table}")')]


def dump_table(db, table, out_dir, prefix, max_rows, rows_per_statement):
    columns = table_columns(db, table)
    if not columns:
        return 0, []
    col_sql = ",".join(f'"{name}"' for name in columns)
    query = f'SELECT * FROM "{table}"'
    if table == "subtitles":
        query += " ORDER BY rowid"
    if max_rows:
        query += f" LIMIT {int(max_rows)}"

    files, written, batch = [], 0, []
    seq = 0

    def flush():
        nonlocal seq, batch
        if not batch:
            return
        seq += 1
        path = out_dir / f"{prefix}-{seq:04d}.sql"
        path.write_text(
            f"INSERT INTO \"{table}\" ({col_sql}) VALUES\n" + ",\n".join(batch) + ";\n",
            encoding="utf-8")
        files.append(path)
        batch = []

    for row in db.execute(query):
        batch.append("(" + ",".join(quote(value) for value in row) + ")")
        written += 1
        if len(batch) >= rows_per_statement:
            flush()
    flush()
    return written, files


def dump_fts_rebuild(db, out_dir, max_rows, rows_per_statement):
    """导入 subtitles 后，按 rowid 区间重建 FTS5 索引。"""
    files = []
    seq = 0
    start = db.execute("SELECT min(rowid) FROM subtitles").fetchone()[0]
    end = db.execute("SELECT max(rowid) FROM subtitles").fetchone()[0]
    if start is None:
        return files
    if max_rows:
        end = start + int(max_rows)
    cursor = start
    while cursor <= end:
        upper = cursor + rows_per_statement - 1
        seq += 1
        path = out_dir / f"90-fts-{seq:04d}.sql"
        path.write_text(
            "INSERT INTO subtitle_search(rowid,text,course_id,video_id,start_ms,end_ms)\n"
            "SELECT rowid,text,course_id,video_id,start_ms,end_ms FROM subtitles\n"
            f"WHERE rowid BETWEEN {cursor} AND {upper};\n",
            encoding="utf-8")
        files.append(path)
        cursor = upper + 1
    return files


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(ROOT / "data" / "courses_catalog.db"))
    parser.add_argument("--out", default=str(ROOT / "data" / "turso"))
    parser.add_argument("--rows-per-statement", type=int, default=500)
    parser.add_argument("--fts-chunk", type=int, default=10000)
    parser.add_argument("--max-rows", type=int, default=0, help="每张表最多导出多少行（本地验证用）")
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.sql"):
        old.unlink()

    db = sqlite3.connect(args.db)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=30000")

    tables, indexes, others = read_schema(db)
    schema_path = out_dir / "00-schema.sql"
    header = f"-- generated {datetime.now(timezone.utc).isoformat()}\nPRAGMA foreign_keys=OFF;\n"
    schema_path.write_text(header + ";\n".join(tables + indexes + others) + ";\n", encoding="utf-8")
    print(f"schema: {len(tables)} 张表 / {len(indexes)} 个索引 → {schema_path.name}")

    total = 0
    for order, table in enumerate(TABLE_ORDER):
        if table == FTS_TABLE or table in EXCLUDE_TABLES:
            continue
        prefix = f"{10 + order * 10:02d}-{table}"
        written, files = dump_table(db, table, out_dir, prefix, args.max_rows,
                                    args.rows_per_statement)
        total += written
        print(f"{table}: {written:,} 行 → {len(files)} 个文件")

    fts_files = dump_fts_rebuild(db, out_dir, args.max_rows, args.fts_chunk)
    print(f"FTS 重建语句: {len(fts_files)} 个文件（导入 subtitles 后执行）")

    size = sum(path.stat().st_size for path in out_dir.glob("*.sql"))
    print(f"合计 {total:,} 行，{len(list(out_dir.glob('*.sql')))} 个文件，{size / 1048576:.1f} MB")
    print(f"输出目录：{out_dir}")


if __name__ == "__main__":
    main()
