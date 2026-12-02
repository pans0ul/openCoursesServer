/** MCP 工具元数据（无副作用，账户页与 A2A 名片共用）。 */

export const MCP_PROTOCOL_VERSION = "2025-06-18";
export const SUPPORTED_PROTOCOL_VERSIONS = ["2024-11-05", "2025-03-26", "2025-06-18"];

export const MCP_TOOL_DEFINITIONS = [
  {
    name: "search_courses",
    title: "课程搜索",
    description: "按关键词搜索免费公开课，返回标题、平台、教师、学科分类和跳转链接。",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "搜索关键词，如「线性代数」" },
        category: { type: "string", description: "一级学科，如「计算机与信息」" },
        platform: { type: "string", description: "平台，如「B站公开课」" },
        limit: { type: "integer", description: "返回数量，默认 10，最大 50" },
      },
      required: ["query"],
    },
  },
  {
    name: "search_subtitles",
    title: "字幕检索",
    description: "在视频字幕中全文检索，返回命中片段、时间戳和课程跳转链接。",
    inputSchema: {
      type: "object",
      properties: {
        query: { type: "string", description: "要在字幕里检索的关键词（至少 3 个字符）" },
        limit: { type: "integer", description: "返回数量，默认 10，最大 50" },
      },
      required: ["query"],
    },
  },
  {
    name: "get_course",
    title: "课程详情",
    description: "按课程 id 获取单门课程详情，含字幕片段数量。",
    inputSchema: {
      type: "object",
      properties: { course_id: { type: "string", description: "课程 id" } },
      required: ["course_id"],
    },
  },
  {
    name: "get_taxonomy",
    title: "学科目录",
    description: "获取一级/二级学科目录，用于筛选课程分类。",
    inputSchema: { type: "object", properties: {} },
  },
  {
    name: "get_coverage",
    title: "收录覆盖",
    description: "按学科统计课程、可检索课程和带评价课程的数量。",
    inputSchema: { type: "object", properties: {} },
  },
  {
    name: "list_platforms",
    title: "来源平台",
    description: "列出收录的来源平台及各自的课程、字幕统计。",
    inputSchema: { type: "object", properties: {} },
  },
  {
    name: "recommend_courses",
    title: "课程推荐",
    description: "按学习目标推荐课程，自动匹配学科分类并返回推荐理由字段。",
    inputSchema: {
      type: "object",
      properties: {
        goal: { type: "string", description: "学习目标，如「零基础学机器学习」" },
        limit: { type: "integer", description: "返回数量，默认 5，最大 20" },
      },
      required: ["goal"],
    },
  },
  {
    name: "ask_course_agent",
    title: "课程问答",
    description: "就公开课相关的问题咨询 AI 课程助手，回答结合站内课程检索结果。",
    inputSchema: {
      type: "object",
      properties: { message: { type: "string", description: "关于公开课的问题" } },
      required: ["message"],
    },
  },
];

export const MCP_TOOL_NAMES = new Set(MCP_TOOL_DEFINITIONS.map((tool) => tool.name));

/** 账户页只需要的字段。 */
export function toolSummaries() {
  return MCP_TOOL_DEFINITIONS.map((tool) => ({
    name: tool.name,
    description: tool.description,
  }));
}

/** 过滤掉已下线的工具名。 */
export function parseCapabilities(raw) {
  if (!raw) return [];
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return [];
  }
  if (!Array.isArray(parsed)) return [];
  return parsed.filter((name) => typeof name === "string" && MCP_TOOL_NAMES.has(name));
}
