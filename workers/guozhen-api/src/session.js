/** 登录会话：Cookie 读写 + user_sessions 表（库里只存 token 的 SHA-256）。 */

import { turso } from "./turso.js";

export const SESSION_TTL_SECONDS = 30 * 24 * 3600;
export const STATE_TTL_SECONDS = 600;

/** 线上用 __Host- 前缀（强制 Secure + Path=/ + 无 Domain），本地 http 调试退回普通名字。 */
export function sessionCookieName(request) {
  return new URL(request.url).protocol === "https:" ? "__Host-guozhen_session" : "guozhen_session";
}

export function stateCookieName(request) {
  return new URL(request.url).protocol === "https:" ? "__Host-guozhen_oauth_state" : "guozhen_oauth_state";
}

export function parseCookies(request) {
  const jar = {};
  for (const part of (request.headers.get("Cookie") || "").split(";")) {
    const index = part.indexOf("=");
    if (index < 0) continue;
    const key = part.slice(0, index).trim();
    if (!key) continue;
    try {
      jar[key] = decodeURIComponent(part.slice(index + 1).trim());
    } catch {
      jar[key] = part.slice(index + 1).trim();
    }
  }
  return jar;
}

export function serializeCookie(name, value, options = {}) {
  const {
    maxAge, httpOnly = true, secure = true, sameSite = "Lax", path = "/",
  } = options;
  const parts = [`${name}=${encodeURIComponent(value)}`, `Path=${path}`, `SameSite=${sameSite}`];
  if (maxAge !== undefined) parts.push(`Max-Age=${maxAge}`);
  if (httpOnly) parts.push("HttpOnly");
  if (secure) parts.push("Secure");
  return parts.join("; ");
}

export function randomToken(bytes = 32) {
  const buffer = new Uint8Array(bytes);
  crypto.getRandomValues(buffer);
  let binary = "";
  for (const byte of buffer) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export async function sha256Hex(text) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** 读当前会话用户；没有或已过期返回 null。 */
export async function currentUser(request, env) {
  const token = parseCookies(request)[sessionCookieName(request)];
  if (!token) return null;
  const [rows] = await turso(env, [{
    sql: `SELECT u.id,u.email,u.display_name,u.created_at,u.plan,u.account_type
          FROM user_sessions s JOIN users u ON u.id=s.user_id
          WHERE s.token_hash=? AND s.expires_at>?`,
    args: [await sha256Hex(token), new Date().toISOString()],
  }]);
  return rows[0] || null;
}

/** 签发会话，返回 token 和 Cookie 头。 */
export async function createSession(env, userId) {
  const token = randomToken(32);
  const now = new Date();
  const expires = new Date(now.getTime() + SESSION_TTL_SECONDS * 1000).toISOString();
  await turso(env, [
    { sql: "DELETE FROM user_sessions WHERE expires_at<=?", args: [now.toISOString()] },
    {
      sql: "INSERT INTO user_sessions(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)",
      args: [await sha256Hex(token), userId, expires, now.toISOString()],
    },
  ]);
  return token;
}

export async function destroySession(request, env) {
  const token = parseCookies(request)[sessionCookieName(request)];
  if (!token) return;
  await turso(env, [{
    sql: "DELETE FROM user_sessions WHERE token_hash=?",
    args: [await sha256Hex(token)],
  }]);
}
