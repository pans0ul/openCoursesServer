#!/usr/bin/env python3
"""
从 YouTube 视频/播放列表抓取字幕，输出为知课 JSONL 格式。
依赖：pip install youtube-transcript-api
      可选：YOUTUBE_API_KEY 环境变量（用于搜索和获取标题）

用法：
    # 单个视频
    python3 scripts/converters/youtube_to_jsonl.py --video-id J7DzL2_Na80 --output subtitles.jsonl

    # 多个视频
    python3 scripts/converters/youtube_to_jsonl.py \
        --video-ids J7DzL2_Na80 xxxxxxxxxxx \
        --output subtitles.jsonl

    # 播放列表（需要 YOUTUBE_API_KEY）
    python3 scripts/converters/youtube_to_jsonl.py \
        --playlist PLxxxxxxxxxxxxxxxx \
        --output subtitles.jsonl

    # 关键词搜索（需要 YOUTUBE_API_KEY）
    python3 scripts/converters/youtube_to_jsonl.py \
        --search "MIT linear algebra" --max 10 \
        --output subtitles.jsonl

输出的 JSONL 文件可用以下命令导入：
    python3 scripts/ingest.py --captions subtitles.jsonl
"""
import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

# 自动加载 .env
def _load_env():
    env_path = Path(__file__).resolve().parents[2] / ".env"
    if not env_path.exists():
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
UA = "OpenCourseIndex/0.1"


def api_key():
    return os.environ.get("YOUTUBE_API_KEY", "").strip()


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def video_details(video_ids):
    """批量获取视频标题和频道名"""
    key = api_key()
    if not key:
        return {vid: {"title": vid, "channel": ""} for vid in video_ids}
    result = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i+50]
        params = urllib.parse.urlencode({"part": "snippet", "id": ",".join(batch), "key": key})
        data = get_json(f"{YT_API}/videos?{params}")
        for item in data.get("items", []):
            s = item.get("snippet", {})
            result[item["id"]] = {"title": s.get("title", item["id"]), "channel": s.get("channelTitle", "")}
        time.sleep(0.3)
    # 补充没找到的
    for vid in video_ids:
        if vid not in result:
            result[vid] = {"title": vid, "channel": ""}
    return result


def playlist_video_ids(playlist_id):
    key = api_key()
    if not key:
        print("错误：--playlist 需要设置 YOUTUBE_API_KEY", file=sys.stderr)
        sys.exit(1)
    ids = []
    page_token = None
    while True:
        params = {"part": "contentDetails", "playlistId": playlist_id, "maxResults": 50, "key": key}
        if page_token:
            params["pageToken"] = page_token
        data = get_json(f"{YT_API}/playlistItems?{urllib.parse.urlencode(params)}")
        for item in data.get("items", []):
            vid = (item.get("contentDetails") or {}).get("videoId")
            if vid:
                ids.append(vid)
        page_token = data.get("nextPageToken")
        if not page_token:
            break
        time.sleep(0.3)
    return ids


def search_youtube(keyword, max_results=20):
    key = api_key()
    if not key:
        print("错误：--search 需要设置 YOUTUBE_API_KEY", file=sys.stderr)
        sys.exit(1)
    ids = []
    page_token = None
    while len(ids) < max_results:
        params = {"part": "id", "q": keyword, "type": "video",
                  "maxResults": min(50, max_results - len(ids)), "key": key}
        if page_token:
            params["pageToken"] = page_token
        data = get_json(f"{YT_API}/search?{urllib.parse.urlencode(params)}")
        for item in data.get("items", []):
            vid = (item.get("id") or {}).get("videoId")
            if vid:
                ids.append(vid)
        page_token = data.get("nextPageToken")
        if not page_token or not data.get("items"):
            break
        time.sleep(0.5)
    return ids[:max_results]


def get_transcript(video_id):
    try:
        from youtube_transcript_api import YouTubeTranscriptApi, NoTranscriptFound, TranscriptsDisabled
    except ImportError:
        print("错误：请先安装依赖：pip install youtube-transcript-api", file=sys.stderr)
        sys.exit(1)
    try:
        tlist = YouTubeTranscriptApi.list_transcripts(video_id)
        # 优先手动中文字幕 → 手动英文 → 自动生成
        for langs in [["zh-CN","zh-Hans","zh"], ["en"], None]:
            try:
                if langs:
                    t = tlist.find_transcript(langs)
                else:
                    t = tlist.find_generated_transcript(["zh-CN","zh","en"])
                return t.fetch()
            except Exception:
                continue
    except Exception:
        pass
    return None


def write_jsonl(fp, video_id, title, channel, transcript):
    url = f"https://www.youtube.com/watch?v={video_id}"
    course = {"platform": "YouTube", "title": title, "url": url, "access_type": "free"}
    count = 0
    for seg in transcript:
        if hasattr(seg, "text"):
            text, start, duration = seg.text, seg.start, seg.duration
        else:
            text = seg.get("text", "")
            start = seg.get("start", 0)
            duration = seg.get("duration", 0)
        text = text.strip()
        if not text:
            continue
        start_ms = int(float(start) * 1000)
        end_ms   = int((float(start) + float(duration)) * 1000)
        fp.write(json.dumps({
            "course": course,
            "video_id": video_id,
            "start_ms": start_ms,
            "end_ms":   end_ms,
            "text":     text,
            "source_url": f"https://www.youtube.com/watch?v={video_id}",
        }, ensure_ascii=False) + "\n")
        count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description="YouTube 字幕 → 知课 JSONL")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--video-id",  dest="video_id",  help="单个 YouTube 视频 ID")
    group.add_argument("--video-ids", dest="video_ids", nargs="+", help="多个视频 ID")
    group.add_argument("--playlist",  help="播放列表 ID（需要 YOUTUBE_API_KEY）")
    group.add_argument("--search",    help="关键词搜索（需要 YOUTUBE_API_KEY）")
    parser.add_argument("--max",    type=int, default=20, help="搜索最多视频数（默认20）")
    parser.add_argument("--output", default="subtitles.jsonl", help="输出文件（追加模式）")
    args = parser.parse_args()

    # 收集视频 ID
    if args.video_id:
        video_ids = [args.video_id]
    elif args.video_ids:
        video_ids = args.video_ids
    elif args.playlist:
        print(f"获取播放列表 {args.playlist}…")
        video_ids = playlist_video_ids(args.playlist)
        print(f"  共 {len(video_ids)} 个视频")
    else:
        print(f"搜索「{args.search}」，最多 {args.max} 个…")
        video_ids = search_youtube(args.search, args.max)
        print(f"  找到 {len(video_ids)} 个视频")

    if not video_ids:
        print("没有找到视频，退出。")
        return

    # 获取标题
    print(f"获取视频信息…")
    details = video_details(video_ids)

    total = 0
    with open(args.output, "a", encoding="utf-8") as fp:
        for vid in video_ids:
            info = details.get(vid, {"title": vid, "channel": ""})
            title = info["title"]
            channel = info["channel"]
            transcript = get_transcript(vid)
            if not transcript:
                print(f"  跳过 {vid}（无可用字幕）：{title[:40]}")
                continue
            n = write_jsonl(fp, vid, title, channel, transcript)
            total += n
            print(f"  ✓ {vid}  {n} 条字幕  {title[:40]}")
            time.sleep(0.5)

    print(f"\n完成：{total} 条字幕写入 {args.output}")
    print(f"导入命令：python3 scripts/ingest.py --captions {args.output}")


if __name__ == "__main__":
    main()
