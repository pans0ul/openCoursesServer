"""账户管理与 MCP Server 测试：真实 HTTP 服务 + 临时数据库。"""

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from datetime import timedelta
from unittest import mock

from scripts import server


class AccountMCPTests(unittest.TestCase):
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
        cls.counter = 0

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.Handler.log_message = cls.original_log
        server.DB_PATH = cls.original_db_path
        cls.temp_dir.cleanup()

    # ── 辅助 ────────────────────────────────────────────────────────────
    def setUp(self):
        with server._QPS_LOCK:
            server._QPS_EVENTS.clear()
        with server._RATE_LOCK:
            server._RATE_BUCKETS.clear()
        AccountMCPTests.counter += 1
        number = AccountMCPTests.counter
        self.email = f"mcp{number}@example.com"
        status, data, headers = self.request("POST", "/api/auth/register", {
            "email": self.email, "password": "password123", "name": f"用户{number}"})
        self.assertEqual(status, 200, data)
        self.cookie = {"Cookie": headers["Set-Cookie"].split(";")[0]}
        status, data, _ = self.request("POST", "/api/account/keys", {"name": "测试 Key"},
                                       headers=self.cookie)
        self.assertEqual(status, 201, data)
        self.key = data["key"]
        status, account, _ = self.request("GET", "/api/account", headers=self.cookie)
        self.key_id = account["keys"][0]["id"]

    def request(self, method, path, payload=None, headers=None):
        body = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(
            self.base + path, data=body, method=method,
            headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                raw = response.read().decode()
                try:
                    body = json.loads(raw) if raw else {}
                except json.JSONDecodeError:
                    body = raw
                return response.status, body, response.headers
        except urllib.error.HTTPError as error:
            raw = error.read().decode()
            try:
                body = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                body = raw
            return error.code, body, error.headers

    def client_json(self, method, path, payload=None, headers=None):
        return self.request(method, path, payload, headers=headers)

    def mcp(self, payload, key=None, session=None):
        headers = {"x-api-key": key or self.key}
        if session:
            headers["Mcp-Session-Id"] = session
        return self.request("POST", "/ai-mcp/streamable/mcp", payload, headers=headers)

    def enable(self, capabilities, key_id=None):
        return self.request("POST", f"/api/account/keys/{key_id or self.key_id}/mcp",
                            {"capabilities": capabilities}, headers=self.cookie)

    def initialize(self):
        status, data, headers = self.mcp({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "clientInfo": {"name": "test"}}})
        self.assertEqual(status, 200, data)
        return data["result"], headers["Mcp-Session-Id"]

    def insert_course(self, course_id="course-1", title="MIT Linear Algebra"):
        with server.connect() as db:
            db.execute("""INSERT INTO courses(
                id,platform,title,teacher,category,subcategory,course_type,access_type,url,updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)""", (
                course_id, "B站公开课", title, "Gilbert Strang", "数学与统计", "线性代数",
                "课程", "free", "https://example.test/course-1", "2026-01-01"))

    # ── 账户接口 ────────────────────────────────────────────────────────
    def test_new_key_exposes_qps_and_empty_mcp_capabilities(self):
        status, account, _ = self.request("GET", "/api/account", headers=self.cookie)
        self.assertEqual(status, 200)
        key = account["keys"][0]
        self.assertEqual(key["qps"], server.cfg.API_KEY_QPS)
        self.assertEqual(key["mcp_capabilities"], [])
        self.assertIn("endpoint", account["mcp"])
        self.assertTrue(account["mcp"]["endpoint"].endswith("/ai-mcp/streamable/mcp"))
        self.assertEqual(len(account["mcp"]["tools"]), 8)

    def test_capability_toggle_validates_and_persists(self):
        status, data, _ = self.enable(["search_courses", "nope"])
        self.assertEqual(status, 400)
        self.assertIn("nope", data["error"])

        status, data, _ = self.enable(["search_courses", "get_taxonomy", "search_courses"])
        self.assertEqual(status, 200, data)
        self.assertEqual(data["mcp_capabilities"], ["search_courses", "get_taxonomy"])

        _, account, _ = self.request("GET", "/api/account", headers=self.cookie)
        self.assertEqual(account["keys"][0]["mcp_capabilities"], ["search_courses", "get_taxonomy"])

    def test_health_reports_version_start_time_and_account_quota(self):
        status, health, _ = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["version"], server.SERVER_VERSION)
        self.assertTrue(health["started_at"])
        self.assertEqual(health["account_quota_monthly"], server._account_quota())
        self.assertEqual(health["mcp_endpoint"], "/ai-mcp/streamable/mcp")

    def test_legacy_mcp_endpoints_are_gone(self):
        for path in ("/mcp/manifest.json", "/mcp/openapi.json"):
            with self.subTest(path=path):
                status, _, _ = self.request("GET", path)
                self.assertEqual(status, 404)
        status, _, _ = self.request("POST", "/mcp/call",
                                    {"tool": "search_courses", "parameters": {"query": "线性代数"}})
        self.assertEqual(status, 404)

    def test_a2a_card_lists_all_tools_and_uses_public_url(self):
        status, card, _ = self.request(
            "GET", "/.well-known/agent.json",
            headers={"Host": "openeduserver.kamaday.me", "X-Forwarded-Proto": "https"})
        self.assertEqual(status, 200)
        self.assertEqual(card["url"], "https://openeduserver.kamaday.me/a2a")
        self.assertEqual([skill["id"] for skill in card["skills"]], list(server.MCP_TOOLS))
        self.assertEqual(len(card["skills"]), 8)

    def test_a2a_task_requires_api_key(self):
        payload = {"id": "t", "sessionId": "s",
                   "message": {"parts": [{"type": "text", "text": "今天天气怎么样"}]}}
        status, body, _ = self.request("POST", "/a2a/tasks/send", payload)
        self.assertEqual(status, 401)
        self.assertEqual(body["error"], "unauthorized")

        status, _, _ = self.request("POST", "/a2a/tasks/send", payload,
                                    headers={"x-api-key": "gzs_invalid"})
        self.assertEqual(status, 401)

    def test_a2a_jsonrpc_message_send(self):
        payload = {"jsonrpc": "2.0", "id": "rpc-1", "method": "message/send",
                   "params": {"message": {"messageId": "m-1", "role": "user",
                                          "parts": [{"kind": "text", "text": "今天天气怎么样"}]}}}
        status, body, _ = self.request("POST", "/a2a", payload,
                                       headers={"x-api-key": self.key})
        self.assertEqual(status, 200, body)
        result = body["result"]
        self.assertEqual(result["kind"], "task")
        self.assertEqual(result["status"]["state"], "completed")
        self.assertTrue(result["artifacts"][0]["parts"][0]["text"])

        status, _, _ = self.request("POST", "/a2a", payload)
        self.assertEqual(status, 401)
        status, body, _ = self.request(
            "POST", "/a2a", {"jsonrpc": "2.0", "id": "rpc-2", "method": "tasks/get"},
            headers={"x-api-key": self.key})
        self.assertEqual(status, 404)
        self.assertEqual(body["error"]["code"], -32601)

    def test_a2a_task_with_key_runs_and_counts_usage(self):
        payload = {"id": "t", "sessionId": "s",
                   "message": {"parts": [{"type": "text", "text": "今天天气怎么样"}]}}
        status, body, _ = self.request("POST", "/a2a/tasks/send", payload,
                                       headers={"x-api-key": self.key})
        self.assertEqual(status, 200, body)
        self.assertEqual(body["status"]["state"], "completed")
        self.assertIn("课程", body["artifacts"][0]["parts"][0]["text"])

        _, usage, _ = self.request("GET", "/api/account/usage", headers=self.cookie)
        self.assertEqual(usage["totals"]["api_calls"], 1)
        capability = {(row["kind"], row["capability"]) for row in usage["by_capability"]}
        self.assertIn(("api", "/a2a/tasks/send"), capability)

    def test_admin_endpoints_require_admin(self):
        for path in ("/api/admin/applications", "/api/admin/summary"):
            with self.subTest(path=path):
                status, body, _ = self.request("GET", path, headers=self.cookie)
                self.assertEqual(status, 403, body)
                self.assertIn("管理员", body["error"])
        status, _, _ = self.request("GET", "/api/admin/applications")
        self.assertEqual(status, 401)

    def test_admin_can_list_and_decide_applications(self):
        _, applied, _ = self.client_json("POST", "/api/apply", {
            "type": "personal", "name": "审核对象", "contact": "apply@example.com",
            "plan": "personal_free", "description": "申请说明"})
        app_id = applied["app_id"]

        with mock.patch.object(server.cfg, "ADMIN_EMAILS", self.email):
            status, data, _ = self.request("GET", "/api/admin/applications", headers=self.cookie)
            self.assertEqual(status, 200, data)
            self.assertTrue(any(row["id"] == app_id for row in data["applications"]))
            self.assertGreaterEqual(data["counts"].get("pending", 0), 1)

            status, data, _ = self.request(
                "POST", f"/api/admin/applications/{app_id}", {"status": "approved"}, headers=self.cookie)
            self.assertEqual(status, 200, data)
            self.assertEqual(data["status"], "approved")
            self.assertFalse(data["email"]["configured"])

            status, _, _ = self.request(
                "POST", f"/api/admin/applications/{app_id}", {"status": "nope"}, headers=self.cookie)
            self.assertEqual(status, 400)
            status, _, _ = self.request(
                "POST", "/api/admin/applications/999999", {"status": "approved"}, headers=self.cookie)
            self.assertEqual(status, 404)

        with server.connect() as db:
            status_in_db = db.execute(
                "SELECT status FROM access_applications WHERE id=?", (app_id,)).fetchone()[0]
        self.assertEqual(status_in_db, "approved")

    def test_anonymous_agent_is_rate_limited(self):
        with mock.patch.object(server.cfg, "RATE_LIMIT_AGENT_PER_HOUR", 1):
            first, _, _ = self.request("POST", "/api/agent", {"message": "今天天气怎么样"})
            second, body, _ = self.request("POST", "/api/agent", {"message": "今天天气怎么样"})
        self.assertEqual(first, 200)
        self.assertEqual(second, 429)
        self.assertIn("频繁", body["error"])

    def test_public_search_is_rate_limited(self):
        with mock.patch.object(server.cfg, "RATE_LIMIT_SEARCH_PER_MIN", 2):
            query = urllib.parse.quote("线性代数")
            codes = [self.request("GET", f"/api/search?q={query}")[0] for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])

    def test_auth_attempts_are_rate_limited(self):
        with server._RATE_LOCK:
            server._RATE_BUCKETS.clear()  # 注册时已写入 auth 桶，先清空再验证限流
        with mock.patch.object(server.cfg, "RATE_LIMIT_AUTH_PER_10MIN", 1):
            first, _, _ = self.request("POST", "/api/auth/login",
                                       {"email": "nobody@example.com", "password": "password123"})
            second, body, _ = self.request("POST", "/api/auth/login",
                                           {"email": "nobody@example.com", "password": "password123"})
        self.assertEqual(first, 401)
        self.assertEqual(second, 429)
        self.assertIn("频繁", body["error"])

    def seed_rating_course(self, course_id="rate-1", title="评分测试课程"):
        with server.connect() as db:
            db.execute("""INSERT OR REPLACE INTO courses(
                id,platform,title,category,subcategory,course_type,access_type,url,updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?)""",
                       (course_id, "测试平台", title, "数学与统计", "线性代数", "课程", "free",
                        "https://example.test/rate", "2026-01-01"))

    def test_rating_requires_login_and_validates_input(self):
        self.seed_rating_course()
        status, _, _ = self.request("POST", "/api/courses/rate-1/rating", {"value": 5})
        self.assertEqual(status, 401)
        status, _, _ = self.request("POST", "/api/courses/rate-1/rating", {"value": 6},
                                    headers=self.cookie)
        self.assertEqual(status, 400)
        status, _, _ = self.request("POST", "/api/courses/rate-1/rating", {"value": "5"},
                                    headers=self.cookie)
        self.assertEqual(status, 400)
        status, _, _ = self.request("POST", "/api/courses/nope/rating", {"value": 5},
                                    headers=self.cookie)
        self.assertEqual(status, 404)

    def test_rating_aggregates_and_updates_per_user(self):
        self.seed_rating_course(course_id="rate-2", title="评分聚合课程")
        status, body, _ = self.request("POST", "/api/courses/rate-2/rating", {"value": 4},
                                       headers=self.cookie)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["rating"]["value"], 4.0)
        self.assertEqual(body["rating"]["count"], 1)
        self.assertEqual(body["rating"]["source"], "站内用户评分")

        # 同一用户改评分：人数不变、分数更新
        status, body, _ = self.request("POST", "/api/courses/rate-2/rating", {"value": 5},
                                       headers=self.cookie)
        self.assertEqual(body["rating"]["value"], 5.0)
        self.assertEqual(body["rating"]["count"], 1)

        # 第二个用户给 3 分 → 平均 4.0
        status, _, headers = self.request("POST", "/api/auth/register",
                                          {"email": "rater2@example.com", "password": "password123",
                                           "name": "第二人"})
        self.assertEqual(status, 200)
        second_cookie = {"Cookie": headers["Set-Cookie"].split(";")[0]}
        status, body, _ = self.request("POST", "/api/courses/rate-2/rating", {"value": 3},
                                       headers=second_cookie)
        self.assertEqual(body["rating"]["value"], 4.0)
        self.assertEqual(body["rating"]["count"], 2)

        # 搜索返回我的评分（仅登录时）
        query = urllib.parse.quote("评分聚合课程")
        status, data, _ = self.request("GET", f"/api/search?q={query}", headers=self.cookie)
        self.assertEqual(status, 200)
        self.assertEqual(data["results"][0]["my_rating"], 5)
        self.assertEqual(data["results"][0]["rating_count"], 2)
        status, data, _ = self.request("GET", f"/api/search?q={query}")
        self.assertIsNone(data["results"][0].get("my_rating"))

    def test_forwarded_ip_separates_rate_limit_buckets(self):
        payload = {"type": "personal", "name": "限流测试", "contact": "rate@example.com",
                   "plan": "personal_free"}
        for _ in range(server.APPLY_RATE_LIMIT):
            status, _, _ = self.request("POST", "/api/apply", payload,
                                        headers={"X-Real-IP": "198.51.100.1"})
            self.assertEqual(status, 200)
        status, _, _ = self.request("POST", "/api/apply", payload,
                                    headers={"X-Real-IP": "198.51.100.1"})
        self.assertEqual(status, 429)
        # 换一个真实 IP 不应受影响
        status, _, _ = self.request("POST", "/api/apply", payload,
                                    headers={"X-Real-IP": "198.51.100.2"})
        self.assertEqual(status, 200)

    def test_legal_pages_and_robots(self):
        for path, marker in (("/terms", "服务条款"), ("/privacy", "隐私政策")):
            with self.subTest(path=path):
                status, body, _ = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertIn(marker, body)
        status, body, _ = self.request("GET", "/robots.txt")
        self.assertEqual(status, 200)
        self.assertIn("Disallow: /api/", body)

    def test_static_assets_revalidate_and_api_does_not(self):
        status, _, headers = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-cache")

        status, _, headers = self.request("GET", "/logos/guozhen.svg?v=20261129")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Cache-Control"), "no-cache")

        status, _, headers = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertIsNone(headers.get("Cache-Control"))

    def test_invalid_limit_returns_400_instead_of_dropping_connection(self):
        for path in ("/api/search?limit=abc", "/api/search_subtitles?limit=abc"):
            with self.subTest(path=path):
                status, body, _ = self.request("GET", path)
                self.assertEqual(status, 400)
                self.assertIn("limit", body["error"])

    def test_limit_is_clamped_to_safe_range(self):
        status, body, _ = self.request("GET", "/api/search?limit=9999")
        self.assertEqual(status, 200)
        self.assertLessEqual(body["count"], 500)

    def test_usage_requires_login(self):
        status, data, _ = self.request("GET", "/api/account/usage")
        self.assertEqual(status, 401)
        self.assertIn("登录", data["error"])

    def test_creating_keys_does_not_change_account_quota(self):
        _, before, _ = self.request("GET", "/api/account", headers=self.cookie)
        self.assertEqual(before["usage"]["quota_monthly"], server._account_quota())
        self.assertEqual(before["usage"]["used_this_month"], 0)

        status, data, _ = self.request("POST", "/api/account/keys", {"name": "second"}, headers=self.cookie)
        self.assertEqual(status, 201, data)

        _, after, _ = self.request("GET", "/api/account", headers=self.cookie)
        self.assertEqual(len(after["keys"]), 2)
        self.assertEqual(after["usage"]["quota_monthly"], before["usage"]["quota_monthly"])
        self.assertEqual(after["usage"]["used_this_month"], 0)
        self.assertTrue(after["usage"]["reset_at"])

    def test_account_quota_is_shared_across_keys(self):
        status, data, _ = self.request("POST", "/api/account/keys", {"name": "second"}, headers=self.cookie)
        self.assertEqual(status, 201, data)
        second_key = data["key"]
        with server.connect() as db:
            db.execute("UPDATE user_api_keys SET used_this_month=? WHERE id=?",
                       (server._account_quota(), self.key_id))

        status, body, _ = self.request("GET", "/api/taxonomy",
                                       headers={"Authorization": f"Bearer {second_key}"})
        self.assertEqual(status, 429)
        self.assertIn("额度", body["error"])

    # ── MCP 协议 ────────────────────────────────────────────────────────
    def test_mcp_requires_valid_api_key(self):
        status, data, _ = self.request("POST", "/ai-mcp/streamable/mcp",
                                       {"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(status, 401)
        self.assertEqual(data["error"]["message"], "unauthorized")

        status, data, _ = self.mcp({"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                                   key="gzs_invalid")
        self.assertEqual(status, 401)

    def test_revoked_key_cannot_use_mcp(self):
        status, _, _ = self.request("POST", f"/api/account/keys/{self.key_id}/revoke", {}, headers=self.cookie)
        self.assertEqual(status, 200)
        status, data, _ = self.mcp({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(status, 401)

    def test_tools_list_is_empty_and_calls_forbidden_without_capabilities(self):
        result, session = self.initialize()
        self.assertEqual(result["serverInfo"]["name"], "guozhen-mcp")
        self.assertEqual(result["capabilities"], {"tools": {"listChanged": False}})

        status, data, _ = self.mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                                   session=session)
        self.assertEqual(status, 200)
        self.assertEqual(data["result"]["tools"], [])

        status, data, _ = self.mcp({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                    "params": {"name": "search_courses",
                                               "arguments": {"query": "线性代数"}}}, session=session)
        self.assertEqual(status, 403)

    def test_enabled_tools_are_listed_and_callable(self):
        self.insert_course()
        self.enable(["search_courses", "get_taxonomy"])
        _, session = self.initialize()

        status, data, _ = self.mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                                   session=session)
        names = [tool["name"] for tool in data["result"]["tools"]]
        self.assertEqual(sorted(names), ["get_taxonomy", "search_courses"])
        self.assertIn("inputSchema", data["result"]["tools"][0])

        status, data, _ = self.mcp({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                    "params": {"name": "search_courses",
                                               "arguments": {"query": "线性代数"}}}, session=session)
        self.assertEqual(status, 200, data)
        result = data["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["structuredContent"]["count"], 1)
        self.assertEqual(result["structuredContent"]["courses"][0]["title"], "MIT Linear Algebra")
        self.assertIn("MIT Linear Algebra", result["content"][0]["text"])

        status, data, _ = self.mcp({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                    "params": {"name": "get_taxonomy", "arguments": {}}}, session=session)
        self.assertEqual(status, 200)
        self.assertEqual(list(data["result"]["structuredContent"]["taxonomy"]),
                         list(server.TAXONOMY))

    def test_tool_argument_errors_are_returned_as_is_error(self):
        self.enable(["search_courses"])
        _, session = self.initialize()
        status, data, _ = self.mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                    "params": {"name": "search_courses", "arguments": {}}}, session=session)
        self.assertEqual(status, 200)
        self.assertTrue(data["result"]["isError"])
        self.assertIn("query", data["result"]["content"][0]["text"])

    def test_unknown_tool_and_unknown_method(self):
        self.enable(["search_courses"])
        _, session = self.initialize()
        status, data, _ = self.mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                    "params": {"name": "nope", "arguments": {}}}, session=session)
        self.assertEqual(status, 400)
        self.assertEqual(data["error"]["code"], -32602)

        status, data, _ = self.mcp({"jsonrpc": "2.0", "id": 3, "method": "resources/list"},
                                   session=session)
        self.assertEqual(status, 404)
        self.assertEqual(data["error"]["code"], -32601)

    def test_invalid_session_id_is_rejected(self):
        self.enable(["search_courses"])
        self.initialize()
        status, data, _ = self.mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                                   session="deadbeef")
        self.assertEqual(status, 404)
        self.assertEqual(data["error"]["message"], "session not found")

    def test_initialized_notification_returns_no_body(self):
        _, session = self.initialize()
        status, data, _ = self.mcp({"jsonrpc": "2.0", "method": "notifications/initialized"},
                                   session=session)
        self.assertEqual(status, 202)
        self.assertEqual(data, {})

    def test_session_can_be_terminated(self):
        self.enable(["get_taxonomy"])
        _, session = self.initialize()
        status, _, _ = self.request("DELETE", "/ai-mcp/streamable/mcp",
                                    headers={"x-api-key": self.key, "Mcp-Session-Id": session})
        self.assertEqual(status, 204)

        status, data, _ = self.mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                                   session=session)
        self.assertEqual(status, 404)
        self.assertEqual(data["error"]["message"], "session not found")

        status, _, _ = self.request("DELETE", "/ai-mcp/streamable/mcp")
        self.assertEqual(status, 401)

    # ── 用量与限流 ──────────────────────────────────────────────────────
    def test_tool_calls_and_protocol_requests_are_counted(self):
        self.enable(["get_taxonomy"])
        _, session = self.initialize()
        self.mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, session=session)
        self.mcp({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                  "params": {"name": "get_taxonomy", "arguments": {}}}, session=session)

        status, usage, _ = self.request("GET", "/api/account/usage?days=7", headers=self.cookie)
        self.assertEqual(status, 200)
        self.assertEqual(usage["totals"]["mcp_calls"], 1)
        self.assertGreaterEqual(usage["totals"]["protocol_calls"], 2)
        self.assertEqual(usage["mcp_tool_count"], 8)
        capability = {(row["kind"], row["capability"]): row["calls"]
                      for row in usage["by_capability"]}
        self.assertEqual(capability[("mcp", "get_taxonomy")], 1)

    def test_rest_api_calls_with_key_are_counted(self):
        status, _, _ = self.request("GET", "/api/taxonomy",
                                    headers={"Authorization": f"Bearer {self.key}"})
        self.assertEqual(status, 200)
        _, usage, _ = self.request("GET", "/api/account/usage", headers=self.cookie)
        self.assertEqual(usage["totals"]["api_calls"], 1)

    def test_monthly_quota_exhaustion_blocks_tool_calls(self):
        self.enable(["get_taxonomy"])
        with server.connect() as db:
            db.execute("UPDATE user_api_keys SET used_this_month=quota_monthly WHERE id=?",
                       (self.key_id,))
        _, session = self.initialize()
        status, data, _ = self.mcp({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                    "params": {"name": "get_taxonomy", "arguments": {}}}, session=session)
        self.assertEqual(status, 429)
        self.assertIn("quota", data["error"]["message"])

    def test_qps_limit_applies_per_key_and_tool(self):
        self.enable(["get_taxonomy", "get_coverage"])
        with server.connect() as db:
            db.execute("UPDATE user_api_keys SET qps=1 WHERE id=?", (self.key_id,))
        _, session = self.initialize()

        def call(tool_name, request_id):
            return self.mcp({"jsonrpc": "2.0", "id": request_id, "method": "tools/call",
                             "params": {"name": tool_name, "arguments": {}}}, session=session)

        status, _, _ = call("get_taxonomy", 2)
        self.assertEqual(status, 200)
        status, data, _ = call("get_taxonomy", 3)
        self.assertEqual(status, 429)
        self.assertIn("QPS", data["error"]["message"])
        # 不同工具各自计数，不受同一秒内其他工具调用影响
        status, _, _ = call("get_coverage", 4)
        self.assertEqual(status, 200)


class McpToolHandlerTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = server.DB_PATH
        server.DB_PATH = Path(self.temp_dir.name) / "courses_catalog.db"
        with server.connect() as db:
            db.execute("""INSERT INTO courses(
                id,platform,title,teacher,category,subcategory,course_type,access_type,url,updated_at
            ) VALUES('cs-1','B站公开课','机器学习入门','李老师','计算机与信息','人工智能',
                     '课程','free','https://example.test/ml','2026-01-01')""")
            db.execute("""INSERT INTO courses(
                id,platform,title,category,subcategory,course_type,access_type,url,updated_at
            ) VALUES('math-1','YouTube','线性代数','数学与统计','线性代数','课程','free',
                     'https://example.test/la','2026-01-01')""")
            db.execute("""INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms,transcript_type)
                VALUES('cs-1','v1','梯度下降是优化算法',1000,2000,'platform')""")
            db.execute("""INSERT INTO subtitle_search(text,course_id,video_id,start_ms,end_ms)
                VALUES('梯度下降是优化算法','cs-1','v1',1000,2000)""")

    def tearDown(self):
        server.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_recommend_courses_matches_taxonomy_category(self):
        with server.connect() as db:
            data = server._mcp_recommend_courses(db, {"goal": "零基础学机器学习"})
        self.assertEqual(data["matched_category"], "计算机与信息")
        self.assertIn("机器学习入门", [course["title"] for course in data["courses"]])

    def test_get_course_returns_counts_and_hides_missing(self):
        with server.connect() as db:
            found = server._mcp_get_course(db, {"course_id": "cs-1"})
            missing = server._mcp_get_course(db, {"course_id": "nope"})
        self.assertTrue(found["found"])
        self.assertEqual(found["course"]["subtitle_segment_count"], 1)
        self.assertFalse(missing["found"])

    def test_search_subtitles_returns_timestamps(self):
        with server.connect() as db:
            data = server._mcp_search_subtitles(db, {"query": "梯度下降"})
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["segments"][0]["time"], "00:00:01")
        self.assertEqual(data["segments"][0]["video_url"], "https://example.test/ml")

    def test_platform_and_coverage_stats(self):
        with server.connect() as db:
            platforms = server._mcp_list_platforms(db, {})["platforms"]
            coverage = server._mcp_get_coverage(db, {})["coverage"]
        self.assertEqual({row["platform"] for row in platforms}, {"B站公开课", "YouTube"})
        self.assertTrue(any(row["subcategory"] == "人工智能" for row in coverage))

    def test_limit_is_clamped_and_validated(self):
        self.assertRaises(server.McpToolError, server._bounded_limit, {"limit": "abc"})
        self.assertEqual(server._bounded_limit({"limit": 999}), 50)
        self.assertEqual(server._bounded_limit({"limit": 0}), 1)


