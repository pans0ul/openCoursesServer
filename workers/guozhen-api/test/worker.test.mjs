import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import test from "node:test";

import worker from "../src/index.js";
import { findOrCreateUserByEmail } from "../src/users.js";

/** 拦截 Worker 对 Turso / OpenRouter / OAuth 的 fetch，并按语句或提示返回预置结果。 */
function mockTurso(handler, llm = null, oauth = null, mail = null) {
  const original = globalThis.fetch;
  const calls = [];
  const llmCalls = [];
  const oauthCalls = [];
  const mailCalls = [];
  globalThis.fetch = async (url, init = {}) => {
    const href = String(url);
    if (mail && (href.includes("api.resend.com") || href.includes("api.brevo.com"))) {
      mailCalls.push({ url: href, body: JSON.parse(init.body || "{}") });
      const result = mail(href, init) || {};
      return new Response(JSON.stringify(result.body ?? { id: "mail-1" }), {
        status: result.status ?? 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (oauth && (href.includes("github.com") || href.includes("googleapis.com"))) {
      oauthCalls.push({ url: href, body: String(init.body || "") });
      const result = oauth(href, init) || {};
      return new Response(JSON.stringify(result.body ?? {}), {
        status: result.status ?? 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    const body = JSON.parse(init.body);
    if (href.includes("openrouter.ai")) {
      llmCalls.push(body);
      const answer = llm ? llm(body) : { content: "默认回答" };
      return new Response(JSON.stringify({
        choices: [{ message: { content: answer.content } }],
      }), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    calls.push({ url, body });
    const statements = body.requests.filter((item) => item.type === "execute");
    const results = statements.map((item, index) => {
      const rows = handler(item.stmt, index) || [];
      const cols = rows.length ? Object.keys(rows[0]) : [];
      return {
        type: "ok",
        response: {
          result: {
            cols: cols.map((name) => ({ name })),
            rows: rows.map((row) => cols.map((name) => toCell(row[name]))),
          },
        },
      };
    });
    return new Response(JSON.stringify({ results: [...results, { type: "ok" }] }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };
  return {
    calls,
    llmCalls,
    oauthCalls,
    mailCalls,
    restore() { globalThis.fetch = original; },
  };
}

function toCell(value) {
  if (value === null || value === undefined) return { type: "null" };
  if (typeof value === "number") {
    return Number.isInteger(value)
      ? { type: "integer", value: String(value) }
      : { type: "float", value };
  }
  return { type: "text", value: String(value) };
}

function env() {
  return { TURSO_URL: "https://example.turso.io", TURSO_TOKEN: "token" };
}

function request(path, headers = {}) {
  return new Request(`https://guozhen.test${path}`, {
    headers: { "CF-Connecting-IP": `ip-${Math.random()}`, ...headers },
  });
}

function agentRequest(message, ip, conversationId = "") {
  return new Request("https://guozhen.test/api/agent", {
    method: "POST",
    headers: { "Content-Type": "application/json", "CF-Connecting-IP": ip },
    body: JSON.stringify({ message, conversation_id: conversationId }),
  });
}

test("health returns counts and sources", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("AS courses")) return [{ courses: 217 }];
    if (stmt.sql.includes("AS subtitles")) return [{ subtitles: 1588155 }];
    return [{ id: "bilibili", label: "B站公开课", status: "live" }];
  });
  try {
    const response = await worker.fetch(request("/api/health"), env(), {});
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.equal(body.courses, 217);
    assert.equal(body.subtitle_segments, 1588155);
    assert.equal(body.runtime, "cloudflare-workers");
    assert.equal(body.sources.length, 1);
    assert.equal(mock.calls[0].url, "https://example.turso.io/v2/pipeline");
    assert.equal(mock.calls[0].body.requests.at(-1).type, "close");
  } finally {
    mock.restore();
  }
});

test("search uses FTS instead of scanning subtitles", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.startsWith("SELECT DISTINCT c.*")) {
      return [{ id: "c1", title: "线性代数", platform: "bilibili", updated_at: "2026-01-01" }];
    }
    if (stmt.sql.includes("GROUP BY course_id")) return [{ course_id: "c1", total: 12, asr_total: 0 }];
    return [{ course_id: "c1", text: "特征值和特征向量", start_ms: 65000, transcript_type: "platform" }];
  });
  try {
    const response = await worker.fetch(request("/api/search?q=特征值"), env(), {});
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.equal(body.count, 1);
    assert.equal(body.results[0].subtitle_segment_count, 12);
    assert.deepEqual(body.results[0].hits, [["00:01:05", "特征值和特征向量", "platform", ""]]);
    assert.ok(!mock.calls[0].body.requests[0].stmt.sql.includes("s.text LIKE"));
    assert.ok(mock.calls[0].body.requests[0].stmt.sql.includes("subtitle_search MATCH"));
  } finally {
    mock.restore();
  }
});

test("short course query skips FTS and subtitle LIKE", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.startsWith("SELECT DISTINCT c.*")) return [];
    return [];
  });
  try {
    const response = await worker.fetch(request("/api/search?q=数学"), env(), {});
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.deepEqual(body.results, []);
    assert.ok(!mock.calls[0].body.requests[0].stmt.sql.includes("MATCH"));
  } finally {
    mock.restore();
  }
});

test("subtitle search below three characters is rejected without touching the DB", async () => {
  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(request("/api/search_subtitles?q=线代"), env(), {});
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.equal(body.count, 0);
    assert.match(body.hint, /至少需要 3 个字符/);
    assert.equal(mock.calls.length, 0);
  } finally {
    mock.restore();
  }
});

test("subtitle search returns time and course fields", async () => {
  const mock = mockTurso(() => [{
    course_title: "线性代数", platform: "bilibili", course_url: "https://b23.tv/x",
    cover_url: "", video_id: "BV1", text: "线性空间", start_ms: 3723000,
    end_ms: 3725000, transcript_type: "asr", transcript_model: "whisper",
  }]);
  try {
    const response = await worker.fetch(request("/api/search_subtitles?q=线性空间"), env(), {});
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.equal(body.results[0].time, "01:02:03");
    assert.equal(body.results[0].course_title, "线性代数");
    assert.equal(body.results[0].transcript_type, "asr");
    assert.equal(body.results[0].video_url, "https://b23.tv/x");
  } finally {
    mock.restore();
  }
});

test("bilibili subtitle hits point at the correct part", async () => {
  const mock = mockTurso(() => [{
    course_title: "数据结构", platform: "B站公开课",
    course_url: "https://www.bilibili.com/video/BV1nJ411V7bd",
    cover_url: "", video_id: "BV1nJ411V7bd-141713718", text: "栈和队列",
    start_ms: 65000, end_ms: 70000, transcript_type: "platform", transcript_model: "",
    page_index: 12, part_title: "第12讲 栈",
  }]);
  try {
    const response = await worker.fetch(request("/api/search_subtitles?q=栈和队列"), env(), {});
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.equal(
      body.results[0].video_url,
      "https://www.bilibili.com/video/BV1nJ411V7bd?p=12",
    );
    assert.equal(body.results[0].part_title, "第12讲 栈");
  } finally {
    mock.restore();
  }
});

test("search skips courses marked missing or private", async () => {
  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(request("/api/search?q=数学"), env(), {});
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.deepEqual(body.results, []);
    const sql = mock.calls[0].body.requests[0].stmt.sql;
    assert.ok(sql.includes("COALESCE(c.availability,'unknown') NOT IN ('missing','private')"));
  } finally {
    mock.restore();
  }
});

test("subtitle search skips unavailable courses and parts", async () => {
  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(request("/api/search_subtitles?q=线性空间"), env(), {});
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.deepEqual(body.results, []);
    const sql = mock.calls[0].body.requests[0].stmt.sql;
    assert.ok(sql.includes("COALESCE(c.availability,'unknown') NOT IN ('missing','private')"));
    assert.ok(sql.includes("v.available IS NULL OR v.available=1"));
  } finally {
    mock.restore();
  }
});

test("turso failures return JSON 503", async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async () => new Response("boom", { status: 500 });
  try {
    const response = await worker.fetch(request("/api/search?q=数学"), env(), {});
    const body = await response.json();
    assert.equal(response.status, 503);
    assert.equal(body.error, "索引服务暂不可用");
  } finally {
    globalThis.fetch = original;
  }
});

test("missing turso env returns JSON 503", async () => {
  const response = await worker.fetch(request("/api/health"), {}, {});
  assert.equal(response.status, 503);
});

test("static routes are rewritten through ASSETS", async () => {
  const seen = [];
  const assets = {
    fetch(req) {
      seen.push(new URL(req.url).pathname);
      return new Response("ok");
    },
  };
  await worker.fetch(request("/about"), { ...env(), ASSETS: assets }, {});
  await worker.fetch(request("/"), { ...env(), ASSETS: assets }, {});
  assert.deepEqual(seen, ["/about.html", "/index.html"]);
});

test("unknown api routes return a migration hint", async () => {
  const response = await worker.fetch(request("/api/admin/summary"), env(), {});
  const body = await response.json();
  assert.equal(response.status, 404);
  assert.match(body.hint, /server\.py/);
});

