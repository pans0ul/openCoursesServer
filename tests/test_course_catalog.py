import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts import server
from scripts.ingest import import_captions, import_courses
from scripts.ingest_youtube import store_video
from scripts.transcribe_audio import store_segments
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
            metrics = migrated.execute("""SELECT view_count,like_count,comment_count,metrics_checked_at
                                          FROM courses WHERE id='legacy'""").fetchone()
            transcript_type = migrated.execute("PRAGMA table_info(subtitles)").fetchall()
        self.assertEqual(tuple(row), ("数学与统计", "线性代数", "课程", "free"))
        self.assertEqual(tuple(metrics), (None, None, None, ""))
        self.assertIn("transcript_type", [column[1] for column in transcript_type])

    def test_removed_163_platform_courses_and_source_are_purged(self):
        # 旧平台清理属于首次初始化时的一次性迁移：先在未初始化的库里写入遗留数据
        legacy = sqlite3.connect(server.DB_PATH)
        legacy.executescript("""
            CREATE TABLE courses (
                id TEXT PRIMARY KEY, platform TEXT NOT NULL, title TEXT NOT NULL,
                url TEXT NOT NULL, access_type TEXT DEFAULT 'unknown', updated_at TEXT NOT NULL
            );
            CREATE TABLE sources (
                id TEXT PRIMARY KEY, label TEXT NOT NULL, status TEXT NOT NULL,
                last_sync TEXT DEFAULT '', detail TEXT DEFAULT ''
            );
            CREATE TABLE subtitles (
                id INTEGER PRIMARY KEY, course_id TEXT NOT NULL, video_id TEXT DEFAULT '',
                text TEXT NOT NULL, start_ms INTEGER NOT NULL, end_ms INTEGER DEFAULT 0,
                source_url TEXT DEFAULT '', transcript_type TEXT DEFAULT 'platform',
                transcript_model TEXT DEFAULT ''
            );
            CREATE VIRTUAL TABLE subtitle_search USING fts5(
                text,course_id UNINDEXED,video_id UNINDEXED,start_ms UNINDEXED,end_ms UNINDEXED,
                tokenize='trigram'
            );
        """)
        legacy.execute("""INSERT INTO courses(id,platform,title,url,access_type,updated_at)
            VALUES('removed-course','网易云课堂','旧课程','https://study.163.com/course/1','free','2026-01-01')""")
        legacy.execute("""INSERT INTO courses(id,platform,title,url,access_type,updated_at)
            VALUES('kept-course','网易公开课','保留课程','https://open.163.com/course/1','free','2026-01-01')""")
        legacy.execute("""INSERT INTO sources(id,label,status,detail)
            VALUES('study163','网易云课堂','live','legacy source')""")
        legacy.execute("""INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms)
            VALUES('removed-course','video-1','旧字幕',0,1000)""")
        legacy.execute("""INSERT INTO subtitle_search(text,course_id,video_id,start_ms,end_ms)
            VALUES('旧字幕','removed-course','video-1',0,1000)""")
        legacy.commit()
        legacy.close()

        with server.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM courses WHERE platform='网易云课堂'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM subtitles WHERE course_id='removed-course'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM subtitle_search WHERE course_id='removed-course'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM sources WHERE id='study163'").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM courses WHERE id='kept-course'").fetchone()[0], 1)

    def test_youtube_video_metrics_are_saved_on_video_course(self):
        with server.connect() as db:
            course_id = store_video(db, "abc12345678", "测试课程", "测试频道", "公开课", {
                "viewCount": "12345", "likeCount": "678", "commentCount": "90"
            })
            row = db.execute("""SELECT view_count,like_count,comment_count,metrics_checked_at
                                FROM courses WHERE id=?""", (course_id,)).fetchone()
        self.assertEqual(tuple(row)[:3], (12345, 678, 90))
        self.assertTrue(row["metrics_checked_at"])

    def test_asr_segments_are_timestamped_searchable_and_replaceable(self):
        with server.connect() as db:
            db.execute("""INSERT INTO courses(id,platform,title,url,access_type,updated_at)
                VALUES('free-course','YouTube','公开课','https://example.test/video','free','2026-01-01')""")
            db.execute("""INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms,transcript_type)
                VALUES('free-course','video-1','平台字幕内容',1000,2000,'platform')""")
            db.execute("""INSERT INTO subtitle_search(text,course_id,video_id,start_ms,end_ms)
                VALUES('平台字幕内容','free-course','video-1',1000,2000)""")

        segments = [{"start": 3.2, "end": 4.8, "text": "自动识别的课堂内容"}]
        self.assertEqual(store_segments("free-course", "video-1", segments, "small"), 1)
        self.assertEqual(store_segments("free-course", "video-1", segments, "small"), 1)
        with server.connect() as db:
            rows = db.execute("""SELECT text,start_ms,end_ms,transcript_type,transcript_model
                FROM subtitles WHERE course_id='free-course' ORDER BY start_ms""").fetchall()
            hits = server.search_subtitles(db, "课堂内容")
            course = server.search(db, "公开课")[0]
        self.assertEqual(len(rows), 2)
        self.assertEqual(tuple(rows[1]), ("自动识别的课堂内容", 3200, 4800, "asr", "small"))
        self.assertEqual(hits[0]["transcript_type"], "asr")
        self.assertEqual(course["asr_segment_count"], 1)

    def test_asr_rejects_paid_or_unverified_courses(self):
        with server.connect() as db:
            db.execute("""INSERT INTO courses(id,platform,title,url,access_type,updated_at)
                VALUES('paid-course','测试平台','收费课','https://example.test/paid','paid','2026-01-01')""")
        with self.assertRaisesRegex(ValueError, "已确认免费的课程"):
            store_segments("paid-course", "video-1", [{"start": 0, "end": 1, "text": "字幕"}], "small")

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
            self.assertEqual(results[0]["subtitle_segment_count"], 1)
            self.assertEqual(results[0]["asr_segment_count"], 0)
            self.assertEqual(server.search(db, "付费课程"), [])
            self.assertEqual(server.search(db, "待核实课程"), [])
            hits = server.search_subtitles(db, "概率分布")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["time"], "00:00:01")

    def test_subtitle_hits_include_bilibili_part_url(self):
        with server.connect() as db:
            db.execute("""INSERT INTO courses(id,platform,title,url,access_type,updated_at)
                VALUES('bili','B站公开课','数据结构','https://www.bilibili.com/video/BV1nJ411V7bd','free','2026-01-01')""")
            db.execute("""INSERT INTO course_videos(course_id,video_id,page_index,part_title)
                VALUES('bili','BV1nJ411V7bd-141713718',12,'第12讲 栈')""")
            db.execute("""INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms)
                VALUES('bili','BV1nJ411V7bd-141713718','栈和队列',65000,70000)""")
            db.execute("""INSERT INTO subtitle_search(text,course_id,video_id,start_ms,end_ms)
                VALUES('栈和队列','bili','BV1nJ411V7bd-141713718',65000,70000)""")
            hits = server.search_subtitles(db, "栈和队列")

        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["page_index"], 12)
        self.assertEqual(hits[0]["part_title"], "第12讲 栈")
        self.assertEqual(
            hits[0]["video_url"],
            "https://www.bilibili.com/video/BV1nJ411V7bd?p=12",
        )

    def test_short_subtitle_query_uses_part_url_and_first_part_stays_clean(self):
        with server.connect() as db:
            db.execute("""INSERT INTO courses(id,platform,title,url,access_type,updated_at)
                VALUES('bili','B站公开课','数据结构','https://www.bilibili.com/video/BV1nJ411V7bd','free','2026-01-01')""")
            db.execute("""INSERT INTO course_videos(course_id,video_id,page_index,part_title)
                VALUES('bili','part-1',1,'第1讲 绪论')""")
            db.execute("""INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms)
                VALUES('bili','part-1','栈结构',1000,2000)""")
            db.execute("""INSERT INTO subtitle_search(text,course_id,video_id,start_ms,end_ms)
                VALUES('栈结构','bili','part-1',1000,2000)""")
            hits = server.search_subtitles(db, "栈结")

        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["video_url"], "https://www.bilibili.com/video/BV1nJ411V7bd")
        self.assertEqual(hits[0]["part_title"], "第1讲 绪论")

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
