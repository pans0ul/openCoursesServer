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

# LLM — 填入至少一个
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

ICOURSE_APP_ID     = os.environ.get("ICOURSE_APP_ID", "")
ICOURSE_APP_SECRET = os.environ.get("ICOURSE_APP_SECRET", "")
