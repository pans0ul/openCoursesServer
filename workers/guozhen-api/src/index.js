/**
 * 果真Server · Cloudflare Worker 只读 API
 *
 * 职责：把公开课程索引的只读查询放到 Workers 边缘，数据存 Turso（libSQL）。
 * 登录、API Key、评分、Agent、申请等写操作仍在 scripts/server.py，后续再迁移。
 *
 * 环境变量（wrangler secret put）：
 *   TURSO_URL   https://<db>-<org>.turso.io
 *   TURSO_TOKEN  Turso 数据库 token
 */

const SERVER_VERSION = "1.5.1";
const PROJECT = "GuozhenServer";
const SEARCH_RATE_LIMIT = 120;

const STATIC_REWRITES = {
  "/": "/index.html",
  "/about": "/about.html",
  "/terms": "/terms.html",
  "/privacy": "/privacy.html",
  "/account": "/account.html",
  "/account/": "/account.html",
};

const rateBuckets = new Map();

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const path = url.pathname;

    if (path.startsWith("/api/")) {
      if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: corsHeaders() });
      if (request.method !== "GET" && request.method !== "HEAD") {
        return json({ error: "该接口只支持 GET" }, 405);
      }
      return handleApi(request, env, url, path);
    }

    if (STATIC_REWRITES[path]) {
      return env.ASSETS.fetch(new Request(new URL(STATIC_REWRITES[path], url), request));
    }
    return env.ASSETS.fetch(request);
  },
};

async function handleApi(request, env, url, path) {
  try {
    if (path === "/api/health") return await health(env);
    if (path === "/api/search") return await searchCourses(env, url, request);
    if (path === "/api/search_subtitles") return await searchSubtitles(env, url, request);
  } catch (error) {
    console.error("api failed", path, error?.stack || error);
    return json({ error: "索引服务暂不可用", detail: String(error?.message || error) }, 503);
  }

  return json({
    error: "该接口暂未迁移到边缘运行时",
    hint: "账户、评分、Agent 等接口仍由 scripts/server.py 提供",
  }, 404);
}

async function health(env) {
  const [[courseRow], [subtitleRow], sources] = await turso(env, [
    { sql: "SELECT count(*) AS courses FROM courses" },
    { sql: "SELECT count(*) AS subtitles FROM subtitles" },
    { sql: "SELECT * FROM sources ORDER BY id" },
  ]);
  return json({
    ok: true,
    project: PROJECT,
    version: SERVER_VERSION,
    runtime: "cloudflare-workers",
    // 边缘版只迁移了只读检索；MCP/A2A/账户仍在源站，避免客户端误连
    capabilities: ["search", "search_subtitles"],
    courses: courseRow?.courses ?? 0,
    subtitle_segments: subtitleRow?.subtitles ?? 0,
    sources,
  });
}

