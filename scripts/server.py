#!/usr/bin/env python3
"""
openCoursesServer — 公开课索引服务
REST API + MCP (Model Context Protocol) + A2A (Google Agent-to-Agent) + LLM Agent 问答
"""
import json
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import sys
import traceback
import urllib.request
import urllib.parse
from datetime import datetime, timezone, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from taxonomy import TAXONOMY, classify_course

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
        DB_PATH = Path(os.environ.get("OPENCOURSESSERVER_DB", ROOT / "data" / "courses_catalog.db"))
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
            subcategory TEXT DEFAULT '',
            tags TEXT DEFAULT '',
            course_type TEXT DEFAULT '',
            access_type TEXT DEFAULT 'unknown',
            rating_value REAL,
            rating_scale REAL,
            rating_count INTEGER,
            rating_source TEXT DEFAULT '',
            rating_checked_at TEXT DEFAULT '',
            view_count INTEGER,
            like_count INTEGER,
            comment_count INTEGER,
            favorite_count INTEGER,
            metrics_checked_at TEXT DEFAULT '',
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
            transcript_type TEXT DEFAULT 'platform',
            transcript_model TEXT DEFAULT '',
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
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE,
            display_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS user_sessions (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS user_api_keys (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            secret_hash TEXT NOT NULL UNIQUE,
            secret_prefix TEXT NOT NULL,
            quota_monthly INTEGER NOT NULL,
            used_this_month INTEGER NOT NULL DEFAULT 0,
            reset_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            revoked_at TEXT DEFAULT '',
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS user_api_keys_owner ON user_api_keys(user_id,revoked_at);
        INSERT OR IGNORE INTO sources(id,label,status,detail) VALUES
            ('bilibili','B站公开课','authorization_required','需设置 BILIBILI_SESSDATA'),
            ('youtube','YouTube','authorization_required','需设置 YOUTUBE_API_KEY'),
            ('open163','网易公开课','pending','待接入'),
            ('icourse163','中国大学MOOC','authorization_required','需平台凭据'),
            ('xuetangx','学堂在线','authorization_required','需平台授权');
    """)
    # 迁移：为现有课程补充分类、收费状态和评价字段；不覆盖已有值。
    cols = [r[1] for r in db.execute("PRAGMA table_info(courses)")]
    migrations = {
        "cover_url": "TEXT DEFAULT ''",
        "subcategory": "TEXT DEFAULT ''",
        "tags": "TEXT DEFAULT ''",
        "course_type": "TEXT DEFAULT ''",
        "access_type": "TEXT DEFAULT 'unknown'",
        "rating_value": "REAL",
        "rating_scale": "REAL",
        "rating_count": "INTEGER",
        "rating_source": "TEXT DEFAULT ''",
        "rating_checked_at": "TEXT DEFAULT ''",
        "view_count": "INTEGER",
        "like_count": "INTEGER",
        "comment_count": "INTEGER",
        "favorite_count": "INTEGER",
        "metrics_checked_at": "TEXT DEFAULT ''",
    }
    for name, definition in migrations.items():
        if name not in cols:
            db.execute(f"ALTER TABLE courses ADD COLUMN {name} {definition}")
    subtitle_cols = [r[1] for r in db.execute("PRAGMA table_info(subtitles)")]
    if "transcript_type" not in subtitle_cols:
        db.execute("ALTER TABLE subtitles ADD COLUMN transcript_type TEXT DEFAULT 'platform'")
    if "transcript_model" not in subtitle_cols:
        db.execute("ALTER TABLE subtitles ADD COLUMN transcript_model TEXT DEFAULT ''")
    for row in db.execute("SELECT id,title,course_type FROM courses WHERE subcategory='' OR course_type=''").fetchall():
        category, subcategory = classify_course(row["title"])
        course_type = row["course_type"] or course_type_for(row["title"])
        db.execute("UPDATE courses SET category=?,subcategory=?,course_type=? WHERE id=?",
                   (category, subcategory, course_type, row["id"]))
    db.execute("UPDATE courses SET access_type='free' WHERE access_type='unknown' AND platform IN ('B站公开课','YouTube','网易公开课')")
    removed_course_ids = [row[0] for row in db.execute("SELECT id FROM courses WHERE platform='网易云课堂'")]
    if removed_course_ids:
        placeholders = ",".join("?" for _ in removed_course_ids)
        db.execute(f"DELETE FROM subtitle_search WHERE course_id IN ({placeholders})", removed_course_ids)
        db.execute(f"DELETE FROM subtitles WHERE course_id IN ({placeholders})", removed_course_ids)
        db.execute(f"DELETE FROM courses WHERE id IN ({placeholders})", removed_course_ids)
    db.execute("DELETE FROM sources WHERE id='study163' OR label='网易云课堂'")
    db.execute("DELETE FROM sources WHERE id='icourses'")
    return db


def _utcnow():
    return datetime.now(timezone.utc)


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _password_hash(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return f"{salt.hex()}${digest.hex()}"


def _password_matches(password, encoded):
    try:
        salt_hex, expected = encoded.split("$", 1)
        actual = _password_hash(password, bytes.fromhex(salt_hex)).split("$", 1)[1]
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _new_session(db, user_id):
    token = secrets.token_urlsafe(32)
    now = _utcnow()
    db.execute("INSERT INTO user_sessions(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)",
               (_token_hash(token), user_id, (now.replace(microsecond=0) + timedelta(days=30)).isoformat(), now.isoformat()))
    return token


def _session_user(db, token):
    if not token:
        return None
    return db.execute("""SELECT u.id,u.email,u.display_name FROM user_sessions s
        JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?""",
        (_token_hash(token), _utcnow().isoformat())).fetchone()


def _reset_expired_key_usage(db, user_id):
    now = _utcnow()
    rows = db.execute("SELECT id,reset_at FROM user_api_keys WHERE user_id=?", (user_id,)).fetchall()
    for row in rows:
        if now >= datetime.fromisoformat(row["reset_at"]):
            next_reset = datetime(now.year + (now.month == 12), 1 if now.month == 12 else now.month + 1, 1, tzinfo=timezone.utc)
            db.execute("UPDATE user_api_keys SET used_this_month=0,reset_at=? WHERE id=?", (next_reset.isoformat(), row["id"]))


def _api_key_data(db, token, count=False):
    if not token or not token.startswith("gzs_"):
        return None
    digest = _token_hash(token)
    row = db.execute("SELECT * FROM user_api_keys WHERE secret_hash=? AND revoked_at=''", (digest,)).fetchone()
    if not row:
        return None
    now = _utcnow()
    reset_at = datetime.fromisoformat(row["reset_at"])
    if now >= reset_at:
        next_reset = datetime(now.year + (now.month == 12), 1 if now.month == 12 else now.month + 1, 1, tzinfo=timezone.utc)
        db.execute("UPDATE user_api_keys SET used_this_month=0,reset_at=? WHERE id=?", (next_reset.isoformat(), row["id"]))
        row = db.execute("SELECT * FROM user_api_keys WHERE id=?", (row["id"],)).fetchone()
    if count and row["used_this_month"] < row["quota_monthly"]:
        db.execute("UPDATE user_api_keys SET used_this_month=used_this_month+1 WHERE id=?", (row["id"],))
    return row


def _bearer_token(handler):
    value = handler.headers.get("Authorization", "")
    return value[7:].strip() if value.lower().startswith("bearer ") else ""


def _session_token(handler):
    bearer = _bearer_token(handler)
    if bearer:
        return bearer
    cookie = SimpleCookie()
    try:
        cookie.load(handler.headers.get("Cookie", ""))
        return cookie.get("guozhen_session").value if cookie.get("guozhen_session") else ""
    except Exception:
        return ""


def _public_key(row):
    return {"id": row["id"], "name": row["name"], "prefix": row["secret_prefix"],
            "quota_monthly": row["quota_monthly"], "used_this_month": row["used_this_month"],
            "reset_at": row["reset_at"], "created_at": row["created_at"]}


def course_type_for(title):
    text = (title or "").lower()
    if "讲座合集" in text or "系列讲座" in text:
        return "系列讲座"
    if "讲座" in text or "演讲" in text:
        return "讲座"
    return "课程"


def timestamp(ms):
    sec = max(0, int(ms or 0) // 1000)
    return f"{sec // 3600:02d}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"


# ── 搜索 ──────────────────────────────────────────────────────────────────
def search(db, query="", category="", platform="", limit=200):
    sql = "SELECT DISTINCT c.* FROM courses c"
    values = []
    if query:
        sql += (" LEFT JOIN subtitles s ON s.course_id=c.id"
                " WHERE c.access_type='free' AND (c.title LIKE ? OR c.teacher LIKE ? OR c.institution LIKE ?"
                " OR c.category LIKE ? OR c.subcategory LIKE ? OR c.tags LIKE ? OR c.summary LIKE ? OR s.text LIKE ?)")
        values.extend([f"%{query}%"] * 8)
    else:
        sql += " WHERE c.access_type='free'"
    if category and category != "全部":
        sql += " AND c.category LIKE ?"
        values.append(f"%{category}%")
    if platform:
        sql += " AND c.platform=?"
        values.append(platform)
    sql += " ORDER BY c.updated_at DESC, c.title LIMIT ?"
    values.append(max(1, min(int(limit), 500)))
    rows = [dict(r) for r in db.execute(sql, values)]
    if rows:
        ids = [row["id"] for row in rows]
        marks = ",".join("?" for _ in ids)
        counts = db.execute(f"""SELECT course_id,count(*) AS total,
            sum(CASE WHEN transcript_type='asr' THEN 1 ELSE 0 END) AS asr_total
            FROM subtitles WHERE course_id IN ({marks}) GROUP BY course_id""", ids)
        count_by_id = {r["course_id"]: (r["total"], r["asr_total"] or 0) for r in counts}
        for row in rows:
            row["subtitle_segment_count"], row["asr_segment_count"] = count_by_id.get(row["id"], (0, 0))
    for row in rows:
        row["hits"] = []
        if query and len(query) >= 3:
            try:
                hits = db.execute(
                    """SELECT subtitle_search.text,subtitle_search.start_ms,s.transcript_type,s.transcript_model
                       FROM subtitle_search LEFT JOIN subtitles s
                         ON s.course_id=subtitle_search.course_id AND s.video_id=subtitle_search.video_id
                         AND s.start_ms=subtitle_search.start_ms AND s.end_ms=subtitle_search.end_ms
                         AND s.text=subtitle_search.text
                       WHERE subtitle_search MATCH ? AND subtitle_search.course_id=? LIMIT 4""",
                    (f'"{query.replace(chr(34), chr(34)*2)}"', row["id"])
                ).fetchall()
                row["hits"] = [[timestamp(h["start_ms"]), h["text"], h["transcript_type"] or "platform",
                                h["transcript_model"] or ""] for h in hits]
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
                          c.cover_url, f.video_id, f.text, f.start_ms, f.end_ms,s.transcript_type,s.transcript_model
                   FROM subtitle_search f
                   JOIN subtitles s ON s.course_id=f.course_id AND s.video_id=f.video_id
                       AND s.start_ms=f.start_ms AND s.end_ms=f.end_ms AND s.text=f.text
                   JOIN courses c ON c.id=f.course_id
                   WHERE c.access_type='free' AND subtitle_search MATCH ? ORDER BY c.title LIMIT ?""",
                (f'"{query.replace(chr(34), chr(34)*2)}"', max(1, min(int(limit), 500)))
            ).fetchall()
        except sqlite3.OperationalError:
            rows = []
    else:
        rows = db.execute(
            """SELECT c.title AS course_title, c.platform, c.url AS course_url,
                      c.cover_url, s.video_id, s.text, s.start_ms, s.end_ms,s.transcript_type,s.transcript_model
               FROM subtitles s JOIN courses c ON c.id=s.course_id
               WHERE c.access_type='free' AND instr(s.text,?)>0 ORDER BY c.title LIMIT ?""",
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

    system_prompt = """你是果真Server 公开课助手，帮助用户发现和了解优质公开课程。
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
    "name_for_human": "果真Server 真实公开课数据开放平台",
    "name_for_model": "guozhenserver",
    "description_for_human": "搜索真实公开课课程和视频字幕，获取时间戳跳转链接",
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
                    "category": {"type": "string",  "description": "一级学科分类，如计算机与信息、数学与统计、经济与金融"},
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
        "info": {"title": "果真Server API", "version": "1.0.0"},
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
        "/api/taxonomy": {
            "get": {
                "operationId": "get_taxonomy",
                "summary": "获取课程学科目录",
                "responses": {"200": {"description": "一级和二级学科目录"}}
            }
        },
        "/api/coverage": {
            "get": {
                "operationId": "get_course_coverage",
                "summary": "获取学科收录覆盖统计",
                "responses": {"200": {"description": "按一级和二级学科统计课程、字幕和评价覆盖"}}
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
    "name": "果真Server Agent",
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

    def json_response(self, obj, status=200, headers=None):
        body = json.dumps(obj, ensure_ascii=False, indent=None).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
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

        if path.startswith("/api/") and path not in {"/api/account"} and not path.startswith("/api/auth/"):
            bearer = _bearer_token(self)
            if bearer:
                with connect() as db:
                    key = _api_key_data(db, bearer, count=True)
                    if not key:
                        self.json_response({"error": "API key 无效或已撤销"}, 401)
                        return
                    if key["used_this_month"] >= key["quota_monthly"]:
                        self.json_response({"error": "API key 本月额度已用完"}, 429)
                        return

        if path == "/api/account":
            with connect() as db:
                user = _session_user(db, _session_token(self))
                if not user:
                    self.json_response({"error": "请先登录"}, 401)
                    return
                _reset_expired_key_usage(db, user["id"])
                all_keys = db.execute("SELECT * FROM user_api_keys WHERE user_id=? ORDER BY created_at DESC", (user["id"],)).fetchall()
                keys = [row for row in all_keys if not row["revoked_at"]]
                usage = sum(row["used_this_month"] for row in all_keys)
                quota = sum(row["quota_monthly"] for row in all_keys)
                self.json_response({"user": dict(user), "usage": {"used_this_month": usage,
                    "quota_monthly": quota, "reset_at": min((row["reset_at"] for row in all_keys), default="")},
                    "keys": [_public_key(row) for row in keys]})
            return

        # ── 健康检查 ──────────────────────────────────────────────────────
        if path == "/api/health":
            with connect() as db:
                provider = _pick_provider()
                self.json_response({
                    "ok": True,
                    "project": "GuozhenServer",
                    "version": "1.0.0",
                    "courses":           db.execute("SELECT count(*) FROM courses").fetchone()[0],
                    "subtitle_segments": db.execute("SELECT count(*) FROM subtitles").fetchone()[0],
                    "sources":           [dict(r) for r in db.execute("SELECT * FROM sources ORDER BY id")],
                    "llm_provider":      provider or "none",
                    "mcp_endpoint":      "/mcp/manifest.json",
                    "a2a_endpoint":      "/.well-known/agent.json",
                })
            return

        if path == "/api/taxonomy":
            self.json_response({"taxonomy": TAXONOMY})
            return

        if path == "/api/coverage":
            with connect() as db:
                rows = db.execute("""
                    SELECT c.category,c.subcategory,COUNT(*) AS courses,
                           SUM(CASE WHEN EXISTS(SELECT 1 FROM subtitles s WHERE s.course_id=c.id) THEN 1 ELSE 0 END) AS searchable_courses,
                           SUM(CASE WHEN c.rating_value IS NOT NULL THEN 1 ELSE 0 END) AS rated_courses
                    FROM courses c WHERE c.access_type='free'
                    GROUP BY c.category,c.subcategory ORDER BY c.category,c.subcategory
                """).fetchall()
            self.json_response({"coverage": [dict(row) for row in rows]})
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
        if not isinstance(data, dict):
            self.json_response({"error": "JSON body must be an object"}, 400)
            return

        if path.startswith("/api/") and not path.startswith(("/api/auth/", "/api/account/")):
            bearer = _bearer_token(self)
            if bearer:
                with connect() as db:
                    key = _api_key_data(db, bearer, count=True)
                    if not key:
                        self.json_response({"error": "API key 无效或已撤销"}, 401)
                        return
                    if key["used_this_month"] >= key["quota_monthly"]:
                        self.json_response({"error": "API key 本月额度已用完"}, 429)
                        return

        if path in {"/api/auth/register", "/api/auth/login"}:
            email_value = data.get("email") or ""
            email = email_value.strip().lower() if isinstance(email_value, str) else ""
            password = data.get("password") or ""
            if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
                self.json_response({"error": "请输入有效邮箱地址"}, 400)
                return
            if not isinstance(password, str) or len(password) < 8 or len(password) > 256:
                self.json_response({"error": "密码长度需为 8 至 256 个字符"}, 400)
                return
            with connect() as db:
                if path.endswith("register"):
                    name_value = data.get("name") or email.split("@", 1)[0]
                    name = name_value.strip()[:80] if isinstance(name_value, str) else ""
                    if not name:
                        self.json_response({"error": "请填写昵称"}, 400)
                        return
                    try:
                        cur = db.execute("INSERT INTO users(email,display_name,password_hash,created_at) VALUES(?,?,?,?)",
                                         (email, name, _password_hash(password), _utcnow().isoformat()))
                    except sqlite3.IntegrityError:
                        self.json_response({"error": "该邮箱已注册，请直接登录"}, 409)
                        return
                    user_id = cur.lastrowid
                else:
                    user = db.execute("SELECT id,password_hash FROM users WHERE email=?", (email,)).fetchone()
                    if not user or not _password_matches(password, user["password_hash"]):
                        self.json_response({"error": "邮箱或密码错误"}, 401)
                        return
                    user_id = user["id"]
                token = _new_session(db, user_id)
                user = db.execute("SELECT id,email,display_name FROM users WHERE id=?", (user_id,)).fetchone()
            secure = "; Secure" if self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower() == "https" else ""
            cookie = f"guozhen_session={token}; Max-Age=2592000; Path=/api; HttpOnly; SameSite=Strict{secure}"
            self.json_response({"ok": True, "user": dict(user)}, headers={"Set-Cookie": cookie})
            return

        if path == "/api/auth/logout":
            with connect() as db:
                db.execute("DELETE FROM user_sessions WHERE token_hash=?", (_token_hash(_session_token(self)),))
            self.json_response({"ok": True}, headers={"Set-Cookie": "guozhen_session=; Max-Age=0; Path=/api; HttpOnly; SameSite=Strict"})
            return

        if path == "/api/account/keys":
            with connect() as db:
                user = _session_user(db, _session_token(self))
                if not user:
                    self.json_response({"error": "请先登录"}, 401)
                    return
                active = db.execute("SELECT count(*) FROM user_api_keys WHERE user_id=? AND revoked_at=''", (user["id"],)).fetchone()[0]
                if active >= 10:
                    self.json_response({"error": "最多可创建 10 个有效 API key"}, 400)
                    return
                label_value = data.get("name") or "默认 API key"
                label = label_value.strip()[:80] if isinstance(label_value, str) else "默认 API key"
                label = label or "默认 API key"
                secret = "gzs_" + secrets.token_urlsafe(32)
                now = _utcnow()
                next_reset = datetime(now.year + (now.month == 12), 1 if now.month == 12 else now.month + 1, 1, tzinfo=timezone.utc)
                key_id = secrets.token_hex(12)
                quota = int(getattr(cfg, "PLAN_FREE_PERSONAL", 1000))
                db.execute("""INSERT INTO user_api_keys(id,user_id,name,secret_hash,secret_prefix,quota_monthly,reset_at,created_at)
                    VALUES(?,?,?,?,?,?,?,?)""", (key_id, user["id"], label, _token_hash(secret), secret[:12], quota,
                    next_reset.isoformat(), now.isoformat()))
            self.json_response({"ok": True, "key": secret, "message": "请立即复制 API key；关闭后无法再次查看完整密钥。"}, 201)
            return

        if path.startswith("/api/account/keys/") and path.endswith("/revoke"):
            key_id = path.split("/")[-2]
            with connect() as db:
                user = _session_user(db, _session_token(self))
                if not user:
                    self.json_response({"error": "请先登录"}, 401)
                    return
                cur = db.execute("UPDATE user_api_keys SET revoked_at=? WHERE id=? AND user_id=? AND revoked_at=''",
                                 (_utcnow().isoformat(), key_id, user["id"]))
                if not cur.rowcount:
                    self.json_response({"error": "API key 不存在或已撤销"}, 404)
                    return
            self.json_response({"ok": True})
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
    print(f"果真Server  http://{host}:{port}")
    print(f"数据库：{DB_PATH}")
    print(f"LLM：{provider or '未配置（Agent 问答不可用）'}")
    print(f"MCP：http://{host}:{port}/mcp/manifest.json")
    print(f"A2A：http://{host}:{port}/.well-known/agent.json")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
