#!/usr/bin/env python3
"""在 Turso 上创建 OAuth 身份表（幂等）。

已由 `migrations/turso/0002_oauth.sql` 取代，新流程请用：
    python3 scripts/migrate_turso.py --dry-run
    python3 scripts/migrate_turso.py --apply

OAuth 登录需要把「第三方账号 → 本站用户」的映射存下来，
users 表保持原样（password_hash 存空字符串），避免重建表。

用法：
    python3 scripts/migrate_oauth_turso.py
"""

import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.turso_credentials import token_from_env  # noqa: E402

STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS oauth_identities (
        provider TEXT NOT NULL,
        subject TEXT NOT NULL,
        user_id INTEGER NOT NULL,
        email TEXT DEFAULT '',
        login TEXT DEFAULT '',
        created_at TEXT NOT NULL,
        PRIMARY KEY (provider, subject)
    )""",
    "CREATE INDEX IF NOT EXISTS oauth_identities_user ON oauth_identities(user_id)",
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

    rows = pipeline(url, token, "SELECT name FROM sqlite_master WHERE type='table' AND name='oauth_identities'")
    if rows["response"]["result"]["rows"]:
        print("oauth_identities 已就绪")
        return 0
    print("建表失败：未在 sqlite_master 中看到 oauth_identities", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
