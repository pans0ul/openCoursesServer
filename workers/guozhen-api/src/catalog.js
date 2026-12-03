/** 公开课数据访问：REST 与 MCP 工具共用的检索/统计查询。 */

import { AVAILABLE_COURSE, ftsQuery, timestamp, videoUrl } from "./shared.js";
import { turso } from "./turso.js";
import { TAXONOMY, classifyCourse } from "./taxonomy.js";

/** 工具参数不合法时抛出，由 MCP 层转成 isError 结果。 */
export class ToolError extends Error {}

const COURSE_META_COLUMNS = [
  "c.title", "c.teacher", "c.institution", "c.category", "c.subcategory", "c.tags", "c.summary",
];

export function boundedLimit(value, fallback = 10, maximum = 50) {
  if (value === null || value === undefined || value === "") return fallback;
  const number = Number(value);
  if (!Number.isInteger(number)) throw new ToolError("limit 必须是整数");
  return Math.max(1, Math.min(number, maximum));
}

export function courseBrief(row) {
  return {
    id: row.id,
    title: row.title,
    platform: row.platform,
    url: row.url,
    teacher: row.teacher,
    institution: row.institution,
    category: row.category,
    subcategory: row.subcategory,
    course_type: row.course_type,
    rating: row.rating_value,
    rating_scale: row.rating_scale,
    cover_url: row.cover_url,
    availability: row.availability ?? "unknown",
  };
}

/** 课程搜索：课程元数据 LIKE，3 字以上叠加字幕 FTS，避免扫 159 万行字幕。 */
export async function searchCourses(env, options = {}) {
  const query = String(options.query || "").trim();
  const category = String(options.category || "").trim();
  const platform = String(options.platform || "").trim();
  const limit = Math.max(1, Math.min(Number(options.limit) || 200, 500));

  let sql = "SELECT DISTINCT c.* FROM courses c";
  const args = [];
  if (query) {
    const parts = COURSE_META_COLUMNS.map((column) => `${column} LIKE ?`);
    args.push(...COURSE_META_COLUMNS.map(() => `%${query}%`));
    if (query.length >= 3) {
      parts.push("c.id IN (SELECT course_id FROM subtitle_search WHERE subtitle_search MATCH ?)");
      args.push(ftsQuery(query));
    }
    sql += ` WHERE c.access_type='free' AND ${AVAILABLE_COURSE} AND (${parts.join(" OR ")})`;
  } else {
    sql += ` WHERE c.access_type='free' AND ${AVAILABLE_COURSE}`;
  }
  if (category && category !== "全部") {
    sql += " AND c.category LIKE ?";
    args.push(`%${category}%`);
  }
  if (platform) {
    sql += " AND c.platform=?";
    args.push(platform);
  }
  sql += " ORDER BY c.updated_at DESC, c.title LIMIT ?";
  args.push(limit);

  const [rows] = await turso(env, [{ sql, args }]);
  return rows;
}

/** 字幕全文检索：trigram 索引只覆盖 3 字以上查询。 */
export async function searchSubtitles(env, options = {}) {
  const query = String(options.query || "").trim();
  const limit = Math.max(1, Math.min(Number(options.limit) || 100, 500));
  if (!query) return [];
  if (query.length < 3) {
    throw new ToolError("字幕检索至少需要 3 个字符（trigram 索引限制）");
  }
  const [rows] = await turso(env, [{
    sql: `SELECT c.title AS course_title, c.platform, c.url AS course_url,
                 c.cover_url, f.video_id, f.text, f.start_ms, f.end_ms,
                 s.transcript_type, s.transcript_model,
                 v.page_index, v.part_title
          FROM subtitle_search f
          JOIN subtitles s ON s.course_id=f.course_id AND s.video_id=f.video_id
            AND s.start_ms=f.start_ms AND s.end_ms=f.end_ms AND s.text=f.text
          JOIN courses c ON c.id=f.course_id
          LEFT JOIN course_videos v ON v.course_id=f.course_id AND v.video_id=f.video_id
          WHERE c.access_type='free' AND ${AVAILABLE_COURSE}
            AND (v.available IS NULL OR v.available=1)
            AND subtitle_search MATCH ?
          ORDER BY c.title LIMIT ?`,
    args: [ftsQuery(query), limit],
  }]);
  return rows.map((row) => ({
    ...row,
    time: timestamp(row.start_ms),
    video_url: videoUrl(row.course_url, row.platform, row.page_index),
  }));
}