test("unmigrated write routes still answer 501", async () => {
  const response = await worker.fetch(new Request("https://guozhen.test/api/admin/summary", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  }), env(), {});
  assert.equal(response.status, 501);
  assert.match((await response.json()).hint, /MCP/);
});

test("agent answers course questions with retrieval and keeps history", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("c.subcategory LIKE")) {
      return [{
        id: "c9", title: "国学概论", platform: "bilibili", url: "https://b23.tv/x",
        cover_url: "", teacher: "张老师", institution: "某大学", category: "人文与历史",
        subcategory: "宗教与文化研究", tags: "国学", summary: "入门导读", updated_at: "2026-01-01",
      }];
    }
    if (stmt.sql.includes("FROM subtitle_search f")) {
      return [{
        course_title: "国学概论", platform: "bilibili", course_url: "https://b23.tv/x",
        cover_url: "", video_id: "BV1", text: "国学入门从经典读起", start_ms: 65000,
        end_ms: 70000, transcript_type: "platform", transcript_model: "",
      }];
    }
    return [];
  }, () => ({ content: "推荐《国学概论》，从经典导读开始。" }));
  try {
    const first = await worker.fetch(
      agentRequest("推荐一门国学入门课程", "ip-agent-history"),
      { ...env(), OPENROUTER_API_KEY: "key" }, {});
    const body = await first.json();
    assert.equal(first.status, 200);
    assert.equal(body.provider, "openrouter");
    assert.equal(body.reply, "推荐《国学概论》，从经典导读开始。");
    assert.equal(body.courses[0].title, "国学概论");
    assert.equal(body.subtitles[0].time, "00:01:05");
    assert.match(body.conversation_id, /^v1\./);
    assert.equal(mock.llmCalls.length, 1);
    assert.match(mock.llmCalls[0].messages.at(-1).content, /国学入门从经典读起/);

    const second = await worker.fetch(
      agentRequest("这门课难吗", "ip-agent-history", body.conversation_id),
      { ...env(), OPENROUTER_API_KEY: "key" }, {});
    assert.equal(second.status, 200);
    const history = mock.llmCalls[1].messages.map((item) => item.content);
    assert.ok(history.includes("推荐一门国学入门课程"));
    assert.ok(history.includes("推荐《国学概论》，从经典导读开始。"));
  } finally {
    mock.restore();
  }
});

test("agent falls back to 2-char terms when the subject is outside the taxonomy", async () => {
  const mock = mockTurso((stmt) => {
    const likes = (stmt.args || []).map((arg) => arg.value || "");
    if (likes.includes("%国学%")) {
      return [{
        id: "c9", title: "《论语》导读：国学入门", platform: "bilibili",
        url: "https://b23.tv/y", cover_url: "", teacher: "", institution: "",
        category: "人文与历史", subcategory: "中国哲学", tags: "国学",
        summary: "", updated_at: "2026-01-01",
      }];
    }
    return [];
  }, () => ({ content: "推荐《论语》导读。" }));
  try {
    const response = await worker.fetch(
      agentRequest("国学入门课程", "ip-agent-bigram"),
      { ...env(), OPENROUTER_API_KEY: "key" }, {});
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.equal(body.courses.length, 1);
    assert.equal(body.courses[0].title, "《论语》导读：国学入门");

    // 整句 LIKE 落空后才会退到 2 字片段，所以课程检索发生了两次
    const courseCalls = mock.calls.filter((call) =>
      call.body.requests[0].stmt.sql.includes("c.subcategory LIKE"));
    assert.equal(courseCalls.length, 2);
  } finally {
    mock.restore();
  }
});

test("agent rejects off-topic questions without calling the model", async () => {
  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(
      agentRequest("讲个故事", "ip-agent-offtopic"),
      { ...env(), OPENROUTER_API_KEY: "key" }, {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.provider, "restricted");
    assert.equal(mock.llmCalls.length, 0);
    assert.equal(mock.calls.length, 0);
  } finally {
    mock.restore();
  }
});

test("agent needs POST and a message", async () => {
  const getResponse = await worker.fetch(request("/api/agent"), env(), {});
  assert.equal(getResponse.status, 405);

  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(new Request("https://guozhen.test/api/agent", {
      method: "POST",
      headers: { "Content-Type": "application/json", "CF-Connecting-IP": "ip-agent-empty" },
      body: JSON.stringify({ message: "  " }),
    }), env(), {});
    assert.equal(response.status, 400);
    assert.equal((await response.json()).error, "message 不能为空");
  } finally {
    mock.restore();
  }
});

test("agent explains when the model key is missing", async () => {
  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(new Request("https://guozhen.test/api/agent", {
      method: "POST",
      headers: { "Content-Type": "application/json", "CF-Connecting-IP": "ip-agent-nokey" },
      body: JSON.stringify({ message: "推荐一门线性代数课程" }),
    }), env(), {});
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.match(body.reply, /未配置 LLM API Key/);
    assert.equal(body.provider, null);
  } finally {
    mock.restore();
  }
});

test("agent rate limit returns 429 after 20 questions per hour", async () => {
  const mock = mockTurso(() => [], () => ({ content: "回答" }));
  try {
    const ip = "ip-agent-limit";
    for (let i = 0; i < 20; i += 1) {
      const response = await worker.fetch(new Request("https://guozhen.test/api/agent", {
        method: "POST",
        headers: { "Content-Type": "application/json", "CF-Connecting-IP": ip },
        body: JSON.stringify({ message: "推荐课程" }),
      }), { ...env(), OPENROUTER_API_KEY: "key" }, {});
      assert.equal(response.status, 200, `第 ${i + 1} 次应放行`);
    }
    const blocked = await worker.fetch(new Request("https://guozhen.test/api/agent", {
      method: "POST",
      headers: { "Content-Type": "application/json", "CF-Connecting-IP": ip },
      body: JSON.stringify({ message: "推荐课程" }),
    }), { ...env(), OPENROUTER_API_KEY: "key" }, {});
    assert.equal(blocked.status, 429);
  } finally {
    mock.restore();
  }
});

// ── OAuth 登录 / 账户 / 评分 / 申请 ──────────────────────────────────────

function oauthEnv() {
  return {
    ...env(),
    GITHUB_OAUTH_CLIENT_ID: "gh-client",
    GITHUB_OAUTH_CLIENT_SECRET: "gh-secret",
  };
}

function cookieHeader(response, name) {
  const cookie = response.headers.getSetCookie().find((item) => item.startsWith(`${name}=`));
  assert.ok(cookie, `缺少 cookie ${name}`);
  return cookie.split(";")[0];
}

test("github login start redirects to GitHub with a state cookie", async () => {
  const response = await worker.fetch(
    new Request("https://guozhen.test/api/auth/github/start"), oauthEnv(), {});
  assert.equal(response.status, 302);

  const location = new URL(response.headers.get("Location"));
  assert.equal(`${location.origin}${location.pathname}`, "https://github.com/login/oauth/authorize");
  assert.equal(location.searchParams.get("client_id"), "gh-client");
  assert.equal(location.searchParams.get("redirect_uri"), "https://guozhen.test/api/auth/github/callback");
  assert.match(location.searchParams.get("state"), /^[A-Za-z0-9_-]{20,}$/);
  assert.match(cookieHeader(response, "__Host-guozhen_oauth_state"), /^__Host-guozhen_oauth_state=github%3A/);
});

test("login start explains a missing provider configuration", async () => {
  const response = await worker.fetch(
    new Request("https://guozhen.test/api/auth/google/start"), oauthEnv(), {});
  assert.equal(response.status, 503);
  assert.match((await response.json()).error, /Google 登录尚未配置/);
});

test("github callback creates the user, links the identity and sets a session", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("FROM users") && stmt.sql.includes("ORDER BY id DESC")) return [{ id: 7 }];
    return [];
  }, null, (url) => {
    if (url.includes("access_token")) return { body: { access_token: "gho_test" } };
    if (url.endsWith("/user")) {
      return { body: { id: 4242, login: "octo", name: "Octo Cat", email: "octo@example.com" } };
    }
    return { body: [] };
  });
  try {
    const start = await worker.fetch(
      new Request("https://guozhen.test/api/auth/github/start"), oauthEnv(), {});
    const stateCookie = cookieHeader(start, "__Host-guozhen_oauth_state");
    const state = decodeURIComponent(stateCookie.split("=")[1]).split(":")[1];

    const callback = await worker.fetch(new Request(
      `https://guozhen.test/api/auth/github/callback?code=code123&state=${state}`,
      { headers: { Cookie: stateCookie } },
    ), oauthEnv(), {});

    assert.equal(callback.status, 302);
    assert.equal(callback.headers.get("Location"), "https://guozhen.test/account");
    assert.match(cookieHeader(callback, "__Host-guozhen_session"), /^__Host-guozhen_session=[A-Za-z0-9_-]{20,}$/);
    // 会话 cookie 与清理 state 的 cookie 必须是两条独立的 Set-Cookie，逗号拼接会被浏览器整条丢弃
    assert.deepEqual(
      callback.headers.getSetCookie().map((item) => item.split("=")[0]),
      ["__Host-guozhen_session", "__Host-guozhen_oauth_state"],
    );

    const sql = mock.calls.flatMap((call) => call.body.requests.map((item) => item.stmt?.sql || ""));
    assert.ok(sql.some((text) => text.includes("INSERT INTO users")));
    assert.ok(sql.some((text) => text.includes("INSERT OR IGNORE INTO oauth_identities")));
    assert.ok(sql.some((text) => text.includes("INSERT INTO user_sessions")));

    const identity = mock.calls
      .flatMap((call) => call.body.requests)
      .find((item) => item.stmt?.sql.includes("INSERT OR IGNORE INTO oauth_identities"));
    assert.equal(identity.stmt.args[0].value, "github");
    assert.equal(identity.stmt.args[1].value, "4242");
  } finally {
    mock.restore();
  }
});

