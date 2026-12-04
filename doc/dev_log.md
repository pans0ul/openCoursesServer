# openCoursesServer 开发日志

---

## 2026-11-07

### 项目重命名
- 原目录 `/home/ubmac/openCoursesServer` → `/home/ubmac/openCoursesServer`
- 显示名称统一改为 **openCourses**

---

## 已完成功能

### 数据采集

| 模块 | 文件 | 状态 |
|------|------|------|
| 网易公开课 / 云课堂目录爬取 | `scripts/ingest.py` | ✅ |
| B站公开课字幕爬取（需 BILIBILI_SESSDATA） | `scripts/ingest_bilibili.py` | ✅ |
| YouTube 字幕爬取（需 YOUTUBE_API_KEY） | `scripts/ingest_youtube.py` | ✅ |
| VTT 字幕文件转 JSONL | `scripts/converters/vtt_to_jsonl.py` | ✅ |
| SRT 字幕文件转 JSONL | `scripts/converters/srt_to_jsonl.py` | ✅ |
| YouTube 单视频/播放列表导出 JSONL | `scripts/converters/youtube_to_jsonl.py` | ✅ |
| B站字幕导出 JSONL（不写库，供贡献者用） | `scripts/ingest_bilibili.py --export` | ✅ |
| 课程去重工具 | `scripts/dedup.py` | ✅ |

### 数据库（SQLite）

文件位置：`data/courses_catalog.db`

| 表 | 说明 |
|----|------|
| `courses` | 课程元数据，含 `cover_url` 封面字段 |
| `subtitles` | 字幕原始数据，含 `start_ms` / `end_ms` 毫秒时间戳 |
| `subtitle_search` | FTS5 全文检索虚拟表（trigram 分词） |
| `sources` | 各平台接入状态 |
| `access_applications` | 申请接入记录 |
| `api_keys` | API Key 及额度记录 |

当前数据量（2026-11-07）：
- 课程：116 门
- 字幕：429,019 条
- 数据库大小：约 127 MB

已录入 B 站高播放量公开课（22 门）：

| 课程 | 字幕条数 |
|------|---------|
| 高等数学-上海交通大学-乐经良 | 60,899 |
| 高等代数-复旦大学-谢启鸿 | 55,174 |
| 梨米特·同济版高等数学 | 43,988 |
| 数据结构与算法-青岛大学-王卓 | 38,006 |
| 李宏毅2020机器学习 | 34,562 |
| 经济学原理·清华大学 | 34,021 |
| 计算机组成原理·哈工大·刘宏伟 | 22,807 |
| 梨米特·线性代数 | 16,075 |
| MIT线性代数全34讲 | 15,547 |
| 哈佛积极心理学 | 15,412 |
| MIT线性代数中英双语 | 15,086 |
| 信号与系统·MIT·奥本海姆 | 12,382 |
| 耶鲁大学·哲学·死亡 | 11,725 |
| MIT人工智能公开课 | 10,843 |
| 耶鲁大学心理学 | 9,215 |
| 变态心理学·北京大学 | 8,870 |
| 吴恩达深度学习第一课 | 7,253 |
| 哈工大计算机组成原理 | 6,461 |
| 英语语法精讲合集 | 5,652 |
| MIT微积分重点全18讲 | 3,925 |
| 线性代数的本质·3B1B | 1,116 |
| 机器学习白板推导系列 | 0（无CC字幕）|

### 服务端（scripts/server.py）

| 接口 | 路径 | 说明 |
|------|------|------|
| 健康检查 | `GET /api/health` | 课程数、字幕数、LLM 状态 |
| 课程搜索 | `GET /api/search` | 支持 q / category / platform / limit |
| 字幕搜索 | `GET /api/search_subtitles` | 返回时间戳 + 跳转链接 |
| Agent 问答 | `POST /api/agent` | 检索站内课程与字幕后由 LLM 回答，附课程/字幕引用 |
| 申请接入 | `POST /api/apply` | 个人/企业表单，存入数据库 |
| 套餐列表 | `GET /api/plans` | 返回所有套餐配置 |
| MCP 服务 | `POST /ai-mcp/streamable/mcp` | 标准 MCP（Streamable HTTP / JSON-RPC 2.0），请求头 `x-api-key` |
| A2A Agent Card | `GET /.well-known/agent.json` | Google A2A 协议 Agent 描述（8 个 skills） |
| A2A Task | `POST /a2a/tasks/send` | Google A2A 任务执行端点，请求头 `x-api-key` |

### LLM Agent

配置文件：`config.py`（从 `config.example.py` 复制）

支持的 LLM 提供商：

| 提供商 | 配置变量 | 默认模型 |
|--------|---------|---------|
| OpenRouter | `OPENROUTER_API_KEY` | baidu/ernie-5.5-flash-preview:free |
| OpenAI | `OPENAI_API_KEY` | gpt-4o-mini |
| Anthropic Claude | `ANTHROPIC_API_KEY` | claude-3-5-haiku-20241022 |
| Google Gemini | `GEMINI_API_KEY` | gemini-1.5-flash |
| DeepSeek | `DEEPSEEK_API_KEY` | deepseek-chat |
| Moonshot Kimi | `MOONSHOT_API_KEY` | moonshot-v1-8k |
| 阿里通义千问 | `QWEN_API_KEY` | qwen-plus |
| 智谱 GLM | `ZHIPU_API_KEY` | glm-4-flash |

`LLM_PROVIDER=auto` 时按上表顺序自动选第一个有 Key 的。

### 前端（index.html + app.js）

