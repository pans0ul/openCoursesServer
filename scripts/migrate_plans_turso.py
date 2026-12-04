#!/usr/bin/env python3
"""在 Turso 上补充套餐字段（幂等）。

已由 `migrations/turso/0001_plans.sql` 取代，新流程请用：
    python3 scripts/migrate_turso.py --dry-run
    python3 scripts/migrate_turso.py --apply

- users.account_type / users.plan：账号级套餐，审批通过后写入
- access_applications.user_id：申请与账号的绑定，避免按邮箱匹配

SQLite 的 ADD COLUMN 不支持 IF NOT EXISTS，所以先读 PRAGMA table_info。

用法：
    python3 scripts/migrate_plans_turso.py
"""

import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.turso_credentials import token_from_env  # noqa: E402

COLUMNS = {
    "users": {
        "account_type": "TEXT NOT NULL DEFAULT 'personal'",
        "plan": "TEXT NOT NULL DEFAULT 'personal_free'",
    },
    "access_applications": {
        "user_id": "INTEGER",
    },
}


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
    return result["response"]["result"]


def column_names(url, token, table):
    result = pipeline(url, token, f"PRAGMA table_info({table})")
    cols = [col["name"] for col in result["cols"]]
    name_index = cols.index("name")
    return {row[name_index].get("value") for row in result["rows"]}


def main():
    env = load_env()
    base = env.get("TURSO_LIBSQL_URL", "")
    token = token_from_env(env)
    if not base or not token:
        print("缺少 TURSO_LIBSQL_URL / TURSO_TOKEN", file=sys.stderr)
        return 1
    url = base.replace("libsql://", "https://").rstrip("/") + "/v2/pipeline"

    for table, wanted in COLUMNS.items():
        existing = column_names(url, token, table)
        for column, definition in wanted.items():
            if column in existing:
                print(f"跳过 {table}.{column}（已存在）")
                continue
            pipeline(url, token, f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            print(f"已添加 {table}.{column}")

    ok = True
    for table, wanted in COLUMNS.items():
        existing = column_names(url, token, table)
        missing = [column for column in wanted if column not in existing]
        if missing:
            print(f"{table} 仍缺少：{', '.join(missing)}", file=sys.stderr)
            ok = False
        else:
            print(f"{table} 已就绪")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
