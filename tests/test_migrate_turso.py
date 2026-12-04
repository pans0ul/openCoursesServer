#!/usr/bin/env python3
"""migrate_turso.py 的单元测试：SQL 拆分、文件加载、跳过逻辑、事务执行。"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import migrate_turso as mt  # noqa: E402


class SplitStatementsTest(unittest.TestCase):
    def test_splits_on_semicolons(self):
        sql = "CREATE TABLE a(x TEXT);\nCREATE INDEX i ON a(x);"
        self.assertEqual(
            mt.split_statements(sql),
            ["CREATE TABLE a(x TEXT)", "CREATE INDEX i ON a(x)"],
        )

    def test_keeps_semicolon_inside_string(self):
        sql = "INSERT INTO a(x) VALUES('a;b');"
        self.assertEqual(mt.split_statements(sql), ["INSERT INTO a(x) VALUES('a;b')"])

    def test_handles_escaped_quote(self):
        sql = "INSERT INTO a(x) VALUES('it''s;here');"
        self.assertEqual(mt.split_statements(sql), ["INSERT INTO a(x) VALUES('it''s;here')"])

    def test_ignores_comments(self):
        sql = "-- 只有注释\n/* 块注释；带分号 */\n"
        self.assertEqual(mt.split_statements(sql), [])

    def test_keeps_trailing_statement_without_semicolon(self):
        sql = "SELECT 1;\nSELECT 2"
        self.assertEqual(mt.split_statements(sql), ["SELECT 1", "SELECT 2"])

    def test_comment_between_statements_is_not_a_statement(self):
        sql = "SELECT 1;\n-- 说明\n\nSELECT 2;"
        self.assertEqual(mt.split_statements(sql), ["SELECT 1", "SELECT 2"])


class LoadMigrationsTest(unittest.TestCase):
    def _write(self, directory, name, content):
        (Path(directory) / name).write_text(content, encoding="utf-8")

    def test_loads_in_version_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, "0002_b.sql", "SELECT 2;")
            self._write(tmp, "0001_a.sql", "SELECT 1;")
            migrations = mt.load_migrations(tmp)
            self.assertEqual([m.version for m in migrations], ["0001", "0002"])
            self.assertEqual([m.name for m in migrations], ["a", "b"])

    def test_checksum_is_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, "0001_a.sql", "SELECT 1;")
            first = mt.load_migrations(tmp)[0].checksum
            second = mt.load_migrations(tmp)[0].checksum
            self.assertEqual(first, second)
            self.assertEqual(len(first), 64)

    def test_rejects_duplicate_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, "0001_a.sql", "SELECT 1;")
            self._write(tmp, "0001-b.sql", "SELECT 2;")
            with self.assertRaises(SystemExit):
                mt.load_migrations(tmp)

    def test_rejects_bad_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, "initial.sql", "SELECT 1;")
            with self.assertRaises(SystemExit):
                mt.load_migrations(tmp)


class FakeClient:
    def __init__(self, tables=None, ok=True):
        self.tables = tables or {}
        self.ok = ok
        self.queries = []
        self.transactions = []

    def query(self, sql, args=()):
        self.queries.append(sql)
        return self.tables.get(sql, [])

    def run_transaction(self, steps, commit):
        self.transactions.append({"steps": steps, "commit": commit})
        if self.ok:
            return True, []
        return False, [(steps[0][2], "boom")]


def make_migration(statements, version="0001", checksum="c" * 64):
    return mt.Migration(
        version=version,
        name="demo",
        path=Path("0001_demo.sql"),
        checksum=checksum,
        statements=tuple(statements),
    )


class SettleTest(unittest.TestCase):
    def test_skips_existing_column(self):
        client = FakeClient(tables={"PRAGMA table_info(users)": [{"name": "plan"}]})
        schema = mt.Schema(client)
        todo, skipped = mt.settle(
            ["ALTER TABLE users ADD COLUMN plan TEXT", "ALTER TABLE users ADD COLUMN x TEXT"],
            schema,
        )
        self.assertEqual(todo, ["ALTER TABLE users ADD COLUMN x TEXT"])
        self.assertEqual(skipped, [("users", "plan")])

    def test_keeps_create_table_statements(self):
        client = FakeClient()
        schema = mt.Schema(client)
        todo, skipped = mt.settle(["CREATE TABLE IF NOT EXISTS t(x TEXT)"], schema)
        self.assertEqual(todo, ["CREATE TABLE IF NOT EXISTS t(x TEXT)"])
        self.assertEqual(skipped, [])

    def test_schema_caches_table_lookup(self):
        client = FakeClient(tables={"PRAGMA table_info(users)": [{"name": "id"}]})
        schema = mt.Schema(client)
        schema.columns("users")
        schema.columns("users")
        self.assertEqual(client.queries.count("PRAGMA table_info(users)"), 1)


class ApplyMigrationTest(unittest.TestCase):
    def test_dry_run_rolls_back_and_skips_ledger(self):
        client = FakeClient()
        ok, errors, todo, _ = mt.apply_migration(
            client, make_migration(["SELECT 1"]), mt.Schema(client), dry_run=True
        )
        self.assertTrue(ok)
        self.assertEqual(errors, [])
        self.assertEqual(todo, ["SELECT 1"])
        self.assertFalse(client.transactions[0]["commit"])
        labels = [step[2] for step in client.transactions[0]["steps"]]
        self.assertFalse(any("台账" in label for label in labels))

    def test_apply_records_ledger_in_same_transaction(self):
        client = FakeClient()
        migration = make_migration(["ALTER TABLE t ADD COLUMN x TEXT"])
        ok, _, _, _ = mt.apply_migration(
            client, migration, mt.Schema(client), dry_run=False
        )
        self.assertTrue(ok)
        transaction = client.transactions[0]
        self.assertTrue(transaction["commit"])
        self.assertEqual(transaction["steps"][0][0], "ALTER TABLE t ADD COLUMN x TEXT")
        insert_sql, args, _ = transaction["steps"][-1]
        self.assertIn("schema_migrations", insert_sql)
        self.assertEqual(args[0], "0001")
        self.assertEqual(args[1], "demo")
        self.assertEqual(args[2], "c" * 64)

    def test_apply_stops_when_statement_fails(self):
        client = FakeClient(ok=False)
        ok, errors, _, _ = mt.apply_migration(
            client, make_migration(["SELECT 1"]), mt.Schema(client), dry_run=False
        )
        self.assertFalse(ok)
        self.assertEqual(errors[0][1], "boom")

    def test_all_skipped_still_records_ledger(self):
        client = FakeClient(tables={"PRAGMA table_info(users)": [{"name": "plan"}]})
        ok, _, todo, skipped = mt.apply_migration(
            client,
            make_migration(["ALTER TABLE users ADD COLUMN plan TEXT"]),
            mt.Schema(client),
            dry_run=False,
        )
        self.assertTrue(ok)
        self.assertEqual(todo, [])
        self.assertEqual(skipped, [("users", "plan")])
        transaction = client.transactions[0]
        self.assertTrue(transaction["commit"])
        self.assertEqual(transaction["steps"][-1][0], mt.LEDGER_INSERT)
        self.assertEqual(transaction["steps"][-1][1][0], "0001")

    def test_all_skipped_dry_run_touches_nothing(self):
        client = FakeClient(tables={"PRAGMA table_info(users)": [{"name": "plan"}]})
        ok, _, todo, _ = mt.apply_migration(
            client,
            make_migration(["ALTER TABLE users ADD COLUMN plan TEXT"]),
            mt.Schema(client),
            dry_run=True,
        )
        self.assertTrue(ok)
        self.assertEqual(todo, [])
        self.assertEqual(client.transactions, [])


class EncodeArgTest(unittest.TestCase):
    def test_text_and_integer_are_typed(self):
        self.assertEqual(mt.encode_arg("0001"), {"type": "text", "value": "0001"})
        self.assertEqual(mt.encode_arg(7), {"type": "integer", "value": "7"})

    def test_none_and_float(self):
        self.assertEqual(mt.encode_arg(None), {"type": "null"})
        self.assertEqual(mt.encode_arg(1.5), {"type": "float", "value": 1.5})

    def test_bool_becomes_integer(self):
        self.assertEqual(mt.encode_arg(True), {"type": "integer", "value": "1"})
        self.assertEqual(mt.encode_arg(False), {"type": "integer", "value": "0"})


class DriftTest(unittest.TestCase):
    def test_detects_modified_migration(self):
        migration = make_migration(["SELECT 1"], checksum="a" * 64)
        ledger = {"0001": {"version": "0001", "checksum": "b" * 64}}
        with self.assertRaises(SystemExit):
            mt.check_drift([migration], ledger)

    def test_allows_unapplied_and_matching(self):
        migration = make_migration(["SELECT 1"], checksum="a" * 64)
        mt.check_drift([migration], {})
        mt.check_drift([migration], {"0001": {"version": "0001", "checksum": "a" * 64}})


class RepositoryMigrationsTest(unittest.TestCase):
    def test_repository_migrations_are_parseable(self):
        migrations = mt.load_migrations(ROOT / "migrations" / "turso")
        self.assertGreaterEqual(len(migrations), 4)
        for migration in migrations:
            self.assertTrue(migration.statements, f"{migration.path.name} 没有语句")
            for statement in migration.statements:
                self.assertNotIn(";", statement, "拆分后不应残留分号")


if __name__ == "__main__":
    unittest.main()
