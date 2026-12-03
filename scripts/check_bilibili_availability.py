#!/usr/bin/env python3
"""检测 B站课程可用性，并刷新分P映射（幂等，只写本地库）。

判定规则：
- 接口返回 code 非 0：-404 / 62002 记为 missing，-403 / 62004 / 62012 记为 private
- 接口正常但稿件 state 非 0：记为 private
- 正常时对比 `course_videos`：新分P补映射并置 available=1，
  消失的分P置 available=0（字幕保留，检索层会跳过）

可用性写入 `courses.availability` / `availability_checked_at` / `availability_detail`，
取值 unknown / ok / missing / private。missing 与 private 不再进入检索结果。

用法：
    python3 scripts/check_bilibili_availability.py --dry-run
    python3 scripts/check_bilibili_availability.py
    python3 scripts/check_bilibili_availability.py --limit 20 --offset 20
    python3 scripts/check_bilibili_availability.py --course-id <课程ID> --json
"""

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scripts.server as server  # noqa: E402
from scripts.ingest_bilibili import make_session  # noqa: E402

VIEW_API = "https://api.bilibili.com/x/web-interface/view?bvid={}"
BVID_RE = re.compile(r"/video/(BV[0-9A-Za-z]+)")

MISSING_CODES = {-404, 62002}
RESTRICTED_CODES = {-403, 62004, 62012}


def bilibili_courses(db, course_id="", limit=0, offset=0):
    sql = "SELECT id,title,url FROM courses WHERE platform='B站公开课'"
    args = []
    if course_id:
        sql += " AND id=?"
        args.append(course_id)
    sql += " ORDER BY id LIMIT ? OFFSET ?"
    args.extend([int(limit) if limit else -1, max(0, int(offset))])
    return db.execute(sql, args).fetchall()


def bvid_from_url(url):
    match = BVID_RE.search(url or "")
    return match.group(1) if match else ""


def probe(session, bvid):
    """返回 (payload, error)；网络或 JSON 失败时 payload 为 None。"""
    try:
        return session.get(VIEW_API.format(bvid), timeout=20).json(), ""
    except Exception as error:  # requests / JSON 解析异常统一按检查失败处理
        return None, f"{type(error).__name__}: {error}"


def classify_probe(payload):
    """把 view 接口响应归一成 (availability, detail)。"""
    code = payload.get("code")
    message = str(payload.get("message") or "").strip()
    data = payload.get("data") or {}
    if code != 0:
        detail = f"code={code} {message}".strip()
        if code in MISSING_CODES:
            return "missing", detail
        if code in RESTRICTED_CODES:
            return "private", detail
        return "unknown", detail
    try:
        state = int(data.get("state") or 0)
    except (TypeError, ValueError):
        state = 0
    if state != 0:
        return "private", f"state={state}"
    if not (data.get("pages") or []):
        return "unknown", "empty pages"
    return "ok", ""


def parts_from_payload(payload, bvid):
    """返回 {video_id: (page_index, part_title)}。"""
    pages = (payload.get("data") or {}).get("pages") or []
    parts = {}
    for index, page in enumerate(pages, start=1):
        cid = page.get("cid")
        if not cid:
            continue
        try:
            page_index = int(page.get("page") or index)
        except (TypeError, ValueError):
            page_index = index
        title = re.sub(r"<[^>]+>", "", page.get("part") or "").strip()
        parts[f"{bvid}-{cid}"] = (page_index, title)
    return parts


def existing_parts(db, course_id):
    rows = db.execute(
        "SELECT video_id,page_index,part_title FROM course_videos WHERE course_id=?",
        (course_id,),
    ).fetchall()
    return {row["video_id"]: (int(row["page_index"] or 1), row["part_title"] or "") for row in rows}


def diff_parts(existing, current):
    """返回 (added, removed, moved)。"""
    added = sorted(set(current) - set(existing))
    removed = sorted(set(existing) - set(current))
    moved = sorted(video_id for video_id in set(current) & set(existing)
                   if current[video_id] != existing[video_id])
    return added, removed, moved


