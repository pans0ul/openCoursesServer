"""Turso 导入器测试：批量 pipeline、断点续传、UNIQUE 容错。"""

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from scripts import turso_import


class FakeTurso:
    """记录收到的语句；fail_on 可让指定 SQL 返回错误。"""

    def __init__(self):
        self.requests = []
        self.fail_on = {}

    def handler(self):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length).decode())
                statements = [item["stmt"]["sql"] for item in payload["requests"]
                              if item["type"] == "execute"]
                fake.requests.append(statements)
                results = []
                for sql in statements:
                    if sql in fake.fail_on:
                        results.append({"type": "error", "error": {"message": fake.fail_on[sql]}})
                    else:
                        results.append({"type": "ok", "response": {"result": {"cols": [], "rows": []}}})
                results.append({"type": "ok"})
                body = json.dumps({"results": results}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        return Handler

    def start(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    @property
    def statements(self):
        return [sql for batch in self.requests for sql in batch]


class TursoImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)
        (self.dir / "10-a.sql").write_text(
            "INSERT INTO t VALUES (1);\nINSERT INTO t VALUES (2);\n", encoding="utf-8")
        (self.dir / "20-b.sql").write_text(
            "INSERT INTO t VALUES (3);\nINSERT INTO t VALUES (4);\n", encoding="utf-8")
        self.fake = FakeTurso().start()

    def tearDown(self):
        self.fake.stop()
        self.temp.cleanup()

    def run_import(self, *extra):
        argv = ["turso_import.py", "--dir", str(self.dir), "--url", self.fake.url,
                "--token", "test", *extra]
        with mock.patch("sys.argv", argv):
            turso_import.main()

    def test_batches_statements_into_fewer_requests(self):
        self.run_import("--batch", "3")
        self.assertEqual(self.fake.statements,
                         ["INSERT INTO t VALUES (1);", "INSERT INTO t VALUES (2);",
                          "INSERT INTO t VALUES (3);", "INSERT INTO t VALUES (4);"])
        self.assertEqual([len(batch) for batch in self.fake.requests], [3, 1])
        self.assertFalse((self.dir / turso_import.PROGRESS_NAME).exists())

    def test_resume_skips_finished_statements(self):
        (self.dir / turso_import.PROGRESS_NAME).write_text(
            json.dumps({"file": 0, "statement": 2}), encoding="utf-8")
        self.run_import("--batch", "10")
        self.assertEqual(self.fake.statements,
                         ["INSERT INTO t VALUES (3);", "INSERT INTO t VALUES (4);"])

    def test_unique_conflicts_are_treated_as_written(self):
        self.fake.fail_on["INSERT INTO t VALUES (2);"] = "UNIQUE constraint failed: t.rowid"
        self.run_import("--batch", "2")
        self.assertEqual(len(self.fake.statements), 4)

    def test_other_errors_abort_and_keep_progress(self):
        (self.dir / turso_import.PROGRESS_NAME).write_text(
            json.dumps({"file": 0, "statement": 2}), encoding="utf-8")
        self.fake.fail_on["INSERT INTO t VALUES (3);"] = "no such table: t"
        with self.assertRaises(RuntimeError):
            self.run_import("--batch", "3")
        progress = json.loads((self.dir / turso_import.PROGRESS_NAME).read_text())
        self.assertEqual(progress, {"file": 0, "statement": 2})


if __name__ == "__main__":
    unittest.main()
