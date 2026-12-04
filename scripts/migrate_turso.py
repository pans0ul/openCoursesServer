#!/usr/bin/env python3
"""Turso 结构迁移：版本化 SQL + 台账 + 单事务执行。

迁移文件放在 `migrations/turso/`，按文件名前缀（4 位数字）顺序执行。
执行过的版本写入 `schema_migrations` 表，重复运行会自动跳过。

每个版本在**一个事务**里执行：任何一条语句失败就整体回滚，不会留下半成品。
`--dry-run` 会把同样的语句在事务里试跑一遍再回滚，用来在不改线上库的前提下验证 SQL。

用法：
    python3 scripts/migrate_turso.py --status     # 只看台账
    python3 scripts/migrate_turso.py --dry-run    # 试跑后回滚
    python3 scripts/migrate_turso.py --apply      # 执行并记台账

环境变量（优先于 .env）：TURSO_LIBSQL_URL / TURSO_URL、TURSO_TOKEN。
"""

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.turso_credentials import token_from_env  # noqa: E402

MIGRATIONS_DIR = ROOT / "migrations" / "turso"
LEDGER_TABLE = "schema_migrations"

LEDGER_SQL = f"""CREATE TABLE IF NOT EXISTS {LEDGER_TABLE} (
    version TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    checksum TEXT NOT NULL,
    applied_at TEXT NOT NULL
)"""

LEDGER_INSERT = (
    f"INSERT INTO {LEDGER_TABLE}(version,name,checksum,applied_at) VALUES(?,?,?,?)"
)

FILENAME_RE = re.compile(r"^(?P<version>\d{4})[_-](?P<name>.+)\.sql$")
ADD_COLUMN_RE = re.compile(
    r"^\s*ALTER\s+TABLE\s+(?P<table>[A-Za-z_]\w*)\s+ADD\s+(?:COLUMN\s+)?(?P<column>[A-Za-z_]\w*)",
    re.IGNORECASE | re.DOTALL,
)
IDENT_RE = re.compile(r"^[A-Za-z_]\w*$")


def encode_arg(value):
    """Turso pipeline 的 args 必须是带类型标签的值，不能直接传 Python 字符串。"""
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "integer", "value": "1" if value else "0"}
    if isinstance(value, int):
        return {"type": "integer", "value": str(value)}
    if isinstance(value, float):
        return {"type": "float", "value": value}
    return {"type": "text", "value": str(value)}


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    path: Path
    checksum: str
    statements: tuple


# ── SQL 拆分 ────────────────────────────────────────────────────────────


def _trim_leading_comments(statement):
    """去掉语句开头的注释，避免日志里把注释当成 SQL 打印。"""
    while True:
        statement = statement.lstrip()
        if statement.startswith("--"):
            end = statement.find("\n")
            statement = "" if end == -1 else statement[end + 1 :]
            continue
        if statement.startswith("/*"):
            end = statement.find("*/", 2)
            statement = "" if end == -1 else statement[end + 2 :]
            continue
        return statement


def split_statements(sql):
    """按分号拆分 SQL，忽略字符串和注释里的分号。

    只保留有实际内容的语句：整段注释不会变成一条空语句。
    """
    statements = []
    buffer = []
    has_content = False
    index = 0
    length = len(sql)
    while index < length:
        char = sql[index]
        if char == "'":
            end = index + 1
            while end < length:
                if sql[end] == "'":
                    if end + 1 < length and sql[end + 1] == "'":
                        end += 2
                        continue
                    end += 1
                    break
                end += 1
            buffer.append(sql[index:end])
            has_content = True
            index = end
            continue
        if sql.startswith("--", index):
            end = sql.find("\n", index)
            end = length if end == -1 else end
            buffer.append(sql[index:end])
            index = end
            continue
        if sql.startswith("/*", index):
            end = sql.find("*/", index + 2)
            end = length if end == -1 else end + 2
            buffer.append(sql[index:end])
            index = end
            continue
        if char == ";":
            if has_content:
                statement = _trim_leading_comments("".join(buffer))
                if statement:
                    statements.append(statement)
            buffer = []
            has_content = False
            index += 1
            continue
        if not char.isspace():
            has_content = True
        buffer.append(char)
        index += 1
    if has_content:
        statement = _trim_leading_comments("".join(buffer))
        if statement:
            statements.append(statement)
    return statements


# ── 迁移文件 ────────────────────────────────────────────────────────────


def load_migrations(directory):
    """读取并校验迁移文件，按版本号升序返回。"""
    directory = Path(directory)
    if not directory.is_dir():
        raise SystemExit(f"迁移目录不存在：{directory}")

    migrations = []
    seen = {}
    for path in sorted(directory.glob("*.sql")):
        match = FILENAME_RE.match(path.name)
        if not match:
            raise SystemExit(f"迁移文件名必须形如 0001_name.sql：{path.name}")
        version = match.group("version")
        if version in seen:
            raise SystemExit(f"迁移版本重复：{version}（{seen[version]} 与 {path.name}）")
        seen[version] = path.name
        raw = path.read_bytes()
        migrations.append(
            Migration(
                version=version,
                name=match.group("name"),
                path=path,
                checksum=hashlib.sha256(raw).hexdigest(),
                statements=tuple(split_statements(raw.decode("utf-8"))),
            )
        )
    migrations.sort(key=lambda item: item.version)
    return migrations