def apply_check(db, course_id, availability, detail, checked_at, current=None, removed=()):
    """写入课程可用性与分P状态；removed 只置 available=0，不删字幕。"""
    db.execute(
        """UPDATE courses SET availability=?,availability_checked_at=?,availability_detail=?
           WHERE id=?""",
        (availability, checked_at, detail, course_id),
    )
    for video_id, (page_index, part_title) in (current or {}).items():
        db.execute(
            """INSERT INTO course_videos(course_id,video_id,page_index,part_title,available)
               VALUES(?,?,?,?,1)
               ON CONFLICT(course_id,video_id) DO UPDATE SET
                   page_index=excluded.page_index, part_title=excluded.part_title,
                   available=1""",
            (course_id, video_id, page_index, part_title),
        )
    for video_id in removed:
        db.execute(
            "UPDATE course_videos SET available=0 WHERE course_id=? AND video_id=?",
            (course_id, video_id),
        )
    db.commit()


def main():
    parser = argparse.ArgumentParser(description="检测 B站课程可用性")
    parser.add_argument("--course-id", default="", help="只检查指定课程 ID")
    parser.add_argument("--limit", type=int, default=0, help="本次最多检查几门（0 = 全部）")
    parser.add_argument("--offset", type=int, default=0, help="从第几门开始（分批检查）")
    parser.add_argument("--sleep", type=float, default=0.6, help="每门课程之间的等待秒数")
    parser.add_argument("--dry-run", action="store_true", help="只检测，不写数据库")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出报告")
    args = parser.parse_args()

    session = make_session()
    checked_at = datetime.now(timezone.utc).isoformat()
    results = []
    failures = []
    summary = {"ok": 0, "missing": 0, "private": 0, "unknown": 0,
               "added_parts": 0, "removed_parts": 0, "moved_parts": 0}

    with server.connect() as db:
        courses = bilibili_courses(db, args.course_id, args.limit, args.offset)
        if not courses:
            print("没有需要检查的 B站课程。", file=sys.stderr if args.json else sys.stdout)
            return 0

        for index, course in enumerate(courses, start=1):
            bvid = bvid_from_url(course["url"])
            if not bvid:
                failures.append((course["id"], "URL 里没有 BV 号"))
                results.append({"course_id": course["id"], "title": course["title"],
                                "status": "error", "detail": "no bvid"})
                continue

            payload, error = probe(session, bvid)
            if payload is None:
                failures.append((course["id"], error))
                results.append({"course_id": course["id"], "title": course["title"],
                                "status": "error", "detail": error})
                if not args.json:
                    print(f"  ! [{index}/{len(courses)}] {course['title'][:40]}  检查失败：{error}")
                time.sleep(args.sleep)
                continue

            availability, detail = classify_probe(payload)
            current = parts_from_payload(payload, bvid) if availability == "ok" else {}
            existing = existing_parts(db, course["id"])
            added, removed, moved = diff_parts(existing, current) if current else ([], [], [])
            if availability == "ok":
                detail = f"pages={len(current)}"
                if added or removed or moved:
                    detail += f"; +{len(added)} -{len(removed)} ~{len(moved)}"

            if not args.dry_run:
                apply_check(db, course["id"], availability, detail, checked_at,
                            current, removed)

            summary[availability] += 1
            summary["added_parts"] += len(added)
            summary["removed_parts"] += len(removed)
            summary["moved_parts"] += len(moved)
            results.append({
                "course_id": course["id"],
                "title": course["title"],
                "status": availability,
                "detail": detail,
                "added_parts": len(added),
                "removed_parts": len(removed),
                "moved_parts": len(moved),
            })
            if not args.json:
                mark = {"ok": "✓", "missing": "✗", "private": "✗", "unknown": "?"}[availability]
                print(f"  {mark} [{index}/{len(courses)}] {course['title'][:40]}  {detail}")
            time.sleep(args.sleep)

    if args.json:
        print(json.dumps({
            "checked_at": checked_at,
            "dry_run": args.dry_run,
            "checked": len(results),
            "summary": summary,
            "results": results,
            "failures": [{"course_id": cid, "detail": detail} for cid, detail in failures],
        }, ensure_ascii=False, indent=2))
    else:
        print(f"\n完成：检查 {len(results)} 门；ok {summary['ok']}、missing {summary['missing']}、"
              f"private {summary['private']}、unknown {summary['unknown']}；"
              f"分P +{summary['added_parts']} -{summary['removed_parts']} ~{summary['moved_parts']}")
        if args.dry_run:
            print("dry-run：未写入数据库")
        if failures:
            print(f"检查失败 {len(failures)} 门：")
            for course_id, detail in failures:
                print(f"  - {course_id}: {detail}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
