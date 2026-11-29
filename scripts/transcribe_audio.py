#!/usr/bin/env python3
"""Transcribe locally supplied, authorized audio for a free course."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.server import connect


def store_segments(course_id, video_id, segments, transcript_model):
    with connect() as db:
        course = db.execute("SELECT access_type FROM courses WHERE id=?", (course_id,)).fetchone()
        if not course:
            raise ValueError(f"课程不存在：{course_id}")
        if course["access_type"] != "free":
            raise ValueError("只允许为已确认免费的课程导入转写字幕")

        # Replace only ASR rows, then rebuild this course's FTS rows so platform
        # captions remain intact and repeated ASR runs do not duplicate results.
        db.execute("DELETE FROM subtitles WHERE course_id=? AND video_id=? AND transcript_type='asr'",
                   (course_id, video_id))
        db.execute("DELETE FROM subtitle_search WHERE course_id=?", (course_id,))
        added = 0
        for segment in segments:
            text = str(segment["text"]).strip()
            if not text:
                continue
            start_ms = max(0, round(float(segment["start"]) * 1000))
            end_ms = max(start_ms, round(float(segment["end"]) * 1000))
            db.execute("""INSERT INTO subtitles
                (course_id,video_id,text,start_ms,end_ms,source_url,transcript_type,transcript_model)
                VALUES(?,?,?,?,?,'','asr',?)""",
                (course_id, video_id, text, start_ms, end_ms, transcript_model))
            added += 1
        db.execute("""INSERT INTO subtitle_search(text,course_id,video_id,start_ms,end_ms)
            SELECT text,course_id,video_id,start_ms,end_ms FROM subtitles WHERE course_id=?""",
            (course_id,))
    return added


def transcribe(audio_path, model_size="small", language=None):
    try:
        import whisper
    except ImportError as exc:
        raise RuntimeError("请先安装 ASR 依赖：pip install openai-whisper，并安装 ffmpeg") from exc
    model = whisper.load_model(model_size)
    options = {"fp16": False}
    if language:
        options["language"] = language
    result = model.transcribe(str(audio_path), **options)
    return result.get("segments", [])


def main():
    parser = argparse.ArgumentParser(description="转写已获授权的本地课程音频，不下载视频或音频")
    parser.add_argument("--audio", required=True, type=Path, help="本地音频文件")
    parser.add_argument("--course-id", required=True, help="课程目录 ID")
    parser.add_argument("--video-id", required=True, help="原平台视频 ID，用于时间戳跳转")
    parser.add_argument("--language", help="音频语言代码，如 zh 或 en；默认自动识别")
    parser.add_argument("--model", default="small", choices=("tiny", "base", "small", "medium", "large"),
                        help="Whisper 模型（默认 small）")
    args = parser.parse_args()
    if not args.audio.is_file():
        parser.error(f"音频文件不存在：{args.audio}")
    segments = transcribe(args.audio, args.model, args.language)
    count = store_segments(args.course_id, args.video_id, segments, args.model)
    print(f"已写入 {count} 条 AI 转写字幕；来源文件：{args.audio.name}")


if __name__ == "__main__":
    main()
