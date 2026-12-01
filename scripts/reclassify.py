#!/usr/bin/env python3
"""按最新的 taxonomy 规则重新分类未分类课程。

用法：
    python3 scripts/reclassify.py --dry-run   # 只预览
    python3 scripts/reclassify.py             # 写回数据库
"""

import argparse
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from taxonomy import classify_course  # noqa: E402

try:
    import config as cfg

    DB_PATH = Path(cfg.DB_PATH)
except ImportError:
    DB_PATH = ROOT / "data" / "courses_catalog.db"


def main():
    parser = argparse.ArgumentParser(description="重新分类未分类课程")
    parser.add_argument("--dry-run", action="store_true", help="只预览，不写库")
    args = parser.parse_args()

    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    rows = db.execute(
        "SELECT id,title,subcategory FROM courses WHERE subcategory='' OR subcategory='其他/待分类'"
    ).fetchall()

    changes = []
    for row in rows:
        category, subcategory = classify_course(row["title"])
        if subcategory != "其他/待分类":
            changes.append((category, subcategory, row["id"], row["title"]))

    print(f"待分类 {len(rows)} 门，可归类 {len(changes)} 门")
    for (category, subcategory), count in Counter(
            (c, s) for c, s, *_ in changes).most_common():
        print(f"  {category} / {subcategory}: {count}")

    remaining = [row["title"] for row in rows
                 if row["id"] not in {change[2] for change in changes}]
    if remaining:
        print(f"仍无法归类 {len(remaining)} 门：")
        for title in remaining:
            print("  -", title)

    if args.dry_run:
        print("\n--dry-run：未写入数据库")
        return

    db.executemany(
        "UPDATE courses SET category=?, subcategory=? WHERE id=?",
        [(category, subcategory, course_id) for category, subcategory, course_id, _ in changes],
    )
    db.commit()
    db.close()
    print(f"\n已更新 {len(changes)} 门课程")


if __name__ == "__main__":
    main()
