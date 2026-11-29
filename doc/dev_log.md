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
| MCP manifest | `GET /mcp/manifest.json` | Model Context Protocol 工具描述 |
| MCP OpenAPI | `GET /mcp/openapi.json` | OpenAPI 3.0 规范 |
| MCP 调用 | `POST /mcp/call` | 统一工具调用入口 |
| A2A Agent Card | `GET /.well-known/agent.json` | Google A2A 协议 Agent 描述 |
| A2A Task | `POST /a2a/tasks/send` | Google A2A 任务执行端点 |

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
- [ ] 接入 YouTube 公开课字幕（`scripts/ingest_youtube.py`）
- [ ] 部署到公网服务器
- [ ] 实现 API Key 鉴权和额度计数中间件
- [ ] 申请接入审核后台（管理界面）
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
| MCP 服务 | 有 manifest、OpenAPI 描述及自定义 `/mcp/call` HTTP 入口；尚未验证标准 MCP 客户端兼容性 | 在本地用 MCP 客户端完成工具发现和工具调用测试，必要时补齐标准 transport |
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
