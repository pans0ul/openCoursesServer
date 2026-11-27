#!/usr/bin/env python3
"""
将 .srt 字幕文件转换为知课 JSONL 格式。

用法：
    python3 scripts/converters/srt_to_jsonl.py \
        --file lecture1.srt \
        --platform "网易公开课" \
        --title "斯坦福机器学习" \
        --url "https://open.163.com/newview/movie/free?pid=M6GOR8430&mid=M6GORI7T4" \
        --output subtitles.jsonl

多文件：
    python3 scripts/converters/srt_to_jsonl.py \
        --file ep1.srt ep2.srt ep3.srt \
        --platform "中国大学MOOC" --title "概率论" \
        --url "https://www.icourse163.org/course/..." \
        --output subtitles.jsonl
"""
import argparse
import json
import re
import sys
from pathlib import Path


def parse_timestamp(ts: str) -> int:
    """'HH:MM:SS,mmm' 或 'HH:MM:SS.mmm' → 毫秒"""
    ts = ts.strip().replace(",", ".")
    parts = ts.split(":")
    ms_part = int(parts[-1].split(".")[-1].ljust(3, "0")[:3]) if "." in parts[-1] else 0
    secs = 0
    for p in parts:
        secs = secs * 60 + int(p.split(".")[0])
    return secs * 1000 + ms_part


def parse_srt(text: str):
    """解析 SRT，返回 [{start_ms, end_ms, text}]"""
    # 统一换行符
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\n+", text.strip())
    segments = []
    for block in blocks:
        lines = block.strip().splitlines()
        if len(lines) < 2:
            continue
        # 找时间轴行
        time_line = None
        text_lines = []
        for i, line in enumerate(lines):
            m = re.match(r"(\d[\d:,.]+)\s+-->\s+(\d[\d:,.]+)", line)
            if m:
                time_line = m
                text_lines = lines[i+1:]
                break
        if not time_line:
            continue
        start_ms = parse_timestamp(time_line.group(1))
        end_ms   = parse_timestamp(time_line.group(2))
        # 去掉 HTML 标签
        content = " ".join(
            re.sub(r"<[^>]+>", "", l).strip()
            for l in text_lines if l.strip()
        )
        if content:
            segments.append({"start_ms": start_ms, "end_ms": end_ms, "text": content})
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
            # 尝试多种编码
            for enc in ("utf-8", "utf-8-sig", "gbk", "latin-1"):
                try:
                    text = path.read_text(encoding=enc)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                text = path.read_text(encoding="utf-8", errors="replace")
            segments = parse_srt(text)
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
    parser = argparse.ArgumentParser(description="SRT 字幕 → 知课 JSONL")
    parser.add_argument("--file",     nargs="+", required=True, help=".srt 文件路径（可多个）")
    parser.add_argument("--platform", required=True, help="平台名")
    parser.add_argument("--title",    required=True, help="课程标题")
    parser.add_argument("--url",      required=True, help="课程页面 URL")
    parser.add_argument("--access-type", choices=("free", "unknown"), default="unknown",
                        help="课程收费状态；确认免费后传 free，默认 unknown（需核实后才公开检索）")
    parser.add_argument("--output",   default="subtitles.jsonl", help="输出文件（默认 subtitles.jsonl，追加模式）")
    parser.add_argument("--video-id", dest="video_id", default="", help="视频 ID（可选）")
    args = parser.parse_args()
    convert(args.file, args.platform, args.title, args.url, args.output, args.video_id, args.access_type)


if __name__ == "__main__":
    main()
