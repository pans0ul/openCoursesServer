/** 账户、评分与接入申请（边缘版写接口）。 */

import { json } from "./shared.js";
import { currentUser, destroySession, serializeCookie, sessionCookieName } from "./session.js";
import { turso } from "./turso.js";
import { nextResetAt } from "./keys.js";
import { MCP_TOOL_NAMES, parseCapabilities, toolSummaries } from "./mcp-tools.js";

const ACCOUNT_CAPABILITIES = ["profile", "rating", "apply", "api_keys", "usage", "mcp"];
const ACCOUNT_QUOTA = 1000;
const APPLY_RATE_LIMIT = 5;
const APPLY_RATE_WINDOW = 3600_000;

const PLANS = {
  personal_free: { label: "个人免费版", type: "personal" },
  enterprise_free: { label: "企业免费版", type: "enterprise" },
  enterprise_pro: { label: "企业专业版", type: "enterprise" },
  enterprise_scale: { label: "企业旗舰版", type: "enterprise" },
};

const applyBuckets = new Map();

export async function handleAccount(request, env) {
  const user = await currentUser(request, env);
  if (!user) return json({ error: "请先登录" }, 401);

  // 跨月后把过期 Key 的已用次数清零（与源站 _reset_expired_key_usage 一致）。
  await turso(env, [{
    sql: `UPDATE user_api_keys SET used_this_month=0, reset_at=?
          WHERE user_id=? AND revoked_at='' AND reset_at<=?`,
    args: [nextResetAt(), user.id, new Date().toISOString()],
  }]);

  const [[quotaRow], keyRows] = await turso(env, [
    {
      sql: `SELECT COALESCE(sum(used_this_month),0) AS used
            FROM user_api_keys WHERE user_id=? AND revoked_at=''`,
      args: [user.id],
    },
    {
      sql: `SELECT id,name,secret_prefix,quota_monthly,used_this_month,reset_at,created_at,
                   revoked_at,qps,mcp_capabilities
            FROM user_api_keys WHERE user_id=? AND revoked_at='' ORDER BY created_at`,
      args: [user.id],
    },
  ]);

  const adminEmails = (env.ADMIN_EMAILS || "")
    .split(",").map((item) => item.trim().toLowerCase()).filter(Boolean);

  return json({
    user: {
      id: user.id,
      email: user.email,
      display_name: user.display_name,
      created_at: user.created_at,
      is_admin: adminEmails.includes(String(user.email || "").toLowerCase()),
    },
    usage: {
      quota_monthly: ACCOUNT_QUOTA,
      used_this_month: Number(quotaRow?.used || 0),
      reset_at: nextResetAt(),
    },
    keys: keyRows.map((row) => ({
      id: row.id,
      name: row.name,
      prefix: row.secret_prefix,
      quota_monthly: row.quota_monthly,
      used_this_month: row.used_this_month,
      reset_at: row.reset_at,
      created_at: row.created_at,
      qps: row.qps,
      mcp_capabilities: parseCapabilities(row.mcp_capabilities),
    })),
    mcp: {
      endpoint: `${new URL(request.url).origin}/ai-mcp/streamable/mcp`,
      protocol: "Streamable HTTP（JSON-RPC 2.0）",
      timeout_seconds: 60,
      auth_header: "x-api-key",
      tools: toolSummaries(),
    },
    capabilities: ACCOUNT_CAPABILITIES,
  });
}

export async function handleLogout(request, env) {
  await destroySession(request, env);
  const secure = new URL(request.url).protocol === "https:";
  return new Response(JSON.stringify({ ok: true }), {
    status: 200,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "Set-Cookie": serializeCookie(sessionCookieName(request), "", { maxAge: 0, secure }),
    },
  });
}

export async function handleRating(request, env, courseId) {
  const user = await currentUser(request, env);
  if (!user) return json({ error: "请先登录后再评分" }, 401);

  let data;
  try {
    data = await request.json();
  } catch {
    return json({ error: "invalid JSON" }, 400);
  }
  const value = data?.value;
  if (!Number.isInteger(value) || value < 1 || value > 5) {
    return json({ error: "value 必须是 1-5 的整数" }, 400);
  }

  const [course] = await turso(env, [{
    sql: "SELECT id FROM courses WHERE id=? AND access_type='free'",
    args: [courseId],
  }]);
  if (!course.length) return json({ error: "课程不存在" }, 404);

  const now = new Date().toISOString();
  const [, [summaryRow]] = await turso(env, [
    {
      sql: `INSERT INTO course_ratings(user_id,course_id,value,created_at,updated_at)
            VALUES(?,?,?,?,?)
            ON CONFLICT(user_id,course_id)
            DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at`,
      args: [user.id, courseId, value, now, now],
    },
    {
      sql: "SELECT count(*) AS total, avg(value) AS average FROM course_ratings WHERE course_id=?",
      args: [courseId],
    },
  ]);

  const total = Number(summaryRow?.total || 0);
  const average = total ? Math.round(Number(summaryRow.average) * 100) / 100 : null;
  await turso(env, [{
    sql: `UPDATE courses SET rating_value=?,rating_scale=?,rating_count=?,rating_source=?,rating_checked_at=?
          WHERE id=?`,
    args: [average, total ? 5 : null, total, total ? "站内用户评分" : "", now, courseId],
  }]);

  return json({
    ok: true,
    my_rating: value,
    rating: { value: average, scale: 5, count: total, source: "站内用户评分" },
  });
}