test("github callback rejects a mismatched state", async () => {
  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(new Request(
      "https://guozhen.test/api/auth/github/callback?code=code123&state=forged",
      { headers: { Cookie: "__Host-guozhen_oauth_state=github%3Aexpected" } },
    ), oauthEnv(), {});
    assert.equal(response.status, 302);
    assert.equal(response.headers.get("Location"), "https://guozhen.test/account?error=state");
    assert.equal(mock.calls.length, 0);
  } finally {
    mock.restore();
  }
});

test("account requires a session and returns the profile when signed in", async () => {
  const anonymous = await worker.fetch(new Request("https://guozhen.test/api/account"), env(), {});
  assert.equal(anonymous.status, 401);

  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("FROM user_sessions")) {
      return [{ id: 7, email: "octo@example.com", display_name: "Octo Cat", created_at: "2026-01-01T00:00:00Z" }];
    }
    if (stmt.sql.includes("sum(used_this_month)")) {
      return [{ used: 12, reset_at: "2026-12-31T00:00:00Z" }];
    }
    if (stmt.sql.includes("secret_prefix")) {
      return [{
        id: "k1", name: "CLI", secret_prefix: "gzs_abcd1234", quota_monthly: 1000,
        used_this_month: 7, reset_at: "2027-01-01T00:00:00.000Z",
        created_at: "2026-12-01T00:00:00Z", qps: 2, mcp_capabilities: "",
      }];
    }
    return [];
  });
  try {
    const response = await worker.fetch(new Request("https://guozhen.test/api/account", {
      headers: { Cookie: "__Host-guozhen_session=session-token" },
    }), env(), {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.user.email, "octo@example.com");
    assert.equal(body.usage.quota_monthly, 1000);
    assert.equal(body.usage.used_this_month, 12);
    assert.equal(body.keys[0].prefix, "gzs_abcd1234");
    assert.equal(body.keys[0].used_this_month, 7);
    assert.deepEqual(body.keys[0].mcp_capabilities, []);
    assert.deepEqual(body.capabilities, ["profile", "rating", "apply", "api_keys", "usage", "mcp", "admin"]);
  } finally {
    mock.restore();
  }
});

test("rating requires login and stores the value with a refreshed summary", async () => {
  const anonymous = await worker.fetch(new Request("https://guozhen.test/api/courses/c1/rating", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ value: 5 }),
  }), env(), {});
  assert.equal(anonymous.status, 401);

  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("FROM user_sessions")) {
      return [{ id: 7, email: "octo@example.com", display_name: "Octo Cat", created_at: "2026-01-01T00:00:00Z" }];
    }
    if (stmt.sql.startsWith("SELECT id FROM courses")) return [{ id: "c1" }];
    if (stmt.sql.includes("avg(value)")) return [{ total: 3, average: 4.333333 }];
    return [];
  });
  try {
    const response = await worker.fetch(new Request("https://guozhen.test/api/courses/c1/rating", {
      method: "POST",
      headers: { "Content-Type": "application/json", Cookie: "__Host-guozhen_session=session-token" },
      body: JSON.stringify({ value: 5 }),
    }), env(), {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.my_rating, 5);
    assert.deepEqual(body.rating, { value: 4.33, scale: 5, count: 3, source: "站内用户评分" });

    const sql = mock.calls.flatMap((call) => call.body.requests.map((item) => item.stmt?.sql || ""));
    assert.ok(sql.some((text) => text.includes("INSERT INTO course_ratings")));
    assert.ok(sql.some((text) => text.includes("UPDATE courses SET rating_value")));
  } finally {
    mock.restore();
  }
});

test("rating rejects values outside 1-5", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("FROM user_sessions")) {
      return [{ id: 7, email: "octo@example.com", display_name: "Octo Cat", created_at: "2026-01-01T00:00:00Z" }];
    }
    return [];
  });
  try {
    const response = await worker.fetch(new Request("https://guozhen.test/api/courses/c1/rating", {
      method: "POST",
      headers: { "Content-Type": "application/json", Cookie: "__Host-guozhen_session=session-token" },
      body: JSON.stringify({ value: 9 }),
    }), env(), {});
    assert.equal(response.status, 400);
    assert.match((await response.json()).error, /1-5/);
  } finally {
    mock.restore();
  }
});

test("apply validates the email and stores a pending application", async () => {
  const bad = await worker.fetch(new Request("https://guozhen.test/api/apply", {
    method: "POST",
    headers: { "Content-Type": "application/json", "CF-Connecting-IP": "ip-apply-bad" },
    body: JSON.stringify({ name: "张三", contact: "not-an-email" }),
  }), env(), {});
  assert.equal(bad.status, 400);

  const mock = mockTurso((stmt) => (
    stmt.sql.includes("last_insert_rowid") ? [{ app_id: 42 }] : []
  ));
  try {
    const response = await worker.fetch(new Request("https://guozhen.test/api/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json", "CF-Connecting-IP": "ip-apply-ok" },
      body: JSON.stringify({ name: "张三", contact: "zhang@example.com", plan: "personal_free" }),
    }), env(), {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.ok, true);
    assert.equal(body.app_id, 42);
    assert.equal(body.email.configured, false);

    const insert = mock.calls
      .flatMap((call) => call.body.requests)
      .find((item) => item.stmt?.sql.includes("INSERT INTO access_applications"));
    assert.equal(insert.stmt.args[1].value, "张三");
    assert.equal(insert.stmt.args[2].value, "zhang@example.com");
  } finally {
    mock.restore();
  }
});

