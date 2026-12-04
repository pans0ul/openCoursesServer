# API 文档

果真Server 公开课索引服务，当前有两套后端：

| 后端 | 实现 | 地址 | 说明 |
|---|---|---|---|
| 源站 | `scripts/server.py`（Python） | `http://127.0.0.1:8000` | 功能最全，包含密码登录、套餐、学科目录、覆盖统计、管理汇总 |
| 边缘 | `workers/guozhen-api/src/*.js`（Cloudflare Worker） | `https://openeduserver.kamaday.me` | 线上主入口，已迁移的子集；新增邮箱验证码、GitHub/Google OAuth |

机器可读的 OpenAPI 规范见 [`doc/openapi.yaml`](./openapi.yaml)。

---

## 1. 通用约定

### 1.1 认证方式

| 方式 | 传递位置 | 用途 |
|---|---|---|
| 会话 Cookie | `Cookie: guozhen_session=...` | 账户、Key 管理、用量、评分、管理端 |
| OAuth/邮箱会话 Cookie | HTTPS 下为 `__Host-guozhen_session` | 边缘版登录后同样使用 Cookie |
| API Key（REST） | `Authorization: Bearer gzs_...` | 调用公开搜索/Agent 接口，计费并受额度/QPS 限制 |
| API Key（协议） | `x-api-key: gzs_...` | MCP、A2A |

说明：

- 未登录且不带 Key 时，`/api/search`、`/api/search_subtitles`、`/api/agent` 仍可匿名使用，按 IP 限流。
- 同一个 API Key 同时用于 REST、MCP、A2A，MCP 能力需要在账户页单独开通。
- 完整 Key 只在创建时返回一次，格式为 `gzs_` 前缀。
- 月度额度按**账户**共享（默认 1000 次/月），QPS 按**Key**限制（默认 2）。

### 1.2 错误格式

普通 REST 接口：

```json
{ "error": "请先登录" }
```

