"""YouTube 字幕回填：解析、语言选择和重复写入。"""

import json
import tempfile
import unittest
from pathlib import Path

from scripts import server
from scripts.backfill_youtube_subtitles import (
    language_priority,
    parse_json3,
    store_segments,
    video_id_from_url,
)


class ParseJson3Tests(unittest.TestCase):
    def test_skips_rolling_events_and_merges_segments(self):
        payload = {
            "events": [
                {"tStartMs": 0, "dDurationMs": 1000,
                 "segs": [{"utf8": "Hello"}, {"utf8": " world"}]},
                {"tStartMs": 900, "dDurationMs": 100, "aAppend": 1,
                 "segs": [{"utf8": "\n"}]},
                {"tStartMs": 1000, "dDurationMs": 2000,
                 "segs": [{"utf8": "Hello"}, {"utf8": " world"}]},
                {"tStartMs": 2000, "dDurationMs": 1500,
                 "segs": [{"utf8": "Next"}, {"utf8": " line"}]},
                {"tStartMs": 3000, "dDurationMs": 500},
            ]
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "sub.json3"
            path.write_text(json.dumps(payload), encoding="utf-8")
            segments = parse_json3(path)

        self.assertEqual([item["text"] for item in segments], ["Hello world", "Next line"])
        self.assertEqual(segments[0]["start_ms"], 0)
        self.assertEqual(segments[0]["end_ms"], 1000)

    def test_empty_duration_gets_a_positive_end(self):
        payload = {"events": [
            {"tStartMs": 5000, "dDurationMs": 0, "segs": [{"utf8": "Pause"}]},
        ]}
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "sub.json3"
            path.write_text(json.dumps(payload), encoding="utf-8")
            segments = parse_json3(path)

        self.assertEqual(segments[0]["end_ms"], 6000)


class LanguagePriorityTests(unittest.TestCase):
    def test_chinese_title_prefers_chinese_captions(self):
        self.assertEqual(language_priority("线性代数 公开课")[0], "zh-Hans")

    def test_english_title_prefers_original_english_captions(self):
        self.assertEqual(language_priority("MIT Linear Algebra")[0], "en-orig")


class VideoIdTests(unittest.TestCase):
    def test_extracts_id_from_watch_url(self):
        self.assertEqual(
            video_id_from_url("https://www.youtube.com/watch?v=otGGuHt36XA&t=1"),
            "otGGuHt36XA",
        )

    def test_missing_id_returns_empty_string(self):
        self.assertEqual(video_id_from_url("https://www.youtube.com/playlist?list=x"), "")


class StoreSegmentsTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = server.DB_PATH
        server.DB_PATH = Path(self.temp_dir.name) / "courses.db"
        with server.connect() as db:
            db.execute("""INSERT INTO courses(id,platform,title,url,access_type,updated_at)
                          VALUES('c1','YouTube','测试课程','https://example.test','free','2026-01-01')""")

    def tearDown(self):
        server.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_rerun_replaces_and_keeps_fts_rowid_aligned(self):
        segments = [
            {"text": "第一句", "start_ms": 0, "end_ms": 1000},
            {"text": "第二句", "start_ms": 1000, "end_ms": 2000},
        ]
        with server.connect() as db:
            store_segments(db, "c1", "vid-1", segments, "https://example.test")
            store_segments(db, "c1", "vid-1", segments, "https://example.test")

        with server.connect() as db:
            rows = db.execute(
                "SELECT text,start_ms FROM subtitles WHERE course_id='c1' ORDER BY start_ms"
            ).fetchall()
            self.assertEqual([row["text"] for row in rows], ["第一句", "第二句"])
            self.assertEqual(db.execute("SELECT count(*) FROM subtitle_search").fetchone()[0], 2)
            aligned = db.execute("""
                SELECT count(*) FROM subtitles s
                JOIN subtitle_search f ON f.rowid = s.rowid
                WHERE s.course_id='c1' AND f.text = s.text
            """).fetchone()[0]
            self.assertEqual(aligned, 2)


if __name__ == "__main__":
    unittest.main()
