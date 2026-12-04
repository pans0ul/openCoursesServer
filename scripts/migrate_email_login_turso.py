#!/usr/bin/env python3
"""在 Turso 上创建邮箱验证码表（幂等）。

已由 `migrations/turso/0003_email_login.sql` 取代，新流程请用：
    python3 scripts/migrate_turso.py --dry-run
    python3 scripts/migrate_turso.py --apply

只存验证码的 SHA-256，不存明文；consumed_at 非空表示已使用。

用法：
    python3 scripts/migrate_email_login_turso.py
"""

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.turso_credentials import token_from_env  # noqa: E402

STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS login_codes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT NOT NULL,
        code_hash TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        consumed_at TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS login_codes_email ON login_codes(email, created_at)",
]


def load_env():
    env = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def pipeline(url, token, sql):
    body = {
        "requests": [
            {"type": "execute", "stmt": {"sql": sql, "args": []}},
            {"type": "close"},
        ]
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.load(response)
    result = payload["results"][0]
    if result["type"] == "error":
        raise RuntimeError(result["error"]["message"])
    return result


def main():
    env = load_env()
    base = env.get("TURSO_LIBSQL_URL", "")
    token = token_from_env(env)
    if not base or not token:
        print("缺少 TURSO_LIBSQL_URL / TURSO_TOKEN", file=sys.stderr)
        return 1
    url = base.replace("libsql://", "https://").rstrip("/") + "/v2/pipeline"

    for sql in STATEMENTS:
        pipeline(url, token, sql)
        print(f"ok: {sql.splitlines()[0][:70]}")

    rows = pipeline(url, token, "SELECT name FROM sqlite_master WHERE type='table' AND name='login_codes'")
    if rows["response"]["result"]["rows"]:
        print("login_codes 已就绪")
        return 0
    print("建表失败：未在 sqlite_master 中看到 login_codes", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