MCP / A2A JSON-RPC：

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "error": { "code": -32001, "message": "unauthorized" }
}
```

常见 HTTP 状态码：

| 状态码 | 含义 |
|---|---|
| 200 / 201 / 202 / 204 | 成功 / 已创建 / 已接受 / 无内容 |
| 400 | 参数非法 |
| 401 | 未登录或 Key 无效 |
| 403 | 无权限（能力未开通、非管理员） |
| 404 | 资源不存在或方法未实现 |
| 405 | 方法不允许 |
| 409 | 邮箱已注册 |
| 429 | 超出 QPS、月度额度或 IP 限流 |
| 501 | 该接口尚未迁移到边缘运行时 |
| 502 / 503 | 邮件服务或索引服务不可用 |

### 1.3 跨域

所有 API 响应带：

```text
Access-Control-Allow-Origin: *
Access-Control-Allow-Methods: GET, POST, OPTIONS
Access-Control-Allow-Headers: Content-Type, Authorization, x-api-key, Mcp-Session-Id, MCP-Protocol-Version
Access-Control-Expose-Headers: Mcp-Session-Id
```

`OPTIONS` 请求返回 `204`。

---

## 2. 接口总览

### 2.1 公开数据 / 协议

| 方法 | 路径 | 鉴权 | 说明 | 源站 | 边缘 |
|---|---|---|---|---|---|
| GET | `/api/health` | 匿名 | 健康检查、索引统计 | ✅ | ✅ |
| GET | `/api/search` | 匿名 / Bearer | 课程搜索 | ✅ | ✅ |
| GET | `/api/search_subtitles` | 匿名 / Bearer | 字幕全文搜索 | ✅ | ✅ |
| POST | `/api/agent` | 匿名 / Bearer | 课程问答 Agent | ✅ | ✅ |
| GET | `/api/taxonomy` | 匿名 | 学科目录 | ✅ | ❌ |
| GET | `/api/coverage` | 匿名 | 学科覆盖统计 | ✅ | ❌ |
| GET | `/api/plans` | 匿名 | 接入套餐列表 | ✅ | ❌ |

### 2.2 认证

| 方法 | 路径 | 鉴权 | 说明 | 源站 | 边缘 |
|---|---|---|---|---|---|
| POST | `/api/auth/register` | 匿名 | 邮箱密码注册 | ✅ | ❌ |
| POST | `/api/auth/login` | 匿名 | 邮箱密码登录 | ✅ | ❌ |
| POST | `/api/auth/logout` | Cookie | 退出登录 | ✅ | ✅ |
| GET | `/api/auth/providers` | 匿名 | 可用的登录方式 | ❌ | ✅ |
| POST | `/api/auth/email/start` | 匿名 | 发送邮箱验证码 | ❌ | ✅ |
| POST | `/api/auth/email/verify` | 匿名 | 验证码登录/注册 | ❌ | ✅ |
| GET | `/api/auth/{provider}/start` | 匿名 | OAuth 跳转（github/google） | ❌ | ✅ |
| GET | `/api/auth/{provider}/callback` | 匿名 | OAuth 回调 | ❌ | ✅ |

### 2.3 账户 / API Key

| 方法 | 路径 | 鉴权 | 说明 | 源站 | 边缘 |
|---|---|---|---|---|---|
| GET | `/api/account` | Cookie | 账户信息、Key、用量、MCP 配置 | ✅ | ✅ |
| POST | `/api/account/keys` | Cookie | 创建 API Key | ✅ | ✅ |
| POST | `/api/account/keys/{keyId}/revoke` | Cookie | 撤销 Key | ✅ | ✅ |
| POST | `/api/account/keys/{keyId}/mcp` | Cookie | 设置 Key 的 MCP 能力 | ✅ | ✅ |
| GET | `/api/account/usage` | Cookie | 用量统计 | ✅ | ✅ |

### 2.4 管理端

| 方法 | 路径 | 鉴权 | 说明 | 源站 | 边缘 |
|---|---|---|---|---|---|
| GET | `/api/admin/applications` | 管理员 Cookie | 申请列表与状态计数 | ✅ | ✅ |
| POST | `/api/admin/applications/{id}` | 管理员 Cookie | 通过 / 驳回申请 | ✅ | ✅ |
| GET | `/api/admin/summary` | 管理员 Cookie | 站点汇总统计 | ✅ | ❌ |

### 2.5 业务

| 方法 | 路径 | 鉴权 | 说明 | 源站 | 边缘 |
|---|---|---|---|---|---|
| POST | `/api/apply` | 匿名（IP 限流） | 提交接入申请 | ✅ | ✅ |
| POST | `/api/courses/{courseId}/rating` | Cookie | 课程评分（1-5 星） | ✅ | ✅ |

### 2.6 协议端点

| 方法 | 路径 | 鉴权 | 说明 | 源站 | 边缘 |
|---|---|---|---|---|---|
| POST | `/ai-mcp/streamable/mcp` | `x-api-key` | MCP Streamable HTTP | ✅ | ✅ |
| DELETE | `/ai-mcp/streamable/mcp` | `x-api-key` | 终止 MCP 会话 | ✅ | ✅ |
| GET | `/.well-known/agent.json` | 匿名 | A2A Agent Card | ✅ | ✅ |
| GET | `/.well-known/agent-card.json` | 匿名 | Agent Card 别名 | ✅ | ✅ |
| POST | `/a2a` | `x-api-key` | A2A JSON-RPC（`message/send`） | ✅ | ✅ |
| POST | `/a2a/tasks/send` | `x-api-key` | A2A 旧版 REST 入口 | ✅ | ✅ |

---

## 3. 公开接口

### 3.1 `GET /api/health`

返回版本、索引数量、来源、LLM 与协议地址。

> 版本字段随部署变化：边缘 Worker 为 `1.14.0`，源站为 `1.7.0`。

**响应示例**

```json
{
  "ok": true,
  "project": "GuozhenServer",
  "version": "1.14.0",
  "started_at": "2026-12-03T02:00:00+00:00",
  "account_quota_monthly": 1000,
  "courses": 217,
  "subtitle_segments": 1627148,
  "sources": [{ "id": "bilibili", "label": "B站公开课", "status": "live" }],
  "llm_provider": "openrouter",
  "email_configured": true,
  "mcp_endpoint": "/ai-mcp/streamable/mcp",
  "a2a_endpoint": "/.well-known/agent.json"
}
```

### 3.2 `GET /api/search`

| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| `q` | query | string | 否 | 关键词，匹配标题、教师、机构、分类、标签、简介、字幕 |
| `category` | query | string | 否 | 一级学科，`全部` 表示不过滤 |
| `platform` | query | string | 否 | 平台，如 `B站公开课` |
| `limit` | query | integer | 否 | 默认 200，范围 1-500 |

**响应示例**

```json
{
  "results": [
    {
      "id": "course-1",
      "title": "MIT 线性代数",
      "platform": "B站公开课",
      "teacher": "Gilbert Strang",
      "institution": "MIT",
      "category": "数学与统计",
      "subcategory": "线性代数",
      "course_type": "课程",
      "access_type": "free",
      "url": "https://example.test/course-1",
      "cover_url": "",
      "availability": "ok",
      "rating_value": 4.5,
      "rating_scale": 5,
      "rating_count": 10,
      "subtitle_segment_count": 1200,
      "asr_segment_count": 0,
      "hits": [["00:12:30", "命中字幕原文", "platform", ""]],
      "my_rating": null
    }
  ],
  "count": 1,
  "query": "线性代数"
}
```

> 登录后请求会带 `my_rating`；`hits` 仅在关键词长度 ≥ 3 时尝试字幕命中。
> `availability` 为 `unknown` / `ok` / `missing` / `private`；
> 已确认失效（`missing`）或受限（`private`）的课程不会出现在结果里。

### 3.3 `GET /api/search_subtitles`

| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| `q` | query | string | 是 | 字幕关键词 |
| `limit` | query | integer | 否 | 默认 100，范围 1-500 |

**响应示例**

```json
{
  "results": [
    {
      "course_title": "MIT 线性代数",
      "platform": "B站公开课",
      "course_url": "https://example.test/course-1",
      "video_url": "https://example.test/course-1?p=2",
      "cover_url": "",
      "video_id": "BV1xx",
      "text": "字幕原文",
      "start_ms": 750000,
      "end_ms": 753000,
      "time": "00:12:30",
      "transcript_type": "platform",
      "transcript_model": "",
      "page_index": 2,
      "part_title": "第二讲"
    }
  ],
  "count": 1,
  "query": "特征值"
}
```

> B 站多分 P 课程会返回带 `?p=N` 的 `video_url`；边缘版要求关键词至少 3 个字符（trigram 索引限制）。

### 3.4 `POST /api/agent`

**请求**

```json
{
  "message": "推荐一门零基础线性代数课",
  "conversation_id": "可选，上一轮返回的 id"
}
```

**响应**

```json
{
  "reply": "推荐这门课程……",
  "provider": "openrouter",
  "conversation_id": "abc123",
  "keywords": ["线性代数"],
  "courses": [
    { "title": "MIT 线性代数", "platform": "B站公开课", "url": "https://...", "cover_url": "" }
  ],
  "subtitles": [
    {
      "time": "00:12:30",
      "text": "字幕原文",
      "course_title": "MIT 线性代数",
      "course_url": "https://...",
      "video_url": "https://...?p=2",
      "page_index": 2,
      "part_title": "第二讲",
      "platform": "B站公开课",
      "transcript_type": "platform"
    }
  ]
}
```

与课程无关的问题会返回 `provider: "restricted"` 和固定引导语，不调用模型。匿名按 IP 每小时限流（默认 20 次）。

### 3.5 `GET /api/taxonomy`（仅源站）

```json
{
  "taxonomy": {
    "数学与统计": ["线性代数", "概率论"],
    "计算机与信息": ["数据结构", "机器学习"]
  }
}
```

### 3.6 `GET /api/coverage`（仅源站）

```json
{
  "coverage": [
    {
      "category": "数学与统计",
      "subcategory": "线性代数",
      "courses": 12,
      "searchable_courses": 10,
      "rated_courses": 3
    }
  ]
}
```

### 3.7 `GET /api/plans`（仅源站）

```json
{
  "plans": {
    "personal_free": { "label": "个人免费版", "type": "personal", "quota": 1000, "price": 0 },
    "enterprise_pro": { "label": "企业专业版", "type": "enterprise", "quota": 100000, "price": 299 }
  }
}
```

---

## 4. 认证接口

### 4.1 `POST /api/auth/register`（仅源站）

```json
{ "email": "you@example.com", "password": "至少 8 位", "name": "昵称" }
```

成功返回 `200`，设置 `guozhen_session` Cookie（30 天，HttpOnly、SameSite=Strict）：

```json
{ "ok": true, "user": { "id": 1, "email": "you@example.com", "display_name": "昵称" } }
```

错误：邮箱格式 `400`、密码长度 `400`、邮箱已注册 `409`、频繁请求 `429`。

### 4.2 `POST /api/auth/login`（仅源站）

```json
{ "email": "you@example.com", "password": "至少 8 位" }
```

成功同上；邮箱或密码错误返回 `401`。

### 4.3 `POST /api/auth/logout`

无需请求体。删除会话并清 Cookie：

```json
{ "ok": true }
```

### 4.4 `GET /api/auth/providers`（仅边缘）

```json
{ "providers": ["github", "google"], "email": true }
```

`email` 表示邮箱验证码登录是否已配置。

### 4.5 `POST /api/auth/email/start`（仅边缘）

```json
{ "email": "you@example.com" }
```

```json
{ "ok": true, "message": "验证码已发送，10 分钟内有效", "expires_in": 600, "resend_after": 60 }
```

未配置邮件服务返回 `503`；60 秒内重复发送或 IP 超限返回 `429`；发信失败返回 `502`。

### 4.6 `POST /api/auth/email/verify`（仅边缘）

```json
{ "email": "you@example.com", "code": "123456" }
```

成功返回用户信息并设置会话 Cookie：

```json
{ "ok": true, "user": { "id": 1, "email": "you@example.com", "display_name": "you" } }
```

验证码错误/过期返回 `400`，最多尝试 5 次。

### 4.7 `GET /api/auth/{provider}/start`（仅边缘）

`provider` 取值 `github`、`google`。已配置时返回 `302` 跳转到第三方授权页；未配置返回 `503` 并带 `hint`。

### 4.8 `GET /api/auth/{provider}/callback`（仅边缘）

接收 `code`、`state`，校验 state 后换取用户信息、创建本地会话，最终 `302` 跳转回 `/account`。

---

## 5. 账户 / API Key

### 5.1 `GET /api/account`

需要会话 Cookie。

```json
{
  "user": {
    "id": 1,
    "email": "you@example.com",
    "display_name": "昵称",
    "created_at": "2026-12-01T00:00:00+00:00",
    "plan": "personal_free",
    "plan_label": "个人免费版",
    "account_type": "personal",
    "max_keys": 10,
    "is_admin": false
  },
  "usage": { "quota_monthly": 1000, "used_this_month": 12, "reset_at": "2027-01-01T00:00:00.000Z" },
  "keys": [
    {
      "id": "a1b2c3",
      "name": "默认 API key",
      "prefix": "gzs_abc123",
      "quota_monthly": 1000,
      "used_this_month": 12,
      "reset_at": "2027-01-01T00:00:00.000Z",
      "created_at": "2026-12-01T00:00:00+00:00",
      "qps": 2,
      "mcp_capabilities": ["search_courses"]
    }
  ],
  "mcp": {
    "endpoint": "https://openeduserver.kamaday.me/ai-mcp/streamable/mcp",
    "protocol": "Streamable HTTP（JSON-RPC 2.0）",
    "timeout_seconds": 60,
    "auth_header": "x-api-key",
    "tools": [{ "name": "search_courses", "description": "按关键词搜索免费公开课……" }]
  },
  "capabilities": ["profile", "rating", "apply", "api_keys", "usage", "mcp", "admin"]
}
```

> 源站返回的 `plan` 相关字段可能较少；以实际响应为准。`capabilities` 为边缘版字段。

### 5.2 `POST /api/account/keys`

```json
{ "name": "我的服务" }
```

`201`：

```json
{
  "ok": true,
  "key": "gzs_完整密钥只显示一次",
  "message": "请立即复制 API key；关闭后无法再次查看完整密钥。"
}
```

每个账号最多 10 个有效 Key；未登录 `401`。

### 5.3 `POST /api/account/keys/{keyId}/revoke`

成功：

```json
{ "ok": true }
```

Key 不存在、已撤销或不属于当前用户返回 `404`。

### 5.4 `POST /api/account/keys/{keyId}/mcp`

```json
{ "capabilities": ["search_courses", "get_taxonomy"] }
```

成功：

```json
{ "ok": true, "key_id": "a1b2c3", "mcp_capabilities": ["search_courses", "get_taxonomy"] }
```

未知能力返回 `400`；Key 不存在或已撤销返回 `404`；未登录 `401`。

### 5.5 `GET /api/account/usage?days=30`

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `days` | integer | 30 | 统计天数，范围 1-90 |

```json
{
  "days": 30,
  "totals": { "api_calls": 12, "mcp_calls": 5, "protocol_calls": 8, "all_calls": 25 },
  "by_capability": [
    { "kind": "mcp", "capability": "search_courses", "calls": 5 },
    { "kind": "api", "capability": "/api/search", "calls": 12 }
  ],
  "daily": [
    { "day": "2026-12-03", "api_calls": 12, "mcp_calls": 5, "protocol_calls": 8 }
  ],
  "mcp_tool_count": 8
}
```

---

## 6. 管理端

仅 `ADMIN_EMAILS` 中配置的邮箱可用。未登录 `401`，非管理员 `403`。

### 6.1 `GET /api/admin/applications?status=pending`

`status` 可选：`pending`、`approved`、`rejected`。最多返回 200 条，按 id 倒序。

```json
{
  "applications": [
    {
      "id": 1,
      "type": "personal",
      "name": "张三",
      "contact": "you@example.com",
      "platform": "自建服务",
      "api_endpoint": "https://example.com/api",
      "description": "用途说明",
      "plan": "personal_free",
      "status": "pending",
      "created_at": "2026-12-01T00:00:00+00:00"
    }
  ],
  "counts": { "pending": 3, "approved": 10, "rejected": 1 }
}
```

### 6.2 `POST /api/admin/applications/{id}`

```json
{ "status": "approved", "note": "可选备注", "plan": "可选，边缘版支持修改套餐" }
```

```json
{
  "ok": true,
  "id": 1,
  "status": "approved",
  "email": { "configured": true, "sent": true },
  "note": "可选备注"
}
```

`status` 只接受 `approved` / `rejected`，否则 `400`；申请不存在 `404`。

### 6.3 `GET /api/admin/summary`（仅源站）

```json
{
  "users": 100,
  "keys": 120,
  "pending_applications": 3,
  "courses": 217,
  "subtitle_segments": 1627148
}
```

---

## 7. 业务接口

### 7.1 `POST /api/apply`

```json
{
  "type": "personal",
  "name": "张三",
  "contact": "you@example.com",
  "platform": "自建服务",
  "api_endpoint": "https://example.com/api",
  "description": "用途说明",
  "plan": "personal_free"
}
```

```json
{
  "ok": true,
  "app_id": 1,
  "message": "申请已提交，确认邮件已发送至 you@example.com。",
  "plan": { "label": "个人免费版", "type": "personal", "quota": 1000, "price": 0 },
  "email": { "configured": true, "applicant_sent": true, "admin_sent": true }
}
```

规则：

- `name`、`contact` 必填，`contact` 必须是有效邮箱；
- `plan` 必须是有效套餐；
- `type=personal` 不能选择企业套餐；
- 按 IP 限流（默认每小时 5 次），超限 `429`。

### 7.2 `POST /api/courses/{courseId}/rating`

需要会话 Cookie。

```json
{ "value": 5 }
```

```json
{
  "ok": true,
  "my_rating": 5,
  "rating": { "value": 4.5, "scale": 5, "count": 10, "source": "站内用户评分" }
}
```

`value` 必须是 1-5 的整数；课程不存在 `404`；未登录 `401`。

---

## 8. MCP

### 8.1 端点

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/ai-mcp/streamable/mcp` | JSON-RPC 入口，需要 `x-api-key` |
| DELETE | `/ai-mcp/streamable/mcp` | 终止会话，`204` |
| GET | `/ai-mcp/streamable/mcp` | `405`，只支持 POST |

