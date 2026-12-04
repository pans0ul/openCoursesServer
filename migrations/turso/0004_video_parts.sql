-- 0004 · B站分P映射与课程可用性
--
-- course_videos：多分P课程的一分P一行，搜索返回的 video_url 会带 ?p=序号
-- courses.availability*：ok / unknown / missing / private
-- course_videos.available=0：该分P已从 B站消失，不再进入搜索结果
--
-- 建表语句已经包含 available，后面两条 ALTER 只针对旧库。

CREATE TABLE IF NOT EXISTS course_videos (
    course_id TEXT NOT NULL,
    video_id TEXT NOT NULL,
    page_index INTEGER NOT NULL DEFAULT 1,
    part_title TEXT DEFAULT '',
    available INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (course_id, video_id),
    FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS course_videos_course ON course_videos(course_id);

ALTER TABLE courses ADD COLUMN availability TEXT DEFAULT 'unknown';
ALTER TABLE courses ADD COLUMN availability_checked_at TEXT DEFAULT '';
ALTER TABLE courses ADD COLUMN availability_detail TEXT DEFAULT '';

ALTER TABLE course_videos ADD COLUMN available INTEGER NOT NULL DEFAULT 1;
