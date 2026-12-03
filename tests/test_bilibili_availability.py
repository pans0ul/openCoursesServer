"""B站课程可用性：判定、分P对比、落库与检索过滤。"""

import tempfile
import unittest
from pathlib import Path

from scripts import server
from scripts.check_bilibili_availability import (
    apply_check,
    classify_probe,
    diff_parts,
    parts_from_payload,
)


class ClassifyProbeTests(unittest.TestCase):
    def test_ok_course(self):
        payload = {"code": 0, "data": {"state": 0, "pages": [{"cid": 1}]}}
        self.assertEqual(classify_probe(payload), ("ok", ""))

    def test_removed_course_is_missing(self):
        payload = {"code": -404, "message": "啥都木有"}
        availability, detail = classify_probe(payload)
        self.assertEqual(availability, "missing")
        self.assertIn("-404", detail)

    def test_restricted_course_is_private(self):
        payload = {"code": 62012, "message": "仅UP主自己可见"}
        availability, detail = classify_probe(payload)
        self.assertEqual(availability, "private")
        self.assertIn("62012", detail)

    def test_unexpected_code_stays_unknown(self):
        payload = {"code": -500, "message": "服务器错误"}
        self.assertEqual(classify_probe(payload), ("unknown", "code=-500 服务器错误"))

    def test_nonzero_state_is_private(self):
        payload = {"code": 0, "data": {"state": 1, "pages": [{"cid": 1}]}}
        self.assertEqual(classify_probe(payload), ("private", "state=1"))

    def test_empty_pages_stays_unknown(self):
        payload = {"code": 0, "data": {"state": 0, "pages": []}}
        self.assertEqual(classify_probe(payload), ("unknown", "empty pages"))


class PartsTests(unittest.TestCase):
    def test_part_numbers_and_titles_are_normalized(self):
        payload = {"data": {"pages": [
            {"page": 1, "cid": 100, "part": "<em>第一讲</em>"},
            {"cid": 200, "part": ""},
        ]}}
        self.assertEqual(parts_from_payload(payload, "BV1xx"), {
            "BV1xx-100": (1, "第一讲"),
            "BV1xx-200": (2, ""),
        })

    def test_diff_detects_added_removed_and_moved(self):
        existing = {
            "v1": (1, "第一讲"),
            "v2": (2, "第二讲"),
            "v3": (3, "第三讲"),
        }
        current = {
            "v1": (2, "第一讲"),
            "v2": (3, "第二讲"),
            "v4": (4, "第四讲"),
        }
        added, removed, moved = diff_parts(existing, current)
        self.assertEqual(added, ["v4"])
        self.assertEqual(removed, ["v3"])
        self.assertEqual(moved, ["v1", "v2"])


class ApplyCheckTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = server.DB_PATH
        server.DB_PATH = Path(self.temp_dir.name) / "courses.db"
        with server.connect() as db:
            db.execute("""INSERT INTO courses(id,platform,title,url,access_type,updated_at)
                          VALUES('c1','B站公开课','测试课程','https://www.bilibili.com/video/BV1xx',
                                 'free','2026-01-01')""")
            db.execute("""INSERT INTO course_videos(course_id,video_id,page_index,part_title)
                          VALUES('c1','v1',1,'第一讲'),('c1','v2',2,'第二讲')""")
            db.execute("""INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms)
                          VALUES('c1','v2','旧分P的字幕',0,1000)""")

    def tearDown(self):
        server.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_apply_updates_course_and_part_flags_without_deleting_subtitles(self):
        current = {"v1": (2, "第一讲（重排）"), "v3": (3, "第三讲")}
        with server.connect() as db:
            apply_check(db, "c1", "ok", "pages=2; +1 -1 ~1",
                        "2026-12-03T00:00:00+00:00", current, ["v2"])
            apply_check(db, "c1", "ok", "pages=2; +1 -1 ~1",
                        "2026-12-03T00:00:00+00:00", current, ["v2"])

        with server.connect() as db:
            course = db.execute(
                "SELECT availability,availability_checked_at,availability_detail FROM courses WHERE id='c1'"
            ).fetchone()
            self.assertEqual(course["availability"], "ok")
            self.assertEqual(course["availability_checked_at"], "2026-12-03T00:00:00+00:00")
            self.assertEqual(course["availability_detail"], "pages=2; +1 -1 ~1")

            parts = {row["video_id"]: (row["page_index"], row["available"]) for row in db.execute(
                "SELECT video_id,page_index,available FROM course_videos WHERE course_id='c1'")}
            self.assertEqual(parts, {"v1": (2, 1), "v3": (3, 1), "v2": (2, 0)})
            self.assertEqual(
                db.execute("SELECT count(*) FROM subtitles WHERE course_id='c1'").fetchone()[0], 1)

    def test_missing_course_is_marked_without_touching_parts(self):
        with server.connect() as db:
            apply_check(db, "c1", "missing", "code=-404 啥都木有",
                        "2026-12-03T00:00:00+00:00")

        with server.connect() as db:
            self.assertEqual(
                db.execute("SELECT availability FROM courses WHERE id='c1'").fetchone()[0], "missing")
            self.assertEqual(
                db.execute("SELECT count(*) FROM course_videos WHERE available=1").fetchone()[0], 2)


class SearchFilterTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = server.DB_PATH
        server.DB_PATH = Path(self.temp_dir.name) / "courses.db"
        with server.connect() as db:
            db.executemany("""INSERT INTO courses
                (id,platform,title,url,access_type,updated_at,availability)
                VALUES(?,?,?,?,'free','2026-01-01',?)""", [
                ("ok", "B站公开课", "线性代数公开课", "https://example.test/ok", "ok"),
                ("gone", "B站公开课", "已失效的线性代数课", "https://example.test/gone", "missing"),
            ])
            for rowid, course_id, video_id, text in [
                (1, "ok", "v1", "特征值和特征向量"),
                (2, "ok", "v2", "这条分P已经失效"),
                (3, "gone", "v3", "失效课程的字幕"),
            ]:
                db.execute("""INSERT INTO subtitles(id,course_id,video_id,text,start_ms,end_ms)
                              VALUES(?,?,?,?,0,1000)""", (rowid, course_id, video_id, text))
                db.execute("""INSERT INTO subtitle_search(rowid,text,course_id,video_id,start_ms,end_ms)
                              VALUES(?,?,?,?,0,1000)""", (rowid, text, course_id, video_id))
            db.execute("""INSERT INTO course_videos(course_id,video_id,page_index,part_title,available)
                          VALUES('ok','v2',2,'旧分P',0)""")

    def tearDown(self):
        server.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_course_search_skips_missing_courses(self):
        with server.connect() as db:
            rows = server.search(db, "线性代数")
        self.assertEqual([row["id"] for row in rows], ["ok"])

    def test_subtitle_search_skips_missing_courses_and_unavailable_parts(self):
        with server.connect() as db:
            rows = server.search_subtitles(db, "特征值")
        self.assertEqual([row["course_title"] for row in rows], ["线性代数公开课"])

        with server.connect() as db:
            rows = server.search_subtitles(db, "失效")
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
