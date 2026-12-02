/** 用户查找 / 创建（OAuth 与邮箱验证码共用）。 */

import { DEFAULT_PLAN, planFor } from "./plans.js";
import { turso } from "./turso.js";

/**
 * 按邮箱找用户，没有就建一个。
 * OAuth 用户和验证码用户的 password_hash 都是空字符串（不重建 users 表）。
 * 登录时补发已通过但尚未绑定账号的接入申请套餐（先申请、后注册的场景）。
 */
export async function findOrCreateUserByEmail(env, email, displayName) {
  const [existing] = await turso(env, [{
    sql: "SELECT id FROM users WHERE lower(email)=lower(?)",
    args: [email],
  }]);
  if (existing.length) {
    await applyApprovedPlan(env, existing[0].id, email);
    return existing[0].id;
  }

  const now = new Date().toISOString();
  const name = String(displayName || email.split("@")[0] || "用户").slice(0, 80);
  const [, [created]] = await turso(env, [
    {
      sql: "INSERT INTO users(email,display_name,password_hash,created_at) VALUES(?,?,?,?)",
      args: [email, name, "", now],
    },
    { sql: "SELECT id FROM users WHERE lower(email)=lower(?) ORDER BY id DESC LIMIT 1", args: [email] },
  ]);
  await applyApprovedPlan(env, created.id, email);
  return created.id;
}

/** 只处理还没绑定账号的已通过申请，避免管理员降级后被旧申请重新升级。 */
async function applyApprovedPlan(env, userId, email) {
  const [rows] = await turso(env, [{
    sql: `SELECT id,plan FROM access_applications
          WHERE lower(contact)=lower(?) AND status='approved' AND user_id IS NULL
          ORDER BY id DESC LIMIT 1`,
    args: [email],
  }]);
  const application = rows[0];
  if (!application) return;

  const [users] = await turso(env, [{
    sql: "SELECT plan FROM users WHERE id=?",
    args: [userId],
  }]);
  if ((users[0]?.plan || DEFAULT_PLAN) !== DEFAULT_PLAN) return;

  const plan = planFor(application.plan);
  await turso(env, [
    {
      sql: "UPDATE users SET account_type=?,plan=? WHERE id=?",
      args: [plan.type, application.plan, userId],
    },
    {
      sql: "UPDATE user_api_keys SET quota_monthly=?,qps=? WHERE user_id=? AND revoked_at=''",
      args: [plan.quota, plan.qps, userId],
    },
    {
      sql: "UPDATE access_applications SET user_id=? WHERE id=? AND user_id IS NULL",
      args: [userId, application.id],
    },
  ]);
}