请求头：

```text
x-api-key: gzs_...
Mcp-Session-Id: <initialize 返回的会话 id，可省略>
Content-Type: application/json
```

### 8.2 JSON-RPC 方法

| 方法 | 说明 | 计费类型 |
|---|---|---|
| `initialize` | 握手，返回协议版本和 `Mcp-Session-Id` | `mcp_protocol` |
| `notifications/initialized` | 初始化完成通知，`202` 无响应体 | `mcp_protocol` |
| `notifications/cancelled` | 取消通知 | `mcp_protocol` |
| `ping` | 连通性检查 | 不计费 |
| `tools/list` | 返回当前 Key 已开通的工具 | `mcp_protocol` |
| `tools/call` | 调用工具，计 1 次 | `mcp` |

握手示例：

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "initialize",
  "params": { "protocolVersion": "2025-06-18", "clientInfo": { "name": "demo" } }
}
```

工具调用示例：

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",
  "params": {
    "name": "search_courses",
    "arguments": { "query": "线性代数", "limit": 5 }
  }
}
```

成功结果：

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": {
    "content": [{ "type": "text", "text": "{...}" }],
    "structuredContent": { "query": "线性代数", "count": 1, "courses": [] },
    "isError": false
  }
}
```

工具参数错误返回 `isError: true`；能力未开通返回 `403`、`-32003`；未知工具 `400`、`-32602`；未知方法 `404`、`-32601`；QPS/额度超限 `429`、`-32004`。

### 8.3 工具清单

| 名称 | 标题 | 参数 | 返回 |
|---|---|---|---|
| `search_courses` | 课程搜索 | `query`（必填）、`category`、`platform`、`limit`（默认 10，最大 50） | `{query,count,courses[]}` |
| `search_subtitles` | 字幕检索 | `query`（必填）、`limit`（默认 10，最大 50） | `{query,count,segments[]}` |
| `get_course` | 课程详情 | `course_id`（必填） | `{found,course}` |
| `get_taxonomy` | 学科目录 | 无 | `{taxonomy}` |
| `get_coverage` | 收录覆盖 | 无 | `{subjects,coverage[]}` |
| `list_platforms` | 来源平台 | 无 | `{platforms[]}` |
| `recommend_courses` | 课程推荐 | `goal`（必填）、`limit`（默认 5，最大 20） | `{goal,matched_category,matched_subcategory,count,courses[]}` |
| `ask_course_agent` | 课程问答 | `message`（必填） | `{reply,provider,courses[],subtitles[]}` |

---

## 9. A2A

### 9.1 `GET /.well-known/agent.json`

公开的 Agent Card，`url` 会根据 `SITE_PUBLIC_URL` 或请求头推断：

```json
{
  "name": "果真Server Agent",
  "description": "公开课索引 Agent，可搜索课程、检索字幕时间戳、推荐课程并回答课程问题",
  "url": "https://openeduserver.kamaday.me/a2a",
  "version": "1.14.0",
  "capabilities": { "streaming": false, "pushNotifications": false },
  "skills": [
    {
      "id": "search_courses",
      "name": "课程搜索",
      "description": "按关键词搜索免费公开课……",
      "tags": ["courses", "education", "open-course"],
      "inputModes": ["text"],
      "outputModes": ["text", "data"]
    }
  ]
}
```

`/.well-known/agent-card.json` 返回相同内容。

### 9.2 `POST /a2a`

需要 `x-api-key`。标准 JSON-RPC，仅实现 `message/send`：

```json
{
  "jsonrpc": "2.0",
  "id": "rpc-1",
  "method": "message/send",
  "params": {
    "message": {
      "messageId": "m-1",
      "role": "user",
      "parts": [{ "kind": "text", "text": "推荐一门线性代数入门课" }]
    }
  }
}
```

```json
{
  "jsonrpc": "2.0",
  "id": "rpc-1",
  "result": {
    "kind": "task",
    "id": "m-1",
    "contextId": "",
    "status": { "state": "completed" },
    "artifacts": [
      {
        "artifactId": "answer",
        "parts": [
          { "kind": "text", "text": "推荐这门线性代数入门课……" },
          { "kind": "data", "data": { "courses": [], "subtitles": [] } }
        ]
      }
    ]
  }
}
```

其他方法返回 `404`、`-32601`；`parts` 无文本返回 `400`、`-32602`。

### 9.3 `POST /a2a/tasks/send`

旧版 REST 兼容入口，请求体：

```json
{
  "id": "t-1",
  "sessionId": "s-1",
  "message": { "parts": [{ "type": "text", "text": "公开课怎么选" }] }
}
```

响应为 Task 对象：

```json
{
  "id": "t-1",
  "sessionId": "s-1",
  "status": { "state": "completed" },
  "artifacts": [
    { "parts": [{ "type": "text", "text": "……" }] },
    { "parts": [{ "type": "data", "data": { "courses": [], "subtitles": [] } }] }
  ]
}
```

> A2A 与 MCP 共用 API Key、额度和 QPS；A2A 每次调用按 `api` 用量记录。

---

## 10. 边缘版差异

边缘 Worker 收到未迁移的接口时：

- `GET` → `404`，body 为：

  ```json
  { "error": "该接口暂未迁移到边缘运行时", "hint": "MCP、A2A 与申请审核仍由源站 scripts/server.py 提供" }
  ```

- 非 `GET` → `501`，body 为：

  ```json
  { "error": "该接口暂未迁移到边缘运行时", "hint": "MCP 与 A2A 仍由源站 scripts/server.py 提供" }
  ```

未迁移清单：`/api/taxonomy`、`/api/coverage`、`/api/plans`、`/api/admin/summary`、`/api/auth/register`、`/api/auth/login`。

---

## 11. 调用示例

以下示例默认使用 `bash` + `curl` + `jq`。请先设置：

```bash
# 源站（本地默认）
BASE=http://127.0.0.1:8000
# 线上边缘 Worker
# BASE=https://openeduserver.kamaday.me