export async function handleKeyMcp(request, env, keyId) {
  const user = await currentUser(request, env);
  if (!user) return json({ error: "请先登录" }, 401);

  let data;
  try {
    data = await request.json();
  } catch {
    return json({ error: "invalid JSON" }, 400);
  }
  const capabilities = data?.capabilities;
  if (!Array.isArray(capabilities) || !capabilities.every((name) => typeof name === "string")) {
    return json({ error: "capabilities 必须是字符串数组" }, 400);
  }
  const unknown = capabilities.filter((name) => !MCP_TOOL_NAMES.has(name));
  if (unknown.length) {
    return json({ error: `未知的 MCP 能力：${unknown.join(", ")}` }, 400);
  }
  const deduped = [...new Set(capabilities)];

  const [rows] = await turso(env, [{
    sql: "SELECT id FROM user_api_keys WHERE id=? AND user_id=? AND revoked_at=''",
    args: [keyId, user.id],
  }]);
  if (!rows.length) return json({ error: "API key 不存在或已撤销" }, 404);

  await turso(env, [{
    sql: "UPDATE user_api_keys SET mcp_capabilities=? WHERE id=? AND user_id=? AND revoked_at=''",
    args: [JSON.stringify(deduped), keyId, user.id],
  }]);
  return json({ ok: true, key_id: keyId, mcp_capabilities: deduped });
}

export async function handleApply(request, env) {
  if (applyRateLimited(clientIp(request))) {
    return json({ error: "提交太频繁，请稍后再试" }, 429);
  }

  let data;
  try {
    data = await request.json();
  } catch {
    return json({ error: "invalid JSON" }, 400);
  }
  if (!data || typeof data !== "object") return json({ error: "JSON body must be an object" }, 400);

  const type = data.type === "enterprise" ? "enterprise" : "personal";
  const name = String(data.name || "").trim();
  const contact = String(data.contact || "").trim();
  const platform = String(data.platform || "").trim().slice(0, 120);
  const endpoint = String(data.api_endpoint || "").trim().slice(0, 200);
  const description = String(data.description || "").trim().slice(0, 2000);
  const plan = String(data.plan || "personal_free");

  if (!name || !contact) return json({ error: "name 和 contact 为必填项" }, 400);
  if (contact.length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(contact)) {
    return json({ error: "请填写有效的联系邮箱" }, 400);
  }
  if (!PLANS[plan]) {
    return json({ error: `plan 无效，可选值：${Object.keys(PLANS).join(", ")}` }, 400);
  }
  if (type === "personal" && plan.includes("enterprise")) {
    return json({ error: "个人申请不能选择企业套餐" }, 400);
  }

  const now = new Date().toISOString();
  await turso(env, [{
    sql: `INSERT INTO access_applications(type,name,contact,platform,api_endpoint,description,plan,status,created_at)
          VALUES(?,?,?,?,?,?,?,'pending',?)`,
    args: [type, name.slice(0, 80), contact, platform, endpoint, description, plan, now],
  }]);

  return json({
    ok: true,
    message: "申请已提交（邮件通知尚未开通，我们会在后台查看）。",
    plan: PLANS[plan],
    email: { configured: false, applicant_sent: false },
  });
}

function applyRateLimited(ip) {
  if (!ip) return false;
  const now = Date.now();
  if (applyBuckets.size > 5000) {
    for (const [key, bucket] of applyBuckets) {
      if (now - bucket.start >= APPLY_RATE_WINDOW) applyBuckets.delete(key);
    }
  }
  const bucket = applyBuckets.get(ip);
  if (!bucket || now - bucket.start >= APPLY_RATE_WINDOW) {
    applyBuckets.set(ip, { start: now, count: 1 });
    return false;
  }
  bucket.count += 1;
  return bucket.count > APPLY_RATE_LIMIT;
}

function clientIp(request) {
  return request.headers.get("CF-Connecting-IP") || "";
}