- 课程卡片显示封面图，无封面用平台色块兜底
- 搜索结果上方展示字幕命中区，含时间戳跳转按钮
- 首页搜索框支持「搜索课程 / 问 Agent」双模式；Agent 回答引用站内课程与字幕，可一键切回搜索
- B站 `?t=秒数`、YouTube `&t=秒s` 支持精确跳转
- 悬浮 Agent 对话框（右下角），结合检索结果回答问题
- 顶部「申请接入」按钮，个人/企业两种类型，4 个套餐

### 申请接入套餐

| 套餐 | 类型 | 免费额度 | 价格 |
|------|------|---------|------|
| 个人免费版 | 个人 | 1,000 次/月 | 免费 |
| 企业免费版 | 企业 | 10,000 次/月 | 免费 |
| 企业专业版 | 企业 | 100,000 次/月 | ¥299/月 |
| 企业旗舰版 | 企业 | 无限制 | ¥999/月 |

### 贡献与复现

- `courses_list.txt` — BV 号清单，PR 贡献
- `scripts/bootstrap.sh` — 一键复现脚本
- `.env.example` / `config.example.py` — 配置模板
- `.github/ISSUE_TEMPLATE/recommend_course.md` — 推荐课程 Issue 模板

---

## 待办 / 下一步

- [ ] 重新跑 `scripts/ingest_bilibili.py` 更新课程封面（`cover_url` 字段）
- [x] 配置 OpenRouter（`.env` 中的 `OPENROUTER_API_KEY`），启用 Agent 问答
- [ ] 继续抓更多学科的 B 站公开课字幕
- [x] 接入 YouTube 公开课字幕（`scripts/ingest_youtube.py`，已索引 81 门）
- [ ] 部署到公网服务器（部署配置已就绪：`deploy/`、`doc/deploy.md`、备份脚本）
- [x] 实现 API Key 鉴权和额度计数（账户级额度 + QPS + 用量统计）
- [x] 申请接入审核后台（账户页「申请审核」，支持通过/驳回 + 邮件通知）
- [ ] 中国大学 MOOC 官方接口对接（需 `ICOURSE_APP_ID` / `ICOURSE_APP_SECRET`）

---

## 2026-11-19 MVP 现状复核

### B站课程索引

- 本工作区的 `data/courses_catalog.db` 当前包含课程目录数据。
- `courses_list.txt` 中有 **21 个待采集 BV 号**，不是已完成入库的索引。覆盖主题及数量：数学 7、计算机 3、机器学习 / AI 4、经济学 1、心理学 3、哲学 1、工程 / 信号 1、语言 1。
- README 中“22 门 B站课、约 43 万条字幕”的估算与当前清单及工作区数据库不一致，需以后续实际数据库统计为准并更新文档。

### MVP 七项目标状态

| 目标 | 当前状态 | 后续工作 |
|------|------|------|
| 录入不同类别的 B站公开课 | 有 `courses_list.txt` 和 B站采集脚本；当前工作区数据库为空，清单覆盖类别有限 | 先确定一级分类和覆盖标准，再按分类录入课程并统计实际字幕量 |
| 字幕检索及跳转 | 搜索和时间戳跳转逻辑已实现 | 用真实视频核对 B站分P、毫秒到秒转换、时间戳链接落点和失效视频处理 |
| MCP 服务 | 已提供标准 Streamable HTTP MCP（`/ai-mcp/streamable/mcp`，8 个工具、`x-api-key` 鉴权、QPS/额度限制）；旧版 manifest/OpenAPI/`/mcp/call` 已下线 | 用真实 MCP 客户端完成工具发现与调用验证 |
| AI Agent 课程咨询 | 前端对话框和 `/api/agent` 已实现 | 配置 LLM 服务并验证检索上下文、推荐结果和无结果时的答复 |
| 线上部署 | 有本地启动 / bootstrap 说明，未发现线上部署配置 | 选择部署环境，准备运行配置、持久化数据库和健康检查，再部署验证 |
| 开源贡献方法 | README 已说明 Issue、PR 添加 BV 号及字幕 JSONL 导入 | 对照 MVP 实际流程更新贡献说明与数据验收规则 |
| 合作机会 | 尚无合作进展记录 | 寻找数据库存储 / 服务器合作方及 LLM 服务商，准备项目介绍和资源需求 |

### 建议推进顺序

1. 确定课程分类体系、首批覆盖范围和课程收录标准。
2. 录入首批 B站课程，核实数据库里的课程数、字幕数及分类分布。
3. 验证字幕搜索和真实视频时间戳跳转。
4. 本地完成 MCP 客户端互通测试，并验证 Agent 的课程咨询流程。
5. 部署线上 MVP，补齐贡献文档，再开展服务器与 LLM 合作对接。


---

## 2026-11-30 P1 推进

- **分类质量**：`taxonomy._RULES` 扩充（MIT 单集标题、中文经典、法学、医学、设计与心理等），新增 `scripts/reclassify.py`；待分类 76 → 2。
- **B站分P字幕**：修复 `requests` 依赖（`requirements.txt`），按 BV 逐个重跑 `scripts/ingest_bilibili.py`，补齐分P字幕并刷新来源状态。
- **站内评分**：新增 `course_ratings` 表与 `POST /api/courses/<id>/rating`；课程卡片支持 1–5 星打分，搜索返回 `my_rating`，聚合写入 `rating_value/rating_scale/rating_count`，来源标记为「站内用户评分」。
- **真实客户端验证**：官方 `mcp` Python SDK 完成 initialize / tools/list / tools/call；官方 `a2a-sdk` 暴露不兼容后补齐 A2A JSON-RPC `POST /a2a`（`message/send`），Card `url` 指向 `/a2a`，并新增 `/.well-known/agent-card.json`。
- **模型稳定性**：新增 `OPENROUTER_FALLBACK_MODELS`，主模型 429/5xx 时按序重试；仅主模型强制 provider 限制。
- **合规**：新增 `/terms`、`/privacy`（模板，待法务确认）、`robots.txt`、`sitemap.xml`，申请弹窗与页脚接入。
- **账户页**：支持中英切换（含 MCP 工具英文说明）；移动端 API Key 表格改为卡片布局。
- **部署与运维**：`deploy/`（systemd/nginx）、`scripts/backup_db.py`、`doc/deploy.md`、GitHub Actions（单测 + JS 语法 + E2E）。

