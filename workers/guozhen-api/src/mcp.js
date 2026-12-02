/**
 * MCP Streamable HTTP（JSON-RPC 2.0）边缘实现。
 *
 * POST /ai-mcp/streamable/mcp
 *   - 鉴权：x-api-key: gzs_...
 *   - 无状态：不签发 Mcp-Session-Id，每个请求独立校验 Key 与能力
 *   - 计费：initialize/tools/list 记 mcp_protocol；tools/call 扣额度并记 mcp
 */

import { answerCourseQuestion } from "./agent.js";
import {
  ToolError, boundedLimit, courseBrief, coverageRows, getCourse, platformRows,
  recommendCourses, searchCourses, searchSubtitles, taxonomy,
} from "./catalog.js";
import {
  accountUsed, chargeUsage, qpsAllow, quotaExhausted, recordUsage, resolveApiKey,
} from "./keys.js";
import {
  MCP_PROTOCOL_VERSION, MCP_TOOL_DEFINITIONS, SUPPORTED_PROTOCOL_VERSIONS,
  parseCapabilities,
} from "./mcp-tools.js";
import { corsHeaders, json } from "./shared.js";

const TOOL_BY_NAME = new Map(MCP_TOOL_DEFINITIONS.map((tool) => [tool.name, tool]));

const INSTRUCTIONS = "检索公开课与视频字幕。每次工具调用计 1 次用量。";

const HANDLERS = {
  async search_courses(env, args) {
    const query = String(args.query || "").trim();
    if (!query) throw new ToolError("query 不能为空");
    const rows = await searchCourses(env, {
      query,
      category: args.category || "",
      platform: args.platform || "",
      limit: boundedLimit(args.limit, 10, 50),
    });
    return { query, count: rows.length, courses: rows.map(courseBrief) };
  },

  async search_subtitles(env, args) {
    const query = String(args.query || "").trim();
    if (!query) throw new ToolError("query 不能为空");
    const rows = await searchSubtitles(env, {
      query,
      limit: boundedLimit(args.limit, 10, 50),
    });
    return {
      query,
      count: rows.length,
      segments: rows.map((row) => ({
        time: row.time,
        text: row.text,
        course_title: row.course_title,
        platform: row.platform,
        course_url: row.course_url,
        video_url: row.video_url,
        page_index: row.page_index ?? null,
        part_title: row.part_title || "",
        transcript_type: row.transcript_type || "platform",
      })),
    };
  },

  get_course(env, args) {
    return getCourse(env, args.course_id);
  },

  async get_taxonomy() {
    return { taxonomy: taxonomy() };
  },

  async get_coverage(env) {
    const rows = await coverageRows(env);
    return { subjects: rows.length, coverage: rows };
  },

  async list_platforms(env) {
    return { platforms: await platformRows(env) };
  },

  recommend_courses(env, args) {
    return recommendCourses(env, {
      goal: String(args.goal || args.query || "").trim(),
      limit: args.limit,
    });
  },

  async ask_course_agent(env, args) {
    const message = String(args.message || "").trim();
    if (!message) throw new ToolError("message 不能为空");
    const answer = await answerCourseQuestion(env, message);
    return {
      reply: answer.reply,
      provider: answer.provider,
      courses: answer.courses.slice(0, 3).map(courseBrief),
      subtitles: answer.subtitles.slice(0, 3).map((row) => ({
        time: row.time,
        text: row.text,
        course_title: row.course_title,
        course_url: row.course_url,
      })),
    };
  },
};

function rpcResult(id, result) {
  return json({ jsonrpc: "2.0", id: id ?? null, result });
}

function rpcError(id, code, message, status = 200) {
  return json({ jsonrpc: "2.0", id: id ?? null, error: { code, message } }, status);
}

function emptyResponse(status = 202) {
  return new Response(null, {
    status,
    headers: {
      "Cache-Control": "no-store",
      ...corsHeaders(),
      "Access-Control-Expose-Headers": "Mcp-Session-Id",
    },
  });
}

