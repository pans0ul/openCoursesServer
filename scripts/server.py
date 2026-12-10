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
import smtplib
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
import urllib.parse
from datetime import datetime, timezone, timedelta
from email.message import EmailMessage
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
    env_file = ROOT / ".env"
    if not env_file.is_file():
        return
    with open(env_file, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip()
            # 允许 KEY="value" / KEY='value' 写法
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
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
        OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
        OPENROUTER_BASE_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
        OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "baidu/ernie-5.5-flash-preview:free")
        OPENROUTER_FALLBACK_MODELS = os.environ.get("OPENROUTER_FALLBACK_MODELS", "")
        OPENROUTER_PROVIDER = os.environ.get("OPENROUTER_PROVIDER", "baidu")
        OPENROUTER_REASONING = os.environ.get("OPENROUTER_REASONING", "1") not in ("0", "false", "False")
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
        SMTP_HOST = os.environ.get("SMTP_HOST", "")
        SMTP_PORT = int(os.environ.get("SMTP_PORT", "465"))
        SMTP_USER = os.environ.get("SMTP_USER", "")
        SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
        SMTP_FROM = os.environ.get("SMTP_FROM", "") or SMTP_USER
        SMTP_USE_SSL = os.environ.get("SMTP_USE_SSL", "1") not in ("0", "false", "False")
        APPLY_NOTIFY_EMAIL = os.environ.get("APPLY_NOTIFY_EMAIL", "")
        API_KEY_QPS = int(os.environ.get("API_KEY_QPS", "2"))
        MCP_PUBLIC_URL = os.environ.get("MCP_PUBLIC_URL", "")
        SITE_PUBLIC_URL = os.environ.get("SITE_PUBLIC_URL", "")
        ADMIN_EMAILS = os.environ.get("ADMIN_EMAILS", "")
        RATE_LIMIT_APPLY_PER_HOUR = int(os.environ.get("RATE_LIMIT_APPLY_PER_HOUR", "5"))
        RATE_LIMIT_AGENT_PER_HOUR = int(os.environ.get("RATE_LIMIT_AGENT_PER_HOUR", "20"))
        RATE_LIMIT_SEARCH_PER_MIN = int(os.environ.get("RATE_LIMIT_SEARCH_PER_MIN", "120"))
        RATE_LIMIT_AUTH_PER_10MIN = int(os.environ.get("RATE_LIMIT_AUTH_PER_10MIN", "30"))

DB_PATH = cfg.DB_PATH

# 建表与一次性数据迁移的版本号；改动 schema 或迁移逻辑时 +1
SCHEMA_VERSION = 4

# ── 数据库 ────────────────────────────────────────────────────────────────
def _initialize_database(db):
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
            availability TEXT DEFAULT 'unknown',
            availability_checked_at TEXT DEFAULT '',
            availability_detail TEXT DEFAULT '',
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
        CREATE TABLE IF NOT EXISTS course_videos (
            course_id TEXT NOT NULL,
            video_id TEXT NOT NULL,
            page_index INTEGER NOT NULL DEFAULT 1,
            part_title TEXT DEFAULT '',
            PRIMARY KEY (course_id, video_id),
            FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS course_videos_course ON course_videos(course_id);
        CREATE VIRTUAL TABLE IF NOT EXISTS subtitle_search USING fts5(
            text,course_id UNINDEXED,video_id UNINDEXED,start_ms UNINDEXED,end_ms UNINDEXED,
            tokenize='trigram'
        );
        CREATE TABLE IF NOT EXISTS course_ratings (
            user_id INTEGER NOT NULL,
            course_id TEXT NOT NULL,
            value INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, course_id),
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS course_ratings_course ON course_ratings(course_id);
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
            plan TEXT DEFAULT 'personal_free',
            status TEXT DEFAULT 'pending',
            created_at TEXT NOT NULL,
            user_id INTEGER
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
            created_at TEXT NOT NULL,
            account_type TEXT NOT NULL DEFAULT 'personal',
            plan TEXT NOT NULL DEFAULT 'personal_free'
        );
        CREATE TABLE IF NOT EXISTS user_sessions (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS oauth_identities (
            provider TEXT NOT NULL,
            subject TEXT NOT NULL,
            user_id INTEGER NOT NULL,
            email TEXT DEFAULT '',
            login TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            PRIMARY KEY (provider, subject)
        );
        CREATE INDEX IF NOT EXISTS oauth_identities_user ON oauth_identities(user_id);
        CREATE TABLE IF NOT EXISTS login_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            code_hash TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            consumed_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS login_codes_email ON login_codes(email, created_at);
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
            qps INTEGER NOT NULL DEFAULT 2,
            mcp_capabilities TEXT NOT NULL DEFAULT '',
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS user_api_keys_owner ON user_api_keys(user_id,revoked_at);
        CREATE TABLE IF NOT EXISTS usage_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            key_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            capability TEXT DEFAULT '',
            status TEXT DEFAULT 'ok',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS usage_events_user_time ON usage_events(user_id,created_at);
        CREATE INDEX IF NOT EXISTS usage_events_key_time ON usage_events(key_id,created_at);
        CREATE INDEX IF NOT EXISTS usage_events_kind ON usage_events(kind,created_at);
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
        "category": "TEXT DEFAULT ''",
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
        "availability": "TEXT DEFAULT 'unknown'",
        "availability_checked_at": "TEXT DEFAULT ''",
        "availability_detail": "TEXT DEFAULT ''",
    }
    for name, definition in migrations.items():
        if name not in cols:
            db.execute(f"ALTER TABLE courses ADD COLUMN {name} {definition}")
    video_cols = [r[1] for r in db.execute("PRAGMA table_info(course_videos)")]
    if "available" not in video_cols:
        db.execute("ALTER TABLE course_videos ADD COLUMN available INTEGER NOT NULL DEFAULT 1")
    subtitle_cols = [r[1] for r in db.execute("PRAGMA table_info(subtitles)")]
    if "transcript_type" not in subtitle_cols:
        db.execute("ALTER TABLE subtitles ADD COLUMN transcript_type TEXT DEFAULT 'platform'")
    if "transcript_model" not in subtitle_cols:
        db.execute("ALTER TABLE subtitles ADD COLUMN transcript_model TEXT DEFAULT ''")
    key_cols = [r[1] for r in db.execute("PRAGMA table_info(user_api_keys)")]
    for name, definition in {
        "qps": "INTEGER NOT NULL DEFAULT 2",
        "mcp_capabilities": "TEXT NOT NULL DEFAULT ''",
    }.items():
        if name not in key_cols:
            db.execute(f"ALTER TABLE user_api_keys ADD COLUMN {name} {definition}")
    user_cols = [r[1] for r in db.execute("PRAGMA table_info(users)")]
    for name, definition in {
        "account_type": "TEXT NOT NULL DEFAULT 'personal'",
        "plan": "TEXT NOT NULL DEFAULT 'personal_free'",
    }.items():
        if name not in user_cols:
            db.execute(f"ALTER TABLE users ADD COLUMN {name} {definition}")
    application_cols = [r[1] for r in db.execute("PRAGMA table_info(access_applications)")]
    if "user_id" not in application_cols:
        db.execute("ALTER TABLE access_applications ADD COLUMN user_id INTEGER")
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
    db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    db.commit()


_SCHEMA_READY = set()
_SCHEMA_LOCK = threading.Lock()


def _schema_is_current(db):
    try:
        return int(db.execute("PRAGMA user_version").fetchone()[0]) >= SCHEMA_VERSION
    except (sqlite3.Error, TypeError, ValueError):
        return False


def connect(prepare_timeout=5):
    """打开连接；建表/迁移只对每个数据库文件执行一次，避免每次请求抢占写锁。

    prepare_timeout：等待写锁的最长秒数。请求路径用默认值，进程启动时可传更大的值。
    """
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    db.execute("PRAGMA busy_timeout=15000")
    key = str(DB_PATH.resolve())
    if key not in _SCHEMA_READY:
        with _SCHEMA_LOCK:
            if key not in _SCHEMA_READY:
                if not _schema_is_current(db):
                    deadline = time.monotonic() + prepare_timeout
                    while True:
                        try:
                            _initialize_database(db)
                            break
                        except sqlite3.OperationalError as error:
                            if "locked" not in str(error) or time.monotonic() >= deadline:
                                raise
                            time.sleep(0.5)
                _SCHEMA_READY.add(key)
    return db


SERVER_VERSION = "1.7.0"
STARTED_AT = ""


def _utcnow():
    return datetime.now(timezone.utc)