### Cloudflare 前置 + CI 部署（1.5.1）

- **真实 IP**：新增 `_client_ip()`，仅在本机回环（`TRUSTED_PROXY_IPS`，默认 `127.0.0.1,::1`）连接时信任 `CF-Connecting-IP` / `X-Real-IP` / `X-Forwarded-For`，避免公网伪造转发头绕过限流；限流、申请、登录、Agent 全部改用该解析结果。
- **建表去锁**：用 `PRAGMA user_version` 标记 schema 版本，已初始化的库不再在每个进程首个请求执行 `executescript`；启动时以 120s 等待窗口完成迁移，避免 ingest 写库期间首个请求被锁后直接断开连接。
- **部署**：新增 `.github/workflows/deploy.yml`（测试 → rsync → 重启 → 健康检查），`tests.yml` 支持 `workflow_call` 复用；`deploy/nginx.conf.example` 增加 Cloudflare Origin Certificate、静态资源 no-cache、可选 real_ip。
- **文档**：`doc/deploy.md` 增加 Cloudflare 接入（SSL Full strict、缓存规则、100s 超时、Tunnel）、GitHub Actions 变量/密钥清单、语料库手工同步流程。
- **字幕去重**：重跑 `ingest_bilibili.py` 会重复插入同一分P。`store_subtitles` 改为先删旧行再插入，并让 FTS 显式复用 `subtitles.rowid`；新增 `scripts/dedupe_subtitles.py` 清理存量，删除 169,589 条重复行（1,757,744 → 1,588,155），FTS 同步。

### 静态文件泄漏修复 + Worker 骨架

- **安全问题**：源站直接以仓库根目录做 `SimpleHTTPRequestHandler` 根，`/.env`、`/config.py`、`data/courses_catalog.db`、`/scripts/`、`/.git/HEAD` 都可被匿名下载（本机实测均返回 200）。新增 `static_path_allowed()` 白名单（页面 + `logos/` 图片 + `robots.txt`/`sitemap.xml`），`do_GET` 与 `do_HEAD` 共用；`deploy/nginx.conf.example` 增加 dotfile/源码/数据库 deny 作为兜底，但保留 `/.well-known/` 给 A2A Card。
- **测试**：新增 `tests/test_static_exposure.py`，覆盖 `.env`/`config.py`/数据库/源码/`.git` 拒绝、页面与品牌资源放行、HEAD 同规则、`..` 穿越。
- **边缘只读 API**：新增 `workers/guozhen-api/`（`/api/health`、`/api/search`、`/api/search_subtitles` + 静态页），不依赖 npm 运行时包，直接调 Turso `/v2/pipeline`。
  - 课程搜索不再 `LEFT JOIN subtitles` 做全表 LIKE，改为课程字段 LIKE + FTS 命中 course_id，避免每次搜索读 159 万行。
  - 字幕搜索 1–2 字直接返回 `hint`，不退回全表 `instr`；本地 Python 服务行为不变。
  - 9 个 Node 测试（`node --test`）覆盖健康检查、FTS 路径、短词、错误降级、静态重写。
- **静态资源构建**：新增 `scripts/build_worker_assets.py` 白名单复制到 `public/`，避免把 514MB 数据库与 `.env` 上传到 Workers Assets。
- **文档**：新增 `doc/turso.md`（建库、导出、导入、Worker 部署、nginx 灰度回源、额度与 trigram 验证、未迁移边界），`README.md` 与 `doc/deploy.md` 增加入口；README 数据统计更新为 217 门 / 1,588,155 条 / 514MB。

### Turso 真机导入与 Worker 验证（2026-12-01）

- **实测环境**：Turso `aws-ap-southeast-1`，SQLite 3.47.0；`tokenize='trigram'` 可用（此前最大的未知项）。
- **导出**：`scripts/export_for_turso.py` 生成 3,359 个分片 / 193.2 MB，10 秒完成。
- **导入**：为跨境高延迟加了 `--batch`，把多条语句合并进一个 `/v2/pipeline`（默认 20，本次用 10），并支持 `TURSO_LIBSQL_URL` 自动转 `https://`。全量 1,588,155 行 + FTS 重建约 25 分钟；`courses` / `subtitles` / `subtitle_search` 行数一致。
- **检索验证**：`"线性代数"` 命中 173 条、`"特征值"` 命中 1,763 条；课程 + 字幕 + 来源统计与本地库一致。
- **Worker 本地验收**：`wrangler dev` 连真实 Turso，`/api/health`、`/api/search`、`/api/search_subtitles`、静态页全部通过；`wrangler deploy --dry-run` 通过（17 个静态资源）。
- **测试**：新增 `tests/test_turso_import.py`（批量、断点续传、UNIQUE 容错、错误中止），单测总数 114。

### Worker 线上部署（2026-12-01）

- **地址**：`https://guozhen-api.pans0ul.workers.dev`（Workers 免费档，`workers_dev` 开启、`preview_urls` 关闭）。
- **secrets**：`TURSO_URL` / `TURSO_TOKEN` 通过 `wrangler secret put` 写入，未进仓库。
- **线上验收**：`/api/health` 217 门 / 1,588,155 条；`/api/search?q=线性代数` 正常；`/api/search_subtitles?q=特征值` 0.6s；静态页 200；`/.env`、`/config.py`、`/api/account` 404。
- **性能**：统计与 FTS 命中改为并行请求，搜索从 1.8s 降到约 1.1–1.5s（本地经代理测）。
- **部署环境**：本机直连 Cloudflare 超时，需临时把 Clash 切到全局；已封装 `/tmp/opencode/clash_toggle.py` 并在部署后恢复 rule 模式。

