/** OAuth 登录：GitHub / Google / 微信 → 本地会话（不保存第三方 access_token）。 */

import { json } from "./shared.js";
import {
  createSession, parseCookies, randomToken, serializeCookie, sessionCookieName,
  stateCookieName, STATE_TTL_SECONDS, SESSION_TTL_SECONDS,
} from "./session.js";
import { turso } from "./turso.js";

const PROVIDERS = {
  github: {
    label: "GitHub",
    authorizeUrl: "https://github.com/login/oauth/authorize",
    tokenUrl: "https://github.com/login/oauth/access_token",
    scope: "read:user user:email",
    envHint: "GITHUB_OAUTH_CLIENT_ID / GITHUB_OAUTH_CLIENT_SECRET",
    clientId: (env) => env.GITHUB_OAUTH_CLIENT_ID,
    clientSecret: (env) => env.GITHUB_OAUTH_CLIENT_SECRET,
    async profile(accessToken) {
      const user = await fetchJson("https://api.github.com/user", {
        headers: { Authorization: `Bearer ${accessToken}`, "User-Agent": "guozhen-server" },
      });
      let email = user.email || "";
      if (!email) {
        const emails = await fetchJson("https://api.github.com/user/emails", {
          headers: { Authorization: `Bearer ${accessToken}`, "User-Agent": "guozhen-server" },
        }).catch(() => []);
        const primary = (Array.isArray(emails) ? emails : [])
          .find((item) => item.primary && item.verified);
        email = primary?.email || "";
      }
      return {
        subject: String(user.id),
        email,
        login: user.login || "",
        displayName: user.name || user.login || "GitHub 用户",
        fallbackEmail: `${user.login || user.id}@users.noreply.github.com`,
      };
    },
  },
  google: {
    label: "Google",
    authorizeUrl: "https://accounts.google.com/o/oauth2/v2/auth",
    tokenUrl: "https://oauth2.googleapis.com/token",
    scope: "openid email profile",
    extraAuthParams: { access_type: "online", prompt: "select_account" },
    envHint: "GOOGLE_OAUTH_CLIENT_ID / GOOGLE_OAUTH_CLIENT_SECRET",
    clientId: (env) => env.GOOGLE_OAUTH_CLIENT_ID,
    clientSecret: (env) => env.GOOGLE_OAUTH_CLIENT_SECRET,
    async profile(accessToken) {
      const user = await fetchJson("https://openidconnect.googleapis.com/v1/userinfo", {
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      return {
        subject: String(user.sub),
        email: user.email_verified ? (user.email || "") : "",
        login: user.email || "",
        displayName: user.name || "Google 用户",
        fallbackEmail: `google-${user.sub}@users.noreply.local`,
      };
    },
  },
  wechat: {
    label: "微信",
    envHint: "WECHAT_OAUTH_APP_ID / WECHAT_OAUTH_APP_SECRET",
    clientId: (env) => env.WECHAT_OAUTH_APP_ID,
    clientSecret: (env) => env.WECHAT_OAUTH_APP_SECRET,
    /** 微信参数名与 OAuth 2.0 不同（appid），且要求 URL 以 #wechat_redirect 结尾。 */
    authorize({ clientId, redirectUri, state }) {
      const url = new URL("https://open.weixin.qq.com/connect/qrconnect");
      url.searchParams.set("appid", clientId);
      url.searchParams.set("redirect_uri", redirectUri);
      url.searchParams.set("response_type", "code");
      url.searchParams.set("scope", "snsapi_login");
      url.searchParams.set("state", state);
      url.hash = "wechat_redirect";
      return url.toString();
    },
    /** 微信不提供邮箱，只能按 openid/unionid 建独立账号。 */
    async profileFromCode({ env, code }) {
      const tokenUrl = new URL("https://api.weixin.qq.com/sns/oauth2/access_token");
      tokenUrl.searchParams.set("appid", env.WECHAT_OAUTH_APP_ID);
      tokenUrl.searchParams.set("secret", env.WECHAT_OAUTH_APP_SECRET);
      tokenUrl.searchParams.set("code", code);
      tokenUrl.searchParams.set("grant_type", "authorization_code");
      const token = await fetchJson(tokenUrl.toString());
      if (!token.access_token || token.errcode) {
        throw new Error(`微信 token 交换失败：${token.errmsg || token.errcode || "unknown"}`);
      }

      const infoUrl = new URL("https://api.weixin.qq.com/sns/userinfo");
      infoUrl.searchParams.set("access_token", token.access_token);
      infoUrl.searchParams.set("openid", token.openid);
      infoUrl.searchParams.set("lang", "zh_CN");
      const info = await fetchJson(infoUrl.toString());
      if (info.errcode) {
        throw new Error(`微信用户信息获取失败：${info.errmsg || info.errcode}`);
      }

      const subject = String(info.unionid || info.openid || token.openid || "");
      if (!subject) throw new Error("微信未返回 openid");
      return {
        subject,
        email: "",
        login: info.nickname || "",
        displayName: info.nickname || "微信用户",
        fallbackEmail: `wechat-${subject}@users.noreply.local`,
      };
    },
  },
};

export function oauthProviders(env) {
  return Object.entries(PROVIDERS)
    .filter(([, config]) => Boolean(config.clientId(env) && config.clientSecret(env)))
    .map(([id, config]) => ({ id, label: config.label }));
}

export async function handleOAuthStart(request, env, providerId) {
  const config = PROVIDERS[providerId];
  if (!config) return json({ error: "不支持的登录方式" }, 404);
  const clientId = config.clientId(env);
  const clientSecret = config.clientSecret(env);
  if (!clientId || !clientSecret) {
    return json({
      error: `${config.label} 登录尚未配置`,
      hint: `请为 Worker 设置 ${config.envHint}`,
    }, 503);
  }

  const url = new URL(request.url);
  const state = randomToken(24);
  const redirectUri = callbackUrl(url.origin, providerId);
  const location = typeof config.authorize === "function"
    ? config.authorize({ clientId, redirectUri, state, scope: config.scope })
    : defaultAuthorizeUrl(config, clientId, redirectUri, state);

  return new Response(null, {
    status: 302,
    headers: {
      Location: location,
      "Cache-Control": "no-store",
      "Set-Cookie": serializeCookie(stateCookieName(request), `${providerId}:${state}`, {
        maxAge: STATE_TTL_SECONDS,
        secure: url.protocol === "https:",
      }),
    },
  });
}

function defaultAuthorizeUrl(config, clientId, redirectUri, state) {
  const target = new URL(config.authorizeUrl);
  target.searchParams.set("client_id", clientId);
  target.searchParams.set("redirect_uri", redirectUri);
  target.searchParams.set("scope", config.scope);
  target.searchParams.set("state", state);
  target.searchParams.set("response_type", "code");
  for (const [key, value] of Object.entries(config.extraAuthParams || {})) {
    target.searchParams.set(key, value);
  }
  return target.toString();
}

export async function handleOAuthCallback(request, env, providerId) {
  const config = PROVIDERS[providerId];
  if (!config) return json({ error: "不支持的登录方式" }, 404);

  const url = new URL(request.url);
  const code = url.searchParams.get("code") || "";
  const state = url.searchParams.get("state") || "";
  const rawState = parseCookies(request)[stateCookieName(request)] || "";
  const [cookieProvider, cookieState] = rawState.split(":");

  const clearState = serializeCookie(stateCookieName(request), "", {
    maxAge: 0, secure: url.protocol === "https:",
  });

  if (!code || !state || cookieProvider !== providerId || cookieState !== state) {
    return redirectToAccount(url.origin, "state", [clearState]);
  }

  try {
    const profile = await profileFromCode(config, env, providerId, code, url.origin);
    const userId = await upsertUser(env, providerId, profile);
    const token = await createSession(env, userId);
    const cookies = [
      serializeCookie(sessionCookieName(request), token, {
        maxAge: SESSION_TTL_SECONDS,
        secure: url.protocol === "https:",
      }),
      clearState,
    ];
    return redirectToAccount(url.origin, null, cookies);
  } catch (error) {
    console.error("oauth callback failed", providerId, error?.stack || error);
    return redirectToAccount(url.origin, "oauth", [clearState]);
  }
}

function callbackUrl(origin, providerId) {
  return `${origin}/api/auth/${providerId}/callback`;
}

/**
 * 302 回账户页。
 * 多个 Set-Cookie 必须逐条 append：浏览器不会解析逗号拼接的 Set-Cookie 头，
 * 拼在一起会导致会话 cookie 被整条丢弃（表现为登录后又回到登录页）。
 */
function redirectToAccount(origin, errorCode, cookies) {
  const headers = new Headers({
    Location: errorCode ? `${origin}/account?error=${errorCode}` : `${origin}/account`,
    "Cache-Control": "no-store",
  });
  for (const cookie of cookies) headers.append("Set-Cookie", cookie);
  return new Response(null, { status: 302, headers });
}

async function profileFromCode(config, env, providerId, code, origin) {
  if (typeof config.profileFromCode === "function") {
    return config.profileFromCode({ env, code, origin });
  }
  const accessToken = await exchangeCode(config, env, providerId, code, origin);
  return config.profile(accessToken);
}

async function exchangeCode(config, env, providerId, code, origin) {
  const response = await fetch(config.tokenUrl, {
    method: "POST",
    headers: {
      "Content-Type": "application/x-www-form-urlencoded",
      Accept: "application/json",
    },
    body: new URLSearchParams({
      client_id: config.clientId(env),
      client_secret: config.clientSecret(env),
      code,
      redirect_uri: callbackUrl(origin, providerId),
      grant_type: "authorization_code",
    }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.access_token) {
    throw new Error(`${config.label} token 交换失败：${data.error_description || data.error || response.status}`);
  }
  return data.access_token;
}

async function fetchJson(url, init) {
  const response = await fetch(url, init);
  if (!response.ok) throw new Error(`${url} → HTTP ${response.status}`);
  return response.json();
}

/**
 * 找到或创建本站用户。
 * 已有 oauth 身份 → 直接返回；否则按邮箱匹配老用户（方案 2），再否则新建。
 * 微信没有邮箱，走 fallbackEmail，只能按 openid/unionid 独立建号。
 */
async function upsertUser(env, providerId, profile) {
  const [identity] = await turso(env, [{
    sql: "SELECT user_id FROM oauth_identities WHERE provider=? AND subject=?",
    args: [providerId, profile.subject],
  }]);
  if (identity.length) return identity[0].user_id;

  const email = profile.email || profile.fallbackEmail;
  const now = new Date().toISOString();

  const [existing] = await turso(env, [{
    sql: "SELECT id FROM users WHERE lower(email)=lower(?)",
    args: [email],
  }]);

  let userId;
  if (existing.length) {
    userId = existing[0].id;
  } else {
    const [, [created]] = await turso(env, [
      {
        sql: "INSERT INTO users(email,display_name,password_hash,created_at) VALUES(?,?,?,?)",
        args: [email, profile.displayName.slice(0, 80), "", now],
      },
      { sql: "SELECT id FROM users WHERE lower(email)=lower(?) ORDER BY id DESC LIMIT 1", args: [email] },
    ]);
    userId = created.id;
  }

  await turso(env, [{
    sql: `INSERT OR IGNORE INTO oauth_identities(provider,subject,user_id,email,login,created_at)
          VALUES(?,?,?,?,?,?)`,
    args: [providerId, profile.subject, userId, profile.email || "", profile.login || "", now],
  }]);
  return userId;
}