test("apply sends an applicant receipt and an admin notice immediately", async () => {
  const mock = mockTurso((stmt) => (
    stmt.sql.includes("last_insert_rowid") ? [{ app_id: 42 }] : []
  ), null, null, () => ({ status: 200 }));
  const mailEnv = {
    ...env(),
    EMAIL_API_KEY: "mail-key",
    EMAIL_FROM: "apply@guozhen.test",
    APPLY_NOTIFY_EMAIL: "admin@guozhen.test",
  };
  try {
    const response = await worker.fetch(post("/api/apply", {
      type: "personal", name: "张三", contact: "zhang@example.com",
      plan: "personal_free", description: "课程数据",
    }), mailEnv, {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.app_id, 42);
    assert.deepEqual(body.email, { configured: true, applicant_sent: true, admin_sent: true });
    assert.equal(mock.mailCalls.length, 2);

    const applicant = mock.mailCalls.find((call) => call.body.to[0] === "zhang@example.com");
    const admin = mock.mailCalls.find((call) => call.body.to[0] === "admin@guozhen.test");
    assert.match(applicant.body.subject, /已收到你的接入申请 #42/);
    assert.match(applicant.body.text, /申请编号：#42/);
    assert.match(admin.body.subject, /【新申请】#42/);
    assert.equal(admin.body.reply_to, "zhang@example.com");
    assert.match(admin.body.text, /用途：课程数据/);
  } finally {
    mock.restore();
  }
});

test("apply still succeeds when the applicant receipt fails", async () => {
  const mock = mockTurso((stmt) => (
    stmt.sql.includes("last_insert_rowid") ? [{ app_id: 43 }] : []
  ), null, null, (url, init) => {
    const body = JSON.parse(init.body || "{}");
    return { status: body.to?.[0] === "admin@guozhen.test" ? 200 : 500 };
  });
  const mailEnv = {
    ...env(),
    EMAIL_API_KEY: "mail-key",
    EMAIL_FROM: "apply@guozhen.test",
    ADMIN_EMAILS: "admin@guozhen.test",
  };
  try {
    const response = await worker.fetch(post("/api/apply", {
      type: "personal", name: "李四", contact: "li@example.com", plan: "personal_free",
    }), mailEnv, {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.app_id, 43);
    assert.deepEqual(body.email, { configured: true, applicant_sent: false, admin_sent: true });
    assert.equal(storedStatements(mock).filter((item) =>
      item.stmt.sql.includes("INSERT INTO access_applications")).length, 1);
  } finally {
    mock.restore();
  }
});

test("apply rejects an enterprise plan for a personal application", async () => {
  const response = await worker.fetch(new Request("https://guozhen.test/api/apply", {
    method: "POST",
    headers: { "Content-Type": "application/json", "CF-Connecting-IP": "ip-apply-plan" },
    body: JSON.stringify({ name: "张三", contact: "zhang@example.com", plan: "enterprise_pro" }),
  }), env(), {});
  assert.equal(response.status, 400);
  assert.match((await response.json()).error, /个人申请不能选择企业套餐/);
});

test("auth providers endpoint lists configured logins without touching Turso", async () => {
  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(
      new Request("https://guozhen.test/api/auth/providers"), oauthEnv(), {});
    assert.equal(response.status, 200);
    assert.deepEqual(await response.json(), { providers: ["github"], email: false });
    assert.equal(mock.calls.length, 0);

    const withGoogle = { ...oauthEnv(), GOOGLE_OAUTH_CLIENT_ID: "g-id", GOOGLE_OAUTH_CLIENT_SECRET: "g-secret" };
    const both = await worker.fetch(
      new Request("https://guozhen.test/api/auth/providers"), withGoogle, {});
    assert.deepEqual(await both.json(), { providers: ["github", "google"], email: false });

    const empty = await worker.fetch(
      new Request("https://guozhen.test/api/auth/providers"), env(), {});
    assert.deepEqual(await empty.json(), { providers: [], email: false });
  } finally {
    mock.restore();
  }
});

test("auth providers endpoint rejects non-GET", async () => {
  const response = await worker.fetch(new Request("https://guozhen.test/api/auth/providers", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: "{}",
  }), env(), {});
  assert.equal(response.status, 405);
});



// ── 邮箱验证码登录 ───────────────────────────────────────────────────────

function emailEnv() {
  return { ...env(), EMAIL_API_KEY: "mail-key", EMAIL_FROM: "login@guozhen.test" };
}

function sha256(text) {
  return createHash("sha256").update(text).digest("hex");
}

function post(path, body) {
  return new Request(`https://guozhen.test${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "CF-Connecting-IP": `ip-${Math.random()}` },
    body: JSON.stringify(body),
  });
}

function storedStatements(mock) {
  return mock.calls.flatMap((call) => call.body.requests).filter((item) => item.type === "execute");
}

test("email login sends a code and stores only its hash", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("SELECT created_at FROM login_codes")) return [];
    return [];
  }, null, null, () => ({ status: 200 }));
  try {
    const response = await worker.fetch(post("/api/auth/email/start", { email: " User@Example.COM " }), emailEnv(), {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.ok, true);
    assert.equal(body.resend_after, 60);

    assert.equal(mock.mailCalls.length, 1);
    assert.equal(mock.mailCalls[0].body.to[0], "user@example.com");
    const code = (mock.mailCalls[0].body.text.match(/(\d{6})/) || [])[1];
    assert.match(code, /^\d{6}$/);

    const insert = storedStatements(mock).find((item) => item.stmt.sql.includes("INSERT INTO login_codes"));
    assert.equal(insert.stmt.args[0].value, "user@example.com");
    assert.equal(insert.stmt.args[1].value, sha256(`:user@example.com:${code}`));
    assert.ok(insert.stmt.args[1].value.length === 64);
    assert.notEqual(insert.stmt.args[1].value, code);
  } finally {
    mock.restore();
  }
});

test("email login is unavailable until the mail service is configured", async () => {
  const start = await worker.fetch(post("/api/auth/email/start", { email: "a@b.com" }), env(), {});
  assert.equal(start.status, 503);
  assert.match((await start.json()).hint, /EMAIL_API_KEY/);

  const verify = await worker.fetch(post("/api/auth/email/verify", { email: "a@b.com", code: "123456" }), env(), {});
  assert.equal(verify.status, 503);
});

test("email login refuses to send again within the cooldown window", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("SELECT created_at FROM login_codes")) {
      return [{ created_at: new Date().toISOString() }];
    }
    return [];
  }, null, null, () => ({ status: 200 }));
  try {
    const response = await worker.fetch(post("/api/auth/email/start", { email: "a@b.com" }), emailEnv(), {});
    assert.equal(response.status, 429);
    assert.equal(mock.mailCalls.length, 0);
  } finally {
    mock.restore();
  }
});

test("email login rejects malformed addresses before touching the database", async () => {
  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(post("/api/auth/email/start", { email: "not-an-email" }), emailEnv(), {});
    assert.equal(response.status, 400);
    assert.equal(mock.calls.length, 0);
  } finally {
    mock.restore();
  }
});

test("email verify signs the user in and consumes the code", async () => {
  const hash = sha256(":user@example.com:123456");
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("FROM login_codes")) {
      return [{ id: 1, code_hash: hash, expires_at: new Date(Date.now() + 60_000).toISOString(), attempts: 0 }];
    }
    if (stmt.sql.includes("ORDER BY id DESC")) return [{ id: 11 }];
    return [];
  });
  try {
    const response = await worker.fetch(
      post("/api/auth/email/verify", { email: "User@Example.com", code: "123456" }), emailEnv(), {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.ok, true);
    assert.equal(body.user.email, "user@example.com");

    const cookies = response.headers.getSetCookie();
    assert.equal(cookies.length, 1);
    assert.match(cookies[0], /^__Host-guozhen_session=/);

    const sql = storedStatements(mock).map((item) => item.stmt.sql);
    assert.ok(sql.some((text) => text.includes("INSERT INTO users")));
    assert.ok(sql.some((text) => text.includes("UPDATE login_codes SET consumed_at")));
    assert.ok(sql.some((text) => text.includes("INSERT INTO user_sessions")));
  } finally {
    mock.restore();
  }
});

test("email verify counts a wrong code as a failed attempt", async () => {
  const hash = sha256(":user@example.com:999999");
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("FROM login_codes")) {
      return [{ id: 1, code_hash: hash, expires_at: new Date(Date.now() + 60_000).toISOString(), attempts: 1 }];
    }
    return [];
  });
  try {
    const response = await worker.fetch(
      post("/api/auth/email/verify", { email: "user@example.com", code: "123456" }), emailEnv(), {});
    assert.equal(response.status, 400);
    assert.match((await response.json()).error, /验证码不正确/);

    const update = storedStatements(mock).find((item) => item.stmt.sql.includes("attempts=attempts+1"));
    assert.equal(update.stmt.args[0].value, "1");
  } finally {
    mock.restore();
  }
});

test("email verify rejects an expired code and burns it", async () => {
  const hash = sha256(":user@example.com:123456");
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("FROM login_codes")) {
      return [{ id: 7, code_hash: hash, expires_at: new Date(Date.now() - 1000).toISOString(), attempts: 0 }];
    }
    return [];
  });
  try {
    const response = await worker.fetch(
      post("/api/auth/email/verify", { email: "user@example.com", code: "123456" }), emailEnv(), {});
    assert.equal(response.status, 400);
    const update = storedStatements(mock).find((item) => item.stmt.sql.includes("UPDATE login_codes SET consumed_at"));
    assert.equal(update.stmt.args[1].value, "7");
  } finally {
    mock.restore();
  }
});

test("email verify rejects a malformed code without a query", async () => {
  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(
      post("/api/auth/email/verify", { email: "user@example.com", code: "12ab" }), emailEnv(), {});
    assert.equal(response.status, 400);
    assert.equal(mock.calls.length, 0);
  } finally {
    mock.restore();
  }
});

// ── API Key 管理与使用统计 ───────────────────────────────────────────────

const SESSION_COOKIE = "__Host-guozhen_session=session-token";

function signedUser(stmt) {
  if (stmt.sql.includes("FROM user_sessions")) {
    return [{ id: 7, email: "octo@example.com", display_name: "Octo Cat", created_at: "2026-01-01T00:00:00Z" }];
  }
  return null;
}

function postAs(path, body, cookie = SESSION_COOKIE) {
  return new Request(`https://guozhen.test${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "CF-Connecting-IP": `ip-${Math.random()}`, Cookie: cookie },
    body: JSON.stringify(body),
  });
}

test("creating an API key returns the secret once and stores only its hash", async () => {
  const mock = mockTurso((stmt) => {
    const user = signedUser(stmt);
    if (user) return user;
    if (stmt.sql.includes("count(*) AS total FROM user_api_keys")) return [{ total: 0 }];
    return [];
  });
  try {
    const response = await worker.fetch(
      postAs("/api/account/keys", { name: "  CLI key  " }), env(), {});
    assert.equal(response.status, 201);
    const body = await response.json();
    assert.equal(body.ok, true);
    assert.match(body.key, /^gzs_[A-Za-z0-9_-]{40,}$/);
    assert.equal(body.message.includes("立即复制"), true);

    const insert = storedStatements(mock).find((item) => item.stmt.sql.includes("INSERT INTO user_api_keys"));
    assert.equal(insert.stmt.args[1].value, "7");
    assert.equal(insert.stmt.args[2].value, "CLI key");
    assert.equal(insert.stmt.args[3].value, sha256(body.key));
    assert.notEqual(insert.stmt.args[3].value, body.key);
    assert.equal(insert.stmt.args[4].value, body.key.slice(0, 12));
    assert.equal(insert.stmt.args[5].value, "1000");
    assert.equal(insert.stmt.args[8].value, "2");
    assert.equal(insert.stmt.args[6].value, new Date(Date.UTC(
      new Date().getUTCFullYear(), new Date().getUTCMonth() + 1, 1)).toISOString());
  } finally {
    mock.restore();
  }
});

test("creating an API key requires a session", async () => {
  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(post("/api/account/keys", { name: "x" }), env(), {});
    assert.equal(response.status, 401);
    assert.equal(mock.calls.length, 0);
  } finally {
    mock.restore();
  }
});

test("a user cannot hold more than ten active keys", async () => {
  const mock = mockTurso((stmt) => {
    const user = signedUser(stmt);
    if (user) return user;
    if (stmt.sql.includes("count(*) AS total FROM user_api_keys")) return [{ total: 10 }];
    return [];
  });
  try {
    const response = await worker.fetch(postAs("/api/account/keys", { name: "x" }), env(), {});
    assert.equal(response.status, 400);
    assert.match((await response.json()).error, /最多可创建 10 个/);
    assert.ok(!storedStatements(mock).some((item) => item.stmt.sql.includes("INSERT INTO user_api_keys")));
  } finally {
    mock.restore();
  }
});

test("revoking a key marks it revoked for the owner", async () => {
  const mock = mockTurso((stmt) => {
    const user = signedUser(stmt);
    if (user) return user;
    if (stmt.sql.includes("SELECT id FROM user_api_keys WHERE id=?")) return [{ id: "k1" }];
    return [];
  });
  try {
    const response = await worker.fetch(postAs("/api/account/keys/k1/revoke", {}), env(), {});
    assert.equal(response.status, 200);
    assert.deepEqual(await response.json(), { ok: true });

    const update = storedStatements(mock).find((item) => item.stmt.sql.includes("SET revoked_at=?"));
    assert.equal(update.stmt.args[1].value, "k1");
    assert.equal(update.stmt.args[2].value, "7");
  } finally {
    mock.restore();
  }
});

test("revoking an unknown or already revoked key returns 404", async () => {
  const mock = mockTurso((stmt) => signedUser(stmt) || []);
  try {
    const response = await worker.fetch(postAs("/api/account/keys/missing/revoke", {}), env(), {});
    assert.equal(response.status, 404);
    assert.ok(!storedStatements(mock).some((item) => item.stmt.sql.includes("SET revoked_at=?")));
  } finally {
    mock.restore();
  }
});

test("usage stats aggregate by kind, capability and day", async () => {
  const mock = mockTurso((stmt) => {
    const user = signedUser(stmt);
    if (user) return user;
    if (stmt.sql.includes("GROUP BY kind,capability")) {
      return [{ kind: "api", capability: "/api/search", calls: 5 }];
    }
    if (stmt.sql.includes("GROUP BY kind")) {
      return [{ kind: "api", calls: 5 }, { kind: "mcp", calls: 2 }];
    }
    if (stmt.sql.includes("GROUP BY day")) {
      return [{ day: "2026-12-01", api_calls: 5, mcp_calls: 2, protocol_calls: 1 }];
    }
    return [];
  });
  try {
    const response = await worker.fetch(request("/api/account/usage?days=7", { Cookie: SESSION_COOKIE }), env(), {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.days, 7);
    assert.deepEqual(body.totals, { api_calls: 5, mcp_calls: 2, protocol_calls: 0, all_calls: 7 });
    assert.deepEqual(body.by_capability, [{ kind: "api", capability: "/api/search", calls: 5 }]);
    assert.deepEqual(body.daily, [{ day: "2026-12-01", api_calls: 5, mcp_calls: 2, protocol_calls: 1 }]);
    assert.equal(body.mcp_tool_count, 8);
  } finally {
    mock.restore();
  }
});

test("usage stats clamp the range and require a session", async () => {
  const mock = mockTurso((stmt) => signedUser(stmt) || []);
  try {
    const anonymous = await worker.fetch(request("/api/account/usage"), env(), {});
    assert.equal(anonymous.status, 401);

    const clamped = await worker.fetch(
      request("/api/account/usage?days=999", { Cookie: SESSION_COOKIE }), env(), {});
    assert.equal((await clamped.json()).days, 90);

    const fallback = await worker.fetch(
      request("/api/account/usage?days=abc", { Cookie: SESSION_COOKIE }), env(), {});
    assert.equal((await fallback.json()).days, 30);
  } finally {
    mock.restore();
  }
});

test("a bearer key is validated, counted and recorded on public api calls", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("secret_hash=?")) {
      return [{
        id: "k1", user_id: 7, used_this_month: 3, quota_monthly: 1000, qps: 2,
        reset_at: "2099-01-01T00:00:00.000Z",
      }];
    }
    if (stmt.sql.includes("COALESCE(SUM(used_this_month)")) return [{ used: 3 }];
    if (stmt.sql.startsWith("SELECT DISTINCT c.*")) return [];
    return [];
  });
  try {
    const response = await worker.fetch(
      request("/api/search?q=数学", { Authorization: "Bearer gzs_valid_key" }), env(), {});
    assert.equal(response.status, 200);

    const sql = storedStatements(mock).map((item) => item.stmt);
    const update = sql.find((item) => item.sql.includes("used_this_month=used_this_month+1"));
    assert.equal(update.args[0].value, "k1");
    const insert = sql.find((item) => item.sql.includes("INSERT INTO usage_events"));
    assert.equal(insert.args[0].value, "7");
    assert.equal(insert.args[1].value, "k1");
    assert.equal(insert.args[2].value, "api");
    assert.equal(insert.args[3].value, "/api/search");
  } finally {
    mock.restore();
  }
});