# 登录后的会话 Cookie 文件
COOKIE_JAR=cookies.txt
```

说明：

- `curl -c` 写入 Cookie，`curl -b` 读取 Cookie；
- 源站 HTTP 下 Cookie 名为 `guozhen_session`，边缘 HTTPS 下为 `__Host-guozhen_session`，使用 Cookie jar 时无需手动区分；
- 示例中的 `$KEY`、`$KEY_ID`、`$SESSION` 都是前一步命令生成或从响应中提取的变量。

---

### 11.1 注册与密码登录（源站）

源站支持邮箱 + 密码登录；边缘 Worker 没有这两个接口，改用 11.2 的邮箱验证码或 OAuth。

```bash
# 注册（成功会直接写入会话 Cookie）
curl -s -c "$COOKIE_JAR" -X POST "$BASE/api/auth/register" \
  -H 'Content-Type: application/json' \
  -d '{
    "email": "you@example.com",
    "password": "password123",
    "name": "演示用户"
  }' | jq

# 登录（已有账号时使用）
curl -s -c "$COOKIE_JAR" -X POST "$BASE/api/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{
    "email": "you@example.com",
    "password": "password123"
  }' | jq

# 查看当前账号，确认 Cookie 有效
curl -s -b "$COOKIE_JAR" "$BASE/api/account" | jq '{
  email: .user.email,
  plan: .user.plan,
  used: .usage.used_this_month,
  quota: .usage.quota_monthly,
  keys: [.keys[] | {id, name, prefix, mcp_capabilities}]
}'