### 边缘版 Agent 问答（1.6.0，2026-12-01）

- **原因**：边缘站点直接打开时，Agent 的 `POST /api/agent` 被只读 Worker 拦成 `405 该接口只支持 GET`；同时 `guozhen.kamaday.com` 已指向 HugeDomains，没有可用源站兜底。
- **实现**：新增 `workers/guozhen-api/src/agent.js`，复用 Turso 课程/字幕检索与 OpenRouter；话题判定、检索词、系统提示由 `scripts/export_agent_terms.py` 从 `server.py` 生成，避免两端漂移。
- **会话**：最近 8 条消息编码在 `conversation_id` 里，无状态、可跨实例；单条消息上限 1000 字。
- **模型**：默认 `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free`，备用 `particle-ai/particle-1:free`、`nvidia/nemotron-3-ultra-550b-a55b:free`；Baidu 免费模型上游 TPM 限流严重，已弃用为默认。`OPENROUTER_API_KEY` 用 Worker secret。
- **限流**：20 次/小时/IP，单实例内存近似；空检索结果会明确提示「暂未收录」，不编造课程名。
- **验收**：线上 `国学入门课程` 约 3.8s 返回「暂未收录」并给出相关方向；`讲个故事` 返回受限回复；`/api/health` 的 capabilities 增加 `agent`。
- **测试**：Worker 测试 14 个（新增话题限制、检索上下文、多轮、缺 Key、限流）；Python 单测保持 114 个。

### Agent 课程检索兜底 2 字片段（1.6.1，2026-12-01）

- **问题**：问「国学入门课程」时 Agent 回答「暂未收录」，但 `GET /api/search?q=国学` 有 22 门课。
  原因是课程检索只把整句和 `TAXONOMY` 学科词当 LIKE 条件，「国学」不在词表里，
  `%国学入门课程%` 命中 0 条。
- **修复**：学科词检索落空时，退回 2 字片段检索。片段先按停用词（`_AGENT_TERM_STOPWORDS`）
  打掩码，避免「学入」「门课」这类跨词片段误伤「伦理学入门」「投资学入门」。
- **两端同步**：`scripts/server.py` 的 `_agent_bigram_terms` 与
  `workers/guozhen-api/src/agent.js` 的 `bigramTerms` 行为一致。
- **验收**：线上「国学入门课程」返回《论语》导读、先秦儒家哲学等 3 门课；
  「推荐一门线性代数课程」仍返回 MIT 18.06 等正确结果，未被放宽后的检索带偏。
- **测试**：Python 117 个、Worker 15 个全通过（新增 3 个兜底用例）。

### OAuth 账户、评分与申请迁移到边缘（1.7.0，2026-12-02）

- **背景**：密码登录的 PBKDF2-SHA256 310,000 次迭代本机实测约 174ms，是 Workers 免费档
  10ms CPU 的 17 倍，账户一直无法迁移；`guozhen.kamaday.com` 失效后也没有源站兜底。
- **方案**：改用 OAuth（GitHub / Google）。服务端换 token，`client_secret` 只存在 Worker；
  第三方 `access_token` 不落库；会话 token 随机 32 字节，库里只存 SHA-256。
- **表结构**：新增 `oauth_identities(provider, subject, user_id, email, login, created_at)`，
  `users.password_hash` 对 OAuth 用户存空字符串，不重建 users 表。
- **老用户**：按已验证邮箱自动绑定（方案 2）；邮箱对不上则新建用户。
- **新接口**：`/api/auth/{github,google}/{start,callback}`、`/api/auth/logout`、
  `/api/account`、`POST /api/courses/<id>/rating`、`POST /api/apply`。
- **前端**：`/account` 的登录卡片在边缘版显示 OAuth 按钮，源站（`/api/health` 无
  `oauth_providers`）继续显示邮箱密码表单；未迁移的 Key/统计/MCP/审核面板自动隐藏。
- **验收**：本地 `wrangler dev` 连真实 Turso 跑通账户读取、评分写入、申请落库并已清理测试数据；
  线上 `openeduserver.kamaday.me` 的 `/api/health` 返回
  `oauth_providers: ["github","google"]`，两个 `/api/auth/<provider>/start` 都正确 302
  并带上 `redirect_uri=https://openeduserver.kamaday.me/api/auth/<provider>/callback`。
- **测试**：Worker 25 个（新增 OAuth 开始/回调/state 校验/账户/评分/申请 11 个），
  Python 117 个全通过。
- **登录卡片**：`/account` 先探测登录方式再渲染，探测期间显示「正在加载登录方式…」，
  不再先闪出邮箱表单；探测走新增的轻量接口 `GET /api/auth/providers`（不查 Turso），
  避免用 `/api/health`（要统计 150 万行字幕，实测 1.7s）。
- **运维**：两个早期测试账号（`pans0ul@163.comm` id=1、`pans0ul@163.com` id=2）已连同
  API Key / 会话 / OAuth 身份一并删除，备份在 `data/backups/`（已 gitignore）；下次 OAuth
  登录会按邮箱重新建号。

### 修复 OAuth 登录后仍显示登录页（1.7.1，2026-12-02）

- **根因**：回调同时要写「会话 cookie」和「清理 state cookie」，代码把两条 `Set-Cookie`
  用 `", "` 拼成一条。浏览器不解析逗号拼接的 `Set-Cookie`，导致整条被丢弃；
  数据库里会话行正常写入，但浏览器没有 cookie，`/api/account` 继续 401，
  表现就是「登录成功后又回到登录页」。