test("an unknown bearer key is rejected before the search runs", async () => {
  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(
      request("/api/search?q=数学", { Authorization: "Bearer gzs_revoked" }), env(), {});
    assert.equal(response.status, 401);
    assert.match((await response.json()).error, /无效或已撤销/);
    assert.ok(!storedStatements(mock).some((item) => item.stmt.sql.startsWith("SELECT DISTINCT c.*")));
  } finally {
    mock.restore();
  }
});

test("a key over the monthly account quota is refused", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("secret_hash=?")) {
      return [{
        id: "k1", user_id: 7, used_this_month: 900, quota_monthly: 1000, qps: 2,
        reset_at: "2099-01-01T00:00:00.000Z",
      }];
    }
    if (stmt.sql.includes("COALESCE(SUM(used_this_month)")) return [{ used: 1000 }];
    return [];
  });
  try {
    const response = await worker.fetch(
      request("/api/search?q=数学", { Authorization: "Bearer gzs_valid_key" }), env(), {});
    assert.equal(response.status, 429);
    assert.match((await response.json()).error, /额度已用完/);
    assert.ok(!storedStatements(mock).some((item) => item.stmt.sql.includes("INSERT INTO usage_events")));
  } finally {
    mock.restore();
  }
});

// ── MCP / A2A ───────────────────────────────────────────────────────────

function llmEnv() {
  return { ...env(), OPENROUTER_API_KEY: "llm-key" };
}

function mcpRequest(body, headers = {}) {
  return new Request("https://guozhen.test/ai-mcp/streamable/mcp", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify(body),
  });
}

function a2aRequest(body, headers = {}) {
  return new Request("https://guozhen.test/a2a", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify(body),
  });
}

function keyRow(extra = {}) {
  return {
    id: "k1", user_id: 7, used_this_month: 0, quota_monthly: 1000, qps: 2,
    reset_at: "2099-01-01T00:00:00.000Z",
    mcp_capabilities: JSON.stringify(["search_courses"]),
    ...extra,
  };
}

function mcpMock(capabilities = ["search_courses"], handler = () => []) {
  return mockTurso((stmt) => {
    if (stmt.sql.includes("secret_hash=?")) {
      return [keyRow({ mcp_capabilities: JSON.stringify(capabilities) })];
    }
    if (stmt.sql.includes("COALESCE(SUM(used_this_month)")) return [{ used: 0 }];
    return handler(stmt);
  });
}

test("mcp initialize returns the protocol version and records a protocol event", async () => {
  const mock = mcpMock();
  try {
    const response = await worker.fetch(mcpRequest({
      jsonrpc: "2.0", id: 1, method: "initialize",
      params: { protocolVersion: "2024-11-05" },
    }, { "x-api-key": "gzs_valid" }), env(), {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.result.protocolVersion, "2024-11-05");
    assert.equal(body.result.serverInfo.name, "guozhen-mcp");
    assert.equal(body.result.capabilities.tools.listChanged, false);

    const insert = storedStatements(mock).find((item) => item.stmt.sql.includes("INSERT INTO usage_events"));
    assert.equal(insert.stmt.args[2].value, "mcp_protocol");
    assert.equal(insert.stmt.args[3].value, "initialize");
    assert.ok(!storedStatements(mock).some((item) => item.stmt.sql.includes("used_this_month=used_this_month+1")));
  } finally {
    mock.restore();
  }
});

test("mcp rejects requests without a key", async () => {
  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(mcpRequest({ jsonrpc: "2.0", id: 1, method: "ping" }), env(), {});
    assert.equal(response.status, 401);
    assert.equal((await response.json()).error.code, -32001);
    assert.equal(mock.calls.length, 0);
  } finally {
    mock.restore();
  }
});