# 退出登录
curl -s -b "$COOKIE_JAR" -X POST "$BASE/api/auth/logout" | jq
```

登录响应示例：

```json
{
  "ok": true,
  "user": {
    "id": 1,
    "email": "you@example.com",
    "display_name": "演示用户"
  }
}
```

常见错误：

| 状态码 | 原因 |
|---|---|
| `400` | 邮箱格式或密码长度不合法 |
| `401` | 邮箱或密码错误 |
| `409` | 邮箱已注册 |
| `429` | 登录/注册请求过于频繁 |

---

### 11.2 邮箱验证码登录（边缘）

边缘 Worker 的登录流程是：查询可用方式 → 发送验证码 → 验证码换会话。

```bash
# 1. 查询当前部署支持哪些登录方式
curl -s "$BASE/api/auth/providers" | jq

# 返回示例：
# { "providers": ["github", "google"], "email": true }

# 2. 发送验证码
curl -s -X POST "$BASE/api/auth/email/start" \
  -H 'Content-Type: application/json' \
  -d '{ "email": "you@example.com" }' | jq

# 返回示例：
# {
#   "ok": true,
#   "message": "验证码已发送，10 分钟内有效",
#   "expires_in": 600,
#   "resend_after": 60
# }

# 3. 用收到的 6 位验证码登录，并保存会话 Cookie
curl -s -c "$COOKIE_JAR" -X POST "$BASE/api/auth/email/verify" \
  -H 'Content-Type: application/json' \
  -d '{
    "email": "you@example.com",
    "code": "123456"
  }' | jq