- **修复**：改用 `Headers.append("Set-Cookie", ...)` 逐条下发，并加回归测试断言
  `getSetCookie()` 返回两条。
- **微信登录（已放弃）**：曾实现 `wechat` provider（`qrconnect` + `appid` + `#wechat_redirect`），
  但微信「网站应用」需要企业主体认证，且通常要求域名 ICP 备案，当前 Cloudflare 域名不满足，
  已移除代码。
- **测试**：Worker 31 个（新增微信开始/回调/token 失败/供应商列表 4 个），Python 117 个全通过。

### 邮箱验证码登录（1.8.0，2026-12-02）

- **背景**：国内用户用不了 GitHub/Google，国内 OAuth（QQ/微博/微信/支付宝）又都要求
  ICP 备案，当前 Cloudflare 域名不满足；密码登录受 Workers 免费档 10ms CPU 限制。
  邮箱验证码是唯一同时覆盖国内与海外、且不需要备案的方案。
- **接口**：`POST /api/auth/email/start` 发 6 位码，`POST /api/auth/email/verify` 校验并签发会话。
- **安全**：码 10 分钟有效、最多 5 次尝试、同邮箱 60 秒冷却、同 IP 每小时 10 次；
  库里只存 `SHA-256(pepper:email:code)`，不存明文；用后写 `consumed_at`。
- **发信**：只走 HTTP API（Workers 无 SMTP），支持 `EMAIL_PROVIDER=resend|brevo`；
  未配置 `EMAIL_API_KEY/EMAIL_FROM` 时接口 503，登录卡片不显示该方式。
- **账号**：验证码登录按邮箱查找或新建用户，`password_hash` 存空字符串，与 OAuth 账号共用 `users` 表。
- **前端**：`/account` 在 OAuth 按钮下方显示「或使用邮箱验证码」，发送后切换为验证码输入 + 60 秒重发倒计时；
  源站没有 `/api/auth/providers`，继续显示邮箱密码表单。
- **测试**：Worker 35 个（新增邮箱验证码 8 个），Python 117 个全通过；
  真实 Turso 上验证了 `login_codes` 的建表、写入、attempts 自增与清理。
- **上线配置**：Resend，发件人 `login@mail-openEduServer.kamaday.me`；
  实测向 163 邮箱发信被正常接收（未拒收），60 秒冷却返回 429。
  同一邮箱若已有 GitHub/Google 账号，验证码登录会直接登录到那个账号，不会新建重复用户。

### API Key 管理与使用统计迁移到边缘（1.9.0，2026-12-02）

- **新增接口**：`POST /api/account/keys`（创建，返回一次性明文）、
  `POST /api/account/keys/<id>/revoke`（撤销）、`GET /api/account/usage?days=N`（1–90，默认 30）。
- **Key 语义与源站一致**：明文 `gzs_<43 字符>`，库里只存 SHA-256 与 12 位前缀；
  每人最多 10 个有效 Key，账户月度额度 1000 次共享，`qps=2`，`reset_at` 为下月 1 日；
  跨月读取账户时自动把过期 Key 的 `used_this_month` 清零。
- **Key 真正可用**：`/api/search`、`/api/search_subtitles`、`/api/agent` 仍允许匿名；
  带 `Authorization: Bearer gzs_...` 时校验 Key、QPS（实例内 1 秒滑窗）与账户额度，
  累加 `used_this_month` 并写入 `usage_events`，统计页因此有真实数据。
- **统计口径**：`totals` 按 `kind`（api / mcp / mcp_protocol）汇总，`by_capability`
  按接口分组，`daily` 按天拆分；`mcp_tool_count` 在边缘版固定 0（MCP 未迁移）。
- **UI**：`capabilities` 增加 `api_keys` / `usage`，账户页自动显示 Key 与统计面板；
  MCP 尚未迁移时隐藏「MCP 开通状态」列、概览卡片和相关快速开始步骤，避免空弹窗。
- **测试**：Worker 45 个（新增 10 个覆盖创建/上限/撤销/统计/Key 鉴权/额度），
  Python 117 个全通过。

### MCP 与 A2A 迁移到边缘（1.10.0，2026-12-02）

- **MCP**：新增 `POST /ai-mcp/streamable/mcp`，实现 JSON-RPC 2.0 的
  `initialize` / `notifications/*` / `ping` / `tools/list` / `tools/call`，支持批量请求。
  8 个工具与源站一致，工具元数据抽到 `src/mcp-tools.js`，账户页与 A2A 名片共用。
- **无状态会话**：边缘版不签发 `Mcp-Session-Id`，每个请求独立校验 `x-api-key`；
  客户端带来的旧 session 头忽略。避免了 Worker 无法共享长连接状态的问题。
- **鉴权与计费**：MCP 校验 Key 的能力开关、QPS 与账户额度；`initialize` /
  `tools/list` / 通知记 `mcp_protocol`，`tools/call` 扣 1 次并记 `mcp`。
- **A2A**：新增公开的 Agent 名片 `/.well-known/agent.json`（兼容 `agent-card.json`），
  以及需要 `x-api-key` 的 `POST /a2a`（JSON-RPC `message/send`）和旧版
  `POST /a2a/tasks/send`；返回 `kind=task` 的文本 + 结构化课程数据。
- **账户**：`capabilities` 增加 `mcp`，`/api/account` 返回 MCP 地址与工具列表；
  新增 `POST /api/account/keys/<id>/mcp` 管理每个 Key 的能力，未知能力返回 400。
- **工具实现**：新增 `src/catalog.js`（课程/字幕/覆盖/平台/推荐查询）与
  `src/taxonomy.js`（由根目录 `taxonomy.py` 生成），Agent 问答复用
  `answerCourseQuestion()`，与 `/api/agent` 共用检索与模型调用。
