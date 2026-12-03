#!/usr/bin/env python3
"""
B站公开课字幕爬取适配器
- 通过关键词搜索公开课视频，或直接指定 BV 号 / 合集 ID
- 获取视频 CC 字幕（含时间戳），写入 subtitle_search 表
- 跳转链接：https://www.bilibili.com/video/BVxxx?p=分P&t=秒数

字幕接口说明：
  B站 CC 字幕需要登录态。请将自己账号的 SESSDATA Cookie 设置为环境变量：
      export BILIBILI_SESSDATA=你的SESSDATA值
  获取方式：浏览器登录 bilibili.com → F12 → Application → Cookies → 复制 SESSDATA 的值

用法：
    python3 scripts/ingest_bilibili.py --search "线性代数 公开课" --max 20
    python3 scripts/ingest_bilibili.py --bvids BV1xx411c7mQ BV1yy411d7Rz
    python3 scripts/ingest_bilibili.py --series 1234567          # 合集 media_id
    python3 scripts/ingest_bilibili.py --check-auth              # 检查登录态是否有效
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.server import connect, course_type_for
from taxonomy import classify_course, classics_tags

# 自动加载 .env 文件
def _load_env():
    env_path = ROOT / ".env"
    if not os.path.exists(env_path):
        return
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip()
            if k and v and k not in os.environ:
                os.environ[k] = v

_load_env()

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


# ── Session 初始化（含访客/登录 Cookie）────────────────────────────────────────

def make_session():
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA,
        "Referer": "https://www.bilibili.com/",
        "Accept": "application/json, text/plain, */*",
    })
    # 先获取访客 buvid
    try:
        s.get("https://www.bilibili.com/", timeout=15)
        fp = s.get("https://api.bilibili.com/x/frontend/finger/spi", timeout=10).json()
        s.cookies.set("buvid3", fp["data"]["b_3"])
        s.cookies.set("buvid4", fp["data"]["b_4"])
    except Exception as e:
        print(f"  [警告] 获取访客Cookie失败: {e}")

    # 如果配置了 SESSDATA，注入登录 Cookie
    sessdata = os.environ.get("BILIBILI_SESSDATA", "").strip()
    if sessdata:
        s.cookies.set("SESSDATA", sessdata, domain=".bilibili.com")
        print("  [已使用 BILIBILI_SESSDATA 登录态]")
    else:
        print("  [提示] 未设置 BILIBILI_SESSDATA，字幕可能为空。")
        print("         设置方式：export BILIBILI_SESSDATA=你的Cookie值")
    return s


def check_auth(s):
    """检查当前登录状态"""
    r = s.get("https://api.bilibili.com/x/web-interface/nav", timeout=15).json()
    if r.get("code") == 0 and r["data"].get("isLogin"):
        uname = r["data"].get("uname", "")
        print(f"  ✓ 已登录，用户名：{uname}")
        return True
    else:
        print("  ✗ 未登录（访客模式），字幕接口会返回空列表")
        return False


# ── 视频信息 ────────────────────────────────────────────────────────────────

def video_info(s, bvid):
    """返回视频元数据、分P列表和公开统计，或 None。"""
    r = s.get(f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}", timeout=20).json()
    if r.get("code") != 0:
        return None
    v = r["data"]
    title = re.sub(r"<[^>]+>", "", v.get("title", "")).strip()
    cover_url = v.get("pic", "")
    pages = [(int(p.get("page") or index), p["cid"], re.sub(r"<[^>]+>", "", p.get("part") or title))
             for index, p in enumerate(v.get("pages", []), start=1)]
    return (title, v.get("owner", {}).get("name", ""), v.get("tname", "公开课"),
            cover_url, pages, v.get("stat", {}))


# ── 字幕 ────────────────────────────────────────────────────────────────────

def subtitle_urls(s, bvid, cid):
    """返回 [(lang_doc, url)]，优先中文"""
    r = s.get(f"https://api.bilibili.com/x/player/v2?bvid={bvid}&cid={cid}", timeout=20).json()
    if r.get("code") != 0:
        return []
    subs = (r.get("data") or {}).get("subtitle", {}).get("subtitles") or []
    order = {"zh-CN": 0, "zh-Hans": 1, "zh": 2}
    subs = sorted(subs, key=lambda x: order.get(x.get("lan", ""), 99))
    return [(x.get("lan_doc", ""), x["subtitle_url"]) for x in subs if x.get("subtitle_url")]


def fetch_subtitle_body(s, url):
    """下载字幕JSON，返回 body 列表"""
    if url.startswith("//"):
        url = "https:" + url
    r = s.get(url, timeout=20)
    return r.json().get("body") or []


# ── 搜索 ────────────────────────────────────────────────────────────────────

def search_bilibili(s, keyword, max_results=30):
    """搜索视频，返回 bvid 列表"""
    bvids = []
    page = 1
    while len(bvids) < max_results:
        params = urllib.parse.urlencode({
            "keyword": keyword, "search_type": "video",
            "page": page, "page_size": 20, "order": "click",
        })
        r = s.get(f"https://api.bilibili.com/x/web-interface/search/type?{params}", timeout=20).json()
        if r.get("code") != 0:
            print(f"  [搜索失败] code={r.get('code')} msg={r.get('message')}")
            break
        results = (r.get("data") or {}).get("result") or []
        if not results:
            break
        for item in results:
            bvid = item.get("bvid")
            if bvid and bvid not in bvids:
                bvids.append(bvid)
        if len(results) < 20:
            break
        page += 1
        time.sleep(0.8)
    return bvids[:max_results]


# ── 合集 ────────────────────────────────────────────────────────────────────

def series_bvids(s, media_id):
    """获取合集下所有 bvid"""
    bvids = []
    pn = 1
    while True:
        params = urllib.parse.urlencode({"media_id": media_id, "pn": pn, "ps": 20})
        r = s.get(f"https://api.bilibili.com/medialist/gateway/base/spaceDetail?{params}", timeout=20).json()
        if r.get("code") != 0:
            break
        medias = (r.get("data") or {}).get("medias") or []
        if not medias:
            break
        for m in medias:
            bvid = m.get("bvid")
            if bvid:
                bvids.append(bvid)
        if len(medias) < 20:
            break
        pn += 1
        time.sleep(0.5)
    return bvids


# ── 写库 ────────────────────────────────────────────────────────────────────

def make_course_id(bvid):
    return hashlib.sha256(("B站公开课|" + bvid).encode()).hexdigest()[:24]


def store_video(db, bvid, title, owner, category, cover_url="", statistics=None):
    cid = make_course_id(bvid)
    url = f"https://www.bilibili.com/video/{bvid}"
    now = datetime.now(timezone.utc).isoformat()
    subject, subcategory = classify_course(title)
    db.execute("""
        INSERT INTO courses(id,platform,title,teacher,institution,category,subcategory,tags,course_type,access_type,
                            url,source_url,summary,cover_url,updated_at,view_count,like_count,comment_count,
                            favorite_count,metrics_checked_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            title=excluded.title, teacher=excluded.teacher,
            category=excluded.category, subcategory=excluded.subcategory,
            course_type=excluded.course_type, access_type=excluded.access_type,
            cover_url=excluded.cover_url,
            updated_at=excluded.updated_at,view_count=excluded.view_count,like_count=excluded.like_count,
            comment_count=excluded.comment_count,favorite_count=excluded.favorite_count,
            metrics_checked_at=excluded.metrics_checked_at,
            availability='ok', availability_detail=''
    """, (cid, "B站公开课", title, owner, "", subject, subcategory, json.dumps(classics_tags(title), ensure_ascii=False), course_type_for(title),
          "free", url, url, "", cover_url, now,
          (statistics or {}).get("view"), (statistics or {}).get("like"),
          (statistics or {}).get("reply"), (statistics or {}).get("favorite"), now))
    return cid


def store_video_parts(db, course_cid, bvid, pages):
    """记录 B站分P序号与标题，供字幕命中后跳转到正确分P。"""
    for page_index, page_cid, part_title in pages:
        video_id = f"{bvid}-{page_cid}"
        db.execute("""
            INSERT INTO course_videos(course_id,video_id,page_index,part_title,available)
            VALUES(?,?,?,?,1)
            ON CONFLICT(course_id,video_id) DO UPDATE SET
                page_index=excluded.page_index, part_title=excluded.part_title,
                available=1
        """, (course_cid, video_id, page_index, part_title))


def refresh_stats(s):
    with connect() as db:
        rows = db.execute("SELECT url FROM courses WHERE platform='B站公开课'").fetchall()
    bvids = list(dict.fromkeys(match.group(1) for row in rows
                               if (match := re.search(r"/video/(BV[0-9A-Za-z]+)", row["url"]))))
    updated = 0
    with connect() as db:
        for bvid in bvids:
            try:
                info = video_info(s, bvid)
                if not info:
                    continue
                _title, _owner, _category, _cover_url, _pages, statistics = info
                db.execute("""UPDATE courses SET view_count=?,like_count=?,comment_count=?,
                    favorite_count=?,metrics_checked_at=? WHERE id=?""",
                    ((statistics or {}).get("view"), (statistics or {}).get("like"),
                     (statistics or {}).get("reply"), (statistics or {}).get("favorite"),
                     datetime.now(timezone.utc).isoformat(), make_course_id(bvid)))
                updated += 1
                time.sleep(0.3)
            except Exception as exc:
                print(f"  统计刷新失败 {bvid}: {exc}")
    return updated


def store_subtitles(db, course_cid, bvid, page_cid, subs):
    video_id = f"{bvid}-{page_cid}"
    # 重跑同一分P时先清掉旧数据，避免字幕重复累积
    old = [row[0] for row in db.execute(
        "SELECT rowid FROM subtitles WHERE course_id=? AND video_id=?", (course_cid, video_id))]
    if old:
        marks = ",".join("?" for _ in old)
        db.execute(f"DELETE FROM subtitle_search WHERE rowid IN ({marks})", old)
        db.execute(f"DELETE FROM subtitles WHERE rowid IN ({marks})", old)
    added = 0
    for seg in subs:
        text = (seg.get("content") or "").strip()
        if not text:
            continue
        start_ms = int(float(seg.get("from", 0)) * 1000)
        end_ms   = int(float(seg.get("to",   0)) * 1000)
        cur = db.execute(
            "INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms,source_url) VALUES(?,?,?,?,?,?)",
            (course_cid, video_id, text, start_ms, end_ms, "")
        )
        # 显式复用 subtitles 的 rowid，保证 FTS 与字幕行永久一一对应
        db.execute(
            "INSERT INTO subtitle_search(rowid,text,course_id,video_id,start_ms,end_ms) VALUES(?,?,?,?,?,?)",
            (cur.lastrowid, text, course_cid, video_id, start_ms, end_ms)
        )
        added += 1
    return added


def update_source_status(db, detail):
    now = datetime.now(timezone.utc).isoformat()
    db.execute("""
        INSERT INTO sources(id,label,status,last_sync,detail) VALUES(?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            status=excluded.status, last_sync=excluded.last_sync, detail=excluded.detail
    """, ("bilibili", "B站公开课", "live", now, detail))


# ── 主处理流程 ───────────────────────────────────────────────────────────────

def export_bvids(s, bvids, output, verbose=True):
    """只导出 JSONL，不写数据库。供贡献者使用。"""
    total = 0
    with open(output, "a", encoding="utf-8") as fp:
        for bvid in bvids:
            try:
                info = video_info(s, bvid)
                if not info:
                    print(f"  跳过 {bvid}：获取视频信息失败")
                    continue
                title, owner, category, cover_url, pages, _statistics = info
                url = f"https://www.bilibili.com/video/{bvid}"
                subject, subcategory = classify_course(title)
                course = {"platform": "B站公开课", "title": title, "url": url,
                          "category": subject, "subcategory": subcategory,
                          "course_type": course_type_for(title), "access_type": "free"}
                if verbose:
                    print(f"  ✓ {bvid}  {title[:45]}  ({len(pages)}P)")
                for page_index, page_cid, part_title in pages:
                    time.sleep(0.5)
                    urls = subtitle_urls(s, bvid, page_cid)
                    if not urls:
                        continue
                    lang_doc, sub_url = urls[0]
                    try:
                        body = fetch_subtitle_body(s, sub_url)
                        video_id = f"{bvid}-{page_cid}"
                        count = 0
                        for seg in body:
                            text = (seg.get("content") or "").strip()
                            if not text:
                                continue
                            start_ms = int(float(seg.get("from", 0)) * 1000)
                            end_ms   = int(float(seg.get("to",   0)) * 1000)
                            fp.write(json.dumps({
                                "course": course,
                                "video_id": video_id,
                                "page_index": page_index,
                                "part_title": part_title,
                                "start_ms": start_ms,
                                "end_ms":   end_ms,
                                "text":     text,
                                "source_url": url,
                            }, ensure_ascii=False) + "\n")
                            count += 1
                            total += 1
                        if verbose and count:
                            print(f"    [{lang_doc}] {part_title[:35]}  → {count} 条")
                    except Exception as e:
                        print(f"    字幕下载失败 {bvid}/{page_cid}: {e}")
                    time.sleep(0.4)
            except Exception as e:
                print(f"  错误 {bvid}: {e}")
            time.sleep(0.8)
    print(f"\n完成：{total} 条字幕写入 {output}")
    print(f"导入命令：python3 scripts/ingest.py --captions {output}")
    return total


def ingest_bvids(s, bvids, verbose=True):
    total_courses = 0
    total_subs = 0
    no_subtitle = 0

    with connect() as db:
        for bvid in bvids:
            try:
                info = video_info(s, bvid)
                if not info:
                    print(f"  跳过 {bvid}：获取视频信息失败")
                    continue
                title, owner, category, cover_url, pages, statistics = info
                course_cid = store_video(db, bvid, title, owner, category, cover_url, statistics)
                store_video_parts(db, course_cid, bvid, pages)
                total_courses += 1
                if verbose:
                    print(f"  ✓ {bvid}  {title[:45]}  ({len(pages)}P)")

                for page_index, page_cid, part_title in pages:
                    time.sleep(0.5)
                    urls = subtitle_urls(s, bvid, page_cid)
                    if not urls:
                        no_subtitle += 1
                        continue
                    lang_doc, sub_url = urls[0]
                    try:
                        body = fetch_subtitle_body(s, sub_url)
                        n = store_subtitles(db, course_cid, bvid, page_cid, body)
                        total_subs += n
                        if verbose and n:
                            print(f"    [{lang_doc}] {part_title[:35]}  → {n} 条字幕")
                    except Exception as e:
                        print(f"    字幕下载失败 {bvid}/{page_cid}: {e}")
                    time.sleep(0.4)

            except Exception as e:
                print(f"  错误 {bvid}: {e}")
            time.sleep(0.8)

        update_source_status(db,
            f"已索引 {total_courses} 个视频，{total_subs} 条字幕；{no_subtitle} 个分P无字幕")

    return total_courses, total_subs


# ── CLI ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="B站公开课字幕爬取适配器")
    parser.add_argument("--search",  help="关键词搜索，如 '线性代数 公开课'")
    parser.add_argument("--max",     type=int, default=20, help="搜索最多抓取视频数（默认20）")
    parser.add_argument("--bvids",   nargs="+", help="直接指定 BV 号列表")
    parser.add_argument("--series",  help="B站合集 media_id")
    parser.add_argument("--check-auth", action="store_true", help="检查登录态是否有效")
    parser.add_argument("--refresh-stats", action="store_true", help="刷新目录中 B 站视频的公开统计")
    parser.add_argument("--export", metavar="FILE", help="只导出 JSONL 不写数据库（供贡献者使用）")
    args = parser.parse_args()

    s = make_session()

    if args.check_auth:
        check_auth(s)
        return
    if args.refresh_stats:
        count = refresh_stats(s)
        print(f"已刷新 {count} 个 B 站视频的公开统计数据。")
        return

    bvids = []
    if args.bvids:
        bvids = args.bvids
    elif args.series:
        print(f"获取合集 {args.series} 的视频列表…")
        bvids = series_bvids(s, args.series)
        print(f"  合集共 {len(bvids)} 个视频")
    elif args.search:
        print(f"搜索「{args.search}」，最多 {args.max} 个结果…")
        bvids = search_bilibili(s, args.search, args.max)
        print(f"  找到 {len(bvids)} 个视频")
    else:
        parser.print_help()
        return

    if not bvids:
        print("没有找到视频，退出。")
        return

    print(f"\n开始处理 {len(bvids)} 个视频…")
    if args.export:
        export_bvids(s, bvids, args.export)
    else:
        courses, subs = ingest_bvids(s, bvids)
        print(f"\n完成：{courses} 门课程，{subs} 条字幕片段已写入索引。")


if __name__ == "__main__":
    main()
