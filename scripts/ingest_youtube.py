#!/usr/bin/env python3
"""
YouTube 公开课字幕爬取适配器
需要环境变量：YOUTUBE_API_KEY=你的Key
需要安装：pip install youtube-transcript-api

用法：
    python3 scripts/ingest_youtube.py --search "linear algebra MIT" --max 20
    python3 scripts/ingest_youtube.py --playlist PLxxxxxx
    python3 scripts/ingest_youtube.py --video-ids dQw4w9WgXcQ xxxxxxxxxxx
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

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

YT_API = "https://www.googleapis.com/youtube/v3"
UA = "OpenCourseIndex/0.1 (public catalog metadata only)"


def api_key():
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not key:
        raise RuntimeError("请先设置环境变量：export YOUTUBE_API_KEY=你的Key")
    return key


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


# ── YouTube Data API v3 ──────────────────────────────────────────────────────

def search_youtube(keyword, max_results=20):
    """关键词搜索，返回 video_id 列表"""
    video_ids = []
    page_token = None
    key = api_key()
    while len(video_ids) < max_results:
        params = {
            "part": "id", "q": keyword, "type": "video",
            "maxResults": min(50, max_results - len(video_ids)),
            "relevanceLanguage": "zh", "key": key,
        }
        if page_token:
            params["pageToken"] = page_token
        data = get_json(f"{YT_API}/search?{urllib.parse.urlencode(params)}")
        for item in data.get("items", []):
            vid = (item.get("id") or {}).get("videoId")
            if vid:
                video_ids.append(vid)
        page_token = data.get("nextPageToken")
        if not page_token or not data.get("items"):
            break
        time.sleep(0.5)
    return video_ids[:max_results]


def playlist_video_ids(playlist_id):
    """获取播放列表全部 videoId"""
    video_ids = []
    page_token = None
    key = api_key()
    while True:
        params = {"part": "contentDetails", "playlistId": playlist_id,
                  "maxResults": 50, "key": key}
        if page_token:
            params["pageToken"] = page_token
        data = get_json(f"{YT_API}/playlistItems?{urllib.parse.urlencode(params)}")
        for item in data.get("items", []):
            vid = (item.get("contentDetails") or {}).get("videoId")
            if vid:
                video_ids.append(vid)
        page_token = data.get("nextPageToken")
        if not page_token:
            break
        time.sleep(0.3)
    return video_ids


def video_details(video_ids):
    """批量获取视频标题、频道名、分类（每次最多50个）"""
    key = api_key()
    result = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i+50]
        params = {"part": "snippet,statistics", "id": ",".join(batch), "key": key}
        data = get_json(f"{YT_API}/videos?{urllib.parse.urlencode(params)}")
        for item in data.get("items", []):
            vid = item["id"]
            s = item.get("snippet", {})
            result[vid] = {
                "title": s.get("title", ""),
                "channel": s.get("channelTitle", ""),
                "category": s.get("categoryId", ""),
                "statistics": item.get("statistics", {}),
            }
        time.sleep(0.3)
    return result


# ── 字幕（youtube-transcript-api，不消耗 API 配额）──────────────────────────

def get_transcript(video_id):
    """返回 [{text, start, duration}] 或 None；优先中文字幕"""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi, NoTranscriptFound, TranscriptsDisabled
    except ImportError:
        raise RuntimeError("请安装：pip install youtube-transcript-api")
    try:
        api = YouTubeTranscriptApi()
        # youtube-transcript-api 1.x replaced the class method with an instance method.
        transcript_list = (api.list(video_id) if hasattr(api, "list")
                           else YouTubeTranscriptApi.list_transcripts(video_id))
        # 优先手动中文字幕
        for lang in ("zh-CN", "zh-Hans", "zh", "zh-TW"):
            try:
                t = transcript_list.find_transcript([lang])
                return t.fetch()
            except NoTranscriptFound:
                pass
        # 退而求其次：英文字幕
        try:
            t = transcript_list.find_transcript(["en"])
            return t.fetch()
        except NoTranscriptFound:
            pass
        # 最后：自动生成字幕
        try:
            t = transcript_list.find_generated_transcript(["zh-CN", "zh", "en"])
            return t.fetch()
        except Exception:
            pass
    except TranscriptsDisabled:
        pass
    except Exception:
        pass
    return None


# ── 写库 ────────────────────────────────────────────────────────────────────

def course_id(video_id):
    return hashlib.sha256(("YouTube|" + video_id).encode()).hexdigest()[:24]


def yt_category(cat_id):
    mapping = {"28": "计算机", "27": "数学科学", "22": "公开课", "24": "公开课", "26": "公开课"}
    return mapping.get(str(cat_id), "公开课")


def store_video(db, video_id, title, channel, category, statistics=None):
    cid = course_id(video_id)
    url = f"https://www.youtube.com/watch?v={video_id}"
    now = datetime.now(timezone.utc).isoformat()
    subject, subcategory = classify_course(title)
    db.execute("""INSERT INTO courses(
        id,platform,title,teacher,institution,category,subcategory,tags,course_type,access_type,
        url,source_url,summary,updated_at
    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET title=excluded.title,teacher=excluded.teacher,
        category=excluded.category,subcategory=excluded.subcategory,
        course_type=excluded.course_type,access_type=excluded.access_type,updated_at=excluded.updated_at""",
        (cid, "YouTube", title, channel, "", subject, subcategory, json.dumps(classics_tags(title), ensure_ascii=False), course_type_for(title),
         "free", url, url, "", now))
    update_video_metrics(db, cid, statistics or {})
    return cid


def update_video_metrics(db, cid, statistics):
    def number(field):
        value = statistics.get(field)
        return int(value) if value is not None else None

    db.execute("""UPDATE courses SET view_count=?,like_count=?,comment_count=?,metrics_checked_at=?
        WHERE id=?""", (number("viewCount"), number("likeCount"), number("commentCount"),
                         datetime.now(timezone.utc).isoformat(), cid))


def refresh_stats(video_ids=None):
    if video_ids is None:
        with connect() as db:
            rows = db.execute("SELECT id,url FROM courses WHERE platform='YouTube'").fetchall()
        video_ids = []
        for row in rows:
            match = re.search(r"[?&]v=([A-Za-z0-9_-]{11})", row["url"])
            if match:
                video_ids.append(match.group(1))
    details = video_details(video_ids)
    updated = 0
    with connect() as db:
        for vid, info in details.items():
            update_video_metrics(db, course_id(vid), info.get("statistics", {}))
            updated += 1
    return updated


def store_subtitles(db, course_cid, video_id, transcript):
    added = 0
    for seg in transcript:
        # youtube-transcript-api 返回对象或字典
        if hasattr(seg, 'text'):
            text, start, duration = seg.text, seg.start, seg.duration
        else:
            text, start, duration = seg.get("text", ""), seg.get("start", 0), seg.get("duration", 0)
        text = text.strip()
        if not text:
            continue
        start_ms = int(float(start) * 1000)
        end_ms = int((float(start) + float(duration)) * 1000)
        db.execute("INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms,source_url) VALUES(?,?,?,?,?,?)",
                   (course_cid, video_id, text, start_ms, end_ms, ""))
        db.execute("INSERT INTO subtitle_search(text,course_id,video_id,start_ms,end_ms) VALUES(?,?,?,?,?)",
                   (text, course_cid, video_id, start_ms, end_ms))
        added += 1
    return added


def update_source_status(db, detail):
    now = datetime.now(timezone.utc).isoformat()
    db.execute("""INSERT INTO sources(id,label,status,last_sync,detail) VALUES(?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET status=excluded.status,last_sync=excluded.last_sync,detail=excluded.detail""",
        ("youtube", "YouTube", "live", now, detail))


# ── 主流程 ───────────────────────────────────────────────────────────────────

def ingest_video_ids(video_ids, verbose=True):
    details = video_details(video_ids)
    total_courses = total_subs = 0
    with connect() as db:
        for vid in video_ids:
            info = details.get(vid)
            if not info:
                print(f"  跳过 {vid}：获取视频信息失败")
                continue
            title = info["title"]
            channel = info["channel"]
            category = yt_category(info["category"])
            cid = store_video(db, vid, title, channel, category, info.get("statistics"))
            total_courses += 1
            if verbose:
                print(f"  ✓ {vid}  {title[:40]}")
            transcript = get_transcript(vid)
            if transcript:
                n = store_subtitles(db, cid, vid, transcript)
                total_subs += n
                if verbose:
                    print(f"    字幕：{n} 条")
            else:
                if verbose:
                    print(f"    无可用字幕")
            time.sleep(1.0)
        update_source_status(db, f"已索引 {total_courses} 个视频，{total_subs} 条字幕片段")
    return total_courses, total_subs


def main():
    parser = argparse.ArgumentParser(description="YouTube 公开课字幕爬取适配器")
    parser.add_argument("--search", help="关键词搜索，如 'MIT linear algebra'")
    parser.add_argument("--max", type=int, default=20, help="搜索最多抓取视频数（默认20）")
    parser.add_argument("--playlist", help="YouTube 播放列表 ID，如 PLxxxxxx")
    parser.add_argument("--video-ids", nargs="+", dest="video_ids", help="直接指定视频 ID 列表")
    parser.add_argument("--refresh-stats", action="store_true", help="刷新目录中 YouTube 视频的播放/点赞/评论统计")
    args = parser.parse_args()

    if args.refresh_stats:
        count = refresh_stats()
        print(f"已刷新 {count} 个 YouTube 视频的公开统计数据。")
        return

    video_ids = []
    if args.video_ids:
        video_ids = args.video_ids
    elif args.playlist:
        print(f"获取播放列表 {args.playlist} 的视频列表…")
        video_ids = playlist_video_ids(args.playlist)
        print(f"  共 {len(video_ids)} 个视频")
    elif args.search:
        print(f"搜索「{args.search}」，最多 {args.max} 个结果…")
        video_ids = search_youtube(args.search, args.max)
        print(f"  找到 {len(video_ids)} 个视频")
    else:
        parser.print_help()
        return

    if not video_ids:
        print("没有找到视频，退出。")
        return

    print(f"\n开始处理 {len(video_ids)} 个视频…")
    courses, subs = ingest_video_ids(video_ids)
    print(f"\n完成：{courses} 门课程，{subs} 条字幕片段已写入索引。")


if __name__ == "__main__":
    main()
