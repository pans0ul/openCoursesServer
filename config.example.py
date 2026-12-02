#!/usr/bin/env python3
"""
openCoursesServer 配置示例
cp config.example.py config.py  然后填入你的密钥
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent

DB_PATH = Path(os.environ.get("OPENCOURSESSERVER_DB", ROOT / "data" / "courses_catalog.db"))
HOST = os.environ.get("OPENCOURSESSERVER_HOST", "0.0.0.0")
PORT = int(os.environ.get("OPENCOURSESSERVER_PORT", "8000"))

BILIBILI_SESSDATA = os.environ.get("BILIBILI_SESSDATA", "")
YOUTUBE_API_KEY   = os.environ.get("YOUTUBE_API_KEY", "")

# LLM — 填入至少一个；配置了 OpenRouter 时优先使用 OpenRouter
OPENROUTER_API_KEY   = os.environ.get("OPENROUTER_API_KEY", "")   # sk-or-v1-...
OPENROUTER_BASE_URL  = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
OPENROUTER_MODEL     = os.environ.get("OPENROUTER_MODEL", "baidu/ernie-5.5-flash-preview:free")
# 主模型 429/5xx 时依次重试的备用模型（逗号分隔）
OPENROUTER_FALLBACK_MODELS = os.environ.get("OPENROUTER_FALLBACK_MODELS", "")
OPENROUTER_PROVIDER  = os.environ.get("OPENROUTER_PROVIDER", "baidu")
OPENROUTER_REASONING = os.environ.get("OPENROUTER_REASONING", "1") not in ("0", "false", "False")

OPENAI_API_KEY    = os.environ.get("OPENAI_API_KEY", "")        # sk-...
OPENAI_BASE_URL   = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
OPENAI_MODEL      = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")     # sk-ant-...
ANTHROPIC_MODEL   = os.environ.get("ANTHROPIC_MODEL", "claude-3-5-haiku-20241022")

GEMINI_API_KEY    = os.environ.get("GEMINI_API_KEY", "")        # AIza...
GEMINI_MODEL      = os.environ.get("GEMINI_MODEL", "gemini-1.5-flash")

ZHIPU_API_KEY     = os.environ.get("ZHIPU_API_KEY", "")         # 智谱
QWEN_API_KEY      = os.environ.get("QWEN_API_KEY", "")          # 通义千问
QWEN_BASE_URL     = os.environ.get("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
MOONSHOT_API_KEY  = os.environ.get("MOONSHOT_API_KEY", "")      # Kimi
DEEPSEEK_API_KEY  = os.environ.get("DEEPSEEK_API_KEY", "")      # DeepSeek

LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "auto")

PLAN_FREE_PERSONAL   = 1_000
PLAN_FREE_ENTERPRISE = 10_000

# SMTP 邮件（申请接入的通知）
SMTP_HOST          = os.environ.get("SMTP_HOST", "")            # 如 smtp.qq.com
SMTP_PORT          = int(os.environ.get("SMTP_PORT", "465"))     # 465=SSL，587=STARTTLS
SMTP_USER          = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD      = os.environ.get("SMTP_PASSWORD", "")
SMTP_FROM          = os.environ.get("SMTP_FROM", "") or SMTP_USER
SMTP_USE_SSL       = os.environ.get("SMTP_USE_SSL", "1") not in ("0", "false", "False")
APPLY_NOTIFY_EMAIL = os.environ.get("APPLY_NOTIFY_EMAIL", "")   # 管理员收件邮箱

# 新创建的 API Key 默认 QPS 上限（每 Key 每接口 1 秒窗口）
API_KEY_QPS = int(os.environ.get("API_KEY_QPS", "2"))
# 果真MCP 对外地址（留空则按请求 Host 自动推断）
MCP_PUBLIC_URL = os.environ.get("MCP_PUBLIC_URL", "")
# 站点对外根地址（A2A Agent Card 使用；留空按请求 Host 推断）
SITE_PUBLIC_URL = os.environ.get("SITE_PUBLIC_URL", "")

# ── 管理员与匿名限流 ─────────────────────────────────────────────────────
# 管理员邮箱（逗号分隔），可在账户页看到「申请审核」入口
ADMIN_EMAILS = os.environ.get("ADMIN_EMAILS", "")
# 匿名接口限流（按 IP）
RATE_LIMIT_APPLY_PER_HOUR   = int(os.environ.get("RATE_LIMIT_APPLY_PER_HOUR", "5"))
RATE_LIMIT_AGENT_PER_HOUR   = int(os.environ.get("RATE_LIMIT_AGENT_PER_HOUR", "20"))
RATE_LIMIT_SEARCH_PER_MIN   = int(os.environ.get("RATE_LIMIT_SEARCH_PER_MIN", "120"))
RATE_LIMIT_AUTH_PER_10MIN   = int(os.environ.get("RATE_LIMIT_AUTH_PER_10MIN", "30"))

ICOURSE_APP_ID     = os.environ.get("ICOURSE_APP_ID", "")
ICOURSE_APP_SECRET = os.environ.get("ICOURSE_APP_SECRET", "")

# ── OAuth 登录（Cloudflare Worker 边缘版）─────────────────────────────────
# 只在 Worker 里读取（wrangler secret put），本地源站仍用邮箱密码登录
GITHUB_OAUTH_CLIENT_ID     = os.environ.get("GITHUB_OAUTH_CLIENT_ID", "")
GITHUB_OAUTH_CLIENT_SECRET = os.environ.get("GITHUB_OAUTH_CLIENT_SECRET", "")
GOOGLE_OAUTH_CLIENT_ID     = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
GOOGLE_OAUTH_CLIENT_SECRET = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "")
WECHAT_OAUTH_APP_ID        = os.environ.get("WECHAT_OAUTH_APP_ID", "")
WECHAT_OAUTH_APP_SECRET    = os.environ.get("WECHAT_OAUTH_APP_SECRET", "")