test("mcp tools/list only exposes enabled capabilities", async () => {
  const mock = mcpMock(["search_courses", "get_taxonomy"]);
  try {
    const response = await worker.fetch(mcpRequest({
      jsonrpc: "2.0", id: 2, method: "tools/list",
    }, { "x-api-key": "gzs_valid" }), env(), {});
    const body = await response.json();
    assert.deepEqual(body.result.tools.map((tool) => tool.name), ["search_courses", "get_taxonomy"]);
    const insert = storedStatements(mock).find((item) => item.stmt.sql.includes("INSERT INTO usage_events"));
    assert.equal(insert.stmt.args[3].value, "tools/list");
  } finally {
    mock.restore();
  }
});

test("mcp notifications return 202 without touching tool logic", async () => {
  const mock = mcpMock();
  try {
    const response = await worker.fetch(mcpRequest({
      jsonrpc: "2.0", method: "notifications/initialized",
    }, { "x-api-key": "gzs_valid" }), env(), {});
    assert.equal(response.status, 202);
    const insert = storedStatements(mock).find((item) => item.stmt.sql.includes("INSERT INTO usage_events"));
    assert.equal(insert.stmt.args[3].value, "notifications/initialized");
  } finally {
    mock.restore();
  }
});

test("mcp refuses a tool that the key did not enable", async () => {
  const mock = mcpMock(["search_courses"]);
  try {
    const response = await worker.fetch(mcpRequest({
      jsonrpc: "2.0", id: 3, method: "tools/call",
      params: { name: "get_coverage", arguments: {} },
    }, { "x-api-key": "gzs_valid" }), env(), {});
    assert.equal(response.status, 403);
    assert.match((await response.json()).error.message, /not enabled/);
    assert.ok(!storedStatements(mock).some((item) => item.stmt.sql.includes("used_this_month=used_this_month+1")));
  } finally {
    mock.restore();
  }
});

test("mcp rejects unknown tools with -32602", async () => {
  const mock = mcpMock(["search_courses"]);
  try {
    const response = await worker.fetch(mcpRequest({
      jsonrpc: "2.0", id: 4, method: "tools/call",
      params: { name: "nope", arguments: {} },
    }, { "x-api-key": "gzs_valid" }), env(), {});
    assert.equal(response.status, 400);
    assert.equal((await response.json()).error.code, -32602);
  } finally {
    mock.restore();
  }
});

test("mcp tools/call returns structured content and charges one call", async () => {
  const mock = mcpMock(["search_courses"], (stmt) => {
    if (stmt.sql.startsWith("SELECT DISTINCT c.*")) {
      return [{
        id: "c1", title: "线性代数", platform: "bilibili", url: "https://b23.tv/x",
        teacher: "张老师", institution: "某大学", category: "数学与统计",
        subcategory: "线性代数", course_type: "公开课", rating_value: 4.5,
        rating_scale: 5, cover_url: "",
      }];
    }
    return [];
  });
  try {
    const response = await worker.fetch(mcpRequest({
      jsonrpc: "2.0", id: 5, method: "tools/call",
      params: { name: "search_courses", arguments: { query: "线性代数", limit: 5 } },
    }, { "x-api-key": "gzs_valid" }), env(), {});
    const body = await response.json();
    assert.equal(body.result.isError, false);
    assert.equal(body.result.structuredContent.count, 1);
    assert.equal(body.result.structuredContent.courses[0].title, "线性代数");
    assert.equal(JSON.parse(body.result.content[0].text).count, 1);

    const statements = storedStatements(mock).map((item) => item.stmt);
    const update = statements.find((item) => item.sql.includes("used_this_month=used_this_month+1"));
    assert.equal(update.args[0].value, "k1");
    const insert = statements.find((item) => item.sql.includes("INSERT INTO usage_events"));
    assert.equal(insert.args[2].value, "mcp");
    assert.equal(insert.args[3].value, "search_courses");
  } finally {
    mock.restore();
  }
});

test("mcp subtitle search below three characters returns a tool error", async () => {
  const mock = mcpMock(["search_subtitles"]);
  try {
    const response = await worker.fetch(mcpRequest({
      jsonrpc: "2.0", id: 6, method: "tools/call",
      params: { name: "search_subtitles", arguments: { query: "线代" } },
    }, { "x-api-key": "gzs_valid" }), env(), {});
    const body = await response.json();
    assert.equal(body.result.isError, true);
    assert.match(body.result.content[0].text, /至少需要 3 个字符/);
  } finally {
    mock.restore();
  }
});

test("mcp supports a JSON-RPC batch", async () => {
  const mock = mcpMock(["search_courses"]);
  try {
    const response = await worker.fetch(mcpRequest([
      { jsonrpc: "2.0", id: 1, method: "ping" },
      { jsonrpc: "2.0", method: "notifications/initialized" },
      { jsonrpc: "2.0", id: 2, method: "tools/list" },
    ], { "x-api-key": "gzs_valid" }), env(), {});
    const body = await response.json();
    assert.equal(Array.isArray(body), true);
    assert.deepEqual(body.map((item) => item.id), [1, 2]);
  } finally {
    mock.restore();
  }
});

test("mcp GET is rejected and DELETE closes without error", async () => {
  const getResponse = await worker.fetch(
    new Request("https://guozhen.test/ai-mcp/streamable/mcp"), env(), {});
  assert.equal(getResponse.status, 405);

  const deleteResponse = await worker.fetch(new Request("https://guozhen.test/ai-mcp/streamable/mcp", {
    method: "DELETE", headers: { "x-api-key": "gzs_valid" },
  }), env(), {});
  assert.equal(deleteResponse.status, 204);
});

test("a2a agent card is public and lists all MCP skills", async () => {
  const response = await worker.fetch(
    new Request("https://guozhen.test/.well-known/agent.json"), env(), {});
  assert.equal(response.status, 200);
  const card = await response.json();
  assert.equal(card.url, "https://guozhen.test/a2a");
  assert.equal(card.skills.length, 8);
  assert.equal(card.skills[0].id, "search_courses");
});

test("a2a requires x-api-key", async () => {
  const mock = mockTurso(() => []);
  try {
    const response = await worker.fetch(a2aRequest({
      jsonrpc: "2.0", id: 1, method: "message/send",
      params: { message: { parts: [{ kind: "text", text: "推荐线性代数" }] } },
    }), env(), {});
    assert.equal(response.status, 401);
    assert.match((await response.json()).message, /x-api-key/);
    assert.equal(mock.calls.length, 0);
  } finally {
    mock.restore();
  }
});

test("a2a message/send answers course questions and records usage", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("secret_hash=?")) return [keyRow()];
    if (stmt.sql.includes("COALESCE(SUM(used_this_month)")) return [{ used: 0 }];
    if (stmt.sql.includes("c.title LIKE")) {
      return [{
        id: "c1", title: "线性代数", platform: "bilibili", url: "https://b23.tv/x",
        cover_url: "", teacher: "张老师", institution: "某大学", category: "数学与统计",
        subcategory: "线性代数", tags: "线代", summary: "入门",
      }];
    }
    if (stmt.sql.includes("FROM subtitle_search f")) return [];
    return [];
  }, () => ({ content: "推荐这门线性代数入门课。" }));
  try {
    const response = await worker.fetch(a2aRequest({
      jsonrpc: "2.0", id: 9, method: "message/send",
      params: {
        message: {
          messageId: "m1", contextId: "ctx1",
          parts: [{ kind: "text", text: "推荐一门线性代数入门课" }],
        },
      },
    }, { "x-api-key": "gzs_valid" }), llmEnv(), {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.result.kind, "task");
    assert.equal(body.result.status.state, "completed");
    assert.equal(body.result.artifacts[0].parts[0].text, "推荐这门线性代数入门课。");
    assert.equal(body.result.artifacts[0].parts[1].kind, "data");
    assert.equal(body.result.artifacts[0].parts[1].data.courses[0].title, "线性代数");

    const statements = storedStatements(mock).map((item) => item.stmt);
    const insert = statements.find((item) => item.sql.includes("INSERT INTO usage_events"));
    assert.equal(insert.args[2].value, "api");
    assert.equal(insert.args[3].value, "/a2a");
  } finally {
    mock.restore();
  }
});

test("a2a legacy tasks/send endpoint returns a task", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("secret_hash=?")) return [keyRow()];
    if (stmt.sql.includes("COALESCE(SUM(used_this_month)")) return [{ used: 0 }];
    if (stmt.sql.includes("c.title LIKE")) return [];
    if (stmt.sql.includes("FROM subtitle_search f")) return [];
    return [];
  }, () => ({ content: "这是课程相关回答。" }));
  try {
    const request = new Request("https://guozhen.test/a2a/tasks/send", {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-api-key": "gzs_valid" },
      body: JSON.stringify({ id: "t1", sessionId: "s1", message: { parts: [{ type: "text", text: "公开课怎么选" }] } }),
    });
    const response = await worker.fetch(request, llmEnv(), {});
    const body = await response.json();
    assert.equal(body.id, "t1");
    assert.equal(body.status.state, "completed");
    assert.equal(body.artifacts[0].parts[0].text, "这是课程相关回答。");
  } finally {
    mock.restore();
  }
});

