/** 用户查找 / 创建（OAuth 与邮箱验证码共用）。 */

import { turso } from "./turso.js";

/**
 * 按邮箱找用户，没有就建一个。
 * OAuth 用户和验证码用户的 password_hash 都是空字符串（不重建 users 表）。
 */
export async function findOrCreateUserByEmail(env, email, displayName) {
  const [existing] = await turso(env, [{
    sql: "SELECT id FROM users WHERE lower(email)=lower(?)",
    args: [email],
  }]);
  if (existing.length) return existing[0].id;

  const now = new Date().toISOString();
  const name = String(displayName || email.split("@")[0] || "用户").slice(0, 80);
  const [, [created]] = await turso(env, [
    {
      sql: "INSERT INTO users(email,display_name,password_hash,created_at) VALUES(?,?,?,?)",
      args: [email, name, "", now],
    },
    { sql: "SELECT id FROM users WHERE lower(email)=lower(?) ORDER BY id DESC LIMIT 1", args: [email] },
  ]);
  return created.id;
}