class PublicUrlTests(unittest.TestCase):
    def test_forwarded_headers_and_localhost_defaults(self):
        from types import SimpleNamespace
        https_handler = SimpleNamespace(headers={"Host": "openeduserver.kamaday.me",
                                                 "X-Forwarded-Proto": "https"})
        local_handler = SimpleNamespace(headers={"Host": "localhost:8000"})
        with mock.patch.object(server.cfg, "MCP_PUBLIC_URL", ""):
            self.assertEqual(server.mcp_public_url(https_handler),
                             "https://openeduserver.kamaday.me/ai-mcp/streamable/mcp")
            self.assertEqual(server.mcp_public_url(local_handler),
                             "http://localhost:8000/ai-mcp/streamable/mcp")

    def test_a2a_public_base_url_prefers_site_config(self):
        from types import SimpleNamespace
        handler = SimpleNamespace(headers={"Host": "localhost:8000"})
        with mock.patch.object(server.cfg, "SITE_PUBLIC_URL", "https://openeduserver.kamaday.me/"):
            self.assertEqual(server.public_base_url(handler), "https://openeduserver.kamaday.me")
        with mock.patch.object(server.cfg, "SITE_PUBLIC_URL", ""), \
                mock.patch.object(server.cfg, "MCP_PUBLIC_URL", ""):
            self.assertEqual(server.mcp_public_url(handler),
                             "http://localhost:8000/ai-mcp/streamable/mcp")

    def test_explicit_config_overrides_host(self):
        from types import SimpleNamespace
        handler = SimpleNamespace(headers={"Host": "localhost:8000"})
        with mock.patch.object(server.cfg, "MCP_PUBLIC_URL",
                               "https://openeduserver.kamaday.me/ai-mcp/streamable/mcp"):
            self.assertEqual(server.mcp_public_url(handler),
                             "https://openeduserver.kamaday.me/ai-mcp/streamable/mcp")


