/**
 * API Key 管理与使用统计（边缘版）。
 *
 * POST /api/account/keys                 创建 Key（返回一次性明文）
 * POST /api/account/keys/<id>/revoke     撤销 Key
 * GET  /api/account/usage?days=N         近 N 天调用统计
 *
 * Key 明文形如 `gzs_<43 字符>`，库里只存 SHA-256 与前 12 位前缀。
 * 带 `Authorization: Bearer gzs_...` 调用公开 API 时，会校验额度与 QPS 并记一条 usage_events。
 */

import { json } from "./shared.js";
import { MCP_TOOL_DEFINITIONS } from "./mcp-tools.js";
import { entitlementFor, planFor } from "./plans.js";
import { currentUser, randomToken, sha256Hex } from "./session.js";
import { turso } from "./turso.js";

const DEFAULT_KEY_NAME = "默认 API key";

const QPS_WINDOW_MS = 1000;
const qpsBuckets = new Map();

/** 下月 1 日 00:00:00 UTC，与源站 _next_reset_at 一致。 */
export function nextResetAt(now = new Date()) {
  return new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1, 1)).toISOString();
}

function newKeyId() {
  const bytes = new Uint8Array(12);
  crypto.getRandomValues(bytes);
  return [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

export async function handleCreateKey(request, env) {
  const user = await currentUser(request, env);
  if (!user) return json({ error: "请先登录" }, 401);

  let data = {};
  try {
    data = (await request.json()) || {};
  } catch {
    data = {};
  }
  const rawName = typeof data?.name === "string" ? data.name.trim().slice(0, 80) : "";
  const name = rawName || DEFAULT_KEY_NAME;

  const plan = entitlementFor(user);
  const [active] = await turso(env, [{
    sql: "SELECT count(*) AS total FROM user_api_keys WHERE user_id=? AND revoked_at=''",
    args: [user.id],
  }]);
  if (Number(active[0]?.total || 0) >= plan.maxKeys) {
    return json({ error: `最多可创建 ${plan.maxKeys} 个有效 API key` }, 400);
  }

  const secret = `gzs_${randomToken(32)}`;
  const now = new Date().toISOString();
  await turso(env, [{
    sql: `INSERT INTO user_api_keys(id,user_id,name,secret_hash,secret_prefix,quota_monthly,
            used_this_month,reset_at,created_at,revoked_at,qps,mcp_capabilities)
          VALUES(?,?,?,?,?,?,0,?,?,'',?,'')`,
    args: [
      newKeyId(), user.id, name, await sha256Hex(secret), secret.slice(0, 12),
      plan.quota, nextResetAt(), now, plan.qps,
    ],
  }]);

  return json({
    ok: true,
    key: secret,
    message: "请立即复制 API key；关闭后无法再次查看完整密钥。",
  }, 201);
}

export async function handleRevokeKey(request, env, keyId) {
  const user = await currentUser(request, env);
  if (!user) return json({ error: "请先登录" }, 401);

  const [rows] = await turso(env, [{
    sql: "SELECT id FROM user_api_keys WHERE id=? AND user_id=? AND revoked_at=''",
    args: [keyId, user.id],
  }]);
  if (!rows.length) return json({ error: "API key 不存在或已撤销" }, 404);

  await turso(env, [{
    sql: "UPDATE user_api_keys SET revoked_at=? WHERE id=? AND user_id=?",
    args: [new Date().toISOString(), keyId, user.id],
  }]);
  return json({ ok: true });
}

export async function handleUsage(request, env, url) {
  const user = await currentUser(request, env);
  if (!user) return json({ error: "请先登录" }, 401);

  const rawDays = Number.parseInt(url.searchParams.get("days") ?? "", 10);
  const days = Number.isFinite(rawDays) ? Math.max(1, Math.min(rawDays, 90)) : 30;

  const since = new Date();
  since.setUTCHours(0, 0, 0, 0);
  since.setUTCDate(since.getUTCDate() - (days - 1));
  const sinceIso = since.toISOString();

  const [totals, byCapability, daily] = await turso(env, [
    {
      sql: `SELECT kind,count(*) AS calls FROM usage_events
            WHERE user_id=? AND created_at>=? GROUP BY kind`,
      args: [user.id, sinceIso],
    },
    {
      sql: `SELECT kind,capability,count(*) AS calls FROM usage_events
            WHERE user_id=? AND created_at>=? GROUP BY kind,capability
            ORDER BY calls DESC, capability`,
      args: [user.id, sinceIso],
    },
    {
      sql: `SELECT substr(created_at,1,10) AS day,
                   sum(CASE WHEN kind='api' THEN 1 ELSE 0 END) AS api_calls,
                   sum(CASE WHEN kind='mcp' THEN 1 ELSE 0 END) AS mcp_calls,
                   sum(CASE WHEN kind='mcp_protocol' THEN 1 ELSE 0 END) AS protocol_calls
            FROM usage_events WHERE user_id=? AND created_at>=?
            GROUP BY day ORDER BY day`,
      args: [user.id, sinceIso],
    },
  ]);

  const byKind = Object.fromEntries(totals.map((row) => [row.kind, Number(row.calls || 0)]));
  const allCalls = Object.values(byKind).reduce((sum, value) => sum + value, 0);

  return json({
    days,
    totals: {
      api_calls: byKind.api || 0,
      mcp_calls: byKind.mcp || 0,
      protocol_calls: byKind.mcp_protocol || 0,
      all_calls: allCalls,
    },
    by_capability: byCapability.map((row) => ({
      kind: row.kind,
      capability: row.capability || "",
      calls: Number(row.calls || 0),
    })),
    daily: daily.map((row) => ({
      day: row.day,
      api_calls: Number(row.api_calls || 0),
      mcp_calls: Number(row.mcp_calls || 0),
      protocol_calls: Number(row.protocol_calls || 0),
    })),
    mcp_tool_count: MCP_TOOL_DEFINITIONS.length,
  });
}

/**
 * 校验明文 Key（`gzs_...`），跨月时先清零；无效/已撤销返回 null。
 * REST、MCP、A2A 三条入口共用。
 */
export async function resolveApiKey(env, token) {
  if (!token || !token.startsWith("gzs_")) return null;
  const [rows] = await turso(env, [{
    sql: `SELECT k.*, u.plan AS owner_plan FROM user_api_keys k
          JOIN users u ON u.id=k.user_id
          WHERE k.secret_hash=? AND k.revoked_at=''`,
    args: [await sha256Hex(token)],
  }]);
  const key = rows[0];
  if (!key) return null;

  if (Date.parse(key.reset_at) <= Date.now()) {
    key.reset_at = nextResetAt();
    key.used_this_month = 0;
    await turso(env, [{
      sql: "UPDATE user_api_keys SET used_this_month=0,reset_at=? WHERE id=?",
      args: [key.reset_at, key.id],
    }]);
  }
  return key;
}

/** 账户当月已用次数（所有 Key 共享）。 */
export async function accountUsed(env, userId) {
  const [rows] = await turso(env, [{
    sql: "SELECT COALESCE(SUM(used_this_month),0) AS used FROM user_api_keys WHERE user_id=?",
    args: [userId],
  }]);
  return Number(rows[0]?.used || 0);
}

/** 只记一条 usage_events，不扣额度（协议请求用）。 */
export function recordUsage(env, key, kind, capability) {
  return turso(env, [{
    sql: `INSERT INTO usage_events(user_id,key_id,kind,capability,status,created_at)
          VALUES(?,?,?,?,'ok',?)`,
    args: [key.user_id, key.id, kind, capability, new Date().toISOString()],
  }]);
}

/** 扣一次额度并记一条 usage_events。 */
export function chargeUsage(env, key, kind, capability) {
  return turso(env, [
    {
      sql: "UPDATE user_api_keys SET used_this_month=used_this_month+1 WHERE id=?",
      args: [key.id],
    },
    {
      sql: `INSERT INTO usage_events(user_id,key_id,kind,capability,status,created_at)
            VALUES(?,?,?,?,'ok',?)`,
      args: [key.user_id, key.id, kind, capability, new Date().toISOString()],
    },
  ]);
}

export function quotaExhausted(used, plan) {
  return Number(used || 0) >= planFor(plan).quota;
}

/**
 * 公开 API 上的可选 Key 鉴权：只有请求带 Bearer 时才校验。
 * 通过返回 null；失败返回 401/429 响应。同时累加额度并记录 usage_events。
 */
export async function enforceApiKey(request, env, route) {
  const header = request.headers.get("Authorization") || "";
  if (!header.toLowerCase().startsWith("bearer ")) return null;

  const key = await resolveApiKey(env, header.slice(7).trim());
  if (!key) return json({ error: "API key 无效或已撤销" }, 401);

  if (!qpsAllow(key.id, route, key.qps)) {
    return json({ error: "请求过于频繁（超出 QPS 限制）" }, 429);
  }
  if (quotaExhausted(await accountUsed(env, key.user_id), key.owner_plan)) {
    return json({ error: "本月额度已用完" }, 429);
  }

  await chargeUsage(env, key, "api", route);
  return null;
}

/** 按 Key + 接口做 1 秒滑窗限流（Worker 实例内近似，不做跨实例共享）。 */
export function qpsAllow(keyId, route, limit) {
  const max = Number(limit);
  if (!max || max <= 0) return true;
  const now = Date.now();
  if (qpsBuckets.size > 5000) {
    for (const [name, bucket] of qpsBuckets) {
      if (now - bucket.start >= QPS_WINDOW_MS) qpsBuckets.delete(name);
    }
  }
  const name = `${keyId}:${route}`;
  const bucket = qpsBuckets.get(name);
  if (!bucket || now - bucket.start >= QPS_WINDOW_MS) {
    qpsBuckets.set(name, { start: now, count: 1 });
    return true;
  }
  bucket.count += 1;
  return bucket.count <= max;
}