async function searchCourses(env, url, request) {
  const limited = rateLimited(clientIp(request), SEARCH_RATE_LIMIT);
  if (limited) return json({ error: "搜索太频繁，请稍后再试" }, 429);

  const q = (url.searchParams.get("q") || "").trim();
  const category = (url.searchParams.get("category") || "").trim();
  const platform = (url.searchParams.get("platform") || "").trim();
  const limit = parseLimit(url.searchParams.get("limit"), 200);

  let sql = "SELECT DISTINCT c.* FROM courses c";
  const args = [];
  if (q) {
    // 不在 subtitles 上做 LIKE：1,588,155 行的全表扫描会把 Turso 免费额度一次打光。
    // 3 字以上用 FTS5 找命中课程，短词只匹配课程元数据。
    sql += " WHERE c.access_type='free' AND (c.title LIKE ? OR c.teacher LIKE ?"
      + " OR c.institution LIKE ? OR c.category LIKE ? OR c.subcategory LIKE ?"
      + " OR c.tags LIKE ? OR c.summary LIKE ?";
    for (let i = 0; i < 7; i += 1) args.push(`%${q}%`);
    if (q.length >= 3) {
      sql += " OR c.id IN (SELECT course_id FROM subtitle_search WHERE subtitle_search MATCH ?)";
      args.push(ftsQuery(q));
    }
    sql += ")";
  } else {
    sql += " WHERE c.access_type='free'";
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
  if (!rows.length) return json({ results: [], count: 0, query: q });

  const placeholders = rows.map(() => "?").join(",");
  // 统计与 FTS 命中互不依赖，并行发两个请求，少一次串行往返
  const countsPromise = turso(env, [{
    sql: `SELECT course_id,count(*) AS total,
                 sum(CASE WHEN transcript_type='asr' THEN 1 ELSE 0 END) AS asr_total
          FROM subtitles WHERE course_id IN (${placeholders}) GROUP BY course_id`,
    args: rows.map((row) => row.id),
  }]).then(([counts]) => counts);

  const hitsPromise = q.length >= 3
    ? turso(env, [{
        sql: `SELECT subtitle_search.text,subtitle_search.start_ms,
                     subtitle_search.course_id,s.transcript_type,s.transcript_model
              FROM subtitle_search LEFT JOIN subtitles s
                ON s.course_id=subtitle_search.course_id AND s.video_id=subtitle_search.video_id
                AND s.start_ms=subtitle_search.start_ms AND s.end_ms=subtitle_search.end_ms
                AND s.text=subtitle_search.text
              WHERE subtitle_search MATCH ? LIMIT 400`,
        args: [ftsQuery(q)],
      }]).then(([hits]) => hits).catch(() => [])
    : Promise.resolve([]);

  const [counts, hitRows] = await Promise.all([countsPromise, hitsPromise]);
  const countById = new Map(counts.map((row) => [row.course_id, row]));
  const hitsById = new Map();
  for (const hit of hitRows) {
    const list = hitsById.get(hit.course_id) || [];
    if (list.length < 4) {
      list.push([timestamp(hit.start_ms), hit.text, hit.transcript_type || "platform", hit.transcript_model || ""]);
      hitsById.set(hit.course_id, list);
    }
  }

  const results = rows.map((row) => {
    const count = countById.get(row.id);
    return {
      ...row,
      subtitle_segment_count: count?.total ?? 0,
      asr_segment_count: count?.asr_total ?? 0,
      hits: hitsById.get(row.id) || [],
    };
  });
  return json({ results, count: results.length, query: q });
}

async function searchSubtitles(env, url, request) {
  const limited = rateLimited(clientIp(request), SEARCH_RATE_LIMIT);
  if (limited) return json({ error: "搜索太频繁，请稍后再试" }, 429);

  const q = (url.searchParams.get("q") || "").trim();
  const limit = parseLimit(url.searchParams.get("limit"), 100);
  if (!q) return json({ results: [], count: 0, query: "" });
  if (q.length < 3) {
    // trigram 索引不覆盖 1–2 字查询，退回全表 instr 会读 159 万行，直接拒绝更安全
    return json({
      results: [], count: 0, query: q,
      hint: "字幕检索至少需要 3 个字符（trigram 索引限制）",
    });
  }

  const [rows] = await turso(env, [{
    sql: `SELECT c.title AS course_title, c.platform, c.url AS course_url,
                 c.cover_url, f.video_id, f.text, f.start_ms, f.end_ms,
                 s.transcript_type, s.transcript_model
          FROM subtitle_search f
          JOIN subtitles s ON s.course_id=f.course_id AND s.video_id=f.video_id
            AND s.start_ms=f.start_ms AND s.end_ms=f.end_ms AND s.text=f.text
          JOIN courses c ON c.id=f.course_id
          WHERE c.access_type='free' AND subtitle_search MATCH ?
          ORDER BY c.title LIMIT ?`,
    args: [ftsQuery(q), limit],
  }]);
  const results = rows.map((row) => ({ ...row, time: timestamp(row.start_ms) }));
  return json({ results, count: results.length, query: q });
}

/** Turso HTTP /v2/pipeline：一次请求执行多条语句，避免逐条往返。 */
async function turso(env, statements) {
  if (!env.TURSO_URL || !env.TURSO_TOKEN) {
    throw new Error("TURSO_URL / TURSO_TOKEN 未配置");
  }
  const endpoint = `${env.TURSO_URL.replace(/\/+$/, "")}/v2/pipeline`;
  const response = await fetch(endpoint, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${env.TURSO_TOKEN}`,
    },
    body: JSON.stringify({
      requests: [
        ...statements.map(({ sql, args = [] }) => ({
          type: "execute",
          stmt: { sql, args: args.map(toArg) },
        })),
        { type: "close" },
      ],
    }),
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`Turso ${response.status}: ${detail.slice(0, 200)}`);
  }
  const payload = await response.json();
  return statements.map((_, index) => {
    const result = payload.results[index];
    if (!result || result.type === "error") {
      throw new Error(result?.error?.message || "Turso 执行失败");
    }
    const cols = result.response.result.cols.map((col) => col.name);
    return result.response.result.rows.map((row) => {
      const record = {};
      row.forEach((value, i) => { record[cols[i]] = fromValue(value); });
      return record;
    });
  });
}

function toArg(value) {
  if (value === null || value === undefined) return { type: "null" };
  if (typeof value === "number") {
    return Number.isInteger(value)
      ? { type: "integer", value: String(value) }
      : { type: "float", value };
  }
  return { type: "text", value: String(value) };
}

function fromValue(value) {
  switch (value.type) {
    case "integer": return Number(value.value);
    case "float": return Number(value.value);
    case "text": return value.value;
    case "blob": return value.value || "";
    default: return null;
  }
}

function ftsQuery(query) {
  return `"${query.replace(/"/g, '""')}"`;
}

function parseLimit(raw, fallback) {
  const value = Number.parseInt(raw ?? "", 10);
  if (!Number.isFinite(value)) return fallback;
  return Math.max(1, Math.min(value, 500));
}

function timestamp(ms) {
  const seconds = Math.max(0, Math.floor(Number(ms || 0) / 1000));
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(Math.floor(seconds / 3600))}:${pad(Math.floor((seconds % 3600) / 60))}:${pad(seconds % 60)}`;
}

/** 边缘实例内的粗粒度限流；精确额度仍由源站账户体系保证。 */
function rateLimited(ip, perMinute) {
  if (!ip) return false;
  const now = Date.now();
  if (rateBuckets.size > 5000) {
    for (const [key, bucket] of rateBuckets) {
      if (now - bucket.start >= 60_000) rateBuckets.delete(key);
    }
  }
  const bucket = rateBuckets.get(ip);
  if (!bucket || now - bucket.start >= 60_000) {
    rateBuckets.set(ip, { start: now, count: 1 });
    return false;
  }
  bucket.count += 1;
  return bucket.count > perMinute;
}

function clientIp(request) {
  return request.headers.get("CF-Connecting-IP") || "";
}

function corsHeaders() {
  return {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization, x-api-key",
  };
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      ...corsHeaders(),
    },
  });
}
