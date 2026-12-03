/**
 * 果真Server · Cloudflare Worker API
 *
 * 职责：公开课程索引、Agent 问答、OAuth 登录、站内评分与接入申请，
 * 数据存 Turso（libSQL）。
 *
 * 环境变量（wrangler secret put）：
 *   TURSO_URL / TURSO_TOKEN
 *   OPENROUTER_API_KEY
 *   GITHUB_OAUTH_CLIENT_ID / GITHUB_OAUTH_CLIENT_SECRET
 *   GOOGLE_OAUTH_CLIENT_ID / GOOGLE_OAUTH_CLIENT_SECRET（可选）
 * 普通变量（wrangler.jsonc vars）：
 *   OPENROUTER_MODEL / OPENROUTER_PROVIDER / OPENROUTER_REASONING
 */

import {
  handleAccount, handleAdminApplicationUpdate, handleAdminApplications,
  handleApply, handleKeyMcp, handleLogout, handleRating,
} from "./account.js";
import { agentCard, handleA2ARpc, handleA2ATasksSend } from "./a2a.js";
import { emailLoginEnabled, handleEmailStart, handleEmailVerify } from "./emailauth.js";
import { handleAgent } from "./agent.js";
import { enforceApiKey, handleCreateKey, handleRevokeKey, handleUsage } from "./keys.js";
import { handleMcp } from "./mcp.js";
import { handleOAuthCallback, handleOAuthStart, oauthProviders } from "./oauth.js";
import { AVAILABLE_COURSE, corsHeaders, ftsQuery, json, parseLimit, timestamp, videoUrl } from "./shared.js";
import { turso } from "./turso.js";
import { SERVER_VERSION } from "./version.js";

const PROJECT = "GuozhenServer";
const SEARCH_RATE_LIMIT = 120;
const OAUTH_PROVIDER_IDS = ["github", "google"];
const API_KEY_ROUTES = { "/api/search": "GET", "/api/search_subtitles": "GET", "/api/agent": "POST" };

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

    const isApi = path.startsWith("/api/");
    const isProtocol = path === "/ai-mcp/streamable/mcp"
      || path === "/a2a" || path === "/a2a/tasks/send"
      || path === "/.well-known/agent.json" || path === "/.well-known/agent-card.json";
    if (isApi || isProtocol) {
      if (request.method === "OPTIONS") {
        return new Response(null, { status: 204, headers: corsHeaders() });
      }
      return isApi ? routeApi(request, env, url, path) : routeProtocol(request, env, path);
    }

    if (STATIC_REWRITES[path]) {
      const target = new URL(STATIC_REWRITES[path], url);
      target.search = url.search;
      return env.ASSETS.fetch(new Request(target, request));
    }
    return env.ASSETS.fetch(request);
  },
};

function routeProtocol(request, env, path) {
  const method = request.method;

  if (path === "/ai-mcp/streamable/mcp") {
    if (method === "POST") return handleMcp(request, env);
    if (method === "DELETE") {
      return new Response(null, {
        status: 204,
        headers: { ...corsHeaders(), "Access-Control-Expose-Headers": "Mcp-Session-Id" },
      });
    }
    return json({ error: "该端点只支持 POST（Streamable HTTP）" }, 405);
  }

  if (path === "/a2a") {
    if (method !== "POST") return json({ error: "该端点只支持 POST" }, 405);
    return handleA2ARpc(request, env);
  }

  if (path === "/a2a/tasks/send") {
    if (method !== "POST") return json({ error: "该端点只支持 POST" }, 405);
    return handleA2ATasksSend(request, env);
  }

  if (method !== "GET" && method !== "HEAD") {
    return json({ error: "该接口只支持 GET" }, 405);
  }
  return json(agentCard(request));
}

