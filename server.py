#!/usr/bin/env python3
"""
openCoursesServer — 公开课索引服务
REST API + MCP (Model Context Protocol) + A2A (Google Agent-to-Agent) + LLM Agent 问答
"""
import json
import os
import sqlite3
import sys
import traceback
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent

# ── 加载 .env ─────────────────────────────────────────────────────────────
def _load_env():
    for env_file in [ROOT / ".env", ROOT / "config.py"]:
        if env_file.suffix == ".env" and env_file.exists():
            with open(env_file, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k, v = k.strip(), v.strip()
                    if k and v and k not in os.environ:
                        os.environ[k] = v

_load_env()

try:
    import config as cfg
except ImportError:
    class cfg:
        DB_PATH = Path(os.environ.get("OPENCOURSESSERVER_DB", ROOT / "data" / "courses.sqlite3"))
        HOST = os.environ.get("OPENCOURSESSERVER_HOST", "0.0.0.0")
        PORT = int(os.environ.get("OPENCOURSESSERVER_PORT", "8000"))
        OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
        OPENAI_BASE_URL = "https://api.openai.com/v1"
        OPENAI_MODEL = "gpt-4o-mini"
        ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
        ANTHROPIC_MODEL = "claude-3-5-haiku-20241022"
        GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
        GEMINI_MODEL = "gemini-1.5-flash"
        ZHIPU_API_KEY = os.environ.get("ZHIPU_API_KEY", "")
        QWEN_API_KEY = os.environ.get("QWEN_API_KEY", "")
        QWEN_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
        MOONSHOT_API_KEY = os.environ.get("MOONSHOT_API_KEY", "")
        DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
        LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "auto")
        PLAN_FREE_PERSONAL = 1_000
        PLAN_FREE_ENTERPRISE = 10_000

DB_PATH = cfg.DB_PATH