# 4. 查看账号
curl -s -b "$COOKIE_JAR" "$BASE/api/account" | jq '.user'
```

注意：

- 未配置邮件服务时，`/api/auth/email/start` 返回 `503`；
- 同一邮箱 60 秒内重复发送返回 `429`；
- 验证码 10 分钟有效，最多尝试 5 次。

OAuth 登录需要浏览器参与，不能只用 curl 完成。可以先查看跳转地址：

```bash
# -i 查看 302 和 Location
curl -si "$BASE/api/auth/github/start" | sed -n '1,12p'

# 已配置时返回 302，Location 指向 GitHub 授权页；
# 未配置时返回 503，并在 hint 中提示需要设置的变量。
```

---

### 11.3 创建 API Key 并开通 MCP 能力

API Key 只在创建时返回一次，务必立即保存。下面的脚本用唯一名称创建 Key，再从账户接口取回 `key_id`。

```bash
KEY_NAME="demo-$(date +%s)"

# 1. 创建 Key
CREATE_RESPONSE=$(curl -s -b "$COOKIE_JAR" -X POST "$BASE/api/account/keys" \
  -H 'Content-Type: application/json' \
  -d "{\"name\":\"$KEY_NAME\"}")

echo "$CREATE_RESPONSE" | jq
KEY=$(echo "$CREATE_RESPONSE" | jq -r '.key')
echo "API Key: $KEY"

# 2. 取回 Key 的 id（MCP 能力开关需要 key_id，不是完整 Key）
KEY_ID=$(curl -s -b "$COOKIE_JAR" "$BASE/api/account" \
  | jq -r --arg name "$KEY_NAME" '.keys[] | select(.name == $name) | .id')
echo "Key ID: $KEY_ID"

# 3. 开通 MCP 能力（只开通需要的工具）
curl -s -b "$COOKIE_JAR" -X POST "$BASE/api/account/keys/$KEY_ID/mcp" \
  -H 'Content-Type: application/json' \
  -d '{
    "capabilities": [
      "search_courses",
      "search_subtitles",
      "get_course",
      "get_taxonomy",
      "get_coverage",
      "list_platforms",
      "recommend_courses",
      "ask_course_agent"
    ]
  }' | jq

# 4. 确认能力已生效
curl -s -b "$COOKIE_JAR" "$BASE/api/account" \
  | jq --arg id "$KEY_ID" '.keys[] | select(.id == $id) | {id, name, mcp_capabilities}'

# 5. 查看用量
curl -s -b "$COOKIE_JAR" "$BASE/api/account/usage?days=7" | jq

# 6. 用完后撤销 Key
# curl -s -b "$COOKIE_JAR" -X POST "$BASE/api/account/keys/$KEY_ID/revoke" | jq
```

只开通部分能力也可以，例如只允许搜索课程和字幕：

```bash
curl -s -b "$COOKIE_JAR" -X POST "$BASE/api/account/keys/$KEY_ID/mcp" \
  -H 'Content-Type: application/json' \
  -d '{ "capabilities": ["search_courses", "search_subtitles"] }' | jq
```

未在上述数组中的工具不会出现在 `tools/list`，直接调用会返回 `403`。

> 后续 11.5 的示例默认 8 个能力全部开通；如果只开通了部分能力，调用未开通的工具会返回 `403`。

---

### 11.4 公开搜索与 Agent 问答

```bash
# 匿名课程搜索
curl -s "$BASE/api/search?q=线性代数&limit=5" | jq '{
  count,
  results: [.results[] | {id, title, platform, url}]
}'

# 匿名字幕搜索
curl -s "$BASE/api/search_subtitles?q=特征值&limit=3" | jq '{
  count,
  results: [.results[] | {time, text, course_title, video_url}]
}'

# 带 API Key 的搜索：计入该账号用量，并受额度/QPS 限制
curl -s "$BASE/api/search?q=线性代数&limit=5" \
  -H "Authorization: Bearer $KEY" | jq '.count'

# Agent 问答
curl -s -X POST "$BASE/api/agent" \
  -H 'Content-Type: application/json' \
  -d '{
    "message": "推荐一门零基础线性代数课程",
    "conversation_id": ""
  }' | jq '{
    reply,
    provider,
    conversation_id,
    courses: [.courses[] | {title, platform, url}]
  }'

# 后续追问：带上上一轮返回的 conversation_id
curl -s -X POST "$BASE/api/agent" \
  -H 'Content-Type: application/json' \
  -d '{
    "message": "这门课需要什么基础？",
    "conversation_id": "上一轮返回的 conversation_id"
  }' | jq '.reply'
```

---

### 11.5 MCP 完整调用流程

MCP 端点：

```text
POST   /ai-mcp/streamable/mcp    JSON-RPC 请求
DELETE /ai-mcp/streamable/mcp    终止会话（源站）
GET    /ai-mcp/streamable/mcp    405，只支持 POST
```

请求头：

```text
x-api-key: gzs_...
Content-Type: application/json
Mcp-Session-Id: <initialize 返回，可选>
```

> 源站的 `initialize` 会返回 `Mcp-Session-Id`；边缘 Worker 是无状态实现，不返回该头，客户端可以继续发送，也可以省略。下面的示例两种后端都可用。
>
> `Mcp-Session-Id` 是 MCP Streamable HTTP 的**可选**会话机制：服务端可以不签发，客户端在没有该头时按无状态模式继续请求即可。边缘版属于这种合法模式，不代表 MCP 不可用。

#### 11.5.1 initialize（握手）

```bash
HEADER_FILE=$(mktemp)

curl -s -D "$HEADER_FILE" -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
      "protocolVersion": "2025-06-18",
      "clientInfo": { "name": "curl-demo", "version": "1.0.0" }
    }
  }' | jq

# 源站会返回 Mcp-Session-Id；边缘版为空
SESSION=$(grep -i '^Mcp-Session-Id:' "$HEADER_FILE" \
  | tr -d '\r' | awk '{print $2}')