test("a2a rejects an unknown JSON-RPC method", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("secret_hash=?")) return [keyRow({ id: "k-a2a-method" })];
    if (stmt.sql.includes("COALESCE(SUM(used_this_month)")) return [{ used: 0 }];
    return [];
  });
  try {
    const response = await worker.fetch(a2aRequest({
      jsonrpc: "2.0", id: 10, method: "tasks/get", params: {},
    }, { "x-api-key": "gzs_valid" }), env(), {});
    assert.equal(response.status, 404);
    assert.equal((await response.json()).error.code, -32601);
  } finally {
    mock.restore();
  }
});

test("account can set the MCP capabilities of a key", async () => {
  const mock = mockTurso((stmt) => {
    const user = signedUser(stmt);
    if (user) return user;
    if (stmt.sql.includes("SELECT id FROM user_api_keys WHERE id=?")) return [{ id: "k1" }];
    return [];
  });
  try {
    const response = await worker.fetch(postAs("/api/account/keys/k1/mcp", {
      capabilities: ["search_courses", "search_courses", "get_taxonomy"],
    }), env(), {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.deepEqual(body.mcp_capabilities, ["search_courses", "get_taxonomy"]);

    const update = storedStatements(mock).find((item) => item.stmt.sql.includes("SET mcp_capabilities=?"));
    assert.equal(update.stmt.args[0].value, JSON.stringify(["search_courses", "get_taxonomy"]));
    assert.equal(update.stmt.args[1].value, "k1");
  } finally {
    mock.restore();
  }
});

test("account rejects unknown MCP capabilities and revoked keys", async () => {
  const mock = mockTurso((stmt) => signedUser(stmt) || []);
  try {
    const bad = await worker.fetch(postAs("/api/account/keys/k1/mcp", {
      capabilities: ["nope"],
    }), env(), {});
    assert.equal(bad.status, 400);
    assert.match((await bad.json()).error, /未知的 MCP 能力/);

    const missing = await worker.fetch(postAs("/api/account/keys/missing/mcp", {
      capabilities: ["search_courses"],
    }), env(), {});
    assert.equal(missing.status, 404);
  } finally {
    mock.restore();
  }
});

test("mcp get_course merges the subtitle counts from the second query", async () => {
  const mock = mcpMock(["get_course"], (stmt) => {
    if (stmt.sql.startsWith("SELECT * FROM courses WHERE id=?")) {
      return [{ id: "c1", title: "线性代数", platform: "bilibili", url: "https://b23.tv/x", access_type: "free" }];
    }
    if (stmt.sql.includes("FROM subtitles WHERE course_id=?")) {
      return [{ total: 120, asr_total: 20 }];
    }
    return [];
  });
  try {
    const response = await worker.fetch(mcpRequest({
      jsonrpc: "2.0", id: 7, method: "tools/call",
      params: { name: "get_course", arguments: { course_id: "c1" } },
    }, { "x-api-key": "gzs_valid" }), env(), {});
    const result = (await response.json()).result.structuredContent;
    assert.equal(result.found, true);
    assert.equal(result.course.title, "线性代数");
    assert.equal(result.course.subtitle_segment_count, 120);
    assert.equal(result.course.asr_segment_count, 20);
  } finally {
    mock.restore();
  }
});

// ── 申请审核（管理员）────────────────────────────────────────────────────

function adminEnv() {
  return {
    ...env(),
    ADMIN_EMAILS: "boss@example.com",
    EMAIL_API_KEY: "mail-key",
    EMAIL_FROM: "login@guozhen.test",
  };
}

function adminSession(stmt) {
  if (stmt.sql.includes("FROM user_sessions")) {
    return [{ id: 7, email: "boss@example.com", display_name: "Boss", created_at: "2026-01-01T00:00:00Z" }];
  }
  return null;
}

test("admin applications require a session and an admin account", async () => {
  const anonymous = await worker.fetch(request("/api/admin/applications"), adminEnv(), {});
  assert.equal(anonymous.status, 401);

  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("FROM user_sessions")) {
      return [{ id: 8, email: "someone@example.com", display_name: "Someone", created_at: "2026-01-01T00:00:00Z" }];
    }
    return [];
  });
  try {
    const forbidden = await worker.fetch(
      request("/api/admin/applications", { Cookie: SESSION_COOKIE }), adminEnv(), {});
    assert.equal(forbidden.status, 403);
  } finally {
    mock.restore();
  }
});

test("admin applications returns rows and status counts", async () => {
  const mock = mockTurso((stmt) => {
    const user = adminSession(stmt);
    if (user) return user;
    if (stmt.sql.includes("GROUP BY status")) {
      return [{ status: "pending", total: 2 }, { status: "approved", total: 1 }];
    }
    if (stmt.sql.startsWith("SELECT * FROM access_applications")) {
      return [
        { id: 2, name: "张三", contact: "a@b.com", plan: "personal_free", status: "pending", created_at: "2026-11-29" },
        { id: 1, name: "测试用户", contact: "t@b.com", plan: "personal_free", status: "pending", created_at: "2026-11-07" },
      ];
    }
    return [];
  });
  try {
    const response = await worker.fetch(
      request("/api/admin/applications", { Cookie: SESSION_COOKIE }), adminEnv(), {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.applications.length, 2);
    assert.deepEqual(body.counts, { pending: 2, approved: 1 });
  } finally {
    mock.restore();
  }
});

test("admin approval updates the status and emails the applicant", async () => {
  const mock = mockTurso((stmt) => {
    const user = adminSession(stmt);
    if (user) return user;
    if (stmt.sql.startsWith("SELECT * FROM access_applications WHERE id=?")) {
      return [{ id: 2, name: "张三", contact: "zhangsan@example.com", plan: "personal_free", status: "pending" }];
    }
    return [];
  }, null, null, () => ({ status: 200 }));
  try {
    const response = await worker.fetch(postAs("/api/admin/applications/2", {
      status: "approved", note: " 欢迎接入  ",
    }), adminEnv(), {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.equal(body.status, "approved");
    assert.equal(body.note, "欢迎接入");
    assert.deepEqual(body.email, { configured: true, sent: true });

    const update = storedStatements(mock).find((item) => item.stmt.sql.includes("UPDATE access_applications"));
    assert.equal(update.stmt.args[0].value, "approved");
    assert.equal(update.stmt.args[1].value, "2");

    assert.equal(mock.mailCalls.length, 1);
    assert.equal(mock.mailCalls[0].body.to[0], "zhangsan@example.com");
    assert.match(mock.mailCalls[0].body.subject, /已通过/);
    assert.match(mock.mailCalls[0].body.text, /欢迎接入/);
  } finally {
    mock.restore();
  }
});

test("admin rejection works without a mail service configured", async () => {
  const mock = mockTurso((stmt) => {
    const user = adminSession(stmt);
    if (user) return user;
    if (stmt.sql.startsWith("SELECT * FROM access_applications WHERE id=?")) {
      return [{ id: 3, name: "李四", contact: "lisi@example.com", plan: "enterprise_pro", status: "pending" }];
    }
    return [];
  });
  try {
    const response = await worker.fetch(postAs("/api/admin/applications/3", {
      status: "rejected", note: "资料不完整",
    }), { ...env(), ADMIN_EMAILS: "boss@example.com" }, {});
    const body = await response.json();
    assert.equal(body.status, "rejected");
    assert.deepEqual(body.email, { configured: false, sent: false });
    assert.equal(mock.mailCalls.length, 0);
  } finally {
    mock.restore();
  }
});

test("admin approval still succeeds when the mail service fails", async () => {
  const mock = mockTurso((stmt) => {
    const user = adminSession(stmt);
    if (user) return user;
    if (stmt.sql.startsWith("SELECT * FROM access_applications WHERE id=?")) {
      return [{ id: 4, name: "王五", contact: "wangwu@example.com", plan: "personal_free", status: "pending" }];
    }
    return [];
  }, null, null, () => ({ status: 502, body: { message: "boom" } }));
  try {
    const response = await worker.fetch(postAs("/api/admin/applications/4", {
      status: "approved",
    }), adminEnv(), {});
    assert.equal(response.status, 200);
    assert.deepEqual((await response.json()).email, { configured: true, sent: false });
  } finally {
    mock.restore();
  }
});

test("admin review validates the status and the application id", async () => {
  const mock = mockTurso((stmt) => adminSession(stmt) || []);
  try {
    const badStatus = await worker.fetch(postAs("/api/admin/applications/2", {
      status: "pending",
    }), adminEnv(), {});
    assert.equal(badStatus.status, 400);
    assert.match((await badStatus.json()).error, /approved 或 rejected/);

    const badId = await worker.fetch(postAs("/api/admin/applications/abc", {
      status: "approved",
    }), adminEnv(), {});
    assert.equal(badId.status, 400);

    const missing = await worker.fetch(postAs("/api/admin/applications/999", {
      status: "approved",
    }), adminEnv(), {});
    assert.equal(missing.status, 404);
  } finally {
    mock.restore();
  }
});

test("admin review forbids non-admin accounts", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("FROM user_sessions")) {
      return [{ id: 8, email: "someone@example.com", display_name: "Someone", created_at: "2026-01-01T00:00:00Z" }];
    }
    return [];
  });
  try {
    const response = await worker.fetch(postAs("/api/admin/applications/2", {
      status: "approved",
    }), adminEnv(), {});
    assert.equal(response.status, 403);
    assert.ok(!storedStatements(mock).some((item) => item.stmt.sql.includes("UPDATE access_applications")));
  } finally {
    mock.restore();
  }
});