class ClientIpTests(unittest.TestCase):
    """反代/Cloudflare 场景下的真实 IP 解析。"""

    @staticmethod
    def fake_handler(peer, headers=None):
        class FakeHandler:
            pass

        FakeHandler.client_address = (peer, 0)
        FakeHandler.headers = headers or {}
        return FakeHandler()

    def test_direct_public_peer_ignores_forwarded_headers(self):
        # 公网直连时伪造 CF-Connecting-IP / X-Forwarded-For 不能绕过限流
        ip = server._client_ip(self.fake_handler("203.0.113.9", {
            "CF-Connecting-IP": "1.1.1.1",
            "X-Real-IP": "2.2.2.2",
            "X-Forwarded-For": "3.3.3.3",
        }))
        self.assertEqual(ip, "203.0.113.9")

    def test_trusted_proxy_prefers_cloudflare_header(self):
        ip = server._client_ip(self.fake_handler("127.0.0.1", {
            "CF-Connecting-IP": "198.51.100.7",
            "X-Real-IP": "10.0.0.1",
            "X-Forwarded-For": "10.0.0.2",
        }))
        self.assertEqual(ip, "198.51.100.7")

    def test_trusted_proxy_uses_forwarded_chain_first_hop(self):
        ip = server._client_ip(self.fake_handler("::1", {
            "X-Forwarded-For": "198.51.100.8, 10.0.0.2",
        }))
        self.assertEqual(ip, "198.51.100.8")

    def test_trusted_proxy_without_headers_uses_peer(self):
        self.assertEqual(server._client_ip(self.fake_handler("127.0.0.1")), "127.0.0.1")

    def test_trusted_proxy_ignores_blank_headers(self):
        ip = server._client_ip(self.fake_handler("127.0.0.1", {
            "CF-Connecting-IP": "   ",
            "X-Real-IP": "",
        }))
        self.assertEqual(ip, "127.0.0.1")