echo "Session: ${SESSION:-（边缘版无会话）}"
```

响应示例：

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "protocolVersion": "2025-06-18",
    "capabilities": { "tools": { "listChanged": false } },
    "serverInfo": {
      "name": "guozhen-mcp",
      "title": "果真Server 公开课 MCP",
      "version": "1.0.0"
    },
    "instructions": "检索公开课与视频字幕。每次工具调用计 1 次用量。"
  }
}
```

#### 11.5.2 查看已开通的工具

```bash
curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -H "Mcp-Session-Id: $SESSION" \
  -d '{
    "jsonrpc": "2.0",
    "id": 2,
    "method": "tools/list"
  }' | jq '.result.tools[] | {name, description}'
```

如果响应是空数组，说明该 Key 还没有开通任何 MCP 能力，先执行 11.3 的 `/mcp` 接口。

#### 11.5.3 调用工具

搜索课程：

```bash
curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -H "Mcp-Session-Id: $SESSION" \
  -d '{
    "jsonrpc": "2.0",
    "id": 3,
    "method": "tools/call",
    "params": {
      "name": "search_courses",
      "arguments": {
        "query": "线性代数",
        "limit": 5
      }
    }
  }' | jq '{
    isError: .result.isError,
    count: .result.structuredContent.count,
    courses: [.result.structuredContent.courses[] | {id, title, platform, url}]
  }'
```

搜索字幕：

```bash
curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -H "Mcp-Session-Id: $SESSION" \
  -d '{
    "jsonrpc": "2.0",
    "id": 4,
    "method": "tools/call",
    "params": {
      "name": "search_subtitles",
      "arguments": {
        "query": "特征值",
        "limit": 3
      }
    }
  }' | jq '{
    count: .result.structuredContent.count,
    segments: [.result.structuredContent.segments[] | {time, text, course_title, video_url}]
  }'
```

按 id 查课程详情：

```bash
# 先从上一步结果里取一个课程 id
COURSE_ID=$(curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -H "Mcp-Session-Id: $SESSION" \
  -d '{
    "jsonrpc": "2.0",
    "id": 5,
    "method": "tools/call",
    "params": {
      "name": "search_courses",
      "arguments": { "query": "线性代数", "limit": 1 }
    }
  }' | jq -r '.result.structuredContent.courses[0].id')

curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -H "Mcp-Session-Id: $SESSION" \
  -d "{
    \"jsonrpc\": \"2.0\",
    \"id\": 6,
    \"method\": \"tools/call\",
    \"params\": {
      \"name\": \"get_course\",
      \"arguments\": { \"course_id\": \"$COURSE_ID\" }
    }
  }" | jq '.result.structuredContent'
```

推荐课程：

```bash
curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -H "Mcp-Session-Id: $SESSION" \
  -d '{
    "jsonrpc": "2.0",
    "id": 7,
    "method": "tools/call",
    "params": {
      "name": "recommend_courses",
      "arguments": {
        "goal": "零基础学习机器学习",
        "limit": 5
      }
    }
  }' | jq '{
    goal: .result.structuredContent.goal,
    matched_category: .result.structuredContent.matched_category,
    courses: [.result.structuredContent.courses[] | {title, platform, url}]
  }'
```

课程问答（会调用 LLM，耗时可能较长）：

```bash
curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -H "Mcp-Session-Id: $SESSION" \
  -d '{
    "jsonrpc": "2.0",
    "id": 8,
    "method": "tools/call",
    "params": {
      "name": "ask_course_agent",
      "arguments": { "message": "线性代数入门应该先学什么？" }
    }
  }' | jq '{
    reply: .result.structuredContent.reply,
    provider: .result.structuredContent.provider,
    courses: [.result.structuredContent.courses[] | {title, platform, url}]
  }'
```

无参数工具：

```bash
# 学科目录
curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -d '{
    "jsonrpc": "2.0",
    "id": 9,
    "method": "tools/call",
    "params": { "name": "get_taxonomy", "arguments": {} }
  }' | jq '.result.structuredContent.taxonomy'

# 收录覆盖
curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -d '{
    "jsonrpc": "2.0",
    "id": 10,
    "method": "tools/call",
    "params": { "name": "get_coverage", "arguments": {} }
  }' | jq '.result.structuredContent'

# 来源平台
curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -d '{
    "jsonrpc": "2.0",
    "id": 11,
    "method": "tools/call",
    "params": { "name": "list_platforms", "arguments": {} }
  }' | jq '.result.structuredContent.platforms'
```

#### 11.5.4 通知与批处理

初始化完成通知返回 `202`，没有响应体：

```bash
curl -si -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -H "Mcp-Session-Id: $SESSION" \
  -d '{
    "jsonrpc": "2.0",
    "method": "notifications/initialized"
  }' | sed -n '1,8p'
```

JSON-RPC 批处理（一次发送多个请求）：

```bash
curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -H "Mcp-Session-Id: $SESSION" \
  -d '[
    { "jsonrpc": "2.0", "id": 12, "method": "ping" },
    { "jsonrpc": "2.0", "id": 13, "method": "tools/list" }
  ]' | jq
```

> JSON-RPC 批处理仅边缘 Worker 支持；源站要求请求体是单个对象，传数组会返回 `400`。

#### 11.5.5 常见 MCP 错误

```bash
# 缺少 Key：401
curl -si -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -d '{ "jsonrpc": "2.0", "id": 1, "method": "initialize" }' | sed -n '1,12p'

# 调用未开通的工具：403（前提是该 Key 没有开通 get_coverage）
curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -d '{
    "jsonrpc": "2.0",
    "id": 14,
    "method": "tools/call",
    "params": { "name": "get_coverage", "arguments": {} }
  }' | jq

# 未知工具：400 + -32602
curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -d '{
    "jsonrpc": "2.0",
    "id": 15,
    "method": "tools/call",
    "params": { "name": "not_a_tool", "arguments": {} }
  }' | jq

# 未知方法：404 + -32601
curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -d '{ "jsonrpc": "2.0", "id": 16, "method": "resources/list" }' | jq

# 工具参数错误：HTTP 200，但 isError=true
curl -s -X POST "$BASE/ai-mcp/streamable/mcp" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -d '{
    "jsonrpc": "2.0",
    "id": 17,
    "method": "tools/call",
    "params": { "name": "search_courses", "arguments": {} }
  }' | jq '.result'
```

