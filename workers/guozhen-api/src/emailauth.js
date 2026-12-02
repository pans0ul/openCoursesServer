/**
 * 邮箱验证码登录：一次性 6 位码，10 分钟有效，库里只存哈希。
 *
 * POST /api/auth/email/start  { email }
 * POST /api/auth/email/verify { email, code }
 */

import { corsHeaders, json } from "./shared.js";
import {
  createSession, serializeCookie, sessionCookieName, sha256Hex, SESSION_TTL_SECONDS,
} from "./session.js";
import { turso } from "./turso.js";
import { mailConfigured, sendLoginCode } from "./mailer.js";
import { findOrCreateUserByEmail } from "./users.js";

const CODE_TTL_MS = 10 * 60 * 1000;
const RESEND_COOLDOWN_MS = 60 * 1000;
const MAX_ATTEMPTS = 5;
const IP_LIMIT_PER_HOUR = 10;

const ipBuckets = new Map();

export function emailLoginEnabled(env) {
  return mailConfigured(env);
}

export async function handleEmailStart(request, env) {
  if (!emailLoginEnabled(env)) {
    return json({
      error: "邮箱验证码登录尚未配置",
      hint: "请为 Worker 设置 EMAIL_API_KEY / EMAIL_FROM（可选 EMAIL_PROVIDER=resend|brevo）",
    }, 503);
  }

  const data = await readJson(request);
  if (!data) return json({ error: "invalid JSON" }, 400);

  const email = normalizeEmail(data.email);
  if (!email) return json({ error: "请填写有效的邮箱" }, 400);

  if (ipLimited(clientIp(request))) {
    return json({ error: "请求太频繁，请稍后再试" }, 429);
  }

  const now = new Date();
  const [last] = await turso(env, [{
    sql: "SELECT created_at FROM login_codes WHERE email=? ORDER BY id DESC LIMIT 1",
    args: [email],
  }]);
  if (last.length && now.getTime() - Date.parse(last[0].created_at) < RESEND_COOLDOWN_MS) {
    return json({ error: "验证码刚发过，请 60 秒后再试" }, 429);
  }

  const code = randomCode();
  const nowIso = now.toISOString();
  const expiresAt = new Date(now.getTime() + CODE_TTL_MS).toISOString();

  await turso(env, [
    { sql: "DELETE FROM login_codes WHERE created_at < ?", args: [new Date(now.getTime() - 86400_000).toISOString()] },
    {
      sql: `INSERT INTO login_codes(email,code_hash,expires_at,attempts,consumed_at,created_at)
            VALUES(?,?,?,0,'',?)`,
      args: [email, await hashCode(env, email, code), expiresAt, nowIso],
    },
  ]);

  try {
    await sendLoginCode(env, email, code);
  } catch (error) {
    console.error("send login code failed", error?.message || error);
    await turso(env, [{ sql: "DELETE FROM login_codes WHERE email=? AND created_at=?", args: [email, nowIso] }]);
    return json({ error: "验证码发送失败，请稍后重试" }, 502);
  }

  return json({
    ok: true,
    message: "验证码已发送，10 分钟内有效",
    expires_in: Math.floor(CODE_TTL_MS / 1000),
    resend_after: Math.floor(RESEND_COOLDOWN_MS / 1000),
  });
}

export async function handleEmailVerify(request, env) {
  if (!emailLoginEnabled(env)) {
    return json({ error: "邮箱验证码登录尚未配置" }, 503);
  }

  const data = await readJson(request);
  if (!data) return json({ error: "invalid JSON" }, 400);

  const email = normalizeEmail(data.email);
  const code = String(data.code || "").trim();
  if (!email) return json({ error: "请填写有效的邮箱" }, 400);
  if (!/^\d{6}$/.test(code)) return json({ error: "请输入 6 位数字验证码" }, 400);

  const [rows] = await turso(env, [{
    sql: `SELECT id,code_hash,expires_at,attempts FROM login_codes
          WHERE email=? AND consumed_at='' ORDER BY id DESC LIMIT 1`,
    args: [email],
  }]);
  const row = rows[0];
  if (!row) return json({ error: "验证码无效或已过期，请重新获取" }, 400);

  if (Date.parse(row.expires_at) < Date.now() || Number(row.attempts) >= MAX_ATTEMPTS) {
    await consume(env, row.id);
    return json({ error: "验证码无效或已过期，请重新获取" }, 400);
  }

  if (!constantTimeEqual(await hashCode(env, email, code), row.code_hash)) {
    await turso(env, [{ sql: "UPDATE login_codes SET attempts=attempts+1 WHERE id=?", args: [row.id] }]);
    return json({ error: "验证码不正确" }, 400);
  }

  await consume(env, row.id);
  const userId = await findOrCreateUserByEmail(env, email, email.split("@")[0]);
  const token = await createSession(env, userId);

  const headers = new Headers({
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
    ...corsHeaders(),
  });
  headers.append("Set-Cookie", serializeCookie(sessionCookieName(request), token, {
    maxAge: SESSION_TTL_SECONDS,
    secure: new URL(request.url).protocol === "https:",
  }));

  return new Response(JSON.stringify({ ok: true, user: { id: userId, email } }), { status: 200, headers });
}

function consume(env, id) {
  return turso(env, [{ sql: "UPDATE login_codes SET consumed_at=? WHERE id=?", args: [new Date().toISOString(), id] }]);
}

async function readJson(request) {
  try {
    const data = await request.json();
    return data && typeof data === "object" ? data : null;
  } catch {
    return null;
  }
}

function normalizeEmail(value) {
  const email = String(value || "").trim().toLowerCase();
  if (email.length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return "";
  return email;
}

/** 6 位数字，用 crypto 取随机数，避免 Math.random 可预测。 */
function randomCode() {
  const buffer = new Uint32Array(1);
  crypto.getRandomValues(buffer);
  return String(buffer[0] % 1_000_000).padStart(6, "0");
}

/** 库里只存哈希；有 pepper 时一起参与，避免库泄露后被离线穷举 100 万种可能。 */
function hashCode(env, email, code) {
  return sha256Hex(`${env.LOGIN_CODE_PEPPER || ""}:${email}:${code}`);
}

function constantTimeEqual(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

function ipLimited(ip) {
  if (!ip) return false;
  const now = Date.now();
  if (ipBuckets.size > 5000) {
    for (const [key, bucket] of ipBuckets) {
      if (now - bucket.start >= 3600_000) ipBuckets.delete(key);
    }
  }
  const bucket = ipBuckets.get(ip);
  if (!bucket || now - bucket.start >= 3600_000) {
    ipBuckets.set(ip, { start: now, count: 1 });
    return false;
  }
  bucket.count += 1;
  return bucket.count > IP_LIMIT_PER_HOUR;
}

function clientIp(request) {
  return request.headers.get("CF-Connecting-IP") || "";
}