- **有意的差异**：边缘版字幕检索要求 ≥3 个字符（trigram 索引），1–2 字直接返回
  工具错误，避免 159 万行全表扫描打光 Turso 免费额度。
- **测试**：Worker 63 个（新增 18 个覆盖 MCP 协议、工具鉴权/计费、A2A 名片与任务、
  Key 能力管理），Python 117 个全通过。

### 申请审核后台迁移到边缘（1.11.0，2026-12-02）

- **新增接口**：`GET /api/admin/applications?status=`（最多 200 条 + 状态计数）、
  `POST /api/admin/applications/<id>`（`approved` / `rejected`，可带 `note`）。
- **权限**：只有 `ADMIN_EMAILS`（逗号分隔，Worker secret）里的账号能访问；
  未登录返回 401，非管理员返回 403。`/api/account` 的 `is_admin` 与
  `capabilities`（新增 `admin`）同步调整，前端「申请审核」面板自动出现。
- **邮件通知**：复用已有 Resend/Brevo HTTP 发信，把 `mailer.js` 抽成通用
  `sendMail()`（登录验证码与审核结果共用）。未配置发信时只更新状态、
  返回 `email.sent=false`；发信失败也不影响审批结果。
- **前端**：管理面板原本就存在于 `account.html` / `account.js`，这次只改了
  「配置了 SMTP」的文案；通过/驳回、计数、刷新均复用原有逻辑。
- **上线配置**：Worker secret `ADMIN_EMAILS=idvdpans0ul@163.com`。
- **测试**：Worker 70 个（新增 7 个覆盖列表、计数、通过/驳回、邮件成功/失败、
  非管理员与非法参数），Python 117 个全通过。

### 个人/企业套餐落地（1.12.0，2026-12-02）

- **数据模型**：`users.account_type` / `users.plan` 保存账号套餐，
  `access_applications.user_id` 绑定申请与账号；迁移脚本
  `python3 scripts/migrate_plans_turso.py`（幂等，已执行）。
- **统一权益**：新增 `src/plans.js`，四档套餐分别定义额度、QPS、Key 上限：
  个人免费 1,000 / 2 / 10，企业免费 10,000 / 10 / 50，
  企业专业 100,000 / 20 / 100，企业旗舰 1,000,000 / 50 / 500。
- **执行点**：创建 Key 使用套餐额度/QPS/Key 上限；账户用量与 MCP/A2A 的额度
  检查读取 Key 所属账号的套餐，不再写死 1,000。
- **审批联动**：管理员通过申请时把套餐写回 `users` 和该账号现有有效 Key，
  支持在请求里用 `plan` 覆盖；申请提交时若已登录会写入 `user_id`。
- **先申请后注册**：首次登录时 `users.js` 会自动补发已通过且未绑定的申请套餐，
  并回填 `user_id`；已有非默认套餐的账号不会被旧申请覆盖。
- **前端**：账户概览新增「套餐」一行，显示套餐名与个人/企业类型；额度条读取套餐额度。
- **测试**：Worker 78 个（新增 8 个覆盖套餐额度/QPS/Key 上限、额度校验、
  审批写回、登录补发与不覆盖），Python 117 个全通过。

### B站分P跳转、申请回执与发布文档（1.13.0，2026-12-02）

- **B站分P映射**：新增 `course_videos(course_id,video_id,page_index,part_title)`，
  `ingest_bilibili.py` 抓取时自动写入；旧库用 `scripts/backfill_bilibili_parts.py`
  补齐，本次本地补齐 56 门课程 / 3,011 个分P。
- **跳转链接**：字幕检索结果新增 `video_url` / `page_index` / `part_title`；
  B站多分P自动拼 `?p=N`，前端字幕区、Agent 引用、MCP、A2A 全部改用 `video_url`。
  没有映射时回退课程根链接，不影响旧数据。
- **申请接入回执**：边缘版 `POST /api/apply` 返回 `app_id`（`last_insert_rowid()`），
  前端成功页不再显示 `#undefined`；邮件提示区分「已配置、待审核通知」与「未配置」。
- **域名统一**：`terms.html` / `privacy.html` / `robots.txt` / `sitemap.xml`、
  `README.md`、`doc/deploy.md`、`.env.example`、`deploy/nginx.conf.example`
  与测试里的 `guozhen.kamaday.com` 统一为 `openeduserver.kamaday.me`；
  `doc/dev_log.md` 的历史记录保留原域名。
- **贡献流程**：新增 `CONTRIBUTING.md` 与 `.github/pull_request_template.md`，
  补充免费课程、授权、时间戳、多分P、JSONL 字段和 PR 验收规则。
- **合作材料**：新增 `doc/partnership.md`，列出当前指标、资源缺口、合作方式、
  边界和接入流程。
- **发布与运维**：新增 `doc/release.md`（备份、迁移顺序、部署、验收、回滚、监控）
  与 `scripts/check_health.py`（cron / 外部监控可调用）；Turso 备份使用
  `turso db shell <db> .dump`。
- **数据同步**：`scripts/export_for_turso.py` 导出 `course_videos`；
  `scripts/sync_video_parts_turso.py` 可幂等建表并只同步分P映射，
  避免为一次字段变更重导 159 万行字幕。
- **发布**：先用 `scripts/backup_turso.py` 备份 schema 与账户/课程/申请等小表
  （238 行，跳过未改动的 159 万行字幕）；`sync_video_parts_turso.py` 在 Turso
  建 `course_videos` 并写入 3,011 条映射；`wrangler deploy` 发布 1.13.0。
- **线上验收**：`/api/health` 返回 1.13.0 / 217 门 / 1,588,155 条；
  `q=哈喽大家好` 返回 `video_url=...?p=15`；`/terms`、`/robots.txt`、`/sitemap.xml`
  已使用 `openeduserver.kamaday.me`；`agent.json` 的 `url` 与版本同步；
  `POST /api/apply` 实测返回 `app_id=9`，测试申请已删除。
