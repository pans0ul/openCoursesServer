#!/usr/bin/env python3
"""
去重脚本：删除相同课程（完全相同标题、相同导师+高相似、URL相同）
运行：python3 scripts/dedup.py           # 预览
      python3 scripts/dedup.py --apply   # 实际删除
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.server import connect


def normalize(s):
    s = re.sub(r"【[^】]*】", "", s)
    s = re.sub(r"\([^)]*\)", "", s)
    s = re.sub(r"（[^）]*）", "", s)
    s = re.sub(r"[^\u4e00-\u9fff a-zA-Z0-9]", " ", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def title_similarity(a, b):
    na, nb = normalize(a), normalize(b)
    if na == nb:
        return 1.0
    wa, wb = set(na.split()), set(nb.split())
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def find_duplicates(db):
    courses = [dict(r) for r in db.execute(
        "SELECT id, platform, title, teacher, url, updated_at FROM courses ORDER BY title"
    )]
    to_delete = set()

    for i, a in enumerate(courses):
        if a["id"] in to_delete:
            continue
        group = [a]
        for j, b in enumerate(courses):
            if i >= j or b["id"] in to_delete:
                continue
            na, nb   = normalize(a["title"]), normalize(b["title"])
            sim      = title_similarity(a["title"], b["title"])
            same_url = a["url"] == b["url"]
            exact    = (na == nb)
            # 同平台 + 标题极高相似（≥0.82）
            same_plat_sim = (a["platform"] == b["platform"] and sim >= 0.82)
            # 同导师（非空）+ 高相似（≥0.75）
            ta, tb = (a["teacher"] or "").strip(), (b["teacher"] or "").strip()
            same_teach_sim = (ta and ta == tb and sim >= 0.75)

            if exact or same_url or same_plat_sim or same_teach_sim:
                group.append(b)

        if len(group) > 1:
            def score(c):
                n = db.execute(
                    "SELECT count(*) FROM subtitles WHERE course_id=?", (c["id"],)
                ).fetchone()[0]
                return (n, c.get("updated_at", ""))
            group.sort(key=score, reverse=True)
            keep = group[0]
            for dup in group[1:]:
                to_delete.add(dup["id"])
            n_keep = db.execute(
                "SELECT count(*) FROM subtitles WHERE course_id=?", (keep["id"],)
            ).fetchone()[0]
            print(f"  保留 ({n_keep}条字幕): [{keep['platform']}] {keep['title'][:50]}")
            for dup in group[1:]:
                n = db.execute(
                    "SELECT count(*) FROM subtitles WHERE course_id=?", (dup["id"],)
                ).fetchone()[0]
                print(f"  删除 ({n}条字幕): [{dup['platform']}] {dup['title'][:50]}")

    return list(to_delete)


def dedup(dry_run=True):
    with connect() as db:
        before = db.execute("SELECT count(*) FROM courses").fetchone()[0]
        print(f"当前课程数：{before}\n分析重复…\n")
        to_delete = find_duplicates(db)
        if not to_delete:
            print("没有发现重复课程。")
            return
        print(f"\n共发现 {len(to_delete)} 条重复")
        if dry_run:
            print("[预览模式] 加 --apply 执行删除")
            return
        for cid in to_delete:
            db.execute("DELETE FROM subtitle_search WHERE course_id=?", (cid,))
            db.execute("DELETE FROM subtitles WHERE course_id=?", (cid,))
            db.execute("DELETE FROM courses WHERE id=?", (cid,))
        after = db.execute("SELECT count(*) FROM courses").fetchone()[0]
        print(f"删除完成：{before} → {after}（删除 {before - after} 条）")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="实际执行删除")
    args = parser.parse_args()
    dedup(dry_run=not args.apply)