async function routeApi(request, env, url, path) {
  const method = request.method;

  // 公开接口允许匿名访问；带 Bearer Key 时额外校验额度/QPS 并计入使用统计。
  if (API_KEY_ROUTES[path] === method) {
    const denied = await enforceApiKey(request, env, path);
    if (denied) return denied;
  }

  if (path === "/api/agent") {
    if (method !== "POST") return json({ error: "该接口只支持 POST" }, 405);
    return handleAgent(request, env);
  }

  if (path === "/api/auth/providers") {
    if (method !== "GET") return json({ error: "该接口只支持 GET" }, 405);
    return json({
      providers: oauthProviders(env).map((item) => item.id),
      email: emailLoginEnabled(env),
    });
  }

  if (path === "/api/auth/email/start" || path === "/api/auth/email/verify") {
    if (method !== "POST") return json({ error: "该接口只支持 POST" }, 405);
    return path.endsWith("/start")
      ? handleEmailStart(request, env)
      : handleEmailVerify(request, env);
  }

  const oauthMatch = path.match(/^\/api\/auth\/([a-z]+)\/(start|callback)$/);
  if (oauthMatch && OAUTH_PROVIDER_IDS.includes(oauthMatch[1])) {
    if (method !== "GET" && method !== "HEAD") {
      return json({ error: "该接口只支持 GET" }, 405);
    }
    return oauthMatch[2] === "start"
      ? handleOAuthStart(request, env, oauthMatch[1])
      : handleOAuthCallback(request, env, oauthMatch[1]);
  }

  if (path === "/api/auth/logout") {
    if (method !== "POST") return json({ error: "该接口只支持 POST" }, 405);
    return handleLogout(request, env);
  }

  if (path === "/api/account") {
    if (method !== "GET") return json({ error: "该接口只支持 GET" }, 405);
    return handleAccount(request, env);
  }

  if (path === "/api/account/keys") {
    if (method !== "POST") return json({ error: "该接口只支持 POST" }, 405);
    return handleCreateKey(request, env);
  }

  if (path === "/api/account/usage") {
    if (method !== "GET") return json({ error: "该接口只支持 GET" }, 405);
    return handleUsage(request, env, url);
  }

  if (path === "/api/admin/applications") {
    if (method !== "GET") return json({ error: "该接口只支持 GET" }, 405);
    return handleAdminApplications(request, env, url);
  }

  const adminAppMatch = path.match(/^\/api\/admin\/applications\/([^/]+)$/);
  if (adminAppMatch) {
    if (method !== "POST") return json({ error: "该接口只支持 POST" }, 405);
    return handleAdminApplicationUpdate(request, env, decodeURIComponent(adminAppMatch[1]));
  }

  const revokeMatch = path.match(/^\/api\/account\/keys\/([^/]+)\/revoke$/);
  if (revokeMatch) {
    if (method !== "POST") return json({ error: "该接口只支持 POST" }, 405);
    return handleRevokeKey(request, env, decodeURIComponent(revokeMatch[1]));
  }

  const mcpCapsMatch = path.match(/^\/api\/account\/keys\/([^/]+)\/mcp$/);
  if (mcpCapsMatch) {
    if (method !== "POST") return json({ error: "该接口只支持 POST" }, 405);
    return handleKeyMcp(request, env, decodeURIComponent(mcpCapsMatch[1]));
  }

  if (path === "/api/apply") {
    if (method !== "POST") return json({ error: "该接口只支持 POST" }, 405);
    return handleApply(request, env);
  }

  const ratingMatch = path.match(/^\/api\/courses\/([^/]+)\/rating$/);
  if (ratingMatch) {
    if (method !== "POST") return json({ error: "该接口只支持 POST" }, 405);
    return handleRating(request, env, decodeURIComponent(ratingMatch[1]));
  }

  if (method !== "GET" && method !== "HEAD") {
    return json({
      error: "该接口暂未迁移到边缘运行时",
      hint: "MCP 与 A2A 仍由源站 scripts/server.py 提供",
    }, 501);
  }
  return handleApi(request, env, url, path);
}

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
    hint: "MCP、A2A 与申请审核仍由源站 scripts/server.py 提供",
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
    capabilities: [
      "search", "search_subtitles", "agent", "account", "rating", "apply",
      "api_keys", "usage", "mcp", "a2a", "admin",
      ...(emailLoginEnabled(env) ? ["email_login"] : []),
    ],
    oauth_providers: oauthProviders(env).map((item) => item.id),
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
    sql += " WHERE c.access_type='free' AND "
      + `${AVAILABLE_COURSE} AND (c.title LIKE ? OR c.teacher LIKE ?`
      + " OR c.institution LIKE ? OR c.category LIKE ? OR c.subcategory LIKE ?"
      + " OR c.tags LIKE ? OR c.summary LIKE ?";
    for (let i = 0; i < 7; i += 1) args.push(`%${q}%`);
    if (q.length >= 3) {
      sql += " OR c.id IN (SELECT course_id FROM subtitle_search WHERE subtitle_search MATCH ?)";
      args.push(ftsQuery(q));
    }
    sql += ")";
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
              JOIN courses c ON c.id=subtitle_search.course_id
              LEFT JOIN course_videos v
                ON v.course_id=subtitle_search.course_id AND v.video_id=subtitle_search.video_id
              WHERE ${AVAILABLE_COURSE}
                AND (v.available IS NULL OR v.available=1)
                AND subtitle_search MATCH ? LIMIT 400`,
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
    args: [ftsQuery(q), limit],
  }]);
  const results = rows.map((row) => ({
    ...row,
    time: timestamp(row.start_ms),
    video_url: videoUrl(row.course_url, row.platform, row.page_index),
  }));
  return json({ results, count: results.length, query: q });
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
