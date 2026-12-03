/** Agent 问答：Turso 检索课程/字幕 + OpenRouter 生成回答（边缘版）。 */

import { AGENT_TERMS } from "./agent-terms.js";
import { AVAILABLE_COURSE, ftsQuery, json, timestamp, videoUrl } from "./shared.js";
import { turso } from "./turso.js";

const MAX_HISTORY = 8;
const MAX_HISTORY_CHARS = 1200;
const MAX_CONVERSATION_ID = 14000;
const AGENT_RATE_LIMIT = 20;
const AGENT_RATE_WINDOW = 3600_000;

const COURSE_COLUMNS = [
  "c.title", "c.teacher", "c.institution", "c.category", "c.subcategory", "c.tags", "c.summary",
];
const STOPWORDS = new Set(AGENT_TERMS.queryStopwords);
const SPLIT_RE = /[\s,，。；;：:!！?？、/\\|()（）\[\]【】《》<>"'“”‘’…·]+/;

const agentBuckets = new Map();

/**
 * 组装检索上下文并调用模型；REST /api/agent、MCP ask_course_agent、A2A 共用。
 */
async function generateReply(env, message, courses, subtitles, history = []) {
  const contextLines = [];
  for (const course of courses.slice(0, 3)) {
    contextLines.push(`课程：${course.title}（${course.platform}）`);
  }
  if (!courses.length) contextLines.push("（站内暂未检索到相关课程，不要编造课程名）");
  for (const subtitle of subtitles.slice(0, 3)) {
    contextLines.push(`字幕[${subtitle.time}]：${subtitle.text} — ${subtitle.course_title}`);
  }
  const userContent = contextLines.length
    ? `用户问题：${message}\n\n相关课程检索结果：\n${contextLines.join("\n")}`
    : message;

  const messages = [
    { role: "system", content: AGENT_TERMS.systemPrompt },
    ...history,
    { role: "user", content: userContent },
  ];

  let provider = "openrouter";
  let reply;
  if (!env.OPENROUTER_API_KEY) {
    provider = null;
    reply = "未配置 LLM API Key，请在 Worker 里设置 OPENROUTER_API_KEY。";
  } else {
    try {
      reply = await openRouterReply(env, messages);
    } catch (error) {
      console.error("agent llm failed", error?.stack || error);
      reply = friendlyLlmError(error);
    }
  }
  if (!reply.trim()) reply = "抱歉，我这次没有生成回答，请换个问法再试一次。";
  return { provider, reply };
}

/** 无历史的一问一答，返回原始行供调用方裁剪字段。 */
export async function answerCourseQuestion(env, message) {
  if (!isCourseRelated(message)) {
    return {
      reply: AGENT_TERMS.courseOnlyReply,
      provider: "restricted",
      courses: [],
      subtitles: [],
    };
  }
  const [courses, subtitles] = await Promise.all([
    searchAgentCoursesWithFallback(env, message, 5),
    searchAgentSubtitles(env, message, 5).catch(() => []),
  ]);
  const { provider, reply } = await generateReply(env, message, courses, subtitles);
  return { reply, provider, courses, subtitles };
}

export async function handleAgent(request, env) {
  const limited = rateLimited(request.headers.get("CF-Connecting-IP") || "");
  if (limited) return json({ error: "提问太频繁，请稍后再试" }, 429);

  let data;
  try {
    data = await request.json();
  } catch {
    return json({ error: "invalid JSON" }, 400);
  }
  const message = (data?.message || "").trim();
  if (!message) return json({ error: "message 不能为空" }, 400);
  if (message.length > 1000) return json({ error: "问题太长了，请控制在 1000 字以内" }, 400);

  const history = decodeHistory(data?.conversation_id);
  const conversationId = () => encodeHistory(history);

  if (!isCourseRelated(message)) {
    return json({
      reply: AGENT_TERMS.courseOnlyReply,
      provider: "restricted",
      conversation_id: conversationId(),
      courses: [],
      subtitles: [],
    });
  }

  const [courses, subtitles] = await Promise.all([
    searchAgentCoursesWithFallback(env, message, 5),
    searchAgentSubtitles(env, message, 5).catch(() => []),
  ]);

  const { provider, reply } = await generateReply(env, message, courses, subtitles, history);

  const terms = subjectTerms(message);
  const keywords = (terms.length ? terms : agentQueryTerms(message)).slice(0, 3);
  return json({
    reply,
    provider,
    conversation_id: encodeHistory([
      ...history,
      { role: "user", content: message },
      { role: "assistant", content: reply },
    ]),
    keywords,
    courses: courses.slice(0, 3).map((course) => ({
      title: course.title,
      platform: course.platform,
      url: course.url,
      cover_url: course.cover_url || "",
    })),
    subtitles: subtitles.slice(0, 3).map((subtitle) => ({
      time: subtitle.time,
      text: subtitle.text,
      course_title: subtitle.course_title,
      course_url: subtitle.course_url,
      video_url: subtitle.video_url || subtitle.course_url,
      page_index: subtitle.page_index ?? null,
      part_title: subtitle.part_title || "",
      platform: subtitle.platform,
      transcript_type: subtitle.transcript_type || "",
    })),
  });
}

// ── 话题判定与检索词（与 scripts/server.py 保持一致） ──────────────────────

function isOffTopicRequest(text) {
  if (AGENT_TERMS.offTopicRequestPatterns.some((pattern) => text.includes(pattern))) return true;
  return AGENT_TERMS.codeWords.some((word) => text.includes(word))
    && AGENT_TERMS.writeRequestPatterns.some((pattern) => text.includes(pattern));
}

export function isCourseRelated(message) {
  const text = (message || "").trim().toLowerCase();
  if (!text) return false;
  if (isOffTopicRequest(text)) return false;
  if (AGENT_TERMS.courseTopicHints.some((hint) => text.includes(hint))) return true;
  return !AGENT_TERMS.offTopicHints.some((hint) => text.includes(hint));
}

export function subjectTerms(message) {
  const text = (message || "").toLowerCase();
  const terms = new Set();
  for (const name of AGENT_TERMS.subjects) {
    if (name && text.includes(name)) terms.add(name);
  }
  for (const alias of AGENT_TERMS.subjectAliases) {
    if (text.includes(alias)) terms.add(alias);
  }
  return [...terms].sort((a, b) => b.length - a.length).slice(0, 3);
}

/** 学科词表未覆盖的领域（如「国学」）用 2 字片段兜底检索。 */
export function bigramTerms(message, limit = 8) {
  const text = (message || "").trim();
  if (!text) return [];
  const terms = [];
  const seen = new Set();
  for (const chunk of text.split(SPLIT_RE)) {
    if (!chunk.trim()) continue;
    const han = chunk.replace(/[^\u4e00-\u9fffA-Za-z0-9]/g, "");
    if (!han) continue;
    // 跨停用词边界的片段（如「学入」「门课」）会误伤「伦理学入门」，先打掩码
    const blocked = new Array(han.length).fill(false);
    for (const word of STOPWORDS) {
      if (!word) continue;
      let start = han.indexOf(word);
      while (start >= 0) {
        for (let i = start; i < start + word.length; i += 1) blocked[i] = true;
        start = han.indexOf(word, start + 1);
      }
    }
    for (let start = 0; start < han.length - 1; start += 1) {
      if (blocked[start] || blocked[start + 1]) continue;
      const term = han.slice(start, start + 2);
      const key = term.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      terms.push(term);
      if (terms.length >= limit) return terms;
    }
  }
  return terms;
}

export function agentQueryTerms(message) {
  const text = (message || "").trim();
  if (!text) return [];
  const terms = [];
  const seen = new Set();
  const add = (term) => {
    const value = (term || "").trim();
    if (value.length < 2 || value.length > 40) return;
    const key = value.toLowerCase();
    if (STOPWORDS.has(key) || seen.has(key)) return;
    seen.add(key);
    terms.push(value);
  };

  for (const term of subjectTerms(text)) add(term);
  for (const term of text.match(/[A-Za-z][A-Za-z0-9+#._-]*/g) || []) add(term);
  for (const chunk of text.split(SPLIT_RE)) {
    if (!chunk.trim() || !/[\u4e00-\u9fff]/.test(chunk)) continue;
    const han = chunk.replace(/[^\u4e00-\u9fffA-Za-z0-9]/g, "");
    for (const size of [4, 3]) {
      for (let start = 0; start <= Math.max(0, han.length - size); start += 1) {
        add(han.slice(start, start + size));
        if (terms.length >= 12) break;
      }
      if (terms.length >= 12) break;
    }
    if (terms.length >= 12) break;
  }
  return terms;
}

function courseScore(course, terms) {
  const title = (course.title || "").toLowerCase();
  const tags = (course.tags || "").toLowerCase();
  const subcategory = (course.subcategory || "").toLowerCase();
  const category = (course.category || "").toLowerCase();
  const people = `${course.teacher || ""} ${course.institution || ""}`.toLowerCase();
  const summary = (course.summary || "").toLowerCase();
  let score = 0;
  for (const raw of terms) {
    const term = (raw || "").toLowerCase();
    if (!term) continue;
    if (title.includes(term)) score += 20;
    else if (tags.includes(term)) score += 12;
    else if (subcategory.includes(term)) score += 10;
    else if (category.includes(term)) score += 8;
    else if (people.includes(term)) score += 5;
    else if (summary.includes(term)) score += 2;
  }
  return score;
}

async function searchAgentCoursesWithFallback(env, message, limit) {
  const courses = await searchAgentCourses(env, message, subjectTerms(message), limit)
    .catch(() => []);
  if (courses.length) return courses;
  const bigrams = bigramTerms(message);
  if (!bigrams.length) return [];
  return searchAgentCourses(env, message, bigrams, limit).catch(() => []);
}

async function searchAgentCourses(env, message, terms, limit) {
  const queries = [message, ...terms].filter(Boolean);
  if (!queries.length) return [];
  const parts = [];
  const args = [];
  for (const query of queries) {
    for (const column of COURSE_COLUMNS) {
      parts.push(`${column} LIKE ?`);
      args.push(`%${query}%`);
    }
  }
  const [rows] = await turso(env, [{
    sql: `SELECT DISTINCT c.* FROM courses c
          WHERE c.access_type='free' AND ${AVAILABLE_COURSE}
            AND (${parts.join(" OR ")})
          ORDER BY c.updated_at DESC, c.title LIMIT 100`,
    args,
  }]);
  const scored = rows.map((course) => ({ course, score: courseScore(course, [message, ...terms]) }));
  scored.sort((a, b) => b.score - a.score);
  return scored.slice(0, limit).map((item) => item.course);
}

async function searchAgentSubtitles(env, message, limit) {
  for (const term of agentQueryTerms(message).slice(0, 4)) {
    if (term.length < 3) continue;
    const [rows] = await turso(env, [{
      sql: `SELECT c.title AS course_title, c.platform, c.url AS course_url,
                   c.cover_url, f.video_id, f.text, f.start_ms, f.end_ms,
                   s.transcript_type, s.transcript_model,
                   v.page_index, v.part_title
            FROM subtitle_search f
            JOIN subtitles s ON s.course_id=f.course_id AND s.video_id=f.video_id
              AND s.start_ms=f.start_ms AND s.end_ms=f.end_ms AND s.text=f.text
            JOIN courses c ON c.id=f.course_id
            LEFT JOIN course_videos v ON v.course_id=f.course_id AND v.video_id=f.video_id
            WHERE c.access_type='free' AND ${AVAILABLE_COURSE}
              AND (v.available IS NULL OR v.available=1)
              AND subtitle_search MATCH ?
            ORDER BY c.title LIMIT ?`,
      args: [ftsQuery(term), limit],
    }]);
    if (rows.length) {
      return rows.map((row) => ({
        ...row,
        time: timestamp(row.start_ms),
        video_url: videoUrl(row.course_url, row.platform, row.page_index),
      }));
    }
  }
  return [];
}

// ── OpenRouter ────────────────────────────────────────────────────────────

async function openRouterReply(env, messages) {
  const fallbacks = (env.OPENROUTER_FALLBACK_MODELS || "")
    .split(",").map((name) => name.trim()).filter(Boolean);
  const models = [env.OPENROUTER_MODEL || "baidu/ernie-5.5-flash-preview:free", ...fallbacks];
  let lastError;
  for (let index = 0; index < models.length; index += 1) {
    try {
      return await callOpenRouter(env, models[index], messages, index === 0);
    } catch (error) {
      lastError = error;
    }
  }
  throw lastError;
}

async function callOpenRouter(env, model, messages, enforceProvider) {
  const payload = { model, messages, max_tokens: 1024 };
  const providers = (env.OPENROUTER_PROVIDER || "")
    .split(",").map((name) => name.trim()).filter(Boolean);
  if (providers.length && enforceProvider) {
    payload.provider = { only: providers, allow_fallbacks: false };
  }
  if (env.OPENROUTER_REASONING === "1" || env.OPENROUTER_REASONING === "true") {
    payload.reasoning = { enabled: true };
  }
  const base = (env.OPENROUTER_BASE_URL || "https://openrouter.ai/api/v1").replace(/\/+$/, "");
  const response = await fetch(`${base}/chat/completions`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${env.OPENROUTER_API_KEY}`,
      "X-Title": "GuozhenServer",
    },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(60_000),
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`HTTP ${response.status}: ${detail.slice(0, 200)}`);
  }
  const data = await response.json();
  return data?.choices?.[0]?.message?.content || "";
}

function friendlyLlmError(error) {
  const detail = String(error?.message || error);
  if (detail.includes("timed out") || detail.includes("timeout") || detail.includes("aborted")) {
    return "课程助手暂时无法连接模型服务，请稍后再试。";
  }
  if (detail.startsWith("HTTP 429")) return "课程助手当前请求较多（模型限流），请稍后再试。";
  if (detail.startsWith("HTTP 5")) return "课程助手暂时不可用（模型服务异常），请稍后再试。";
  return `LLM 调用失败（openrouter）：${detail}`;
}

// ── 会话上下文（无状态，编码在 conversation_id 里） ──────────────────────

function encodeHistory(history) {
  const messages = history
    .filter((item) => item && (item.role === "user" || item.role === "assistant"))
    .slice(-MAX_HISTORY)
    .map((item) => ({ role: item.role, content: String(item.content || "").slice(0, MAX_HISTORY_CHARS) }));
  let encoded = `v1.${base64url(JSON.stringify(messages))}`;
  while (encoded.length > MAX_CONVERSATION_ID && messages.length > 2) {
    messages.splice(0, 2);
    encoded = `v1.${base64url(JSON.stringify(messages))}`;
  }
  return encoded;
}

function decodeHistory(conversationId) {
  if (typeof conversationId !== "string" || !conversationId.startsWith("v1.")) return [];
  if (conversationId.length > MAX_CONVERSATION_ID) return [];
  try {
    const parsed = JSON.parse(base64urlDecode(conversationId.slice(3)));
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((item) => item && (item.role === "user" || item.role === "assistant"))
      .slice(-MAX_HISTORY)
      .map((item) => ({ role: item.role, content: String(item.content || "").slice(0, MAX_HISTORY_CHARS) }));
  } catch {
    return [];
  }
}

function base64url(text) {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function base64urlDecode(text) {
  const padded = text.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(text.length / 4) * 4, "=");
  const binary = atob(padded);
  const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
  return new TextDecoder().decode(bytes);
}

// ── 限流（单实例内存，近似值） ────────────────────────────────────────────

function rateLimited(ip) {
  if (!ip) return false;
  const now = Date.now();
  if (agentBuckets.size > 5000) {
    for (const [key, bucket] of agentBuckets) {
      if (now - bucket.start >= AGENT_RATE_WINDOW) agentBuckets.delete(key);
    }
  }
  const bucket = agentBuckets.get(ip);
  if (!bucket || now - bucket.start >= AGENT_RATE_WINDOW) {
    agentBuckets.set(ip, { start: now, count: 1 });
    return false;
  }
  bucket.count += 1;
  return bucket.count > AGENT_RATE_LIMIT;
}