// ── 套餐权益 ────────────────────────────────────────────────────────────

function planUser(stmt, plan) {
  if (stmt.sql.includes("FROM user_sessions")) {
    return [{
      id: 7, email: "octo@example.com", display_name: "Octo Cat",
      created_at: "2026-01-01T00:00:00Z", plan, account_type: plan.startsWith("enterprise") ? "enterprise" : "personal",
    }];
  }
  return null;
}

test("creating a key uses the account plan quota, qps and key limit", async () => {
  const mock = mockTurso((stmt) => {
    const user = planUser(stmt, "enterprise_pro");
    if (user) return user;
    if (stmt.sql.includes("count(*) AS total FROM user_api_keys")) return [{ total: 0 }];
    return [];
  });
  try {
    const response = await worker.fetch(postAs("/api/account/keys", { name: "prod" }), env(), {});
    assert.equal(response.status, 201);
    const insert = storedStatements(mock).find((item) => item.stmt.sql.includes("INSERT INTO user_api_keys"));
    assert.equal(insert.stmt.args[5].value, "100000");
    assert.equal(insert.stmt.args[8].value, "20");
  } finally {
    mock.restore();
  }
});

test("the key limit comes from the plan", async () => {
  const mock = mockTurso((stmt) => {
    const user = planUser(stmt, "enterprise_free");
    if (user) return user;
    if (stmt.sql.includes("count(*) AS total FROM user_api_keys")) return [{ total: 50 }];
    return [];
  });
  try {
    const response = await worker.fetch(postAs("/api/account/keys", { name: "x" }), env(), {});
    assert.equal(response.status, 400);
    assert.match((await response.json()).error, /最多可创建 50 个/);
  } finally {
    mock.restore();
  }
});

test("account returns the plan label and plan quota", async () => {
  const mock = mockTurso((stmt) => {
    const user = planUser(stmt, "enterprise_free");
    if (user) return user;
    if (stmt.sql.includes("sum(used_this_month)")) return [{ used: 5 }];
    return [];
  });
  try {
    const response = await worker.fetch(
      request("/api/account", { Cookie: SESSION_COOKIE }), env(), {});
    const body = await response.json();
    assert.equal(body.user.plan, "enterprise_free");
    assert.equal(body.user.plan_label, "企业免费版");
    assert.equal(body.user.account_type, "enterprise");
    assert.equal(body.user.max_keys, 50);
    assert.equal(body.usage.quota_monthly, 10000);
  } finally {
    mock.restore();
  }
});

test("quota checks follow the key owner's plan", async () => {
  const enterprise = mockTurso((stmt) => {
    if (stmt.sql.includes("secret_hash=?")) {
      return [keyRow({ id: "k-ent", owner_plan: "enterprise_free" })];
    }
    if (stmt.sql.includes("COALESCE(SUM(used_this_month)")) return [{ used: 5000 }];
    if (stmt.sql.startsWith("SELECT DISTINCT c.*")) return [];
    return [];
  });
  try {
    const response = await worker.fetch(
      request("/api/search?q=数学", { Authorization: "Bearer gzs_ent" }), env(), {});
    assert.equal(response.status, 200);
  } finally {
    enterprise.restore();
  }

  const personal = mockTurso((stmt) => {
    if (stmt.sql.includes("secret_hash=?")) {
      return [keyRow({ id: "k-personal", owner_plan: "personal_free" })];
    }
    if (stmt.sql.includes("COALESCE(SUM(used_this_month)")) return [{ used: 1000 }];
    return [];
  });
  try {
    const response = await worker.fetch(
      request("/api/search?q=数学", { Authorization: "Bearer gzs_personal" }), env(), {});
    assert.equal(response.status, 429);
    assert.match((await response.json()).error, /额度已用完/);
  } finally {
    personal.restore();
  }
});

test("approving an application writes the plan back to the account and keys", async () => {
  const mock = mockTurso((stmt) => {
    const admin = adminSession(stmt);
    if (admin) return admin;
    if (stmt.sql.startsWith("SELECT * FROM access_applications WHERE id=?")) {
      return [{
        id: 5, name: "企业客户", contact: "boss@example.com", plan: "enterprise_free",
        status: "pending", user_id: null,
      }];
    }
    if (stmt.sql.startsWith("SELECT id FROM users WHERE lower(email)")) return [{ id: 7 }];
    return [];
  }, null, null, () => ({ status: 200 }));
  try {
    const response = await worker.fetch(postAs("/api/admin/applications/5", {
      status: "approved", plan: "enterprise_pro",
    }), adminEnv(), {});
    assert.equal(response.status, 200);
    const body = await response.json();
    assert.deepEqual(body.account, {
      user_id: 7, plan: "enterprise_pro", plan_label: "企业专业版",
      account_type: "enterprise", quota_monthly: 100000, qps: 20,
    });

    const statements = storedStatements(mock).map((item) => item.stmt);
    const userUpdate = statements.find((item) => item.sql.includes("UPDATE users SET account_type=?"));
    assert.deepEqual(userUpdate.args.map((arg) => arg.value), ["enterprise", "enterprise_pro", "7"]);
    const keyUpdate = statements.find((item) => item.sql.includes("SET quota_monthly=?,qps=?"));
    assert.deepEqual(keyUpdate.args.map((arg) => arg.value), ["100000", "20", "7"]);
    const link = statements.find((item) => item.sql.includes("UPDATE access_applications SET user_id=?"));
    assert.deepEqual(link.args.map((arg) => arg.value), ["7", "5"]);
  } finally {
    mock.restore();
  }
});

test("a login applies an approved application that was submitted before registering", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("SELECT id FROM users WHERE lower(email)")) return [{ id: 7 }];
    if (stmt.sql.includes("FROM access_applications") && stmt.sql.includes("user_id IS NULL")) {
      return [{ id: 3, plan: "enterprise_free" }];
    }
    if (stmt.sql.startsWith("SELECT plan FROM users")) return [{ plan: "personal_free" }];
    return [];
  });
  try {
    const id = await findOrCreateUserByEmail(env(), "boss@example.com", "Boss");
    assert.equal(id, 7);
    const statements = storedStatements(mock).map((item) => item.stmt);
    const userUpdate = statements.find((item) => item.sql.includes("UPDATE users SET account_type=?"));
    assert.deepEqual(userUpdate.args.map((arg) => arg.value), ["enterprise", "enterprise_free", "7"]);
    const keyUpdate = statements.find((item) => item.sql.includes("SET quota_monthly=?,qps=?"));
    assert.deepEqual(keyUpdate.args.map((arg) => arg.value), ["10000", "10", "7"]);
    const link = statements.find((item) => item.sql.includes("UPDATE access_applications SET user_id=?"));
    assert.deepEqual(link.args.map((arg) => arg.value), ["7", "3"]);
  } finally {
    mock.restore();
  }
});

test("an account on a non-default plan is not overwritten during login", async () => {
  const mock = mockTurso((stmt) => {
    if (stmt.sql.includes("SELECT id FROM users WHERE lower(email)")) return [{ id: 7 }];
    if (stmt.sql.includes("FROM access_applications") && stmt.sql.includes("user_id IS NULL")) {
      return [{ id: 3, plan: "enterprise_free" }];
    }
    if (stmt.sql.startsWith("SELECT plan FROM users")) return [{ plan: "enterprise_pro" }];
    return [];
  });
  try {
    await findOrCreateUserByEmail(env(), "boss@example.com", "Boss");
    const sql = storedStatements(mock).map((item) => item.stmt.sql);
    assert.ok(!sql.some((text) => text.includes("UPDATE users SET account_type=?")));
    assert.ok(!sql.some((text) => text.includes("SET quota_monthly=?,qps=?")));
  } finally {
    mock.restore();
  }
});

test("a logged-in applicant is linked to the application", async () => {
  const mock = mockTurso((stmt) => planUser(stmt, "personal_free") || []);
  try {
    const response = await worker.fetch(postAs("/api/apply", {
      type: "personal", name: "个人开发者", contact: "dev@example.com",
      plan: "personal_free", description: "测试",
    }), env(), {});
    assert.equal(response.status, 200);
    const insert = storedStatements(mock).find((item) => item.stmt.sql.includes("INSERT INTO access_applications"));
    assert.equal(insert.stmt.args[6].value, "personal_free");
    assert.equal(insert.stmt.args[8].value, "7");
  } finally {
    mock.restore();
  }
});