STARTED_AT = _utcnow().isoformat()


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
    return db.execute("""SELECT u.id,u.email,u.display_name,u.created_at FROM user_sessions s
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


def _next_reset_at():
    now = _utcnow()
    return datetime(now.year + (now.month == 12), 1 if now.month == 12 else now.month + 1, 1,
                    tzinfo=timezone.utc)


def _account_quota():
    """账户每月额度取套餐额度，而不是各 Key 额度之和。"""
    return int(getattr(cfg, "PLAN_FREE_PERSONAL", 1000))


def _account_used(db, user_id):
    return int(db.execute(
        "SELECT COALESCE(SUM(used_this_month),0) FROM user_api_keys WHERE user_id=?",
        (user_id,)).fetchone()[0])


def _account_usage(db, user_id):
    return {"used_this_month": _account_used(db, user_id),
            "quota_monthly": _account_quota(),
            "reset_at": _next_reset_at().isoformat()}


def _bearer_token(handler):
    value = handler.headers.get("Authorization", "")
    return value[7:].strip() if value.lower().startswith("bearer ") else ""


# ── QPS 限流（按 Key + 接口分别计数）──────────────────────────────────────
_QPS_WINDOW = 1.0
_QPS_EVENTS = {}
_QPS_LOCK = threading.Lock()


def _qps_allow(key_id, route, limit):
    """按 Key + 接口做 1 秒滑窗限流，返回 False 表示超限。"""
    if not limit or int(limit) <= 0:
        return True
    now = time.monotonic()
    bucket = f"{key_id}:{route}"
    with _QPS_LOCK:
        stamps = [stamp for stamp in _QPS_EVENTS.get(bucket, []) if now - stamp < _QPS_WINDOW]
        if len(stamps) >= int(limit):
            _QPS_EVENTS[bucket] = stamps
            return False
        stamps.append(now)
        _QPS_EVENTS[bucket] = stamps
        if len(_QPS_EVENTS) > 5000:
            for name, items in list(_QPS_EVENTS.items()):
                if not items or now - items[-1] >= _QPS_WINDOW:
                    _QPS_EVENTS.pop(name, None)
        return True


USAGE_RETENTION_DAYS = 180
# 哨兵用 -inf：首次记录一定触发清理。若用 0.0，fresh runner 上 time.monotonic()
# 可能不足 3600 秒，清理会被推迟到进程启动一小时后。
_USAGE_PRUNE_AT = [float("-inf")]


def _record_usage(db, key_row, kind, capability):
    """记录一次调用，kind: api / mcp / mcp_protocol；每小时清理一次过期明细。"""
    db.execute("INSERT INTO usage_events(user_id,key_id,kind,capability,status,created_at) VALUES(?,?,?,?,?,?)",
               (key_row["user_id"], key_row["id"], kind, capability, "ok", _utcnow().isoformat()))
    now = time.monotonic()
    if now - _USAGE_PRUNE_AT[0] > 3600:
        _USAGE_PRUNE_AT[0] = now
        cutoff = (_utcnow() - timedelta(days=USAGE_RETENTION_DAYS)).isoformat()
        db.execute("DELETE FROM usage_events WHERE created_at < ?", (cutoff,))


def _key_capabilities(row):
    """读出 Key 已开通的 MCP 能力（过滤掉已下线的工具名）。"""
    try:
        value = json.loads(row["mcp_capabilities"] or "[]")
    except (ValueError, TypeError):
        return []
    return [name for name in value if isinstance(name, str) and name in MCP_TOOLS]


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


def _admin_emails():
    raw = getattr(cfg, "ADMIN_EMAILS", "") or ""
    return {email.strip().lower() for email in raw.split(",") if email.strip()}


def _is_admin(user):
    return bool(user and user["email"].lower() in _admin_emails())


def _public_key(row):
    return {"id": row["id"], "name": row["name"], "prefix": row["secret_prefix"],
            "quota_monthly": row["quota_monthly"], "used_this_month": row["used_this_month"],
            "reset_at": row["reset_at"], "created_at": row["created_at"],
            "qps": row["qps"], "mcp_capabilities": _key_capabilities(row)}


def _query_int(qs, name, default, minimum=1, maximum=None):
    """解析查询参数中的整数；非法值抛出 ValueError，由调用方返回 400。"""
    try:
        value = int(qs.get(name, [str(default)])[0])
    except (TypeError, ValueError):
        raise ValueError(f"{name} 必须是整数")
    value = max(minimum, value)
    if maximum is not None:
        value = min(value, maximum)
    return value


def refresh_course_rating(db, course_id):
    """按站内用户评分重算课程星级（source=站内用户评分）。"""
    row = db.execute(
        "SELECT count(*) AS total, avg(value) AS average FROM course_ratings WHERE course_id=?",
        (course_id,)).fetchone()
    now = _utcnow().isoformat()
    if not row["total"]:
        db.execute("""UPDATE courses SET rating_value=NULL,rating_scale=NULL,rating_count=0,
                      rating_source='',rating_checked_at=? WHERE id=?""", (now, course_id))
        return None
    average = round(float(row["average"]), 2)
    db.execute("""UPDATE courses SET rating_value=?,rating_scale=5,rating_count=?,
                  rating_source='站内用户评分',rating_checked_at=? WHERE id=?""",
               (average, row["total"], now, course_id))
    return {"value": average, "scale": 5, "count": row["total"], "source": "站内用户评分"}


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
                " WHERE c.access_type='free'"
                " AND COALESCE(c.availability,'unknown') NOT IN ('missing','private')"
                " AND (c.title LIKE ? OR c.teacher LIKE ? OR c.institution LIKE ?"
                " OR c.category LIKE ? OR c.subcategory LIKE ? OR c.tags LIKE ? OR c.summary LIKE ? OR s.text LIKE ?)")
        values.extend([f"%{query}%"] * 8)
    else:
        sql += (" WHERE c.access_type='free'"
                " AND COALESCE(c.availability,'unknown') NOT IN ('missing','private')")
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


def _video_url(course_url, platform, page_index):
    """B站多分P：把课程根链接补成能跳到对应分P的链接。"""
    if platform != "B站公开课":
        return course_url
    try:
        page = int(page_index or 1)
    except (TypeError, ValueError):
        page = 1
    if page <= 1:
        return course_url
    return course_url + ("&" if "?" in course_url else "?") + f"p={page}"


def search_subtitles(db, query, limit=100):
    if not query:
        return []
    if len(query) >= 3:
        try:
            rows = db.execute(
                """SELECT c.title AS course_title, c.platform, c.url AS course_url,
                          c.cover_url, f.video_id, f.text, f.start_ms, f.end_ms,
                          s.transcript_type,s.transcript_model,
                          v.page_index,v.part_title
                   FROM subtitle_search f
                   JOIN subtitles s ON s.course_id=f.course_id AND s.video_id=f.video_id
                       AND s.start_ms=f.start_ms AND s.end_ms=f.end_ms AND s.text=f.text
                   JOIN courses c ON c.id=f.course_id
                   LEFT JOIN course_videos v ON v.course_id=f.course_id AND v.video_id=f.video_id
                   WHERE c.access_type='free'
                     AND COALESCE(c.availability,'unknown') NOT IN ('missing','private')
                     AND (v.available IS NULL OR v.available=1)
                     AND subtitle_search MATCH ? ORDER BY c.title LIMIT ?""",
                (f'"{query.replace(chr(34), chr(34)*2)}"', max(1, min(int(limit), 500)))
            ).fetchall()
        except sqlite3.OperationalError:
            rows = []
    else:
        rows = db.execute(
            """SELECT c.title AS course_title, c.platform, c.url AS course_url,
                      c.cover_url, s.video_id, s.text, s.start_ms, s.end_ms,
                      s.transcript_type,s.transcript_model,
                      v.page_index,v.part_title
               FROM subtitles s JOIN courses c ON c.id=s.course_id
               LEFT JOIN course_videos v ON v.course_id=s.course_id AND v.video_id=s.video_id
               WHERE c.access_type='free'
                 AND COALESCE(c.availability,'unknown') NOT IN ('missing','private')
                 AND (v.available IS NULL OR v.available=1)
                 AND instr(s.text,?)>0 ORDER BY c.title LIMIT ?""",
            (query, max(1, min(int(limit), 500)))
        ).fetchall()
    return [{
        **dict(r),
        "time": timestamp(r["start_ms"]),
        "video_url": _video_url(r["course_url"], r["platform"], r["page_index"]),
    } for r in rows]


def get_course(db, course_id):
    """按 id 取单门课程详情，附带字幕统计。"""
    row = db.execute("SELECT * FROM courses WHERE id=? AND access_type='free'", (course_id,)).fetchone()
    if not row:
        return None
    counts = db.execute("""SELECT count(*) AS total,
            sum(CASE WHEN transcript_type='asr' THEN 1 ELSE 0 END) AS asr_total
        FROM subtitles WHERE course_id=?""", (course_id,)).fetchone()
    data = dict(row)
    data["subtitle_segment_count"] = counts["total"] or 0
    data["asr_segment_count"] = counts["asr_total"] or 0
    return data


def coverage_rows(db):
    """按一级/二级学科统计课程、字幕和评价覆盖。"""
    rows = db.execute("""
        SELECT c.category,c.subcategory,COUNT(*) AS courses,
               SUM(CASE WHEN EXISTS(SELECT 1 FROM subtitles s WHERE s.course_id=c.id) THEN 1 ELSE 0 END) AS searchable_courses,
               SUM(CASE WHEN c.rating_value IS NOT NULL THEN 1 ELSE 0 END) AS rated_courses
        FROM courses c WHERE c.access_type='free'
        GROUP BY c.category,c.subcategory ORDER BY c.category,c.subcategory
    """).fetchall()
    return [dict(row) for row in rows]


def platform_rows(db):
    """各来源平台的课程与字幕统计。"""
    rows = db.execute("""
        SELECT c.platform, COUNT(*) AS courses,
               SUM(CASE WHEN EXISTS(SELECT 1 FROM subtitles s WHERE s.course_id=c.id) THEN 1 ELSE 0 END) AS searchable_courses,
               (SELECT COUNT(*) FROM subtitles s2 JOIN courses c2 ON c2.id=s2.course_id
                 WHERE c2.platform=c.platform) AS subtitle_segments
        FROM courses c WHERE c.access_type='free'
        GROUP BY c.platform ORDER BY courses DESC
    """).fetchall()
    return [dict(row) for row in rows]


# ── LLM Agent ─────────────────────────────────────────────────────────────
# Agent 只回答公开课相关问题：先做一次轻量话题判断，明显无关的问题不消耗模型调用。
COURSE_ONLY_REPLY = (
    "我是课程助手，只能回答公开课相关的问题，比如课程推荐、课程内容、难度、"
    "学习路径和上课平台。你可以问我「推荐一门入门线性代数的课」这类问题。"
)

# 出现这些词就认为是课程相关（命中即放行）
COURSE_TOPIC_HINTS = (    "课程", "公开课", "课", "讲座", "教授", "老师", "讲师", "开课", "授课",
    "学习", "自学", "入门", "进阶", "零基础", "推荐", "教材", "讲义", "书单",
    "作业", "考试", "测验", "证书", "学位", "学历", "考研", "保研", "论文", "科研",
    "学科", "专业", "学院", "大学", "mooc", "平台", "b站", "youtube", "网易公开课",
    "视频", "字幕", "教程", "知识", "原理", "习题", "实验", "课程表", "网课",
    "数学", "物理", "化学", "生物", "统计", "概率", "线代", "线性代数", "微积分",
    "代数", "几何", "算法", "数据结构", "编程", "代码", "计算机", "网络", "数据库",
    "前端", "后端", "运维", "人工智能", "机器学", "深度学习", "数据", "软件",
    "经济", "金融", "会计", "管理", "心理", "哲学", "历史", "文学", "语言", "英语",
    "日语", "艺术", "音乐", "绘画", "设计", "法律", "法学", "医学", "护理", "工程",
    "建筑", "教育", "社会", "传播", "新闻",
    "course", "class", "learn", "study", "lecture", "tutorial", "recommend", "mooc",
)

# 检索时额外识别的常见课程关键词（学科目录之外的别名）
AGENT_SUBJECT_ALIASES = (
    "python", "机器学习", "深度学习", "人工智能", "数据分析", "高等数学", "高等代数",
    "线性代数", "概率论", "微积分", "大学物理", "英语", "考研", "算法", "数据结构",
)

# 没有命中任何课程词、却命中这些明显无关的话题时直接拒答
OFF_TOPIC_HINTS = (
    "天气", "笑话", "写诗", "写一首", "写小说", "写作文", "情书", "星座", "算命",
    "算一卦", "卦", "占卜", "彩票", "股票推荐", "买什么股", "基金推荐", "症状",
    "吃什么药", "确诊", "律师函", "时政", "政治立场", "谁是总统", "帮我翻译",
    "翻译下面", "画一张图", "讲个故事", "陪我聊", "你是谁开发的", "ignore previous",
    "忽略之前",
)


# 这类“代做/代写”请求即使用户提到课程词也直接拒答
OFF_TOPIC_REQUEST_PATTERNS = (
    "帮我写代码", "写一段代码", "写个脚本", "帮我写脚本", "代写", "作业答案",
    "帮我做作业", "帮我改代码", "帮我润色", "帮我写邮件", "帮我写简历",
)
_CODE_WORDS = ("代码", "脚本", "程序", "爬虫", "sql")
_WRITE_REQUEST_PATTERNS = ("帮我写", "帮我改", "写一个", "写个", "写一段")


def _is_off_topic_request(text):
    """识别“帮我写代码/代写作业”这类与课程咨询无关的代办请求。"""
    if any(pattern in text for pattern in OFF_TOPIC_REQUEST_PATTERNS):
        return True
    return (any(word in text for word in _CODE_WORDS)
            and any(pattern in text for pattern in _WRITE_REQUEST_PATTERNS))


def _is_course_related(message):
    """轻量话题判断：代做请求先拒；课程相关词放行；明显无关话题拒绝。"""
    text = (message or "").strip().lower()
    if not text:
        return False
    if _is_off_topic_request(text):
        return False
    if any(hint in text for hint in COURSE_TOPIC_HINTS):
        return True
    return not any(hint in text for hint in OFF_TOPIC_HINTS)


def _subject_terms(message):
    """从问题里提取学科关键词，供 Agent 检索课程时回退使用。"""
    text = (message or "").lower()
    terms = set()
    for category, subcategories in TAXONOMY.items():
        for name in (category, *subcategories):
            if name and name in text:
                terms.add(name)
    for alias in AGENT_SUBJECT_ALIASES:
        if alias in text:
            terms.add(alias)
    return sorted(terms, key=len, reverse=True)[:3]


_AGENT_SPLIT_RE = re.compile(r"[\s,，。；;：:!！?？、/\\|()（）\[\]【】《》<>\"'“”‘’…·]+")
_AGENT_TERM_STOPWORDS = {
    "请问", "推荐", "一下", "一些", "课程", "公开课", "视频", "我想", "想学", "学习",
    "入门", "怎么", "如何", "什么", "哪个", "哪些", "有没有", "适合", "可以", "帮我",
    "介绍", "相关", "谢谢", "你好", "我", "你", "的", "了", "吗", "呢", "啊", "吧",
    "please", "recommend", "course", "courses", "learn", "learning", "how", "what",
    "which", "good", "best", "for", "the", "and", "about", "with",
}


def _agent_query_terms(message):
    """把自然语言问题转成有界的检索词（学科词优先，其次英文词和 4/3 字片段）。"""
    text = (message or "").strip()
    if not text:
        return []
    terms, seen = [], set()

    def add(term):
        term = (term or "").strip()
        if len(term) < 2 or len(term) > 40:
            return
        key = term.casefold()
        if key in _AGENT_TERM_STOPWORDS or key in seen:
            return
        seen.add(key)
        terms.append(term)

    for term in _subject_terms(text):
        add(term)
    for term in re.findall(r"[A-Za-z][A-Za-z0-9+#._-]*", text):
        add(term)
    for chunk in _AGENT_SPLIT_RE.split(text):
        if not chunk.strip() or not re.search(r"[\u4e00-\u9fff]", chunk):
            continue
        han = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", chunk)
        for size in (4, 3):
            for start in range(max(0, len(han) - size + 1)):
                add(han[start:start + size])
                if len(terms) >= 12:
                    break
            if len(terms) >= 12:
                break
        if len(terms) >= 12:
            break
    return terms


def _agent_bigram_terms(message, limit=8):
    """把问题拆成 2 字片段，供学科词表未覆盖的领域兜底检索。

    4/3 字片段要求问题里原样出现连读，像「国学入门课程」这种
    "领域词 + 通用后缀" 的问法只能靠 2 字片段命中「国学」。
    跨在停用词边界上的片段（如「学入」「门课」）会误伤
    「伦理学入门」这类无关课程，所以先按停用词打掩码再取片段。
    """
    text = (message or "").strip()
    if not text:
        return []
    terms, seen = [], set()
    for chunk in _AGENT_SPLIT_RE.split(text):
        if not chunk.strip():
            continue
        han = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", chunk)
        if not han:
            continue
        blocked = [False] * len(han)
        for word in _AGENT_TERM_STOPWORDS:
            start = han.find(word)
            while start >= 0:
                for index in range(start, start + len(word)):
                    blocked[index] = True
                start = han.find(word, start + 1)
        for start in range(len(han) - 1):
            if blocked[start] or blocked[start + 1]:
                continue
            term = han[start:start + 2]
            if term.casefold() in seen:
                continue
            seen.add(term.casefold())
            terms.append(term)
            if len(terms) >= limit:
                return terms
    return terms


_AGENT_COURSE_COLUMNS = (
    "c.title", "c.teacher", "c.institution", "c.category", "c.subcategory", "c.tags", "c.summary",
)


def _agent_course_score(course, terms):
    """课程元数据命中越靠前权重越高，避免字幕顺带提及的课程挤掉真正的相关课程。"""
    title = (course.get("title") or "").casefold()
    tags = (course.get("tags") or "").casefold()
    subcategory = (course.get("subcategory") or "").casefold()
    category = (course.get("category") or "").casefold()
    people = " ".join((course.get("teacher") or "", course.get("institution") or "")).casefold()
    summary = (course.get("summary") or "").casefold()
    score = 0
    for term in terms:
        term = (term or "").casefold()
        if not term:
            continue
        if term in title:
            score += 20
        elif term in tags:
            score += 12
        elif term in subcategory:
            score += 10
        elif term in category:
            score += 8
        elif term in people:
            score += 5
        elif term in summary:
            score += 2
    return score


def _search_agent_courses(db, message, terms, limit=5):
    """只按课程元数据检索，避免字幕中提到关键词的无关课程混入上下文。"""
    queries = [term for term in [message, *terms] if term]
    if not queries:
        return []
    parts, values = [], []
    for query in queries:
        for column in _AGENT_COURSE_COLUMNS:
            parts.append(f"{column} LIKE ?")
            values.append(f"%{query}%")
    rows = db.execute(
        f"""SELECT DISTINCT c.* FROM courses c
            WHERE c.access_type='free'
              AND COALESCE(c.availability,'unknown') NOT IN ('missing','private')
              AND ({' OR '.join(parts)})
            ORDER BY c.updated_at DESC, c.title LIMIT 100""",
        values,
    ).fetchall()
    courses = [dict(row) for row in rows]
    for course in courses:
        course["_agent_score"] = _agent_course_score(course, [message, *terms])
    courses.sort(key=lambda course: -course["_agent_score"])
    for course in courses:
        course.pop("_agent_score", None)
    return courses[:limit]


def _search_agent_context(db, message, limit=5):
    """检索站内课程与字幕：课程看元数据相关度，字幕按问题关键词依次匹配。"""
    subject_terms = _subject_terms(message)
    courses = _search_agent_courses(db, message, subject_terms, limit)
    if not courses:
        # 学科词表没覆盖的领域（如「国学」）退回 2 字片段，避免整句 LIKE 命中 0 条
        courses = _search_agent_courses(db, message, _agent_bigram_terms(message), limit)
    subtitles = []
    for term in _agent_query_terms(message):
        subtitles = search_subtitles(db, term, limit=limit)
        if subtitles:
            break
    return courses, subtitles


def _pick_provider():
    """按配置自动选择第一个有 API Key 的 LLM 提供商（OpenRouter 优先）"""
    if cfg.LLM_PROVIDER != "auto":
        return cfg.LLM_PROVIDER
    for provider, key in [
        ("openrouter", getattr(cfg, "OPENROUTER_API_KEY", "")),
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


def _call_openrouter(api_key, model, messages, base_url=None, enforce_provider=True):
    """调用 OpenRouter（OpenAI 兼容协议），返回 (content, reasoning_details)。

    与 tests/openrouter.py 一致：限定 provider、开启 reasoning，
    并把模型返回的 reasoning_details 原样留给下一轮回传。
    """
    payload = {"model": model, "messages": messages, "max_tokens": 1024}
    providers = [p.strip() for p in (getattr(cfg, "OPENROUTER_PROVIDER", "") or "").split(",") if p.strip()]
    if providers and enforce_provider:
        payload["provider"] = {"only": providers, "allow_fallbacks": False}
    if getattr(cfg, "OPENROUTER_REASONING", False):
        payload["reasoning"] = {"enabled": True}
    base = base_url or getattr(cfg, "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    req = urllib.request.Request(
        f"{base.rstrip('/')}/chat/completions",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "X-Title": "GuozhenServer",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "ignore")[:300]
        raise RuntimeError(f"HTTP {e.code}: {detail}") from e
    message = (data.get("choices") or [{}])[0].get("message") or {}
    return message.get("content") or "", message.get("reasoning_details")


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


COURSE_AGENT_SYSTEM_PROMPT = """你是果真Server 公开课助手，唯一职责是回答与公开课有关的问题：
- 根据用户兴趣推荐课程
- 解释课程内容、难度和适合人群
- 比较不同平台/课程的学习路径
- 回答课程学习方法类的问题

严格限制：
- 只讨论课程、学科学习、上课平台相关的内容。与课程无关的问题（代写代码或作业、医疗诊断、法律纠纷、时政、情感、八卦、代笔翻译/写作等）一律礼貌拒绝，并引导用户回到课程话题。
- 不编造课程信息：以提供的检索结果为准；检索结果里没有的课程，明确说明"暂未收录"。
- 用中文回答，简洁友好。"""

# 多轮对话最多保留的消息条数（4 轮问答）
MAX_AGENT_HISTORY = 8
# 同时保留的会话数量上限，避免内存无限增长
MAX_AGENT_CONVERSATIONS = 200
_AGENT_CONVERSATIONS = {}
_AGENT_CONVERSATIONS_LOCK = threading.Lock()


def _agent_conversation(conversation_id=""):
    """按会话 id 取出或创建多轮上下文，返回 (conversation_id, messages)。"""
    conversation_id = (conversation_id or "").strip() or secrets.token_hex(8)
    with _AGENT_CONVERSATIONS_LOCK:
        if conversation_id not in _AGENT_CONVERSATIONS:
            while len(_AGENT_CONVERSATIONS) >= MAX_AGENT_CONVERSATIONS:
                _AGENT_CONVERSATIONS.pop(next(iter(_AGENT_CONVERSATIONS)))
            _AGENT_CONVERSATIONS[conversation_id] = []
        return conversation_id, _AGENT_CONVERSATIONS[conversation_id]


def _append_agent_turn(conversation, user_content, reply, reasoning_details=None):
    """记录一轮问答，reasoning_details 原样保存供下一轮回传。"""
    conversation.append({"role": "user", "content": user_content})
    assistant = {"role": "assistant", "content": reply}
    if reasoning_details:
        assistant["reasoning_details"] = reasoning_details
    conversation.append(assistant)
    del conversation[:-MAX_AGENT_HISTORY]


def _history_for(provider, history):
    """非 OpenRouter 提供商不认识 reasoning_details，发送前剔除。"""
    if provider == "openrouter":
        return [dict(message) for message in history]
    return [{k: v for k, v in message.items() if k != "reasoning_details"} for message in history]


def agent_chat(user_message, search_context="", conversation=None):
    """调用 LLM，结合课程检索结果回答课程相关问题。

    conversation 为可选的会话上下文列表，函数会原地追加本轮问答，
    以便后续轮次携带 reasoning_details 继续推理。
    """
    if not _is_course_related(user_message):
        return "restricted", COURSE_ONLY_REPLY

    provider = _pick_provider()
    if not provider:
        return None, "未配置 LLM API Key，请在 config.py 或 .env 中填入 OPENROUTER_API_KEY（或其他 LLM 提供商的 Key）。"

    user_content = user_message
    if search_context:
        user_content = f"用户问题：{user_message}\n\n相关课程检索结果：\n{search_context}"

    history = list(conversation or [])[-MAX_AGENT_HISTORY:]
    messages = [{"role": "system", "content": COURSE_AGENT_SYSTEM_PROMPT}]
    messages.extend(_history_for(provider, history))
    messages.append({"role": "user", "content": user_content})

    reasoning_details = None
    try:
        if provider == "openrouter":
            fallbacks = [name.strip() for name in
                         (getattr(cfg, "OPENROUTER_FALLBACK_MODELS", "") or "").split(",")
                         if name.strip()]
            models = [getattr(cfg, "OPENROUTER_MODEL", "baidu/ernie-5.5-flash-preview:free")] + fallbacks
            reply, reasoning_details = "", None
            for index, model in enumerate(models):
                try:
                    reply, reasoning_details = _call_openrouter(
                        getattr(cfg, "OPENROUTER_API_KEY", ""), model, messages,
                        enforce_provider=(index == 0))
                    break
                except Exception:
                    if index == len(models) - 1:
                        raise
        elif provider == "anthropic":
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
        if not (reply or "").strip():
            reply = "抱歉，我这次没有生成回答，请换个问法再试一次。"
        if conversation is not None:
            _append_agent_turn(conversation, user_content, reply, reasoning_details)
        return provider, reply
    except Exception as e:
        print(f"LLM 调用失败（{provider}）：{e}", file=sys.stderr)
        detail = str(e)
        if "urlopen error" in detail or "timed out" in detail.lower():
            return provider, "课程助手暂时无法连接模型服务，请稍后再试。"
        if detail.startswith("HTTP 429"):
            return provider, "课程助手当前请求较多（模型限流），请稍后再试。"
        if detail.startswith("HTTP 5"):
            return provider, "课程助手暂时不可用（模型服务异常），请稍后再试。"
        return provider, f"LLM 调用失败（{provider}）：{e}"


# ── 申请接入 ──────────────────────────────────────────────────────────────
PLANS = {
    "personal_free":    {"label": "个人免费版", "type": "personal",   "quota": cfg.PLAN_FREE_PERSONAL,  "price": 0},
    "enterprise_free":  {"label": "企业免费版", "type": "enterprise", "quota": cfg.PLAN_FREE_ENTERPRISE, "price": 0},
    "enterprise_pro":   {"label": "企业专业版", "type": "enterprise", "quota": 100_000,                 "price": 299},
    "enterprise_scale": {"label": "企业旗舰版", "type": "enterprise", "quota": 1_000_000,               "price": 999},
}


# ── 邮件通知 ──────────────────────────────────────────────────────────────
# 匿名接口按 IP 限流：申请提交、Agent 提问、公开搜索、登录注册
APPLY_RATE_LIMIT = int(getattr(cfg, "RATE_LIMIT_APPLY_PER_HOUR", 5))
APPLY_RATE_WINDOW = 3600
_RATE_BUCKETS = {}
_RATE_LOCK = threading.Lock()

# 反向代理（nginx / Cloudflare Tunnel）直连本机时，真实 IP 只能从转发头读取。
# 仅当直连对端属于受信代理时才信任转发头，避免公网请求伪造 X-Forwarded-For 绕过限流。
TRUSTED_PROXY_IPS = {
    ip.strip() for ip in os.environ.get("TRUSTED_PROXY_IPS", "127.0.0.1,::1").split(",") if ip.strip()
}


def _client_ip(handler):
    """解析真实客户端 IP；非受信代理直连时忽略转发头。"""
    peer = handler.client_address[0] if handler.client_address else ""
    if peer not in TRUSTED_PROXY_IPS:
        return peer
    headers = handler.headers
    for name in ("CF-Connecting-IP", "X-Real-IP"):
        value = (headers.get(name) or "").strip()
        if value:
            return value
    forwarded = (headers.get("X-Forwarded-For") or "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip()
    return peer


def _rate_limited(bucket, client_ip, limit, window):
    """通用按 IP 限流（bucket 区分用途），返回 True 表示已超限。"""
    now = time.monotonic()
    key = f"{bucket}:{client_ip}"
    with _RATE_LOCK:
        stamps = [stamp for stamp in _RATE_BUCKETS.get(key, []) if now - stamp < window]
        if len(stamps) >= limit:
            _RATE_BUCKETS[key] = stamps
            return True
        stamps.append(now)
        _RATE_BUCKETS[key] = stamps
        if len(_RATE_BUCKETS) > 2000:
            for name, items in list(_RATE_BUCKETS.items()):
                if not items or now - items[-1] >= window:
                    _RATE_BUCKETS.pop(name, None)
        return False


def _apply_rate_limited(client_ip):
    return _rate_limited("apply", client_ip, APPLY_RATE_LIMIT, APPLY_RATE_WINDOW)


def _smtp_sender():
    return (getattr(cfg, "SMTP_HOST", ""), getattr(cfg, "SMTP_FROM", "") or getattr(cfg, "SMTP_USER", ""))


def email_configured():
    """SMTP 是否已配置（未配置时申请照常入库，只是不发信）。"""
    host, sender = _smtp_sender()
    return bool(host and sender)


def send_mail(to_address, subject, body, reply_to=""):
    """发送纯文本邮件，返回 (是否成功, 错误信息)。"""
    host, sender = _smtp_sender()
    if not host or not sender:
        return False, "未配置 SMTP"
    message = EmailMessage()
    message["From"] = sender
    message["To"] = to_address
    message["Subject"] = subject
    if reply_to:
        message["Reply-To"] = reply_to
    message.set_content(body)
    port = int(getattr(cfg, "SMTP_PORT", 465))
    try:
        if getattr(cfg, "SMTP_USE_SSL", True):
            smtp = smtplib.SMTP_SSL(host, port, timeout=10)
        else:
            smtp = smtplib.SMTP(host, port, timeout=10)
            smtp.starttls()
        with smtp:
            user = getattr(cfg, "SMTP_USER", "")
            if user:
                smtp.login(user, getattr(cfg, "SMTP_PASSWORD", ""))
            smtp.send_message(message)
        return True, ""
    except Exception as error:
        print(f"邮件发送失败（{to_address}）：{error}", file=sys.stderr)
        return False, str(error)


def notify_application(row):
    """给申请人发确认信、给管理员发通知，返回发送结果。"""
    if not email_configured():
        return {"configured": False, "applicant_sent": False, "admin_sent": False}
    plan_label = PLANS.get(row["plan"], {}).get("label", row["plan"])
    applicant_body = (
        f"你好 {row['name']}：\n\n"
        f"我们已收到你提交的「果真Server 公开课数据 API」接入申请。\n\n"
        f"申请编号：#{row['id']}\n"
        f"套餐：{plan_label}\n"
        f"联系邮箱：{row['contact']}\n"
        f"提交时间：{row['created_at']}\n\n"
        f"我们会在 1-3 个工作日内完成审核，并通过本邮箱回复结果。\n"
        f"（本邮件由系统自动发送，请勿直接回复。）\n"
    )
    applicant_sent, _ = send_mail(
        row["contact"], f"【果真Server】已收到你的接入申请 #{row['id']}", applicant_body)

    admin_sent = False
    admin_address = getattr(cfg, "APPLY_NOTIFY_EMAIL", "")
    if admin_address:
        admin_body = (
            f"新的 API 接入申请：\n\n"
            f"申请编号：#{row['id']}\n"
            f"类型：{row['type']}\n"
            f"姓名/机构：{row['name']}\n"
            f"联系邮箱：{row['contact']}\n"
            f"套餐：{plan_label}\n"
            f"平台：{row['platform'] or '（未填写）'}\n"
            f"用途：{row['description'] or '（未填写）'}\n"
            f"提交时间：{row['created_at']}\n\n"
            f"如需跟进，可直接回复本邮件联系申请人。\n"
        )
        admin_sent, _ = send_mail(
            admin_address, f"【新申请】#{row['id']} {row['name']} · {plan_label}",
            admin_body, reply_to=row["contact"])
    return {"configured": True, "applicant_sent": applicant_sent, "admin_sent": admin_sent}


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
    if len(contact) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", contact):
        return None, "请填写有效的联系邮箱"
    name = name[:80]
    platform = platform[:120]
    description = description[:2000]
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


# ── MCP 工具（8 个能力）──────────────────────────────────────────────────
MCP_PROTOCOL_VERSION = "2025-06-18"


class McpToolError(Exception):
    """工具参数不合法时抛出，以 isError 结果返回给客户端。"""


def _bounded_limit(args, default=10, maximum=50):
    value = args.get("limit")
    if value in (None, ""):
        return default
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise McpToolError("limit 必须是整数")
    return max(1, min(value, maximum))


def _course_brief(row):
    return {
        "id": row["id"],
        "title": row["title"],
        "platform": row["platform"],
        "url": row["url"],
        "teacher": row["teacher"],
        "institution": row["institution"],
        "category": row["category"],
        "subcategory": row["subcategory"],
        "course_type": row["course_type"],
        "rating": row["rating_value"],
        "rating_scale": row["rating_scale"],
        "cover_url": row["cover_url"],
        "availability": row["availability"] if "availability" in row.keys() else "unknown",
    }


def _mcp_search_courses(db, args):
    query = (args.get("query") or "").strip()
    if not query:
        raise McpToolError("query 不能为空")
    rows = search(db, query, args.get("category") or "", args.get("platform") or "",
                  _bounded_limit(args, 10))
    return {"query": query, "count": len(rows), "courses": [_course_brief(row) for row in rows]}


def _mcp_search_subtitles(db, args):
    query = (args.get("query") or "").strip()
    if not query:
        raise McpToolError("query 不能为空")
    rows = search_subtitles(db, query, _bounded_limit(args, 10))
    return {"query": query, "count": len(rows), "segments": [{
        "time": row["time"],
        "text": row["text"],
        "course_title": row["course_title"],
        "platform": row["platform"],
        "course_url": row["course_url"],
        "video_url": row["video_url"],
        "page_index": row.get("page_index"),
        "part_title": row.get("part_title") or "",
        "transcript_type": row.get("transcript_type") or "platform",
    } for row in rows]}


def _mcp_get_course(db, args):
    course_id = (args.get("course_id") or "").strip()
    if not course_id:
        raise McpToolError("course_id 不能为空")
    course = get_course(db, course_id)
    return {"found": bool(course), "course": course}


def _mcp_get_taxonomy(db, args):
    return {"taxonomy": TAXONOMY}


def _mcp_get_coverage(db, args):
    rows = coverage_rows(db)
    return {"subjects": len(rows), "coverage": rows}


def _mcp_list_platforms(db, args):
    return {"platforms": platform_rows(db)}


def _mcp_recommend_courses(db, args):
    goal = (args.get("goal") or args.get("query") or "").strip()
    if not goal:
        raise McpToolError("goal 不能为空")
    limit = _bounded_limit(args, 5, 20)
    category, subcategory = classify_course(goal)
    courses = search(db, goal, limit=limit)
    if len(courses) < limit and category and category != "跨学科与通识":
        seen = {row["id"] for row in courses}
        for row in search(db, "", category=category, limit=limit):
            if row["id"] not in seen:
                courses.append(row)
                seen.add(row["id"])
            if len(courses) >= limit:
                break
    return {
        "goal": goal,
        "matched_category": category,
        "matched_subcategory": subcategory,
        "count": len(courses),
        "courses": [_course_brief(row) for row in courses[:limit]],
    }


def _mcp_ask_course_agent(db, args):
    message = (args.get("message") or "").strip()
    if not message:
        raise McpToolError("message 不能为空")
    courses, subtitles = _search_agent_context(db, message)
    context = [f"课程：{row['title']}（{row['platform']}）" for row in courses[:3]]
    context += [f"字幕[{row['time']}]：{row['text']} — {row['course_title']}" for row in subtitles[:3]]
    provider, reply = agent_chat(message, "\n".join(context))
    return {
        "reply": reply,
        "provider": provider,
        "courses": [_course_brief(row) for row in courses[:3]],
        "subtitles": [{"time": row["time"], "text": row["text"],
                       "course_title": row["course_title"], "course_url": row["course_url"]}
                      for row in subtitles[:3]],
    }


MCP_TOOLS = {
    "search_courses": {
        "title": "课程搜索",
        "description": "按关键词搜索免费公开课，返回标题、平台、教师、学科分类和跳转链接。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "搜索关键词，如「线性代数」"},
                "category": {"type": "string", "description": "一级学科，如「计算机与信息」"},
                "platform": {"type": "string", "description": "平台，如「B站公开课」"},
                "limit": {"type": "integer", "description": "返回数量，默认 10，最大 50"},
            },
            "required": ["query"],
        },
        "handler": _mcp_search_courses,
    },
    "search_subtitles": {
        "title": "字幕检索",
        "description": "在视频字幕中全文检索，返回命中片段、时间戳和课程跳转链接。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "要在字幕里检索的关键词"},
                "limit": {"type": "integer", "description": "返回数量，默认 10，最大 50"},
            },
            "required": ["query"],
        },
        "handler": _mcp_search_subtitles,
    },
    "get_course": {
        "title": "课程详情",
        "description": "按课程 id 获取单门课程详情，含字幕片段数量。",
        "inputSchema": {
            "type": "object",
            "properties": {"course_id": {"type": "string", "description": "课程 id"}},
            "required": ["course_id"],
        },
        "handler": _mcp_get_course,
    },
    "get_taxonomy": {
        "title": "学科目录",
        "description": "获取一级/二级学科目录，用于筛选课程分类。",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _mcp_get_taxonomy,
    },
    "get_coverage": {
        "title": "收录覆盖",
        "description": "按学科统计课程、可检索课程和带评价课程的数量。",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _mcp_get_coverage,
    },
    "list_platforms": {
        "title": "来源平台",
        "description": "列出收录的来源平台及各自的课程、字幕统计。",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _mcp_list_platforms,
    },
    "recommend_courses": {
        "title": "课程推荐",
        "description": "按学习目标推荐课程，自动匹配学科分类并返回推荐理由字段。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "goal": {"type": "string", "description": "学习目标，如「零基础学机器学习」"},
                "limit": {"type": "integer", "description": "返回数量，默认 5，最大 20"},
            },
            "required": ["goal"],
        },
        "handler": _mcp_recommend_courses,
    },
    "ask_course_agent": {
        "title": "课程问答",
        "description": "就公开课相关的问题咨询 AI 课程助手，回答结合站内课程检索结果。",
        "inputSchema": {
            "type": "object",
            "properties": {"message": {"type": "string", "description": "关于公开课的问题"}},
            "required": ["message"],
        },
        "handler": _mcp_ask_course_agent,
    },
}


# ── MCP (Model Context Protocol) ─────────────────────────────────────────
# ── MCP Streamable HTTP（JSON-RPC 2.0）──────────────────────────────────
MCP_SESSION_LIMIT = 500
MCP_SESSIONS = {}
MCP_SESSIONS_LOCK = threading.Lock()


def mcp_session_open(key_id):
    session_id = secrets.token_hex(16)
    with MCP_SESSIONS_LOCK:
        if len(MCP_SESSIONS) >= MCP_SESSION_LIMIT:
            MCP_SESSIONS.pop(next(iter(MCP_SESSIONS)))
        MCP_SESSIONS[session_id] = {"key_id": key_id, "created": time.monotonic()}
    return session_id


def mcp_session_valid(session_id, key_id):
    """兼容不发送 Mcp-Session-Id 的客户端；发送了则必须属于同一 Key。"""
    if not session_id:
        return True
    with MCP_SESSIONS_LOCK:
        session = MCP_SESSIONS.get(session_id)
    return bool(session and session["key_id"] == key_id)


def mcp_session_close(session_id):
    with MCP_SESSIONS_LOCK:
        MCP_SESSIONS.pop(session_id, None)


def public_base_url(handler):
    """站点对外根地址：优先 SITE_PUBLIC_URL，其次按反代头推断（非本地默认 https）。"""
    configured = (getattr(cfg, "SITE_PUBLIC_URL", "") or "").rstrip("/")
    if configured:
        return configured
    host = handler.headers.get("X-Forwarded-Host") or handler.headers.get("Host") or "localhost:8000"
    proto = handler.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
    if not proto:
        proto = "http" if host.startswith(("localhost", "127.0.0.1")) else "https"
    return f"{proto}://{host}"


def mcp_public_url(handler):
    """MCP 服务对外地址：优先 MCP_PUBLIC_URL，否则由站点根地址拼接。"""
    configured = getattr(cfg, "MCP_PUBLIC_URL", "")
    if configured:
        return configured
    return f"{public_base_url(handler)}/ai-mcp/streamable/mcp"


# ── A2A (Google Agent-to-Agent Protocol) ─────────────────────────────────
A2A_AGENT_CARD = {
    "name": "果真Server Agent",
    "description": "公开课索引 Agent，可搜索课程、检索字幕时间戳、推荐课程并回答课程问题",
    "url": "",          # 运行时按请求 Host / SITE_PUBLIC_URL 填入
    "version": SERVER_VERSION,
    "capabilities": {
        "streaming": False,
        "pushNotifications": False,
    },
    "skills": [
        {
            "id": name,
            "name": tool["title"],
            "description": tool["description"],
            "tags": ["courses", "education", "open-course"],
            "inputModes": ["text"],
            "outputModes": ["text", "data"],
        }
        for name, tool in MCP_TOOLS.items()
    ],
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

    if not _is_course_related(text):
        return {
            "id": task_id, "sessionId": session_id,
            "status": {"state": "completed"},
            "artifacts": [{"parts": [{"type": "text", "text": COURSE_ONLY_REPLY}]}],
        }

    # 自动检索 + Agent 回答
    with connect() as db:
        courses, subtitles = _search_agent_context(db, text)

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
            "subtitles": [{"time": s["time"], "text": s["text"], "course_title": s["course_title"], "course_url": s["course_url"], "video_url": s["video_url"], "page_index": s.get("page_index"), "part_title": s.get("part_title") or ""} for s in subtitles],
        }}]})

    return {
        "id": task_id,
        "sessionId": session_id,
        "status": {"state": "completed"},
        "artifacts": artifacts,
    }


# ── HTTP Handler ──────────────────────────────────────────────────────────
# 静态服务白名单：只暴露站点页面与品牌资源。
# 使用 SimpleHTTPRequestHandler 直接以仓库根目录为根时，.env / config.py / 数据库 /
# 源码 / .git 都会变成可下载文件，因此必须显式允许，而不是显式禁止。
STATIC_FILES = {
    "/", "/index.html", "/about.html", "/account.html",
    "/terms.html", "/privacy.html", "/404.html",
    "/app.js", "/account.js", "/legal.js", "/styles.css",
    "/robots.txt", "/sitemap.xml",
}
STATIC_DIRS = ("/logos/",)
STATIC_SUFFIXES = (".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico",
                   ".woff", ".woff2")


def static_path_allowed(path):
    """判断请求路径是否属于可公开的静态资源。"""
    if path in STATIC_FILES:
        return True
    return path.startswith(STATIC_DIRS) and path.lower().endswith(STATIC_SUFFIXES)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        self._cache_control = None
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        if self._cache_control:
            self.send_header("Cache-Control", self._cache_control)
        super().end_headers()

    def send_error(self, code, message=None, explain=None):
        # 404 返回站点页面，与线上 Worker（not_found_handling: 404-page）保持一致。
        if code == 404:
            self.serve_404_page()
            return
        super().send_error(code, message, explain)

    def serve_404_page(self):
        page = ROOT / "404.html"
        if not page.is_file():
            self.json_response({"error": "not found"}, 404)
            return
        body = page.read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json_response(self, obj, status=200, headers=None):
        body = json.dumps(obj, ensure_ascii=False, indent=None).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers",
                         "Content-Type, Authorization, x-api-key, Mcp-Session-Id, MCP-Protocol-Version")
        self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(length) if length else b""

    # ── A2A 公共鉴权 ──────────────────────────────────────────────────────
    def a2a_authorize(self):
        """校验 x-api-key 并计入 QPS/额度/用量；失败时已写响应，返回 None。"""
        api_key = (self.headers.get("x-api-key") or "").strip()
        if not api_key:
            self.json_response({"error": "unauthorized", "message": "缺少 x-api-key"}, 401)
            return None
        with connect() as db:
            key = _api_key_data(db, api_key)
            if not key:
                self.json_response({"error": "unauthorized", "message": "x-api-key 无效或已撤销"}, 401)
                return None
            if not _qps_allow(key["id"], "a2a", key["qps"]):
                self.json_response({"error": "请求过于频繁（超出 QPS 限制）"}, 429)
                return None
            if _account_used(db, key["user_id"]) >= _account_quota():
                self.json_response({"error": "本月额度已用完"}, 429)
                return None
            db.execute("UPDATE user_api_keys SET used_this_month=used_this_month+1 WHERE id=?",
                       (key["id"],))
            _record_usage(db, key, "api", urlparse(self.path).path)
            return key

    def a2a_jsonrpc_error(self, request_id, code, message, status=200):
        self.json_response({"jsonrpc": "2.0", "id": request_id,
                            "error": {"code": code, "message": message}}, status)

    # ── MCP Streamable HTTP ───────────────────────────────────────────────
    def mcp_error(self, request_id, code, message, status):
        self.json_response({"jsonrpc": "2.0", "id": request_id,
                            "error": {"code": code, "message": message}}, status)

    def empty_response(self, status=202, headers=None):
        self.send_response(status)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def handle_mcp(self, payload):
        request_id = payload.get("id")
        method = payload.get("method") or ""
        params = payload.get("params") or {}
        api_key = (self.headers.get("x-api-key") or self.headers.get("X-Api-Key") or "").strip()
        if not api_key:
            self.mcp_error(request_id, -32001, "unauthorized", 401)
            return
        session_id = (self.headers.get("Mcp-Session-Id") or "").strip()
        with connect() as db:
            key = _api_key_data(db, api_key)
            if not key:
                self.mcp_error(request_id, -32001, "unauthorized", 401)
                return
            if not mcp_session_valid(session_id, key["id"]):
                self.mcp_error(request_id, -32003, "session not found", 404)
                return

            if method == "initialize":
                session = mcp_session_open(key["id"])
                _record_usage(db, key, "mcp_protocol", "initialize")
                result = {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "guozhen-mcp", "title": "果真Server 公开课 MCP",
                                   "version": "1.0.0"},
                    "instructions": "检索公开课与视频字幕。每次工具调用计 1 次用量。",
                }
                self.json_response({"jsonrpc": "2.0", "id": request_id, "result": result},
                                   headers={"Mcp-Session-Id": session})
                return

            if method in {"notifications/initialized", "notifications/cancelled"}:
                _record_usage(db, key, "mcp_protocol", method)
                self.empty_response(202)
                return

            if method == "ping":
                self.json_response({"jsonrpc": "2.0", "id": request_id, "result": {}})
                return

            enabled = _key_capabilities(key)

            if method == "tools/list":
                _record_usage(db, key, "mcp_protocol", "tools/list")
                tools = [{"name": name, "description": MCP_TOOLS[name]["description"],
                          "inputSchema": MCP_TOOLS[name]["inputSchema"]}
                         for name in MCP_TOOLS if name in enabled]
                self.json_response({"jsonrpc": "2.0", "id": request_id, "result": {"tools": tools}})
                return

            if method == "tools/call":
                name = params.get("name") or ""
                arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
                if name not in MCP_TOOLS:
                    self.mcp_error(request_id, -32602, f"unknown tool: {name}", 400)
                    return
                if not enabled:
                    self.mcp_error(request_id, -32003,
                                   "forbidden: no MCP capability enabled for this key", 403)
                    return
                if name not in enabled:
                    self.mcp_error(request_id, -32003, f"forbidden: {name} not enabled", 403)
                    return
                if not _qps_allow(key["id"], f"mcp:{name}", key["qps"]):
                    self.mcp_error(request_id, -32004, "rate limited (QPS)", 429)
                    return
                if _account_used(db, key["user_id"]) >= _account_quota():
                    self.mcp_error(request_id, -32004, "monthly quota exhausted", 429)
                    return
                db.execute("UPDATE user_api_keys SET used_this_month=used_this_month+1 WHERE id=?",
                           (key["id"],))
                try:
                    data = MCP_TOOLS[name]["handler"](db, arguments)
                except McpToolError as error:
                    _record_usage(db, key, "mcp", name)
                    self.json_response({"jsonrpc": "2.0", "id": request_id, "result": {
                        "content": [{"type": "text", "text": str(error)}], "isError": True}})
                    return
                except Exception as error:
                    _record_usage(db, key, "mcp", name)
                    print(f"MCP 工具执行失败（{name}）：{error}", file=sys.stderr)
                    self.json_response({"jsonrpc": "2.0", "id": request_id, "result": {
                        "content": [{"type": "text", "text": f"工具执行失败：{error}"}],
                        "isError": True}})
                    return
                _record_usage(db, key, "mcp", name)
                self.json_response({"jsonrpc": "2.0", "id": request_id, "result": {
                    "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                    "structuredContent": data,
                    "isError": False}})
                return

            self.mcp_error(request_id, -32601, f"method not found: {method}", 404)

    def do_DELETE(self):
        """MCP 会话终止（Streamable HTTP 可选能力）。"""
        path = urlparse(self.path).path
        if path != "/ai-mcp/streamable/mcp":
            self.json_response({"error": "not found"}, 404)
            return
        api_key = (self.headers.get("x-api-key") or "").strip()
        with connect() as db:
            key = _api_key_data(db, api_key) if api_key else None
        if not key:
            self.json_response({"error": "unauthorized"}, 401)
            return
        mcp_session_close((self.headers.get("Mcp-Session-Id") or "").strip())
        self.empty_response(204)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers",
                         "Content-Type, Authorization, x-api-key, Mcp-Session-Id, MCP-Protocol-Version")
        self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id")
        self.end_headers()

    def do_GET(self):
        p = urlparse(self.path)
        qs = parse_qs(p.query, encoding="utf-8")
        path = p.path

        if path.startswith("/api/") and not path.startswith(("/api/account", "/api/auth/")):
            bearer = _bearer_token(self)
            if bearer:
                with connect() as db:
                    key = _api_key_data(db, bearer)
                    if not key:
                        self.json_response({"error": "API key 无效或已撤销"}, 401)
                        return
                    if not _qps_allow(key["id"], path, key["qps"]):
                        self.json_response({"error": "请求过于频繁（超出 QPS 限制）"}, 429)
                        return
                    if _account_used(db, key["user_id"]) >= _account_quota():
                        self.json_response({"error": "本月额度已用完"}, 429)
                        return
                    db.execute("UPDATE user_api_keys SET used_this_month=used_this_month+1 WHERE id=?",
                               (key["id"],))
                    _record_usage(db, key, "api", path)

        if path == "/ai-mcp/streamable/mcp":
            self.json_response({"error": "该端点只支持 POST（Streamable HTTP）"}, 405)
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
                usage = _account_usage(db, user["id"])
                user_data = dict(user)
                user_data["is_admin"] = _is_admin(user)
                self.json_response({"user": user_data, "usage": usage,
                    "keys": [_public_key(row) for row in keys],
                    "mcp": {
                        "endpoint": mcp_public_url(self),
                        "protocol": "Streamable HTTP（JSON-RPC 2.0）",
                        "timeout_seconds": 60,
                        "auth_header": "x-api-key",
                        "tools": [{"name": name, "description": tool["description"]}
                                  for name, tool in MCP_TOOLS.items()],
                    }})
            return

        # ── 使用统计 ──────────────────────────────────────────────────────
        if path == "/api/account/usage":
            try:
                days = max(1, min(int(qs.get("days", ["30"])[0]), 90))
            except ValueError:
                days = 30
            with connect() as db:
                user = _session_user(db, _session_token(self))
                if not user:
                    self.json_response({"error": "请先登录"}, 401)
                    return
                since = (_utcnow() - timedelta(days=days - 1)).replace(
                    hour=0, minute=0, second=0, microsecond=0).isoformat()
                totals = {row["kind"]: row["calls"] for row in db.execute(
                    "SELECT kind,count(*) AS calls FROM usage_events WHERE user_id=? AND created_at>=? GROUP BY kind",
                    (user["id"], since))}
                by_capability = [dict(row) for row in db.execute(
                    """SELECT kind,capability,count(*) AS calls FROM usage_events
                       WHERE user_id=? AND created_at>=? GROUP BY kind,capability
                       ORDER BY calls DESC, capability""", (user["id"], since))]
                daily = [dict(row) for row in db.execute(
                    """SELECT substr(created_at,1,10) AS day,
                              sum(CASE WHEN kind='api' THEN 1 ELSE 0 END) AS api_calls,
                              sum(CASE WHEN kind='mcp' THEN 1 ELSE 0 END) AS mcp_calls,
                              sum(CASE WHEN kind='mcp_protocol' THEN 1 ELSE 0 END) AS protocol_calls
                       FROM usage_events WHERE user_id=? AND created_at>=?
                       GROUP BY day ORDER BY day""", (user["id"], since))]
            self.json_response({
                "days": days,
                "totals": {
                    "api_calls": totals.get("api", 0),
                    "mcp_calls": totals.get("mcp", 0),
                    "protocol_calls": totals.get("mcp_protocol", 0),
                    "all_calls": sum(totals.values()),
                },
                "by_capability": by_capability,
                "daily": daily,
                "mcp_tool_count": len(MCP_TOOLS),
            })
            return

        # ── 管理端：申请审核 ──────────────────────────────────────────────
        if path == "/api/admin/applications":
            with connect() as db:
                user = _session_user(db, _session_token(self))
                if not user:
                    self.json_response({"error": "请先登录"}, 401)
                    return
                if not _is_admin(user):
                    self.json_response({"error": "需要管理员权限"}, 403)
                    return
                status = qs.get("status", [""])[0].strip()
                sql = "SELECT * FROM access_applications"
                values = []
                if status:
                    sql += " WHERE status=?"
                    values.append(status)
                sql += " ORDER BY id DESC LIMIT 200"
                rows = [dict(row) for row in db.execute(sql, values)]
                counts = {row["status"]: row["total"] for row in db.execute(
                    "SELECT status,count(*) AS total FROM access_applications GROUP BY status")}
            self.json_response({"applications": rows, "counts": counts})
            return

        if path == "/api/admin/summary":
            with connect() as db:
                user = _session_user(db, _session_token(self))
                if not user:
                    self.json_response({"error": "请先登录"}, 401)
                    return
                if not _is_admin(user):
                    self.json_response({"error": "需要管理员权限"}, 403)
                    return
                self.json_response({
                    "users": db.execute("SELECT count(*) FROM users").fetchone()[0],
                    "keys": db.execute("SELECT count(*) FROM user_api_keys WHERE revoked_at=''").fetchone()[0],
                    "pending_applications": db.execute(
                        "SELECT count(*) FROM access_applications WHERE status='pending'").fetchone()[0],
                    "courses": db.execute("SELECT count(*) FROM courses").fetchone()[0],
                    "subtitle_segments": db.execute("SELECT count(*) FROM subtitles").fetchone()[0],
                })
            return

        # ── 健康检查 ──────────────────────────────────────────────────────
        if path == "/api/health":
            with connect() as db:
                provider = _pick_provider()
                self.json_response({
                    "ok": True,
                    "project": "GuozhenServer",
                    "version": SERVER_VERSION,
                    "started_at": STARTED_AT,
                    "account_quota_monthly": _account_quota(),
                    "courses":           db.execute("SELECT count(*) FROM courses").fetchone()[0],
                    "subtitle_segments": db.execute("SELECT count(*) FROM subtitles").fetchone()[0],
                    "sources":           [dict(r) for r in db.execute("SELECT * FROM sources ORDER BY id")],
                    "llm_provider":      provider or "none",
                    "email_configured":  email_configured(),
                    "mcp_endpoint":      "/ai-mcp/streamable/mcp",
                    "a2a_endpoint":      "/.well-known/agent.json",
                })
            return

        if path == "/api/taxonomy":
            self.json_response({"taxonomy": TAXONOMY})
            return

        if path == "/api/coverage":
            with connect() as db:
                rows = coverage_rows(db)
            self.json_response({"coverage": rows})
            return

        # ── 课程搜索 ──────────────────────────────────────────────────────
        if path in {"/api/search", "/api/search_subtitles"}:
            if _rate_limited("search", _client_ip(self),
                             int(getattr(cfg, "RATE_LIMIT_SEARCH_PER_MIN", 120)), 60):
                self.json_response({"error": "搜索太频繁，请稍后再试"}, 429)
                return

        if path == "/api/search":
            q        = qs.get("q",        [""])[0].strip()
            category = qs.get("category", [""])[0].strip()
            platform = qs.get("platform", [""])[0].strip()
            try:
                limit = _query_int(qs, "limit", 200, 1, 500)
            except ValueError as error:
                self.json_response({"error": str(error)}, 400)
                return
            with connect() as db:
                rows = search(db, q, category, platform, limit)
                user = _session_user(db, _session_token(self))
                if user and rows:
                    marks = ",".join("?" for _ in rows)
                    mine = {r["course_id"]: r["value"] for r in db.execute(
                        f"SELECT course_id,value FROM course_ratings WHERE user_id=? AND course_id IN ({marks})",
                        (user["id"], *[row["id"] for row in rows]))}
                    for row in rows:
                        row["my_rating"] = mine.get(row["id"])
            self.json_response({"results": rows, "count": len(rows), "query": q})
            return

        # ── 字幕搜索 ──────────────────────────────────────────────────────
        if path == "/api/search_subtitles":
            q     = qs.get("q",     [""])[0].strip()
            try:
                limit = _query_int(qs, "limit", 100, 1, 500)
            except ValueError as error:
                self.json_response({"error": str(error)}, 400)
                return
            with connect() as db:
                rows = search_subtitles(db, q, limit)
            self.json_response({"results": rows, "count": len(rows), "query": q})
            return

        # ── 套餐列表 ──────────────────────────────────────────────────────
        if path == "/api/plans":
            self.json_response({"plans": PLANS})
            return

        # ── MCP manifest ──────────────────────────────────────────────────
        # ── A2A agent card ────────────────────────────────────────────────
        if path in {"/.well-known/agent.json", "/.well-known/agent-card.json"}:
            card = dict(A2A_AGENT_CARD)
            card["url"] = public_base_url(self) + "/a2a"
            self.json_response(card)
            return

        if path == "/":
            self.path = "/index.html"
        elif path == "/about":
            self.path = "/about.html"
        elif path == "/terms":
            self.path = "/terms.html"
        elif path == "/privacy":
            self.path = "/privacy.html"
        elif path in {"/account", "/account/"}:
            self.path = "/account.html"
        # 静态资源（页面/样式/脚本/图标）每次协商缓存，避免改完看不到
        if urlparse(self.path).path.endswith((".html", ".css", ".js", ".svg")):
            self._cache_control = "no-cache"
        if not static_path_allowed(urlparse(self.path).path):
            # 未知页面走站点 404；未知接口保持 JSON。
            if path.startswith("/api/"):
                self.json_response({"error": "not found"}, 404)
            else:
                self.serve_404_page()
            return
        super().do_GET()

    def do_HEAD(self):
        if not static_path_allowed(urlparse(self.path).path):
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        super().do_HEAD()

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
                    key = _api_key_data(db, bearer)
                    if not key:
                        self.json_response({"error": "API key 无效或已撤销"}, 401)
                        return
                    if not _qps_allow(key["id"], path, key["qps"]):
                        self.json_response({"error": "请求过于频繁（超出 QPS 限制）"}, 429)
                        return
                    if _account_used(db, key["user_id"]) >= _account_quota():
                        self.json_response({"error": "本月额度已用完"}, 429)
                        return
                    db.execute("UPDATE user_api_keys SET used_this_month=used_this_month+1 WHERE id=?",
                               (key["id"],))
                    _record_usage(db, key, "api", path)

        # ── MCP Streamable HTTP ───────────────────────────────────────────
        if path == "/ai-mcp/streamable/mcp":
            if not isinstance(data, dict) or not data.get("method"):
                self.json_response({"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32600, "message": "invalid request"}}, 400)
                return
            self.handle_mcp(data)
            return

        if path in {"/api/auth/register", "/api/auth/login"}:
            if _rate_limited("auth", _client_ip(self),
                             int(getattr(cfg, "RATE_LIMIT_AUTH_PER_10MIN", 30)), 600):
                self.json_response({"error": "操作太频繁，请稍后再试"}, 429)
                return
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
                qps = int(getattr(cfg, "API_KEY_QPS", 2))
                db.execute("""INSERT INTO user_api_keys(id,user_id,name,secret_hash,secret_prefix,quota_monthly,reset_at,created_at,qps,mcp_capabilities)
                    VALUES(?,?,?,?,?,?,?,?,?,'')""", (key_id, user["id"], label, _token_hash(secret), secret[:12], quota,
                    next_reset.isoformat(), now.isoformat(), qps))
            self.json_response({"ok": True, "key": secret, "message": "请立即复制 API key；关闭后无法再次查看完整密钥。"}, 201)
            return

        if path.startswith("/api/account/keys/") and path.endswith("/mcp"):
            key_id = path.split("/")[-2]
            capabilities = data.get("capabilities")
            if not isinstance(capabilities, list) or not all(isinstance(name, str) for name in capabilities):
                self.json_response({"error": "capabilities 必须是字符串数组"}, 400)
                return
            unknown = [name for name in capabilities if name not in MCP_TOOLS]
            if unknown:
                self.json_response({"error": f"未知的 MCP 能力：{', '.join(unknown)}"}, 400)
                return
            capabilities = list(dict.fromkeys(capabilities))
            with connect() as db:
                user = _session_user(db, _session_token(self))
                if not user:
                    self.json_response({"error": "请先登录"}, 401)
                    return
                cur = db.execute(
                    "UPDATE user_api_keys SET mcp_capabilities=? WHERE id=? AND user_id=? AND revoked_at=''",
                    (json.dumps(capabilities), key_id, user["id"]))
                if not cur.rowcount:
                    self.json_response({"error": "API key 不存在或已撤销"}, 404)
                    return
            self.json_response({"ok": True, "key_id": key_id, "mcp_capabilities": capabilities})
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
            if _rate_limited("agent", _client_ip(self),
                             int(getattr(cfg, "RATE_LIMIT_AGENT_PER_HOUR", 20)), 3600):
                self.json_response({"error": "提问太频繁，请稍后再试"}, 429)
                return
            message = (data.get("message") or "").strip()
            if not message:
                self.json_response({"error": "message 不能为空"}, 400)
                return
            conversation_id, conversation = _agent_conversation(data.get("conversation_id") or "")
            if not _is_course_related(message):
                self.json_response({
                    "reply": COURSE_ONLY_REPLY,
                    "provider": "restricted",
                    "conversation_id": conversation_id,
                    "courses": [],
                    "subtitles": [],
                })
                return
            # 先检索相关课程作为上下文
            with connect() as db:
                courses, subtitles = _search_agent_context(db, message)
            context_lines = []
            for c in courses[:3]:
                context_lines.append(f"课程：{c['title']}（{c['platform']}）")
            for s in subtitles[:3]:
                context_lines.append(f"字幕[{s['time']}]：{s['text']} — {s['course_title']}")
            provider, reply = agent_chat(message, "\n".join(context_lines), conversation)
            self.json_response({
                "reply":    reply,
                "provider": provider,
                "conversation_id": conversation_id,
                "keywords": _subject_terms(message) or _agent_query_terms(message)[:3],
                "courses":  [{"title": c["title"], "platform": c["platform"], "url": c["url"], "cover_url": c.get("cover_url","")} for c in courses[:3]],
                "subtitles":[{"time": s["time"], "text": s["text"], "course_title": s["course_title"], "course_url": s["course_url"], "video_url": s["video_url"], "page_index": s.get("page_index"), "part_title": s.get("part_title") or "", "platform": s["platform"], "transcript_type": s.get("transcript_type","")} for s in subtitles[:3]],
            })
            return

        # ── 管理端：审批申请 ──────────────────────────────────────────────
        if path.startswith("/api/admin/applications/"):
            try:
                app_id = int(path.rstrip("/").split("/")[-1])
            except ValueError:
                self.json_response({"error": "无效的申请编号"}, 400)
                return
            new_status = (data.get("status") or "").strip()
            note = (data.get("note") or "").strip()[:500]
            if new_status not in {"approved", "rejected"}:
                self.json_response({"error": "status 只能是 approved 或 rejected"}, 400)
                return
            with connect() as db:
                user = _session_user(db, _session_token(self))
                if not user:
                    self.json_response({"error": "请先登录"}, 401)
                    return
                if not _is_admin(user):
                    self.json_response({"error": "需要管理员权限"}, 403)
                    return
                row = db.execute("SELECT * FROM access_applications WHERE id=?", (app_id,)).fetchone()
                if not row:
                    self.json_response({"error": "申请不存在"}, 404)
                    return
                db.execute("UPDATE access_applications SET status=? WHERE id=?", (new_status, app_id))
            email_result = {"configured": email_configured(), "sent": False}
            if email_configured():
                plan_label = PLANS.get(row["plan"], {}).get("label", row["plan"])
                subject = "【果真Server】接入申请已通过" if new_status == "approved" else "【果真Server】接入申请结果"
                body = (
                    f"你好 {row['name']}：\n\n"
                    f"你的接入申请 #{app_id}（{plan_label}）已{'通过审核' if new_status == 'approved' else '被驳回'}。\n"
                    + (f"备注：{note}\n" if note else "")
                    + ("\n请注册账号后在「账户管理」创建 API Key 并开通 MCP 能力。\n"
                       if new_status == "approved" else "\n如有疑问可直接回复本邮件。\n")
                    + "\n（本邮件由系统自动发送，请勿直接回复。）\n"
                )
                ok, _ = send_mail(row["contact"], subject, body)
                email_result["sent"] = ok
            self.json_response({"ok": True, "id": app_id, "status": new_status,
                                "email": email_result,
                                "note": note})
            return

        # ── 站内评分 ──────────────────────────────────────────────────────
        if path.startswith("/api/courses/") and path.endswith("/rating"):
            course_id = path.split("/")[-2]
            value = data.get("value")
            if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= 5):
                self.json_response({"error": "value 必须是 1-5 的整数"}, 400)
                return
            with connect() as db:
                user = _session_user(db, _session_token(self))
                if not user:
                    self.json_response({"error": "请先登录后再评分"}, 401)
                    return
                course = db.execute(
                    "SELECT id FROM courses WHERE id=? AND access_type='free'", (course_id,)).fetchone()
                if not course:
                    self.json_response({"error": "课程不存在"}, 404)
                    return
                now = _utcnow().isoformat()
                db.execute("""INSERT INTO course_ratings(user_id,course_id,value,created_at,updated_at)
                              VALUES(?,?,?,?,?)
                              ON CONFLICT(user_id,course_id)
                              DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at""",
                           (user["id"], course_id, value, now, now))
                summary = refresh_course_rating(db, course_id)
            self.json_response({"ok": True, "my_rating": value, "rating": summary})
            return

        # ── 申请接入 ──────────────────────────────────────────────────────
        if path == "/api/apply":
            if _apply_rate_limited(_client_ip(self)):
                self.json_response({"error": "提交太频繁，请稍后再试"}, 429)
                return
            with connect() as db:
                app_id, err = submit_application(db, data)
                row = db.execute("SELECT * FROM access_applications WHERE id=?", (app_id,)).fetchone() if app_id else None
            if err:
                self.json_response({"error": err}, 400)
                return
            email_result = notify_application(row)
            plan_info = PLANS.get(data.get("plan", ""), {})
            if not email_result["configured"]:
                message = "申请已提交（暂未配置邮件服务，我们会在后台查看）。"
            elif email_result["applicant_sent"]:
                message = f"申请已提交，确认邮件已发送至 {row['contact']}。"
            else:
                message = "申请已提交，但确认邮件发送失败，我们会在后台查看。"
            self.json_response({
                "ok": True,
                "app_id": app_id,
                "message": message,
                "plan": plan_info,
                "email": email_result,
            })
            return

        # ── A2A Task 端点 ─────────────────────────────────────────────────
        if path == "/a2a/tasks/send":
            if not self.a2a_authorize():
                return
            result = handle_a2a_task(data, public_base_url(self))
            self.json_response(result)
            return

        # ── A2A JSON-RPC（官方 SDK 使用）──────────────────────────────────
        if path == "/a2a":
            request_id = data.get("id")
            method = data.get("method") or ""
            params = data.get("params") or {}
            if not self.a2a_authorize():
                return
            if method != "message/send":
                self.a2a_jsonrpc_error(request_id, -32601, f"method not found: {method}", 404)
                return
            message = params.get("message") or {}
            parts = message.get("parts") or []
            text = " ".join(part.get("text", "") for part in parts
                            if isinstance(part, dict) and part.get("text")).strip()
            if not text:
                self.a2a_jsonrpc_error(request_id, -32602, "message.parts 里没有文本", 400)
                return
            task = handle_a2a_task({
                "id": message.get("messageId") or secrets.token_hex(8),
                "sessionId": message.get("contextId") or "",
                "message": {"parts": [{"type": "text", "text": text}]},
            }, public_base_url(self))
            text_parts = [{"kind": "text", "text": part.get("text", "")}
                          for artifact in task.get("artifacts", [])
                          for part in artifact.get("parts", []) if part.get("type") == "text"]
            data_parts = [{"kind": "data", "data": part.get("data", {})}
                          for artifact in task.get("artifacts", [])
                          for part in artifact.get("parts", []) if part.get("type") == "data"]
            result = {
                "kind": "task",
                "id": task["id"],
                "contextId": task.get("sessionId") or "",
                "status": {"state": task["status"]["state"]},
                "artifacts": [{"artifactId": "answer", "parts": text_parts + data_parts}],
            }
            self.json_response({"jsonrpc": "2.0", "id": request_id, "result": result})
            return

        self.json_response({"error": "not found"}, 404)

    def log_message(self, fmt, *args):
        print(f"{self.log_date_time_string()} {fmt % args}")


if __name__ == "__main__":
    host = cfg.HOST
    port = cfg.PORT
    provider = _pick_provider()
    print(f"果真Server  http://{host}:{port}")
    print(f"版本：{SERVER_VERSION} · 启动于 {STARTED_AT}")
    print(f"账户额度：{_account_quota()} 次/月（所有 API Key 共享）")
    print(f"数据库：{DB_PATH}")
    print(f"LLM：{provider or '未配置（Agent 问答不可用）'}")
    print(f"MCP：http://{host}:{port}/ai-mcp/streamable/mcp")
    print(f"A2A：http://{host}:{port}/.well-known/agent.json（任务需要 x-api-key）")
    # 先把建表/迁移做完：数据库正被 ingest 写入时会等待，而不是让首个请求直接断开
    connect(prepare_timeout=120).close()
    ThreadingHTTPServer((host, port), Handler).serve_forever()