function pickProtocolVersion(requested) {
  return SUPPORTED_PROTOCOL_VERSIONS.includes(requested) ? requested : MCP_PROTOCOL_VERSION;
}

export async function handleMcp(request, env) {
  let payload;
  try {
    payload = await request.json();
  } catch {
    return rpcError(null, -32700, "parse error", 400);
  }

  if (Array.isArray(payload)) {
    const responses = [];
    for (const message of payload) {
      const response = await processMessage(request, env, message);
      if (response && response.status !== 202) responses.push(await response.json());
    }
    return responses.length ? json(responses) : emptyResponse();
  }
  return processMessage(request, env, payload);
}

async function processMessage(request, env, payload) {
  if (!payload || typeof payload !== "object" || typeof payload.method !== "string") {
    return rpcError(payload?.id ?? null, -32600, "invalid request", 400);
  }

  const id = payload.id;
  const method = payload.method;
  const params = payload.params && typeof payload.params === "object" ? payload.params : {};
  const rawKey = (request.headers.get("x-api-key") || "").trim();
  if (!rawKey) return rpcError(id, -32001, "unauthorized", 401);

  const key = await resolveApiKey(env, rawKey);
  if (!key) return rpcError(id, -32001, "unauthorized", 401);

  if (method === "initialize") {
    await recordUsage(env, key, "mcp_protocol", "initialize");
    return rpcResult(id, {
      protocolVersion: pickProtocolVersion(params.protocolVersion),
      capabilities: { tools: { listChanged: false } },
      serverInfo: { name: "guozhen-mcp", title: "果真Server 公开课 MCP", version: "1.0.0" },
      instructions: INSTRUCTIONS,
    });
  }

  if (method === "notifications/initialized" || method === "notifications/cancelled") {
    await recordUsage(env, key, "mcp_protocol", method);
    return emptyResponse();
  }

  if (method === "ping") return rpcResult(id, {});

  const enabled = parseCapabilities(key.mcp_capabilities);

  if (method === "tools/list") {
    await recordUsage(env, key, "mcp_protocol", "tools/list");
    const tools = MCP_TOOL_DEFINITIONS
      .filter((tool) => enabled.includes(tool.name))
      .map((tool) => ({
        name: tool.name,
        title: tool.title,
        description: tool.description,
        inputSchema: tool.inputSchema,
      }));
    return rpcResult(id, { tools });
  }

  if (method === "tools/call") {
    const name = String(params.name || "");
    const args = params.arguments && typeof params.arguments === "object" ? params.arguments : {};
    const tool = TOOL_BY_NAME.get(name);
    if (!tool) return rpcError(id, -32602, `unknown tool: ${name}`, 400);
    if (!enabled.length) {
      return rpcError(id, -32003, "forbidden: no MCP capability enabled for this key", 403);
    }
    if (!enabled.includes(name)) {
      return rpcError(id, -32003, `forbidden: ${name} not enabled`, 403);
    }
    if (!qpsAllow(key.id, `mcp:${name}`, key.qps)) {
      return rpcError(id, -32004, "rate limited (QPS)", 429);
    }
    if (quotaExhausted(await accountUsed(env, key.user_id), key.owner_plan)) {
      return rpcError(id, -32004, "monthly quota exhausted", 429);
    }

    await chargeUsage(env, key, "mcp", name);
    try {
      const data = await HANDLERS[name](env, args);
      return rpcResult(id, {
        content: [{ type: "text", text: JSON.stringify(data) }],
        structuredContent: data,
        isError: false,
      });
    } catch (error) {
      if (error instanceof ToolError) {
        return rpcResult(id, {
          content: [{ type: "text", text: error.message }],
          isError: true,
        });
      }
      console.error(`MCP tool failed (${name})`, error?.stack || error);
      return rpcResult(id, {
        content: [{ type: "text", text: `工具执行失败：${error?.message || error}` }],
        isError: true,
      });
    }
  }

  return rpcError(id, -32601, `method not found: ${method}`, 404);
}
