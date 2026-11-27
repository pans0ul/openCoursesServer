import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts import server
from scripts.ingest import import_captions, import_courses
from taxonomy import TAXONOMY, classify_course


class CourseCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        server.DB_PATH = Path(self.temp_dir.name) / "courses_catalog.db"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_taxonomy_classifies_common_subjects_and_preserves_unknowns(self):
        self.assertEqual(classify_course("MIT Linear Algebra"), ("数学与统计", "线性代数"))
        self.assertEqual(classify_course("哈佛大学公正课程 Justice"), ("法律与公共事务", "法学"))
        self.assertEqual(classify_course("无明确学科词的公开课"), ("跨学科与通识", "其他/待分类"))
        self.assertEqual(len(TAXONOMY), 15)

    def test_legacy_database_migrates_without_losing_course(self):
        db = sqlite3.connect(server.DB_PATH)
        db.execute("""CREATE TABLE courses (
            id TEXT PRIMARY KEY, platform TEXT NOT NULL, title TEXT NOT NULL,
            teacher TEXT DEFAULT '', institution TEXT DEFAULT '', category TEXT DEFAULT '',
            url TEXT NOT NULL, source_url TEXT DEFAULT '', summary TEXT DEFAULT '',
            cover_url TEXT DEFAULT '', updated_at TEXT NOT NULL
        )""")
        db.execute("""INSERT INTO courses(id,platform,title,category,url,updated_at)
                      VALUES('legacy','B站公开课','MIT Linear Algebra','公开课','https://example.test/course','2026-01-01')""")
        db.commit()
        db.close()

        with server.connect() as migrated:
            row = migrated.execute("""SELECT category,subcategory,course_type,access_type
                                      FROM courses WHERE id='legacy'""").fetchone()
        self.assertEqual(tuple(row), ("数学与统计", "线性代数", "课程", "free"))

    def test_search_hides_paid_and_unverified_courses_and_returns_ratings(self):
        path = Path(self.temp_dir.name) / "captions.jsonl"
        row = {
            "course": {
                "platform": "测试平台", "title": "概率论入门", "url": "https://example.test/free",
                "access_type": "free", "rating": {
                    "value": 4.7, "scale": 5, "count": 42,
                    "source": "课程页", "checked_at": "2026-11-24"
                }
            },
            "video_id": "v1", "start_ms": 1000, "end_ms": 2000,
            "text": "概率分布与随机变量", "source_url": "https://example.test/source"
        }
        path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
        self.assertEqual(import_captions(str(path)), 1)

        with server.connect() as db:
            db.execute("""INSERT INTO courses(
                id,platform,title,category,subcategory,course_type,access_type,url,updated_at
            ) VALUES('paid','测试平台','付费课程','数学与统计','微积分','课程','paid',
                    'https://example.test/paid','2026-01-01')""")
            db.execute("""INSERT INTO courses(
                id,platform,title,category,subcategory,course_type,access_type,url,updated_at
            ) VALUES('unknown','测试平台','待核实课程','数学与统计','微积分','课程','unknown',
                    'https://example.test/unknown','2026-01-01')""")

            results = server.search(db, "概率论入门")
            self.assertEqual([item["title"] for item in results], ["概率论入门"])
            self.assertEqual((results[0]["rating_value"], results[0]["rating_count"]), (4.7, 42))
            self.assertEqual(server.search(db, "付费课程"), [])
            self.assertEqual(server.search(db, "待核实课程"), [])
            hits = server.search_subtitles(db, "概率分布")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["time"], "00:00:01")

    def test_paid_course_and_invalid_rating_are_rejected(self):
        path = Path(self.temp_dir.name) / "captions.jsonl"
        paid = {
            "course": {"platform": "测试平台", "title": "付费课程", "url": "https://example.test/paid",
                       "access_type": "paid"},
            "start_ms": 0, "text": "课程内容"
        }
        path.write_text(json.dumps(paid, ensure_ascii=False) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "付费课程"):
            import_captions(str(path))

        invalid = {
            "course": {"platform": "测试平台", "title": "评分错误", "url": "https://example.test/rating",
                       "access_type": "free", "rating": {"value": 6, "scale": 5}},
            "start_ms": 0, "text": "课程内容"
        }
        path.write_text(json.dumps(invalid, ensure_ascii=False) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "评分必须满足"):
            import_captions(str(path))

    def test_metadata_only_course_can_store_rating_without_becoming_subtitle_searchable(self):
        path = Path(self.temp_dir.name) / "courses.jsonl"
        row = {"course": {
            "platform": "测试平台", "title": "艺术史公开课", "url": "https://example.test/art-history",
            "access_type": "free", "rating": {
                "value": 4.9, "scale": 5, "count": 120,
                "source": "课程页", "checked_at": "2026-11-24"
            }
        }}
        path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
        self.assertEqual(import_courses(str(path)), 1)
        with server.connect() as db:
            results = server.search(db, "艺术史公开课")
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]["rating_value"], 4.9)
            self.assertEqual(server.search_subtitles(db, "画作鉴赏"), [])


if __name__ == "__main__":
    unittest.main()
