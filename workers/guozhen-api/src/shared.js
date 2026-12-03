/** HTTP 响应、时间戳与查询参数的公共小工具。 */

export function corsHeaders() {
  return {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers":
      "Content-Type, Authorization, x-api-key, Mcp-Session-Id, MCP-Protocol-Version",
    "Access-Control-Expose-Headers": "Mcp-Session-Id",
  };
}

export function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      ...corsHeaders(),
    },
  });
}

export function ftsQuery(query) {
  return `"${query.replace(/"/g, '""')}"`;
}

/** 已确认失效或受限的课程不再进入检索结果。 */
export const AVAILABLE_COURSE =
  "COALESCE(c.availability,'unknown') NOT IN ('missing','private')";

export function parseLimit(raw, fallback) {
  const value = Number.parseInt(raw ?? "", 10);
  if (!Number.isFinite(value)) return fallback;
  return Math.max(1, Math.min(value, 500));
}

/** B站多分P：把课程根链接补成能跳到对应分P的链接。 */
export function videoUrl(courseUrl, platform, pageIndex) {
  if (!courseUrl) return "";
  if (platform !== "B站公开课") return courseUrl;
  const page = Number.parseInt(pageIndex ?? "1", 10);
  if (!Number.isFinite(page) || page <= 1) return courseUrl;
  return courseUrl + (courseUrl.includes("?") ? "&" : "?") + `p=${page}`;
}

export function timestamp(ms) {
  const seconds = Math.max(0, Math.floor(Number(ms || 0) / 1000));
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(Math.floor(seconds / 3600))}:${pad(Math.floor((seconds % 3600) / 60))}:${pad(seconds % 60)}`;
}