/** 单门课程详情，附带字幕统计。 */
export async function getCourse(env, courseId) {
  const id = String(courseId || "").trim();
  if (!id) throw new ToolError("course_id 不能为空");
  const [courseRows, countRows] = await turso(env, [
    { sql: "SELECT * FROM courses WHERE id=? AND access_type='free'", args: [id] },
    {
      sql: `SELECT count(*) AS total,
                   sum(CASE WHEN transcript_type='asr' THEN 1 ELSE 0 END) AS asr_total
            FROM subtitles WHERE course_id=?`,
      args: [id],
    },
  ]);
  const course = courseRows[0];
  if (!course) return { found: false, course: null };
  const counts = countRows[0] || {};
  return {
    found: true,
    course: {
      ...course,
      subtitle_segment_count: Number(counts.total || 0),
      asr_segment_count: Number(counts.asr_total || 0),
    },
  };
}

export function taxonomy() {
  return TAXONOMY;
}

/** 按一级/二级学科统计课程、可检索课程与带评价课程。 */
export async function coverageRows(env) {
  const [rows] = await turso(env, [{
    sql: `SELECT c.category,c.subcategory,COUNT(*) AS courses,
                 SUM(CASE WHEN EXISTS(SELECT 1 FROM subtitles s WHERE s.course_id=c.id) THEN 1 ELSE 0 END) AS searchable_courses,
                 SUM(CASE WHEN c.rating_value IS NOT NULL THEN 1 ELSE 0 END) AS rated_courses
          FROM courses c WHERE c.access_type='free'
          GROUP BY c.category,c.subcategory ORDER BY c.category,c.subcategory`,
  }]);
  return rows;
}

/** 各来源平台的课程与字幕统计。 */
export async function platformRows(env) {
  const [rows] = await turso(env, [{
    sql: `SELECT c.platform, COUNT(*) AS courses,
                 SUM(CASE WHEN EXISTS(SELECT 1 FROM subtitles s WHERE s.course_id=c.id) THEN 1 ELSE 0 END) AS searchable_courses,
                 (SELECT COUNT(*) FROM subtitles s2 JOIN courses c2 ON c2.id=s2.course_id
                   WHERE c2.platform=c.platform) AS subtitle_segments
          FROM courses c WHERE c.access_type='free'
          GROUP BY c.platform ORDER BY courses DESC`,
  }]);
  return rows;
}

/** 按学习目标推荐：先按关键词搜，数量不足再按命中的一级学科补齐。 */
export async function recommendCourses(env, options = {}) {
  const goal = String(options.goal || "").trim();
  if (!goal) throw new ToolError("goal 不能为空");
  const limit = boundedLimit(options.limit, 5, 20);
  const [category, subcategory] = classifyCourse(goal);

  const collected = await searchCourses(env, { query: goal, limit });
  if (collected.length < limit && category && category !== "跨学科与通识") {
    const seen = new Set(collected.map((row) => row.id));
    const fallback = await searchCourses(env, { category, limit });
    for (const row of fallback) {
      if (seen.has(row.id)) continue;
      collected.push(row);
      seen.add(row.id);
      if (collected.length >= limit) break;
    }
  }

  return {
    goal,
    matched_category: category,
    matched_subcategory: subcategory,
    count: Math.min(collected.length, limit),
    courses: collected.slice(0, limit).map(courseBrief),
  };
}