def check_drift(migrations, ledger):
    """已应用的版本如果文件被改过就报错：历史迁移只能新增，不能改。"""
    for migration in migrations:
        applied = ledger.get(migration.version)
        if applied and applied.get("checksum") and applied["checksum"] != migration.checksum:
            raise SystemExit(
                f"{migration.path.name} 在应用后被修改过（checksum 不一致）。\n"
                "请新增一个迁移版本，而不是修改已应用的迁移文件。"
            )


# ── Turso 客户端 ────────────────────────────────────────────────────────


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
    base = (
        os.environ.get("TURSO_LIBSQL_URL")
        or os.environ.get("TURSO_URL")
        or env.get("TURSO_LIBSQL_URL")
        or env.get("TURSO_URL")
        or ""
    ).strip()
    token = token_from_env(env)
    if not base or not token:
        raise SystemExit("缺少 TURSO_LIBSQL_URL / TURSO_URL 与 TURSO_TOKEN")
    return base.replace("libsql://", "https://").rstrip("/") + "/v2/pipeline", token


class TursoClient:
    """Turso HTTP pipeline 的最小封装。"""

    def __init__(self, url, token, timeout=120):
        self.url = url
        self.token = token
        self.timeout = timeout

    def _post(self, payload):
        request = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode(),
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:  # pragma: no cover - 网络错误
            detail = exc.read().decode("utf-8", "ignore")[:300]
            raise RuntimeError(f"Turso 返回 {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:  # pragma: no cover - 网络错误
            raise RuntimeError(f"连接 Turso 失败：{exc.reason}") from exc

    def query(self, sql, args=()):
        payload = self._post(
            {
                "requests": [
                    {
                        "type": "execute",
                        "stmt": {"sql": sql, "args": [encode_arg(v) for v in args]},
                    },
                    {"type": "close"},
                ]
            }
        )
        results = payload.get("results", [])
        if not results:
            raise RuntimeError("Turso 返回空结果")
        item = results[0]
        if item.get("type") == "error":
            raise RuntimeError(item["error"]["message"])
        result = item["response"]["result"]
        columns = [column["name"] for column in result.get("cols", [])]
        return [
            {name: cell.get("value") for name, cell in zip(columns, row)}
            for row in result.get("rows", [])
        ]

    def run_transaction(self, steps, commit):
        """在同一个连接上执行 BEGIN + steps + COMMIT/ROLLBACK。

        steps 是 (sql, args, label) 列表；label 只用于报错定位。
        Turso 的 pipeline 在语句报错后仍会继续执行，所以这里先看结果，
        再决定提交还是回滚。
        """
        requests = [{"type": "execute", "stmt": {"sql": "BEGIN", "args": []}}]
        requests += [
            {
                "type": "execute",
                "stmt": {"sql": sql, "args": [encode_arg(v) for v in args]},
            }
            for sql, args, _label in steps
        ]
        payload = self._post({"requests": requests})
        results = payload.get("results", [])

        errors = []
        for index, item in enumerate(results):
            if item.get("type") != "error":
                continue
            if index == 0:
                label = "BEGIN"
            elif index - 1 < len(steps):
                label = steps[index - 1][2]
            else:
                label = f"第 {index} 条"
            errors.append((label, item["error"]["message"]))

        baton = payload.get("baton")
        if not baton:
            raise RuntimeError("事务连接未保持（缺少 baton），改动已隐式回滚")

        final = "COMMIT" if (commit and not errors) else "ROLLBACK"
        tail = self._post(
            {
                "baton": baton,
                "requests": [
                    {"type": "execute", "stmt": {"sql": final, "args": []}},
                    {"type": "close"},
                ],
            }
        )
        for item in tail.get("results", []):
            if item.get("type") == "error":
                errors.append((final, item["error"]["message"]))
        return (not errors), errors


class Schema:
    """按需读取远端表结构，避免为不相关的表发 PRAGMA。"""

    def __init__(self, client):
        self.client = client
        self._tables = {}

    def columns(self, table):
        if table not in self._tables:
            if not IDENT_RE.match(table):
                raise ValueError(f"非法表名：{table}")
            rows = self.client.query(f"PRAGMA table_info({table})")
            self._tables[table] = {row["name"] for row in rows}
        return self._tables[table]


# ── 执行计划 ────────────────────────────────────────────────────────────


def settle(statements, schema):
    """跳过已存在的 ADD COLUMN。

    SQLite 的 ADD COLUMN 不支持 IF NOT EXISTS，而旧库可能已经有这一列，
    所以这里按实际结构判断，保证迁移脚本在“已迁移过”的库上也能跑完。
    """
    todo = []
    skipped = []
    for statement in statements:
        match = ADD_COLUMN_RE.match(statement)
        if match and match.group("column") in schema.columns(match.group("table")):
            skipped.append((match.group("table"), match.group("column")))
            continue
        todo.append(statement)
    return todo, skipped


def summarize(sql, limit=72):
    line = " ".join(sql.split())
    return line if len(line) <= limit else line[: limit - 1] + "…"


def apply_migration(client, migration, schema, dry_run):
    """执行（或试运行）一个版本，返回 (ok, errors, todo, skipped)。"""
    todo, skipped = settle(migration.statements, schema)
    steps = [(sql, [], summarize(sql)) for sql in todo]
    if not dry_run:
        steps.append(
            (
                LEDGER_INSERT,
                [
                    migration.version,
                    migration.name,
                    migration.checksum,
                    datetime.now(timezone.utc).isoformat(),
                ],
                f"记录台账 {migration.version}",
            )
        )
    if not steps:
        return True, [], todo, skipped
    ok, errors = client.run_transaction(steps, commit=not dry_run)
    return ok, errors, todo, skipped


def fetch_ledger(client):
    try:
        rows = client.query(
            f"SELECT version,name,checksum,applied_at FROM {LEDGER_TABLE} ORDER BY version"
        )
    except RuntimeError as exc:
        if "no such table" in str(exc).lower():
            return None
        raise
    return {row["version"]: row for row in rows}


# ── 命令 ────────────────────────────────────────────────────────────────


def print_status(migrations, ledger):
    if ledger is None:
        print(f"迁移目录：{MIGRATIONS_DIR if MIGRATIONS_DIR.exists() else '(未找到)'}")
        print(f"台账：{LEDGER_TABLE} 尚未创建（还没有执行过 migrate_turso.py --apply）")
        for migration in migrations:
            print(f"  ⏳ {migration.version} {migration.name}（待执行）")
        return
    applied = [m for m in migrations if m.version in ledger]
    pending = [m for m in migrations if m.version not in ledger]
    print(f"迁移目录：{MIGRATIONS_DIR if MIGRATIONS_DIR.exists() else '(未找到)'}")
    print(f"台账：{LEDGER_TABLE} 已记录 {len(ledger)} 个版本")
    for migration in applied:
        print(f"  ✅ {migration.version} {migration.name} · {ledger[migration.version]['applied_at']}")
    for migration in pending:
        print(f"  ⏳ {migration.version} {migration.name}（待执行）")
    if not migrations:
        print("没有任何迁移文件")


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Turso 结构迁移（版本化 + 台账 + 事务）")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--status", action="store_true", help="只查看台账与待执行版本")
    group.add_argument("--dry-run", action="store_true", help="在事务里试跑后回滚")
    group.add_argument("--apply", action="store_true", help="执行并写入台账")
    parser.add_argument("--dir", default="", help="迁移目录，默认 migrations/turso")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    directory = Path(args.dir) if args.dir else MIGRATIONS_DIR
    migrations = load_migrations(directory)

    url, token = endpoint()
    client = TursoClient(url, token)

    if args.status:
        print_status(migrations, fetch_ledger(client))
        return 0

    # dry-run 不建台账：保持对线上库完全只读（语句本身也在事务里回滚）。
    if not args.dry_run:
        client.query(LEDGER_SQL)
    ledger = fetch_ledger(client) or {}
    check_drift(migrations, ledger)

    pending = [m for m in migrations if m.version not in ledger]
    if not pending:
        print(f"没有待执行的迁移（已应用 {len(ledger)} 个版本）")
        return 0

    schema = Schema(client)
    action = "试运行" if args.dry_run else "执行"
    if not args.dry_run:
        print("提示：正式迁移前建议先跑 python3 scripts/backup_turso.py")

    failed = False
    for migration in pending:
        print(f"[{migration.version}] {migration.path.name} · {action}")
        ok, errors, todo, skipped = apply_migration(
            client, migration, schema, dry_run=args.dry_run
        )
        for table, column in skipped:
            print(f"  跳过 {table}.{column}（已存在）")
        for statement in todo:
            print(f"  + {summarize(statement)}")
        if not todo:
            print("  结构已存在，无需执行")
        if not ok:
            failed = True
            sys.stdout.flush()
            for label, message in errors:
                print(f"  ✗ {label}\n    {message}", file=sys.stderr)
            print("  已回滚，未写入台账", file=sys.stderr)
            break
        print("  试运行通过（已回滚）" if args.dry_run else "  已提交")

    if failed:
        return 1
    if args.dry_run:
        print(f"done：{len(pending)} 个版本试运行通过，线上未被修改")
    else:
        print(f"done：{len(pending)} 个版本已应用")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
