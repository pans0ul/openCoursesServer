import assert from "node:assert/strict";
import test from "node:test";

import worker from "../src/index.js";

/** 拦截 Worker 对 Turso / OpenRouter 的 fetch，并按语句或提示返回预置结果。 */
function mockTurso(handler, llm = null) {
  const original = globalThis.fetch;
  const calls = [];
  const llmCalls = [];
  globalThis.fetch = async (url, init) => {
    const body = JSON.parse(init.body);
    if (String(url).includes("openrouter.ai")) {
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
  const response = await worker.fetch(request("/api/account"), env(), {});
  const body = await response.json();
  assert.equal(response.status, 404);
  assert.match(body.hint, /server\.py/);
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
