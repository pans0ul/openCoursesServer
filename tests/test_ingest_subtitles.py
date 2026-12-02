"""B站字幕入库：同一分P重跑不能产生重复行。"""

import tempfile
import unittest
from pathlib import Path

from scripts import server
from scripts.ingest_bilibili import store_subtitles, store_video_parts


class StoreSubtitlesTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = server.DB_PATH
        server.DB_PATH = Path(self.temp_dir.name) / "courses.db"
        with server.connect() as db:
            db.execute("""INSERT INTO courses(id,platform,title,url,access_type,updated_at)
                          VALUES('c1','B站公开课','测试课程','https://example.test','free','2026-01-01')""")

    def tearDown(self):
        server.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_rerun_same_page_replaces_instead_of_appending(self):
        subs = [{"content": "第一句", "from": 0, "to": 1},
                {"content": "第二句", "from": 1, "to": 2}]
        with server.connect() as db:
            self.assertEqual(store_subtitles(db, "c1", "BV1xx", "100", subs), 2)
            self.assertEqual(store_subtitles(db, "c1", "BV1xx", "100", subs), 2)

        with server.connect() as db:
            rows = db.execute("SELECT text,start_ms FROM subtitles WHERE course_id='c1' ORDER BY start_ms").fetchall()
            self.assertEqual([row["text"] for row in rows], ["第一句", "第二句"])
            self.assertEqual(db.execute("SELECT count(*) FROM subtitle_search").fetchone()[0], 2)

    def test_video_parts_are_upserted_by_page(self):
        pages = [(1, "100", "第1讲"), (2, "200", "第2讲")]
        with server.connect() as db:
            store_video_parts(db, "c1", "BV1xx", pages)
            store_video_parts(db, "c1", "BV1xx", [(2, "200", "第2讲（修订）")])

        with server.connect() as db:
            rows = db.execute("""SELECT video_id,page_index,part_title FROM course_videos
                                 WHERE course_id='c1' ORDER BY page_index""").fetchall()
        self.assertEqual([tuple(row) for row in rows], [
            ("BV1xx-100", 1, "第1讲"),
            ("BV1xx-200", 2, "第2讲（修订）"),
        ])

    def test_fts_rowid_matches_subtitles_rowid(self):
        subs = [{"content": "对齐检查", "from": 0, "to": 1}]
        with server.connect() as db:
            store_subtitles(db, "c1", "BV1yy", "200", subs)

        with server.connect() as db:
            matches = db.execute("""
                SELECT count(*) FROM subtitles s JOIN subtitle_search f ON f.rowid = s.rowid
                WHERE s.course_id='c1' AND f.text = s.text
            """).fetchone()[0]
            self.assertEqual(matches, 1)


if __name__ == "__main__":
    unittest.main()
