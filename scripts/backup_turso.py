#!/usr/bin/env python3
"""通过 Turso HTTP API 备份远端库（不依赖 turso CLI）。

默认备份 schema 与所有小表，跳过 `subtitles`（159 万行）和 FTS 影子表：
分P / 套餐 / 账户类迁移不会改字幕，导出字幕只会让备份变慢。需要完整备份时加
`--include-subtitles`（FTS 由 subtitles 重建，不单独导出）。

用法：
    python3 scripts/backup_turso.py
    python3 scripts/backup_turso.py --out data/backups/turso.sql
    python3 scripts/backup_turso.py --include-subtitles
"""

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.export_for_turso import quote  # noqa: E402
from scripts.turso_credentials import token_from_env  # noqa: E402

SMALL_TABLES = [
    "users",
    "courses",
    "sources",
    "course_videos",
    "course_ratings",
    "user_sessions",
    "user_api_keys",
    "usage_events",
    "access_applications",
    "oauth_identities",
    "login_codes",
]
FTS_SHADOW = {"subtitle_search", "subtitle_search_data", "subtitle_search_idx",
              "subtitle_search_content", "subtitle_search_docsize",
              "subtitle_search_config"}


def load_env():
    env = {}
    path = ROOT / ".env"
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def endpoint():
    env = load_env()
    base = (os.environ.get("TURSO_URL") or os.environ.get("TURSO_LIBSQL_URL")
            or env.get("TURSO_LIBSQL_URL") or env.get("TURSO_URL") or "").strip()
    token = token_from_env(env)
    if not base or not token:
        raise SystemExit("缺少 TURSO_URL / TURSO_LIBSQL_URL 与 TURSO_TOKEN")
    return base.replace("libsql://", "https://").rstrip("/") + "/v2/pipeline", token


def pipeline(url, token, sql, args=()):
    body = {
        "requests": [
            {"type": "execute", "stmt": {"sql": sql, "args": list(args)}},
            {"type": "close"},
        ],
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        payload = json.load(response)
    result = payload["results"][0]
    if result["type"] == "error":
        raise RuntimeError(result["error"]["message"])
    return result["response"]["result"]


def from_value(value):
    kind = value.get("type")
    if kind == "null":
        return None
    if kind == "integer":
        return int(value["value"])
    if kind == "float":
        return float(value["value"])
    if kind == "text":
        return value["value"]
    if kind == "blob":
        return bytes.fromhex(value["value"]) if value.get("value") else b""
    return value.get("value")


def schema_sql(url, token):
    result = pipeline(
        url, token,
        "SELECT type,name,sql FROM sqlite_master WHERE sql IS NOT NULL "
        "AND name NOT LIKE 'sqlite_%' ORDER BY CASE type WHEN 'table' THEN 0 "
        "WHEN 'index' THEN 1 ELSE 2 END, name",
    )
    cols = [col["name"] for col in result["cols"]]
    rows = [dict(zip(cols, [from_value(v) for v in row])) for row in result["rows"]]
    return [row["sql"] for row in rows
            if row["name"] not in FTS_SHADOW and row["sql"]]


def table_columns(url, token, table):
    result = pipeline(url, token, f'PRAGMA table_info("{table}")')
    cols = [col["name"] for col in result["cols"]]
    name_index = cols.index("name")
    return [from_value(row[name_index]) for row in result["rows"]]


def dump_table(url, token, table, out_dir, batch):
    columns = table_columns(url, token, table)
    if not columns:
        return 0
    col_sql = ",".join(f'"{name}"' for name in columns)
    inserted = 0
    last_rowid = -1
    seq = 0
    while True:
        result = pipeline(
            url, token,
            f'SELECT rowid,* FROM "{table}" WHERE rowid>? ORDER BY rowid LIMIT ?',
            [{"type": "integer", "value": str(last_rowid)},
             {"type": "integer", "value": str(batch)}],
        )
        if not result["rows"]:
            break
        values = []
        for row in result["rows"]:
            converted = [from_value(value) for value in row]
            last_rowid = converted[0]
            values.append("(" + ",".join(quote(value) for value in converted[1:]) + ")")
        seq += 1
        path = out_dir / f"{table}-{seq:04d}.sql"
        path.write_text(
            f"INSERT INTO \"{table}\" ({col_sql}) VALUES\n" + ",\n".join(values) + ";\n",
            encoding="utf-8")
        inserted += len(values)
    return inserted


def main():
    parser = argparse.ArgumentParser(description="备份 Turso 远端库")
    parser.add_argument("--out", default="", help="输出目录；默认 data/backups/turso-<时间>")
    parser.add_argument("--batch", type=int, default=2000)
    parser.add_argument("--include-subtitles", action="store_true",
                        help="同时导出 subtitles（159 万行，较慢）")
    args = parser.parse_args()

    url, token = endpoint()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out_dir = Path(args.out) if args.out else ROOT / "data" / "backups" / f"turso-{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)

    tables = list(SMALL_TABLES)
    if args.include_subtitles:
        tables.append("subtitles")

    schema = schema_sql(url, token)
    (out_dir / "00-schema.sql").write_text(
        "PRAGMA foreign_keys=OFF;\n" + ";\n".join(schema) + ";\n", encoding="utf-8")
    print(f"schema: {len(schema)} 条 → 00-schema.sql")

    total = 0
    for table in tables:
        count = dump_table(url, token, table, out_dir, max(1, args.batch))
        total += count
        print(f"{table}: {count:,} 行")
    print(f"完成：{total:,} 行 → {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
