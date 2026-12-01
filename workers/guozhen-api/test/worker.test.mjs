import assert from "node:assert/strict";
import test from "node:test";

import worker from "../src/index.js";

/** 拦截 Worker 对 Turso 的 fetch，并按语句返回预置结果。 */
function mockTurso(handler) {
  const original = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, init) => {
    const body = JSON.parse(init.body);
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
