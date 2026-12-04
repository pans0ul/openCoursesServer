import os
import unittest
from unittest import mock

from scripts import backup_turso
from scripts.backup_turso import from_value


class TursoValueTests(unittest.TestCase):
    def test_decodes_libsql_typed_values(self):
        self.assertIsNone(from_value({"type": "null"}))
        self.assertEqual(from_value({"type": "integer", "value": "42"}), 42)
        self.assertEqual(from_value({"type": "float", "value": "1.5"}), 1.5)
        self.assertEqual(from_value({"type": "text", "value": "字幕"}), "字幕")
        self.assertEqual(from_value({"type": "blob", "value": "00ff"}), b"\x00\xff")

    def test_unknown_type_falls_back_to_raw_value(self):
        self.assertEqual(from_value({"type": "custom", "value": "x"}), "x")


class EndpointTests(unittest.TestCase):
    def test_cleans_embedded_newlines_in_token(self):
        env = {
            "TURSO_URL": "",
            "TURSO_LIBSQL_URL": "libsql://example.turso.io",
            "TURSO_TOKEN": "eyJ\nabc.def",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            url, token = backup_turso.endpoint()
        self.assertEqual(url, "https://example.turso.io/v2/pipeline")
        self.assertEqual(token, "eyJabc.def")


if __name__ == "__main__":
    unittest.main()