- **测试**：Python 126 个、Worker 79 个、E2E 40 项全通过。

### 申请提交即时通知与成功页修复（1.13.1，2026-12-02）

- **成功页初始可见**：`#applySuccess` 只有 `hidden` class，但 CSS 里没有对应规则，
  打开弹窗时“申请已提交”会直接显示在表单下方。新增 `#applySuccess.hidden{display:none}`，
  并补 `tests/test_apply_ui.py` 防止回归。
- **提交后立即发信**：边缘版 `POST /api/apply` 入库后调用 `notifyApplication()`：
  给申请人发确认回执，给 `APPLY_NOTIFY_EMAIL`（未配置时退回 `ADMIN_EMAILS`）发新申请通知；
  管理员邮件带 `reply_to`，可直接回复申请人。发信失败不影响申请入库。
- **返回结果**：`email` 现在同时返回 `configured` / `applicant_sent` / `admin_sent`；
  成功页按实际发信结果提示，不再误报“未发送”。
- **发布**：线上 1.13.1（Version ID `01e0c826-a4d2-417a-8971-178b73c247f2`）。
- **线上验收**：提交测试申请返回 `app_id=10`、
  `email={configured:true,applicant_sent:true,admin_sent:true}`；
  申请人和管理员均收到邮件，测试记录已删除。
- **测试**：Python 128 个、Worker 81 个全通过。

# mvp progress -- 20261202
仍然影响 MVP 的问题
                                                                                                                                                                                 MCP
     ┌────────┬───────────────────────────────┬───────────────────────────────────────────────────────────────────┬─────────────────────────────────────────────────────────┐    • cloudbase                 Connected
     │ 优先级 │ 缺口                          │ 现状                                                              │ 影响                                                    │
     ├────────┼───────────────────────────────┼───────────────────────────────────────────────────────────────────┼─────────────────────────────────────────────────────────┤
     │ P1     │ 2 字中文字幕检索不可用        │ 线上实测 数学、心理、线性 都返回 0 条 + “至少 3 个字符”；课程搜索 │ 用户最常输入的中文学科词查不到字幕，这是目前最大的体验  │
     │        │                               │ 正常                                                              │ 缺口                                                    │
     ├────────┼───────────────────────────────┼───────────────────────────────────────────────────────────────────┼─────────────────────────────────────────────────────────┤
     │ P1     │ B站失效视频 / 分P变更没有检测 │ course_videos 已补 3,011 个分P，但没有可用性检查；视频下架或分P调 │ 时间戳跳转可能 404，影响“点击直达”的核心卖点            │
     │        │                               │ 整后链接会失效                                                    │                                                         │
     ├────────┼───────────────────────────────┼───────────────────────────────────────────────────────────────────┼─────────────────────────────────────────────────────────┤
     │ P1     │ 新申请没有通知管理员  (解决)        │ 边缘版 /api/apply 只入库；只有审批通过/驳回时才发邮件             │ 管理员必须主动登录后台看申请，容易漏审                  │
     ├────────┼───────────────────────────────┼───────────────────────────────────────────────────────────────────┼─────────────────────────────────────────────────────────┤
     │ P2     │ 可检索字幕覆盖不足            │ 217 门课程中只有 80 门有字幕：B站 55/56，YouTube 25/81，网易公开  │ 63% 的课程只能看目录，不能全文检索                      │
     │        │                               │ 课 80 门只有元数据                                                │                                                         │
     ├────────┼───────────────────────────────┼───────────────────────────────────────────────────────────────────┼─────────────────────────────────────────────────────────┤
     │ P2     │ 二级学科深度不足              │ 27 个二级学科不足 3 门课程                                        │ 按 mvp_course_taxonomy_draft.md 的“初步覆盖”标准仍未达  │
     │        │                               │                                                                   │ 标                                                      │
     ├────────┼───────────────────────────────┼───────────────────────────────────────────────────────────────────┼─────────────────────────────────────────────────────────┤
     │ P2     │ 平台评分为 0                  │ 217 门课程都没有平台评分，只有站内用户评分                        │ “真实平台评分”这个卖点目前没有数据支撑                  │
     ├────────┼───────────────────────────────┼───────────────────────────────────────────────────────────────────┼─────────────────────────────────────────────────────────┤
     │ P2     │ 监控/备份未自动化             │ check_health.py、backup_turso.py 已就绪，但没有 cron / 外部告     │ 线上故障、额度耗尽、数据异常不能第一时间发现            │
     │        │                               │ 警；本次备份是手工执行                                            │                                                         │
     ├────────┼───────────────────────────────┼───────────────────────────────────────────────────────────────────┼─────────────────────────────────────────────────────────┤
     │ P3     │ 合作机会仍为 0                │ doc/partnership.md 已写好，但没有实际合作方或洽谈记录             │ 七项目标中唯一完全没有落地的一项                        │
     ├────────┼───────────────────────────────┼───────────────────────────────────────────────────────────────────┼─────────────────────────────────────────────────────────┤
     │ P3     │ 法务条款未审核                │ /terms、/privacy 已更新域名，但内容仍是模板                       │ 对外正式运营前需要法务确认                              │
     ├────────┼───────────────────────────────┼───────────────────────────────────────────────────────────────────┼─────────────────────────────────────────────────────────┤
     │ P3     │ Agent 质量/延迟不稳定         │ 依赖免费 OpenRouter 模型，实测 3–5 秒，存在 429 风险              │ 演示可用，规模化体验不稳定；缺评测集                    │
     ├────────┼───────────────────────────────┼───────────────────────────────────────────────────────────────────┼─────────────────────────────────────────────────────────┤
     │ P3     │ 源站与边缘版行为不一致        │ 源站 _account_quota() 仍写死 1000，申请不绑定 user_id；边缘版已按 │ 如果继续支持源站自部署，套餐/额度行为会对不上           │
     │        │                               │ 套餐执行                                                          │                                                         │
     └────────┴───────────────────────────────┴───────────────────────────────────────────────────────────────────┴─────────────────────────────────────────────────────────┘