#### 11.5.6 终止会话

```bash
curl -si -X DELETE "$BASE/ai-mcp/streamable/mcp" \
  -H "x-api-key: $KEY" \
  -H "Mcp-Session-Id: $SESSION" | sed -n '1,8p'
```

源站返回 `204` 并删除会话；边缘版本身无状态，同样返回 `204`。

---

### 11.6 A2A 调用示例

```bash
# 1. 获取 Agent Card
curl -s "$BASE/.well-known/agent.json" | jq '{
  name,
  url,
  version,
  skills: [.skills[] | {id, name}]
}'

# 2. 标准 JSON-RPC message/send
curl -s -X POST "$BASE/a2a" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -d '{
    "jsonrpc": "2.0",
    "id": "rpc-demo-1",
    "method": "message/send",
    "params": {
      "message": {
        "messageId": "m-demo-1",
        "role": "user",
        "parts": [
          { "kind": "text", "text": "推荐一门线性代数入门课" }
        ]
      }
    }
  }' | jq '{
    state: .result.status.state,
    text: .result.artifacts[0].parts[0].text,
    courses: [.result.artifacts[]?.parts[]? | select(.kind == "data") | .data.courses[]? | {title, platform, url}]
  }'

# 3. 旧版 REST tasks/send（保留兼容）
curl -s -X POST "$BASE/a2a/tasks/send" \
  -H 'Content-Type: application/json' \
  -H "x-api-key: $KEY" \
  -d '{
    "id": "task-demo-1",
    "sessionId": "session-demo-1",
    "message": {
      "parts": [
        { "type": "text", "text": "公开课应该怎么选？" }
      ]
    }
  }' | jq '{
    id,
    state: .status.state,
    text: .artifacts[0].parts[0].text
  }'

# 4. 未带 Key：401
curl -si -X POST "$BASE/a2a" \
  -H 'Content-Type: application/json' \
  -d '{
    "jsonrpc": "2.0",
    "id": "rpc-demo-2",
    "method": "message/send",
    "params": { "message": { "parts": [{ "kind": "text", "text": "你好" }] } }
  }' | sed -n '1,12p'
```

注意标准 `message/send` 使用 `parts[].kind`，旧版 `tasks/send` 使用 `parts[].type`。

---

### 11.7 申请、评分与管理端

提交接入申请（匿名，按 IP 限流）：

```bash
curl -s -X POST "$BASE/api/apply" \
  -H 'Content-Type: application/json' \
  -d '{
    "type": "personal",
    "name": "演示用户",
    "contact": "you@example.com",
    "platform": "自建服务",
    "api_endpoint": "https://example.com/api",
    "description": "用于课程检索演示",
    "plan": "personal_free"
  }' | jq
```

课程评分（需要登录 Cookie）：

```bash
# 先搜索取一个课程 id
COURSE_ID=$(curl -s "$BASE/api/search?q=线性代数&limit=1" \
  | jq -r '.results[0].id')

curl -s -b "$COOKIE_JAR" -X POST "$BASE/api/courses/$COURSE_ID/rating" \
  -H 'Content-Type: application/json' \
  -d '{ "value": 5 }' | jq
```

管理端（需要管理员账号的 Cookie）：

> 源站用邮箱 + 密码登录；边缘版没有密码登录，管理员请先用 11.2 的邮箱验证码或 OAuth 流程拿到 Cookie。

```bash
# 管理员登录（源站），使用单独的 Cookie jar
ADMIN_COOKIE_JAR=admin-cookies.txt
curl -s -c "$ADMIN_COOKIE_JAR" -X POST "$BASE/api/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{
    "email": "admin@example.com",
    "password": "admin-password"
  }' | jq

# 查看待审申请
curl -s -b "$ADMIN_COOKIE_JAR" "$BASE/api/admin/applications?status=pending" \
  | jq '{
    counts,
    applications: [.applications[] | {id, name, contact, plan, status}]
  }'

# 通过申请
APP_ID=$(curl -s -b "$ADMIN_COOKIE_JAR" "$BASE/api/admin/applications?status=pending" \
  | jq -r '.applications[0].id')

curl -s -b "$ADMIN_COOKIE_JAR" -X POST "$BASE/api/admin/applications/$APP_ID" \
  -H 'Content-Type: application/json' \
  -d '{
    "status": "approved",
    "note": "资料完整，予以通过"
  }' | jq

# 站点汇总（仅源站）
curl -s -b "$ADMIN_COOKIE_JAR" "$BASE/api/admin/summary" | jq
```

---

### 11.8 常见问题排查

| 现象 | 可能原因 | 排查方式 |
|---|---|---|
| `401 unauthorized` | MCP/A2A 没带 `x-api-key`，或 Key 已撤销 | 检查 `Authorization` / `x-api-key`，重新创建 Key |
| `403 forbidden` | Key 没有开通对应 MCP 能力 | 调用 `/api/account/keys/<key-id>/mcp` 开通 |
| `404 session not found` | 源站 `Mcp-Session-Id` 不属于该 Key，或已 DELETE | 重新 `initialize`，不要混用不同 Key 的会话 |
| `429` | QPS、月度额度或 IP 限流 | 查看 `/api/account/usage`，降低频率或等待重置 |
| `501` | 请求了边缘版未迁移的接口 | 改用源站，或确认该接口是否已迁移 |
| `tools/list` 为空 | 该 Key 的 `mcp_capabilities` 为空 | 先开通能力，再重新请求 |
| `isError: true` | 工具参数错误，不是协议错误 | 查看 `content[0].text` 中的具体提示 |

