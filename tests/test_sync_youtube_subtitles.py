"""YouTube 字幕同步：多行 INSERT 的 SQL 与参数必须一一对应。"""

import tempfile
import unittest
from pathlib import Path

from scripts import server
from scripts.sync_youtube_subtitles_turso import build_inserts


class BuildInsertsTests(unittest.TestCase):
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

    def test_placeholder_count_matches_argument_count(self):
        rows = [
            {"id": 1, "video_id": "v1", "text": "第一句", "start_ms": 0, "end_ms": 1000,
             "source_url": "https://example.test", "transcript_type": "platform",
             "transcript_model": ""},
            {"id": 2, "video_id": "v1", "text": "第二句", "start_ms": 1000, "end_ms": 2000,
             "source_url": "https://example.test", "transcript_type": "platform",
             "transcript_model": ""},
        ]
        statements = build_inserts("c1", rows)

        self.assertEqual(len(statements), 2)
        for sql, args in statements:
            self.assertEqual(sql.count("?"), len(args))
        self.assertEqual(len(statements[0][1]), 2 * 9)
        self.assertEqual(len(statements[1][1]), 2 * 6)

    def test_generated_sql_writes_rows_and_keeps_fts_rowid_aligned(self):
        rows = [
            {"id": 1, "video_id": "v1", "text": "alpha", "start_ms": 0, "end_ms": 1000,
             "source_url": "", "transcript_type": "platform", "transcript_model": ""},
            {"id": 2, "video_id": "v1", "text": "beta", "start_ms": 1000, "end_ms": 2000,
             "source_url": "", "transcript_type": "platform", "transcript_model": ""},
        ]
        with server.connect() as db:
            for sql, args in build_inserts("c1", rows):
                db.execute(sql, args)

        with server.connect() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM subtitles WHERE course_id='c1'").fetchone()[0], 2)
            aligned = db.execute("""
                SELECT count(*) FROM subtitles s
                JOIN subtitle_search f ON f.rowid = s.rowid
                WHERE s.course_id='c1' AND f.text = s.text
            """).fetchone()[0]
            self.assertEqual(aligned, 2)


if __name__ == "__main__":
    unittest.main()
