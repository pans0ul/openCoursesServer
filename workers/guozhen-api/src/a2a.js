/**
 * A2A（Agent-to-Agent）边缘实现。
 *
 * GET  /.well-known/agent.json · /.well-known/agent-card.json   公共 Agent 名片
 * POST /a2a                         JSON-RPC message/send（需要 x-api-key）
 * POST /a2a/tasks/send              旧版 Task 端点（需要 x-api-key）
 */

import { answerCourseQuestion } from "./agent.js";
import { accountUsed, chargeUsage, qpsAllow, quotaExhausted, resolveApiKey } from "./keys.js";
import { MCP_TOOL_DEFINITIONS } from "./mcp-tools.js";
import { json } from "./shared.js";
import { SERVER_VERSION } from "./version.js";

export function agentCard(request) {
  const origin = new URL(request.url).origin;
  return {
    name: "果真Server Agent",
    description: "公开课索引 Agent，可搜索课程、检索字幕时间戳、推荐课程并回答课程问题",
    url: `${origin}/a2a`,
    version: SERVER_VERSION,
    capabilities: { streaming: false, pushNotifications: false },
    skills: MCP_TOOL_DEFINITIONS.map((tool) => ({
      id: tool.name,
      name: tool.title,
      description: tool.description,
      tags: ["courses", "education", "open-course"],
      inputModes: ["text"],
      outputModes: ["text", "data"],
    })),
  };
}

/** 处理 A2A Task 请求，返回 Task 响应。 */
export async function handleA2ATask(taskData, env) {
  const taskId = taskData?.id || "";
  const sessionId = taskData?.sessionId || "";
  const message = taskData?.message || {};
  const parts = Array.isArray(message.parts) ? message.parts : [];
  const text = parts
    .filter((part) => part && part.type === "text")
    .map((part) => part.text || "")
    .join(" ")
    .trim();

  if (!text) {
    return {
      id: taskId,
      sessionId,
      status: { state: "failed" },
      error: { code: -32600, message: "empty message" },
    };
  }

  const answer = await answerCourseQuestion(env, text);
  const artifacts = [{ parts: [{ type: "text", text: answer.reply }] }];
  if (answer.courses.length) {
    artifacts.push({
      parts: [{
        type: "data",
        data: {
          courses: answer.courses.map((course) => ({
            title: course.title,
            platform: course.platform,
            url: course.url,
            cover_url: course.cover_url || "",
          })),
          subtitles: answer.subtitles.map((row) => ({
            time: row.time,
            text: row.text,
            course_title: row.course_title,
            course_url: row.course_url,
            video_url: row.video_url || row.course_url,
            page_index: row.page_index ?? null,
            part_title: row.part_title || "",
          })),
        },
      }],
    });
  }

  return {
    id: taskId,
    sessionId,
    status: { state: "completed" },
    artifacts,
  };
}

async function authorize(request, env, route) {
  const rawKey = (request.headers.get("x-api-key") || "").trim();
  if (!rawKey) {
    return { error: json({ error: "unauthorized", message: "缺少 x-api-key" }, 401) };
  }
  const key = await resolveApiKey(env, rawKey);
  if (!key) {
    return { error: json({ error: "unauthorized", message: "x-api-key 无效或已撤销" }, 401) };
  }
  if (!qpsAllow(key.id, "a2a", key.qps)) {
    return { error: json({ error: "请求过于频繁（超出 QPS 限制）" }, 429) };
  }
  if (quotaExhausted(await accountUsed(env, key.user_id), key.owner_plan)) {
    return { error: json({ error: "本月额度已用完" }, 429) };
  }
  await chargeUsage(env, key, "api", route);
  return { key };
}

/** 官方 SDK 使用的 JSON-RPC 端点：POST /a2a。 */
export async function handleA2ARpc(request, env) {
  const auth = await authorize(request, env, "/a2a");
  if (auth.error) return auth.error;

  let data;
  try {
    data = await request.json();
  } catch {
    return json({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "parse error" } }, 400);
  }

  const requestId = data?.id ?? null;
  const method = data?.method || "";
  if (method !== "message/send") {
    return json({
      jsonrpc: "2.0", id: requestId,
      error: { code: -32601, message: `method not found: ${method}` },
    }, 404);
  }

  const message = data?.params?.message || {};
  const parts = Array.isArray(message.parts) ? message.parts : [];
  const text = parts
    .map((part) => (part && typeof part.text === "string" ? part.text : ""))
    .join(" ")
    .trim();
  if (!text) {
    return json({
      jsonrpc: "2.0", id: requestId,
      error: { code: -32602, message: "message.parts 里没有文本" },
    }, 400);
  }

  const task = await handleA2ATask({
    id: message.messageId || randomHex(8),
    sessionId: message.contextId || "",
    message: { parts: [{ type: "text", text }] },
  }, env);

  const textParts = [];
  const dataParts = [];
  for (const artifact of task.artifacts || []) {
    for (const part of artifact.parts || []) {
      if (part.type === "text") textParts.push({ kind: "text", text: part.text || "" });
      if (part.type === "data") dataParts.push({ kind: "data", data: part.data || {} });
    }
  }

  return json({
    jsonrpc: "2.0",
    id: requestId,
    result: {
      kind: "task",
      id: task.id,
      contextId: task.sessionId || "",
      status: { state: task.status.state },
      artifacts: [{ artifactId: "answer", parts: [...textParts, ...dataParts] }],
    },
  });
}

/** 旧版端点：POST /a2a/tasks/send。 */
export async function handleA2ATasksSend(request, env) {
  const auth = await authorize(request, env, "/a2a/tasks/send");
  if (auth.error) return auth.error;

  let data;
  try {
    data = await request.json();
  } catch {
    return json({ error: "invalid JSON" }, 400);
  }
  if (!data || typeof data !== "object") {
    return json({ error: "JSON body must be an object" }, 400);
  }
  return json(await handleA2ATask(data, env));
}

function randomHex(bytes) {
  const buffer = new Uint8Array(bytes);
  crypto.getRandomValues(buffer);
  return [...buffer].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}