class UsageRetentionTests(unittest.TestCase):
    def test_old_usage_events_are_pruned(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = server.DB_PATH
            server.DB_PATH = Path(tmp) / "usage.db"
            try:
                with server.connect() as db:
                    db.execute("""INSERT INTO users(email,display_name,password_hash,created_at)
                        VALUES('u@example.com','u','x','2026-01-01')""")
                    db.execute("""INSERT INTO user_api_keys(
                        id,user_id,name,secret_hash,secret_prefix,quota_monthly,reset_at,created_at
                    ) VALUES('k1',1,'k','h','gzs_',1000,'2027-01-01','2026-01-01')""")
                    old = (server._utcnow() - timedelta(days=server.USAGE_RETENTION_DAYS + 10)).isoformat()
                    db.execute("""INSERT INTO usage_events(user_id,key_id,kind,capability,status,created_at)
                        VALUES(1,'k1','api','/api/search','ok',?)""", (old,))
                    key = db.execute("SELECT * FROM user_api_keys WHERE id='k1'").fetchone()
                    server._USAGE_PRUNE_AT[0] = float("-inf")
                    server._record_usage(db, key, "api", "/api/taxonomy")
                    rows = db.execute("SELECT capability FROM usage_events ORDER BY id").fetchall()
                self.assertEqual([row["capability"] for row in rows], ["/api/taxonomy"])
            finally:
                server.DB_PATH = original


class KeyTableMigrationTests(unittest.TestCase):
    def test_legacy_key_table_gets_qps_and_capability_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = server.DB_PATH
            server.DB_PATH = Path(tmp) / "legacy.db"
            try:
                import sqlite3
                db = sqlite3.connect(server.DB_PATH)
                db.execute("""CREATE TABLE user_api_keys (
                    id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, name TEXT NOT NULL,
                    secret_hash TEXT NOT NULL UNIQUE, secret_prefix TEXT NOT NULL,
                    quota_monthly INTEGER NOT NULL, used_this_month INTEGER NOT NULL DEFAULT 0,
                    reset_at TEXT NOT NULL, created_at TEXT NOT NULL, revoked_at TEXT DEFAULT '')""")
                db.commit()
                db.close()
                with server.connect() as migrated:
                    columns = [row[1] for row in migrated.execute("PRAGMA table_info(user_api_keys)")]
                    qps_default = migrated.execute(
                        "SELECT dflt_value FROM pragma_table_info('user_api_keys') WHERE name='qps'"
                    ).fetchone()[0]
                self.assertIn("qps", columns)
                self.assertIn("mcp_capabilities", columns)
                self.assertEqual(qps_default, "2")
            finally:
                server.DB_PATH = original


if __name__ == "__main__":
    unittest.main()
