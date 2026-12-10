"""静态资源白名单测试：仓库文件不能被当作静态资源下载。"""

import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from scripts import server


class StaticWhitelistTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.original_db_path = server.DB_PATH
        server.DB_PATH = Path(cls.temp_dir.name) / "courses_catalog.db"
        cls.original_log = server.Handler.log_message
        server.Handler.log_message = lambda *args, **kwargs: None
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.httpd_thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.httpd_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.Handler.log_message = cls.original_log
        server.DB_PATH = cls.original_db_path
        cls.temp_dir.cleanup()

    def status(self, path, method="GET"):
        request = urllib.request.Request(self.base + path, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code

    def test_repository_files_are_not_served(self):
        for path in ("/.env", "/config.py", "/data/courses_catalog.db",
                     "/scripts/server.py", "/AGENTS.md", "/.git/HEAD",
                     "/requirements.txt", "/tests/test_agent.py",
                     "/logs/guozhen.svg", "/logos/../.env"):
            with self.subTest(path=path):
                self.assertEqual(self.status(path), 404)

    def test_public_pages_and_assets_are_served(self):
        for path in ("/", "/index.html", "/app.js", "/account.js", "/legal.js",
                     "/styles.css", "/account", "/about", "/terms", "/privacy",
                     "/robots.txt", "/sitemap.xml", "/logos/guozhen.svg"):
            with self.subTest(path=path):
                self.assertEqual(self.status(path), 200)

    def test_head_requests_use_the_same_whitelist(self):
        self.assertEqual(self.status("/.env", method="HEAD"), 404)
        self.assertEqual(self.status("/index.html", method="HEAD"), 200)

    def test_unknown_path_returns_the_site_404_page(self):
        request = urllib.request.Request(self.base + "/no-such-page", method="GET")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=10)
        self.assertEqual(caught.exception.code, 404)
        body = caught.exception.read().decode("utf-8")
        self.assertIn("这一页没找到", body)
        self.assertEqual(self.status("/404.html"), 200)

    def test_whitelist_helper_rejects_parent_traversal(self):
        self.assertFalse(server.static_path_allowed("/logos/../.env"))
        self.assertFalse(server.static_path_allowed("/logos/sub/../../.env"))
        self.assertFalse(server.static_path_allowed("/logos/"))
        self.assertTrue(server.static_path_allowed("/logos/favicon-zh.svg"))


if __name__ == "__main__":
    unittest.main()