### B站课程可用性与分P变动检测（schema v4，2026-12-03）

- **检测脚本**：新增 `scripts/check_bilibili_availability.py`。调用 B站 `view`
  接口，把 `-404 / 62002` 判为 `missing`，`-403 / 62004 / 62012` 和 `state != 0`
  判为 `private`，其余异常码保持 `unknown`；正常时对比本地分P，补新分P并标记消失分P。
- **数据结构**：`courses` 增加 `availability` / `availability_checked_at` /
  `availability_detail`，`course_videos` 增加 `available`（`SCHEMA_VERSION = 4`）。
  检测只写标记，不删除字幕。
- **检索过滤**：源站与边缘 Worker 的课程搜索、字幕搜索、Agent 检索都会跳过
  `missing` / `private` 课程和 `available=0` 的分P。
- **同步**：`scripts/sync_video_parts_turso.py` 增加远端补列、可用性同步和
  B站来源摘要；测试申请与分P同步仍幂等。
- **测试**：新增 `tests/test_bilibili_availability.py`，Worker 增加可用性过滤用例；
  Python 149 个、Worker 83 个通过。
- **发布**：Turso 已补列并同步（56 门 `ok`、3,011 个分P `available=1`）；
  Worker `1.14.0`（Version ID `5f6bec8d-1cc4-4b24-b25c-3932041a7685`），
  `/api/health` 与课程/字幕搜索已验证。首次全量检测 56 门全部可用、分P无变化。

### Turso 结构迁移版本化（2026-12-04）

- **迁移器**：新增 `scripts/migrate_turso.py`，从 `migrations/turso/` 读取
  `0001`~`0004`，按版本号顺序执行；已应用版本记录在 `schema_migrations`
  台账表，重复运行自动跳过。
- **事务**：每个版本在同一个连接上 `BEGIN` + 语句 + `COMMIT`；用 Turso
  pipeline 的 `baton` 保持连接，任意语句失败改为 `ROLLBACK`，不留半成品。
  `--dry-run` 用同样的语句试跑后回滚，线上库不被修改。
- **幂等**：SQLite 没有 `ADD COLUMN IF NOT EXISTS`，迁移器会先读
  `PRAGMA table_info`，跳过已存在的列，旧库和新库共用同一份文件。
- **防漂移**：台账记录文件 SHA-256，修改已应用的迁移会被拒绝执行，只能新增版本。
- **环境变量**：读 `TURSO_LIBSQL_URL` / `TURSO_URL` 与 `TURSO_TOKEN`，缺失时回退 `.env`，
  为后续在 CI 里执行做准备。
- **取代旧脚本**：`migrate_plans_turso.py` / `migrate_oauth_turso.py` /
  `migrate_email_login_turso.py` 的内容拆成 `0001`~`0003`，旧脚本仅保留兼容。
- **测试**：新增 `tests/test_migrate_turso.py`（24 个用例，覆盖 SQL 拆分、
  文件校验、跳过逻辑、类型化参数、事务提交/回滚、checksum 漂移）。
- **线上验证**：先 `--dry-run` 确认 4 个版本可执行且全部回滚；随后 `--apply`
  写入台账，`--status` 显示 4 个版本已应用，再跑 `--dry-run` 提示“没有待执行的迁移”。
  损坏语句与篡改文件两个用例都返回非零并保持库结构不变。
- **CI 集成**：`deploy.yml` 改为 测试 → 检查 Turso 凭据 → 备份（artifact 保留 14 天）
  → `--dry-run` → `--apply` → `build:assets` → `wrangler deploy` → 健康检查。
  缺少 `TURSO_LIBSQL_URL` / `TURSO_TOKEN` 时直接失败，避免新代码跑在旧结构上。

### CI/CD 部署链路收敛（2026-12-04）

- **job 条件**：移除 deploy job 级 `if: vars.CLOUDFLARE_ACCOUNT_ID != ''`。
  job 级 `if` 在 environment 绑定之前求值，读不到 environment 变量，导致配置齐全时
  deploy 仍被跳过；改为在 job 内检查 Turso 凭据，缺失时显式失败。
- **令牌清洗**：新增 `scripts/turso_credentials.py`，去掉 `TURSO_TOKEN` 的包裹引号、
  首尾和内部空白/控制字符，并校验剩余字符是合法 JWT/base64url 可见 ASCII。
  `backup_turso.py`、`migrate_turso.py`、两个同步脚本、`turso_import.py` 和旧迁移脚本
  统一接入。CI 备份不再因 `ValueError: Invalid header value` 失败。
- **Cloudflare Git 自动部署**：发现同一 Worker 还连着 Cloudflare Workers Builds，
  push 后会额外生成 assets-only 版本（无 `fetch` handler、无 bindings），
  覆盖 Worker 并清空 secrets。已在 Dashboard 断开，并在 `doc/deploy.md`、
  `doc/release.md`、README 中增加警告。
- **验证**：push run `47429341974` 全绿（测试 → 备份 → 迁移 → 构建 → 部署 → 健康检查）；
  `/api/health` 返回 217 门课 / 1,627,148 条字幕，11 个 Worker secrets 保留；
  搜索、字幕搜索、OAuth providers 正常。
- **文档**：README / README.en / partnership / turso / api / release / deploy /
  worker README 同步更新当前统计、CI 流程和 Git 自动部署冲突说明。
