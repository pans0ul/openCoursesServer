"""Turso 凭据清洗测试：CI secret 中的换行/空白不能进入请求头。"""

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.turso_credentials import clean_token, token_from_env  # noqa: E402


class CleanTokenTests(unittest.TestCase):
    def test_keeps_valid_token_unchanged(self):
        token = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig-_~+/="
        self.assertEqual(clean_token(token), token)

    def test_strips_wrapping_whitespace_and_quotes(self):
        self.assertEqual(clean_token('  "eyJ.a.b" \r\n'), "eyJ.a.b")
        self.assertEqual(clean_token("'eyJ.a.b'"), "eyJ.a.b")

    def test_removes_embedded_line_breaks_and_spaces(self):
        self.assertEqual(clean_token("eyJ\nhbGci\tOiJ .a.b"), "eyJhbGciOiJ.a.b")

    def test_empty_values_become_empty_string(self):
        for value in (None, "", "  \r\n", '""', "''"):
            self.assertEqual(clean_token(value), "")

    def test_rejects_unfixable_characters_without_echoing_token(self):
        with self.assertRaises(ValueError) as ctx:
            clean_token("eyJ.super-secret\u200b.value")
        message = str(ctx.exception)
        self.assertIn("TURSO_TOKEN", message)
        self.assertNotIn("super-secret", message)


class TokenFromEnvTests(unittest.TestCase):
    def test_environment_wins_over_dotenv(self):
        with mock.patch.dict("os.environ", {"TURSO_TOKEN": "env.token"}, clear=False):
            self.assertEqual(token_from_env({"TURSO_TOKEN": "file.token"}), "env.token")

    def test_falls_back_to_dotenv_and_cleans(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(token_from_env({"TURSO_TOKEN": " file\n.token "}), "file.token")

    def test_missing_token_is_empty(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(token_from_env({}), "")

    def test_invalid_token_exits_with_actionable_message(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(SystemExit) as ctx:
                token_from_env({"TURSO_TOKEN": "bad token\u200b"})
        self.assertIn("TURSO_TOKEN", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
