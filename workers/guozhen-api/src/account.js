/** 账户、评分与接入申请（边缘版写接口）。 */

import { json } from "./shared.js";
import { currentUser, destroySession, serializeCookie, sessionCookieName } from "./session.js";
import { turso } from "./turso.js";
import { nextResetAt } from "./keys.js";
import { mailConfigured, sendMail } from "./mailer.js";
import { MCP_TOOL_NAMES, parseCapabilities, toolSummaries } from "./mcp-tools.js";
import { DEFAULT_PLAN, PLANS, entitlementFor, planFor } from "./plans.js";

const ACCOUNT_CAPABILITIES = ["profile", "rating", "apply", "api_keys", "usage", "mcp", "admin"];
const APPLY_RATE_LIMIT = 5;
const APPLY_RATE_WINDOW = 3600_000;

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

  const plan = entitlementFor(user);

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

  return json({
    user: {
      id: user.id,
      email: user.email,
      display_name: user.display_name,
      created_at: user.created_at,
      plan: user.plan || DEFAULT_PLAN,
      plan_label: plan.label,
      account_type: plan.type,
      max_keys: plan.maxKeys,
      is_admin: isAdmin(env, user),
    },
    usage: {
      quota_monthly: plan.quota,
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

function adminEmails(env) {
  return (env.ADMIN_EMAILS || "")
    .split(",").map((item) => item.trim().toLowerCase()).filter(Boolean);
}

function isAdmin(env, user) {
  return adminEmails(env).includes(String(user.email || "").toLowerCase());
}

/** 管理端：申请列表与状态计数（最多 200 条）。 */
export async function handleAdminApplications(request, env, url) {
  const user = await currentUser(request, env);
  if (!user) return json({ error: "请先登录" }, 401);
  if (!isAdmin(env, user)) return json({ error: "需要管理员权限" }, 403);

  const status = (url.searchParams.get("status") || "").trim();
  const [applications, countRows] = await turso(env, [
    status
      ? { sql: "SELECT * FROM access_applications WHERE status=? ORDER BY id DESC LIMIT 200", args: [status] }
      : { sql: "SELECT * FROM access_applications ORDER BY id DESC LIMIT 200" },
    { sql: "SELECT status,count(*) AS total FROM access_applications GROUP BY status" },
  ]);
  const counts = Object.fromEntries(countRows.map((row) => [row.status, Number(row.total || 0)]));
  return json({ applications, counts });
}

/** 管理端：通过 / 驳回申请，并在配置了发信服务时通知申请人。 */
export async function handleAdminApplicationUpdate(request, env, rawId) {
  const user = await currentUser(request, env);
  if (!user) return json({ error: "请先登录" }, 401);
  if (!isAdmin(env, user)) return json({ error: "需要管理员权限" }, 403);

  const id = Number(rawId);
  if (!Number.isInteger(id) || id <= 0) return json({ error: "无效的申请编号" }, 400);

  let data;
  try {
    data = await request.json();
  } catch {
    return json({ error: "invalid JSON" }, 400);
  }
  const status = String(data?.status || "").trim();
  const note = String(data?.note || "").trim().slice(0, 500);
  const requestedPlan = String(data?.plan || "").trim();
  if (status !== "approved" && status !== "rejected") {
    return json({ error: "status 只能是 approved 或 rejected" }, 400);
  }
  if (requestedPlan && !PLANS[requestedPlan]) {
    return json({ error: `plan 无效，可选值：${Object.keys(PLANS).join(", ")}` }, 400);
  }

  const [rows] = await turso(env, [{
    sql: "SELECT * FROM access_applications WHERE id=?",
    args: [id],
  }]);
  const application = rows[0];
  if (!application) return json({ error: "申请不存在" }, 404);

  await turso(env, [{
    sql: "UPDATE access_applications SET status=? WHERE id=?",
    args: [status, id],
  }]);

  const planKey = requestedPlan || application.plan || DEFAULT_PLAN;
  const plan = planFor(planKey);

  // 通过后把套餐写回账号与现有 Key；申请人还没注册时留空，登录时会补上。
  let account = null;
  if (status === "approved") {
    let target = null;
    if (application.user_id) {
      const [rows] = await turso(env, [{
        sql: "SELECT id FROM users WHERE id=?", args: [application.user_id],
      }]);
      target = rows[0] || null;
    }
    if (!target) {
      const [rows] = await turso(env, [{
        sql: "SELECT id FROM users WHERE lower(email)=lower(?)", args: [application.contact],
      }]);
      target = rows[0] || null;
    }
    if (target) {
      await turso(env, [
        {
          sql: "UPDATE users SET account_type=?,plan=? WHERE id=?",
          args: [plan.type, planKey, target.id],
        },
        {
          sql: "UPDATE user_api_keys SET quota_monthly=?,qps=? WHERE user_id=? AND revoked_at=''",
          args: [plan.quota, plan.qps, target.id],
        },
        {
          sql: "UPDATE access_applications SET user_id=? WHERE id=?",
          args: [target.id, id],
        },
      ]);
      account = {
        user_id: target.id,
        plan: planKey,
        plan_label: plan.label,
        account_type: plan.type,
        quota_monthly: plan.quota,
        qps: plan.qps,
      };
    }
  }

  const email = { configured: mailConfigured(env), sent: false };
  if (email.configured) {
    const planLabel = plan.label;
    const subject = status === "approved"
      ? "【果真Server】接入申请已通过"
      : "【果真Server】接入申请结果";
    const body = [
      `你好 ${application.name}：`,
      "",
      `你的接入申请 #${id}（${planLabel}）已${status === "approved" ? "通过审核" : "被驳回"}。`,
      ...(note ? [`备注：${note}`] : []),
      ...(status === "approved"
        ? ["", "请注册账号后在「账户管理」创建 API Key 并开通 MCP 能力。"]
        : ["", "如有疑问可直接回复本邮件。"]),
      "",
      "（本邮件由系统自动发送，请勿直接回复。）",
    ].join("\n");
    try {
      await sendMail(env, application.contact, subject, body);
      email.sent = true;
    } catch (error) {
      console.error("send application result failed", error?.message || error);
    }
  }

  return json({ ok: true, id, status, email, note, account });
}

/** 申请通知地址：优先 APPLY_NOTIFY_EMAIL，未配置时退回 ADMIN_EMAILS。 */
function applyNotifyEmails(env) {
  const raw = env.APPLY_NOTIFY_EMAIL || env.ADMIN_EMAILS || "";
  return [...new Set(raw.split(",").map((item) => item.trim()).filter(Boolean))];
}

/** 提交后立即给申请人发回执、给管理员发通知；发信失败不影响申请入库。 */
async function notifyApplication(env, application) {
  if (!mailConfigured(env)) {
    return { configured: false, applicant_sent: false, admin_sent: false };
  }
  const planLabel = PLANS[application.plan]?.label || application.plan;
  const applicantText = [
    `你好 ${application.name}：`,
    "",
    "我们已收到你提交的「果真Server 公开课数据 API」接入申请。",
    "",
    `申请编号：#${application.id}`,
    `套餐：${planLabel}`,
    `联系邮箱：${application.contact}`,
    `提交时间：${application.created_at}`,
    "",
    "我们会在 1-3 个工作日内完成审核，并通过本邮箱回复结果。",
    "（本邮件由系统自动发送，请勿直接回复。）",
  ].join("\n");

  let applicantSent = false;
  try {
    await sendMail(
      env, application.contact,
      `【果真Server】已收到你的接入申请 #${application.id}`,
      applicantText,
    );
    applicantSent = true;
  } catch (error) {
    console.error("application receipt failed", error?.stack || error);
  }

  const adminText = [
    "新的 API 接入申请：",
    "",
    `申请编号：#${application.id}`,
    `类型：${application.type}`,
    `姓名/机构：${application.name}`,
    `联系邮箱：${application.contact}`,
    `套餐：${planLabel}`,
    `平台：${application.platform || "（未填写）"}`,
    `用途：${application.description || "（未填写）"}`,
    `提交时间：${application.created_at}`,
    "",
    "如需跟进，可直接回复本邮件联系申请人。",
  ].join("\n");

  let adminSent = false;
  for (const address of applyNotifyEmails(env)) {
    try {
      await sendMail(
        env, address,
        `【新申请】#${application.id} ${application.name} · ${planLabel}`,
        adminText,
        { replyTo: application.contact },
      );
      adminSent = true;
    } catch (error) {
      console.error("application admin notice failed", error?.stack || error);
    }
  }

  return { configured: true, applicant_sent: applicantSent, admin_sent: adminSent };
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
  const applicant = await currentUser(request, env).catch(() => null);
  const safeName = name.slice(0, 80);
  const [, idRows] = await turso(env, [
    {
      sql: `INSERT INTO access_applications(type,name,contact,platform,api_endpoint,description,
              plan,status,created_at,user_id)
            VALUES(?,?,?,?,?,?,?,'pending',?,?)`,
      args: [type, safeName, contact, platform, endpoint, description, plan, now,
        applicant?.id ?? null],
    },
    { sql: "SELECT last_insert_rowid() AS app_id" },
  ]);

  const appId = Number(idRows[0]?.app_id || 0) || null;
  const email = await notifyApplication(env, {
    id: appId ?? 0,
    type,
    name: safeName,
    contact,
    platform,
    description,
    plan,
    created_at: now,
  });

  return json({
    ok: true,
    app_id: appId,
    message: email.applicant_sent
      ? "申请已提交，确认邮件已发送至该邮箱。"
      : "申请已提交，审核结果会通过邮件通知。",
    plan: PLANS[plan],
    email,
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