# ── 数据库 ────────────────────────────────────────────────────────────────
def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS courses (
            id TEXT PRIMARY KEY,
            platform TEXT NOT NULL,
            title TEXT NOT NULL,
            teacher TEXT DEFAULT '',
            institution TEXT DEFAULT '',
            category TEXT DEFAULT '',
            url TEXT NOT NULL,
            source_url TEXT DEFAULT '',
            summary TEXT DEFAULT '',
            cover_url TEXT DEFAULT '',
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS courses_platform ON courses(platform);
        CREATE INDEX IF NOT EXISTS courses_title ON courses(title);
        CREATE TABLE IF NOT EXISTS subtitles (
            id INTEGER PRIMARY KEY,
            course_id TEXT NOT NULL,
            video_id TEXT DEFAULT '',
            text TEXT NOT NULL,
            start_ms INTEGER NOT NULL,
            end_ms INTEGER DEFAULT 0,
            source_url TEXT DEFAULT '',
            FOREIGN KEY(course_id) REFERENCES courses(id)
        );
        CREATE INDEX IF NOT EXISTS subtitles_course ON subtitles(course_id,start_ms);
        CREATE VIRTUAL TABLE IF NOT EXISTS subtitle_search USING fts5(
            text,course_id UNINDEXED,video_id UNINDEXED,start_ms UNINDEXED,end_ms UNINDEXED,
            tokenize='trigram'
        );
        CREATE TABLE IF NOT EXISTS sources (
            id TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            status TEXT NOT NULL,
            last_sync TEXT DEFAULT '',
            detail TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS access_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT NOT NULL,
            name TEXT NOT NULL,
            contact TEXT NOT NULL,
            platform TEXT DEFAULT '',
            api_endpoint TEXT DEFAULT '',
            description TEXT DEFAULT '',
            plan TEXT DEFAULT 'free',
            status TEXT DEFAULT 'pending',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS api_keys (
            key TEXT PRIMARY KEY,
            app_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            quota_monthly INTEGER NOT NULL,
            used_this_month INTEGER DEFAULT 0,
            reset_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(app_id) REFERENCES access_applications(id)
        );
        INSERT OR IGNORE INTO sources(id,label,status,detail) VALUES
            ('bilibili','B站公开课','authorization_required','需设置 BILIBILI_SESSDATA'),
            ('youtube','YouTube','authorization_required','需设置 YOUTUBE_API_KEY'),
            ('open163','网易公开课','pending','待接入'),
            ('icourse163','中国大学MOOC','authorization_required','需平台凭据'),
            ('xuetangx','学堂在线','authorization_required','需平台授权');
    """)
    # 迁移：旧表没有 cover_url 列时自动添加
    cols = [r[1] for r in db.execute("PRAGMA table_info(courses)")]
    if "cover_url" not in cols:
        db.execute("ALTER TABLE courses ADD COLUMN cover_url TEXT DEFAULT ''")
    return db


def timestamp(ms):
    sec = max(0, int(ms or 0) // 1000)
    return f"{sec // 3600:02d}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"


# ── 搜索 ──────────────────────────────────────────────────────────────────
def search(db, query="", category="", platform="", limit=200):
    sql = "SELECT DISTINCT c.* FROM courses c"
    values = []
    if query:
        sql += (" LEFT JOIN subtitles s ON s.course_id=c.id"
                " WHERE (c.title LIKE ? OR c.teacher LIKE ? OR c.institution LIKE ?"
                " OR c.category LIKE ? OR c.summary LIKE ? OR s.text LIKE ?)")
        values.extend([f"%{query}%"] * 6)
    else:
        sql += " WHERE 1=1"
    if category and category != "全部":
        sql += " AND c.category LIKE ?"
        values.append(f"%{category}%")
    if platform:
        sql += " AND c.platform=?"
        values.append(platform)
    sql += " ORDER BY c.updated_at DESC, c.title LIMIT ?"
    values.append(max(1, min(int(limit), 500)))
    rows = [dict(r) for r in db.execute(sql, values)]
    for row in rows:
        row["hits"] = []
        if query and len(query) >= 3:
            try:
                hits = db.execute(
                    """SELECT text,start_ms FROM subtitle_search
                       WHERE subtitle_search MATCH ? AND course_id=? LIMIT 4""",
                    (f'"{query.replace(chr(34), chr(34)*2)}"', row["id"])
                ).fetchall()
                row["hits"] = [[timestamp(h["start_ms"]), h["text"]] for h in hits]
            except sqlite3.OperationalError:
                pass
    return rows


def search_subtitles(db, query, limit=100):
    if not query:
        return []
    if len(query) >= 3:
        try:
            rows = db.execute(
                """SELECT c.title AS course_title, c.platform, c.url AS course_url,
                          c.cover_url, f.video_id, f.text, f.start_ms, f.end_ms
                   FROM subtitle_search f
                   JOIN courses c ON c.id=f.course_id
                   WHERE subtitle_search MATCH ? ORDER BY c.title LIMIT ?""",
                (f'"{query.replace(chr(34), chr(34)*2)}"', max(1, min(int(limit), 500)))
            ).fetchall()
        except sqlite3.OperationalError:
            rows = []
    else:
        rows = db.execute(
            """SELECT c.title AS course_title, c.platform, c.url AS course_url,
                      c.cover_url, s.video_id, s.text, s.start_ms, s.end_ms
               FROM subtitles s JOIN courses c ON c.id=s.course_id
               WHERE instr(s.text,?)>0 ORDER BY c.title LIMIT ?""",
            (query, max(1, min(int(limit), 500)))
        ).fetchall()
    return [{**dict(r), "time": timestamp(r["start_ms"])} for r in rows]


# ── LLM Agent ─────────────────────────────────────────────────────────────
def _pick_provider():
    """按配置自动选择第一个有 API Key 的 LLM 提供商"""
    if cfg.LLM_PROVIDER != "auto":
        return cfg.LLM_PROVIDER
    for provider, key in [
        ("openai",    cfg.OPENAI_API_KEY),
        ("anthropic", cfg.ANTHROPIC_API_KEY),
        ("gemini",    cfg.GEMINI_API_KEY),
        ("deepseek",  cfg.DEEPSEEK_API_KEY),
        ("moonshot",  cfg.MOONSHOT_API_KEY),
        ("qwen",      cfg.QWEN_API_KEY),
        ("zhipu",     cfg.ZHIPU_API_KEY),
    ]:
        if key:
            return provider
    return None


def _call_openai_compat(base_url, api_key, model, messages):
    """调用 OpenAI 兼容接口（OpenAI/DeepSeek/Moonshot/Qwen/Zhipu）"""
    payload = json.dumps({"model": model, "messages": messages, "max_tokens": 1024}).encode()
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode())
    return data["choices"][0]["message"]["content"]


def _call_anthropic(api_key, model, messages):
    system_msg = next((m["content"] for m in messages if m["role"] == "system"), "")
    user_msgs  = [m for m in messages if m["role"] != "system"]
    payload = json.dumps({
        "model": model, "max_tokens": 1024,
        "system": system_msg,
        "messages": user_msgs,
    }).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode())
    return data["content"][0]["text"]


def _call_gemini(api_key, model, messages):
    # 转换为 Gemini 格式
    contents = []
    for m in messages:
        if m["role"] == "system":
            contents.append({"role": "user", "parts": [{"text": m["content"]}]})
            contents.append({"role": "model", "parts": [{"text": "好的，我明白了。"}]})
        elif m["role"] == "user":
            contents.append({"role": "user", "parts": [{"text": m["content"]}]})
        else:
            contents.append({"role": "model", "parts": [{"text": m["content"]}]})
    payload = json.dumps({"contents": contents}).encode()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode())
    return data["candidates"][0]["content"]["parts"][0]["text"]


def agent_chat(user_message, search_context=""):
    """调用 LLM，结合课程检索结果回答用户问题"""
    provider = _pick_provider()
    if not provider:
        return None, "未配置 LLM API Key，请在 config.py 中填入至少一个 LLM 提供商的 Key。"

    system_prompt = """你是 openCourses 公开课助手，帮助用户发现和了解优质公开课程。
你可以：
- 根据用户兴趣推荐课程
- 解释课程内容和难度
- 帮助用户选择适合自己的课程
- 回答关于课程平台、学习方法的问题

请用中文回答，简洁友好。如果检索到了相关课程，请结合课程信息回答。"""

    user_content = user_message
    if search_context:
        user_content = f"用户问题：{user_message}\n\n相关课程检索结果：\n{search_context}"

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user",   "content": user_content},
    ]

    try:
        if provider == "anthropic":
            reply = _call_anthropic(cfg.ANTHROPIC_API_KEY, cfg.ANTHROPIC_MODEL, messages)
        elif provider == "gemini":
            reply = _call_gemini(cfg.GEMINI_API_KEY, cfg.GEMINI_MODEL, messages)
        elif provider == "qwen":
            reply = _call_openai_compat(cfg.QWEN_BASE_URL, cfg.QWEN_API_KEY, "qwen-plus", messages)
        elif provider == "deepseek":
            reply = _call_openai_compat("https://api.deepseek.com/v1", cfg.DEEPSEEK_API_KEY, "deepseek-chat", messages)
        elif provider == "moonshot":
            reply = _call_openai_compat("https://api.moonshot.cn/v1", cfg.MOONSHOT_API_KEY, "moonshot-v1-8k", messages)
        elif provider == "zhipu":
            reply = _call_openai_compat("https://open.bigmodel.cn/api/paas/v4", cfg.ZHIPU_API_KEY, "glm-4-flash", messages)
        else:  # openai / default
            reply = _call_openai_compat(cfg.OPENAI_BASE_URL, cfg.OPENAI_API_KEY, cfg.OPENAI_MODEL, messages)
        return provider, reply
    except Exception as e:
        return provider, f"LLM 调用失败（{provider}）：{e}"


# ── 申请接入 ──────────────────────────────────────────────────────────────
PLANS = {
    "personal_free":    {"label": "个人免费版", "type": "personal",   "quota": cfg.PLAN_FREE_PERSONAL,  "price": 0},
    "enterprise_free":  {"label": "企业免费版", "type": "enterprise", "quota": cfg.PLAN_FREE_ENTERPRISE, "price": 0},
    "enterprise_pro":   {"label": "企业专业版", "type": "enterprise", "quota": 100_000,                 "price": 299},
    "enterprise_scale": {"label": "企业旗舰版", "type": "enterprise", "quota": 1_000_000,               "price": 999},
}


def submit_application(db, data):
    app_type    = data.get("type", "personal")
    name        = (data.get("name") or "").strip()
    contact     = (data.get("contact") or "").strip()
    platform    = (data.get("platform") or "").strip()
    api_endpoint= (data.get("api_endpoint") or "").strip()
    description = (data.get("description") or "").strip()
    plan        = data.get("plan", "personal_free")

    if not name or not contact:
        return None, "name 和 contact 为必填项"
    if plan not in PLANS:
        return None, f"plan 无效，可选值：{list(PLANS.keys())}"
    if app_type == "personal" and "enterprise" in plan:
        return None, "个人申请不能选择企业套餐"

    now = datetime.now(timezone.utc).isoformat()
    cur = db.execute(
        """INSERT INTO access_applications(type,name,contact,platform,api_endpoint,description,plan,status,created_at)
           VALUES(?,?,?,?,?,?,?,'pending',?)""",
        (app_type, name, contact, platform, api_endpoint, description, plan, now)
    )
    app_id = cur.lastrowid
    return app_id, None


# ── MCP (Model Context Protocol) ─────────────────────────────────────────
MCP_MANIFEST = {
    "schema_version": "v1",
    "name_for_human": "openCourses 公开课索引",
    "name_for_model": "opencourses",
    "description_for_human": "搜索公开课课程和视频字幕，获取时间戳跳转链接",
    "description_for_model": "Search open courses and timestamped subtitles across platforms like Bilibili and YouTube. Returns course metadata and subtitle segments with video timestamps.",
    "auth": {"type": "none"},
    "api": {"type": "openapi", "url": "/mcp/openapi.json"},
    "tools": [
        {
            "name": "search_courses",
            "description": "按关键词搜索公开课程，返回课程标题、平台、链接、封面",
            "parameters": {
                "type": "object",
                "properties": {
                    "query":    {"type": "string",  "description": "搜索关键词"},
                    "category": {"type": "string",  "description": "课程分类，如计算机、数学科学、经管"},
                    "limit":    {"type": "integer", "description": "返回数量，默认20，最大50"},
                },
                "required": ["query"]
            }
        },
        {
            "name": "search_subtitles",
            "description": "在视频字幕里全文检索，返回命中片段、对应时间戳和课程跳转链接",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string",  "description": "要在字幕里搜索的关键词"},
                    "limit": {"type": "integer", "description": "返回数量，默认20，最大50"},
                },
                "required": ["query"]
            }
        },
        {
            "name": "ask_agent",
            "description": "向 AI 助手咨询公开课推荐和学习建议",
            "parameters": {
                "type": "object",
                "properties": {
                    "message": {"type": "string", "description": "用户问题"},
                },
                "required": ["message"]
            }
        }
    ]
}

MCP_OPENAPI = {
    "openapi": "3.0.0",
    "info": {"title": "openCourses API", "version": "1.0.0"},
    "paths": {
        "/api/search": {
            "get": {
                "operationId": "search_courses",
                "summary": "搜索课程",
                "parameters": [
                    {"name": "q",        "in": "query", "schema": {"type": "string"}},
                    {"name": "category", "in": "query", "schema": {"type": "string"}},
                    {"name": "limit",    "in": "query", "schema": {"type": "integer"}},
                ]
            }
        },
        "/api/search_subtitles": {
            "get": {
                "operationId": "search_subtitles",
                "summary": "搜索字幕",
                "parameters": [
                    {"name": "q",     "in": "query", "schema": {"type": "string"}},
                    {"name": "limit", "in": "query", "schema": {"type": "integer"}},
                ]
            }
        },
        "/api/agent": {
            "post": {
                "operationId": "ask_agent",
                "summary": "AI 课程咨询",
                "requestBody": {
                    "content": {"application/json": {"schema": {
                        "type": "object",
                        "properties": {"message": {"type": "string"}},
                        "required": ["message"]
                    }}}
                }
            }
        }
    }
}

# ── A2A (Google Agent-to-Agent Protocol) ─────────────────────────────────
A2A_AGENT_CARD = {
    "name": "openCourses Agent",
    "description": "公开课索引 Agent，可搜索课程、检索字幕时间戳、提供学习建议",
    "url": "",          # 运行时动态填入
    "version": "1.0.0",
    "capabilities": {
        "streaming": False,
        "pushNotifications": False,
    },
    "skills": [
        {
            "id": "search_courses",
            "name": "搜索公开课",
            "description": "按关键词搜索公开课程",
            "tags": ["courses", "education", "search"],
            "examples": ["搜索线性代数课程", "有哪些机器学习公开课"],
            "inputModes":  ["text"],
            "outputModes": ["text", "data"],
        },
        {
            "id": "search_subtitles",
            "name": "字幕时间戳检索",
            "description": "在视频字幕里检索关键词，返回视频时间戳",
            "tags": ["subtitles", "timestamps", "video"],
            "examples": ["在字幕里找特征向量", "哪个视频讲了梯度下降"],
            "inputModes":  ["text"],
            "outputModes": ["text", "data"],
        },
        {
            "id": "recommend",
            "name": "课程推荐",
            "description": "根据学习目标推荐合适的公开课",
            "tags": ["recommendation", "education"],
            "examples": ["我想学Python，推荐什么课", "零基础学线性代数推荐哪门课"],
            "inputModes":  ["text"],
            "outputModes": ["text"],
        }
    ]
}


def handle_a2a_task(task_data, base_url):
    """处理 A2A Task 请求，返回 Task 响应"""
    task_id   = task_data.get("id", "")
    session_id= task_data.get("sessionId", "")
    message   = task_data.get("message", {})
    parts     = message.get("parts", [])
    text      = " ".join(p.get("text", "") for p in parts if p.get("type") == "text").strip()

    if not text:
        return {
            "id": task_id, "sessionId": session_id, "status": {"state": "failed"},
            "error": {"code": -32600, "message": "empty message"}
        }

    # 自动检索 + Agent 回答
    with connect() as db:
        courses  = search(db, text, limit=5)
        subtitles= search_subtitles(db, text, limit=5)

    context_lines = []
    for c in courses[:3]:
        context_lines.append(f"课程：{c['title']}（{c['platform']}）{c['url']}")
    for s in subtitles[:3]:
        context_lines.append(f"字幕[{s['time']}]：{s['text']} — {s['course_title']} {s['course_url']}")
    context = "\n".join(context_lines)

    provider, reply = agent_chat(text, context)

    artifacts = [{"parts": [{"type": "text", "text": reply}]}]
    # 附上结构化课程数据
    if courses:
        artifacts.append({"parts": [{"type": "data", "data": {
            "courses":   [{"title": c["title"], "platform": c["platform"], "url": c["url"], "cover_url": c.get("cover_url","")} for c in courses],
            "subtitles": [{"time": s["time"], "text": s["text"], "course_title": s["course_title"], "course_url": s["course_url"]} for s in subtitles],
        }}]})

    return {
        "id": task_id,
        "sessionId": session_id,
        "status": {"state": "completed"},
        "artifacts": artifacts,
    }


# ── HTTP Handler ──────────────────────────────────────────────────────────
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def json_response(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False, indent=None).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(length) if length else b""

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()

    def do_GET(self):
        p = urlparse(self.path)
        qs = parse_qs(p.query, encoding="utf-8")
        path = p.path

        # ── 健康检查 ──────────────────────────────────────────────────────
        if path == "/api/health":
            with connect() as db:
                provider = _pick_provider()
                self.json_response({
                    "ok": True,
                    "project": "openCoursesServer",
                    "version": "1.0.0",
                    "courses":           db.execute("SELECT count(*) FROM courses").fetchone()[0],
                    "subtitle_segments": db.execute("SELECT count(*) FROM subtitles").fetchone()[0],
                    "sources":           [dict(r) for r in db.execute("SELECT * FROM sources ORDER BY id")],
                    "llm_provider":      provider or "none",
                    "mcp_endpoint":      "/mcp/manifest.json",
                    "a2a_endpoint":      "/.well-known/agent.json",
                })
            return

        # ── 课程搜索 ──────────────────────────────────────────────────────
        if path == "/api/search":
            q        = qs.get("q",        [""])[0].strip()
            category = qs.get("category", [""])[0].strip()
            platform = qs.get("platform", [""])[0].strip()
            limit    = int(qs.get("limit", ["200"])[0])
            with connect() as db:
                rows = search(db, q, category, platform, limit)
            self.json_response({"results": rows, "count": len(rows), "query": q})
            return

        # ── 字幕搜索 ──────────────────────────────────────────────────────
        if path == "/api/search_subtitles":
            q     = qs.get("q",     [""])[0].strip()
            limit = int(qs.get("limit", ["100"])[0])
            with connect() as db:
                rows = search_subtitles(db, q, limit)
            self.json_response({"results": rows, "count": len(rows), "query": q})
            return

        # ── 套餐列表 ──────────────────────────────────────────────────────
        if path == "/api/plans":
            self.json_response({"plans": PLANS})
            return

        # ── MCP manifest ──────────────────────────────────────────────────
        if path == "/mcp/manifest.json":
            self.json_response(MCP_MANIFEST)
            return

        if path == "/mcp/openapi.json":
            self.json_response(MCP_OPENAPI)
            return

        # ── A2A agent card ────────────────────────────────────────────────
        if path == "/.well-known/agent.json":
            host = self.headers.get("Host", "localhost:8000")
            card = dict(A2A_AGENT_CARD)
            card["url"] = f"http://{host}"
            self.json_response(card)
            return

        if path == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self):
        p = urlparse(self.path)
        path = p.path
        body = self.read_body()

        try:
            data = json.loads(body) if body else {}
        except json.JSONDecodeError:
            self.json_response({"error": "invalid JSON"}, 400)
            return

        # ── Agent 问答 ────────────────────────────────────────────────────
        if path == "/api/agent":
            message = (data.get("message") or "").strip()
            if not message:
                self.json_response({"error": "message 不能为空"}, 400)
                return
            # 先检索相关课程作为上下文
            with connect() as db:
                courses   = search(db, message, limit=5)
                subtitles = search_subtitles(db, message, limit=5)
            context_lines = []
            for c in courses[:3]:
                context_lines.append(f"课程：{c['title']}（{c['platform']}）")
            for s in subtitles[:3]:
                context_lines.append(f"字幕[{s['time']}]：{s['text']} — {s['course_title']}")
            provider, reply = agent_chat(message, "\n".join(context_lines))
            self.json_response({
                "reply":    reply,
                "provider": provider,
                "courses":  [{"title": c["title"], "platform": c["platform"], "url": c["url"], "cover_url": c.get("cover_url","")} for c in courses[:3]],
                "subtitles":[{"time": s["time"], "text": s["text"], "course_title": s["course_title"], "course_url": s["course_url"]} for s in subtitles[:3]],
            })
            return

        # ── 申请接入 ──────────────────────────────────────────────────────
        if path == "/api/apply":
            with connect() as db:
                app_id, err = submit_application(db, data)
            if err:
                self.json_response({"error": err}, 400)
                return
            plan_info = PLANS.get(data.get("plan", ""), {})
            self.json_response({
                "ok": True,
                "app_id": app_id,
                "message": "申请已提交，我们将在 1-3 个工作日内审核并回复。",
                "plan": plan_info,
            })
            return

        # ── A2A Task 端点 ─────────────────────────────────────────────────
        if path == "/a2a/tasks/send":
            host = self.headers.get("Host", "localhost:8000")
            result = handle_a2a_task(data, f"http://{host}")
            self.json_response(result)
            return

        # ── MCP tool 调用（POST /mcp/call）────────────────────────────────
        if path == "/mcp/call":
            tool   = data.get("tool") or data.get("name", "")
            params = data.get("parameters") or data.get("arguments") or {}
            with connect() as db:
                if tool == "search_courses":
                    rows = search(db, params.get("query",""), params.get("category",""), limit=int(params.get("limit",20)))
                    self.json_response({"results": rows, "count": len(rows)})
                elif tool == "search_subtitles":
                    rows = search_subtitles(db, params.get("query",""), limit=int(params.get("limit",20)))
                    self.json_response({"results": rows, "count": len(rows)})
                elif tool == "ask_agent":
                    provider, reply = agent_chat(params.get("message",""))
                    self.json_response({"reply": reply, "provider": provider})
                else:
                    self.json_response({"error": f"未知工具: {tool}"}, 404)
            return

        self.json_response({"error": "not found"}, 404)

    def log_message(self, fmt, *args):
        print(f"{self.log_date_time_string()} {fmt % args}")


if __name__ == "__main__":
    host = cfg.HOST
    port = cfg.PORT
    provider = _pick_provider()
    print(f"openCoursesServer  http://{host}:{port}")
    print(f"数据库：{DB_PATH}")
    print(f"LLM：{provider or '未配置（Agent 问答不可用）'}")
    print(f"MCP：http://{host}:{port}/mcp/manifest.json")
    print(f"A2A：http://{host}:{port}/.well-known/agent.json")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
