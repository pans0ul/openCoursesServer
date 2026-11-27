#!/usr/bin/env python3
"""
将 .vtt 字幕文件转换为知课 JSONL 格式。

用法：
    python3 scripts/converters/vtt_to_jsonl.py \
        --file lecture1.vtt \
        --platform "Coursera" \
        --title "机器学习" \
        --url "https://www.coursera.org/learn/machine-learning" \
        --output subtitles.jsonl

多个文件（同一课程不同分P）：
    python3 scripts/converters/vtt_to_jsonl.py \
        --file lec1.vtt lec2.vtt lec3.vtt \
        --platform "Coursera" \
        --title "机器学习" \
        --url "https://www.coursera.org/learn/machine-learning" \
        --output subtitles.jsonl
"""
import argparse
import json
import re
import sys
from pathlib import Path


def parse_timestamp(ts: str) -> int:
    """'HH:MM:SS.mmm' 或 'MM:SS.mmm' → 毫秒"""
    ts = ts.strip().split(".")[0] + "." + (ts.split(".")[-1] if "." in ts else "000")
    parts = ts.replace(",", ".").split(":")
    ms_part = int(parts[-1].split(".")[-1].ljust(3, "0")[:3])
    secs = 0
    for p in parts:
        secs = secs * 60 + int(p.split(".")[0])
    return secs * 1000 + ms_part


def parse_vtt(text: str):
    """解析 WebVTT，返回 [{start_ms, end_ms, text}]"""
    lines = text.splitlines()
    segments = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        # 时间轴行：00:00:01.000 --> 00:00:04.000
        m = re.match(r"(\d[\d:.,']+)\s+-->\s+(\d[\d:.,']+)", line)
        if m:
            start_ms = parse_timestamp(m.group(1))
            end_ms   = parse_timestamp(m.group(2))
            i += 1
            texts = []
            while i < len(lines) and lines[i].strip():
                # 去掉 VTT 标签 <c.colorXXX>...</c> 等
                clean = re.sub(r"<[^>]+>", "", lines[i]).strip()
                if clean:
                    texts.append(clean)
                i += 1
            text_content = " ".join(texts)
            if text_content:
                segments.append({"start_ms": start_ms, "end_ms": end_ms, "text": text_content})
        else:
            i += 1
    return segments


def convert(files, platform, title, url, output, video_id_prefix="", access_type="unknown"):
    course = {"platform": platform, "title": title, "url": url, "access_type": access_type}
    total = 0
    with open(output, "a", encoding="utf-8") as fp:
        for f in files:
            path = Path(f)
            if not path.exists():
                print(f"  [跳过] 文件不存在：{f}", file=sys.stderr)
                continue
            vid = video_id_prefix or path.stem
            text = path.read_text(encoding="utf-8", errors="replace")
            segments = parse_vtt(text)
            for seg in segments:
                fp.write(json.dumps({
                    "course": course,
                    "video_id": vid,
                    "start_ms": seg["start_ms"],
                    "end_ms":   seg["end_ms"],
                    "text":     seg["text"],
                    "source_url": "",
                }, ensure_ascii=False) + "\n")
                total += 1
            print(f"  {path.name}  →  {len(segments)} 条字幕")
    print(f"\n共写入 {total} 条，输出文件：{output}")
    return total


def main():
    parser = argparse.ArgumentParser(description="VTT 字幕 → 知课 JSONL")
    parser.add_argument("--file",     nargs="+", required=True, help=".vtt 文件路径（可多个）")
    parser.add_argument("--platform", required=True, help="平台名，如 Coursera、TED、学堂在线")
    parser.add_argument("--title",    required=True, help="课程标题")
    parser.add_argument("--url",      required=True, help="课程页面 URL")
    parser.add_argument("--access-type", choices=("free", "unknown"), default="unknown",
                        help="课程收费状态；确认免费后传 free，默认 unknown（需核实后才公开检索）")
    parser.add_argument("--output",   default="subtitles.jsonl", help="输出文件（默认 subtitles.jsonl，追加模式）")
    parser.add_argument("--video-id", dest="video_id", default="", help="视频 ID 前缀（可选，默认用文件名）")
    args = parser.parse_args()
    convert(args.file, args.platform, args.title, args.url, args.output, args.video_id, args.access_type)


if __name__ == "__main__":
    main()
