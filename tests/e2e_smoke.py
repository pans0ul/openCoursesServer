"""全功能逻辑测试（E2E）：真实起服务 + 临时数据库，覆盖所有页面与接口。

用法：
    .venv/bin/python tests/e2e_smoke.py

不会读写 data/ 下的正式数据库；每个检查独立打印 PASS / FAIL / WARN。
"""

import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = []


class WarnResult(Exception):
    """外部依赖不可用（如 LLM 限流）时降级为 WARN，不计为失败。"""


def check(name, fn):
    try:
        detail = fn()
        RESULTS.append(("PASS", name, detail or ""))
    except WarnResult as warning:
        RESULTS.append(("WARN", name, str(warning)))
    except AssertionError as error:
        RESULTS.append(("FAIL", name, str(error)))
    except Exception as error:  # noqa: BLE001 - 汇总所有异常
        RESULTS.append(("FAIL", name, f"{type(error).__name__}: {error}"))


class Client:
    def __init__(self, base):
        self.base = base

    def request(self, method, path, payload=None, headers=None, timeout=60):
        body = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(
            self.base + path, data=body, method=method,
            headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.status, response.read(), response.headers
        except urllib.error.HTTPError as error:
            return error.code, error.read(), error.headers

    def json(self, method, path, payload=None, headers=None, timeout=60):
        status, raw, response_headers = self.request(method, path, payload, headers, timeout)
        try:
            data = json.loads(raw.decode()) if raw else {}
        except json.JSONDecodeError:
            data = {"_raw": raw[:200].decode("utf-8", "ignore")}
        return status, data, response_headers


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def seed_database(path):
    db = sqlite3.connect(path)
    db.execute("""INSERT INTO courses(
        id,platform,title,teacher,institution,category,subcategory,course_type,access_type,
        rating_value,rating_scale,rating_count,url,summary,updated_at
    ) VALUES('c-la','B站公开课','MIT 线性代数','Gilbert Strang','MIT','数学与统计','线性代数','课程','free',
             4.9,5,120,'https://example.test/la','线性代数入门','2026-01-01')""")
    db.execute("""INSERT INTO courses(
        id,platform,title,category,subcategory,course_type,access_type,url,updated_at
    ) VALUES('c-ml','YouTube','机器学习公开课','计算机与信息','人工智能','课程','free',
             'https://example.test/ml','2026-01-02')""")
    db.execute("""INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms,transcript_type)
        VALUES('c-la','v1','特征值与特征向量的定义',1000,3000,'platform')""")
    db.execute("""INSERT INTO subtitle_search(text,course_id,video_id,start_ms,end_ms)
        VALUES('特征值与特征向量的定义','c-la','v1',1000,3000)""")
    db.commit()
    db.close()


def main():
    temp_dir = tempfile.TemporaryDirectory()
    db_path = Path(temp_dir.name) / "e2e.db"
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = {**os.environ, "OPENCOURSESSERVER_DB": str(db_path),
           "OPENCOURSESSERVER_PORT": str(port), "ADMIN_EMAILS": "e2e@example.com"}
    process = subprocess.Popen([sys.executable, "scripts/server.py"], cwd=ROOT, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    client = Client(base)
    try:
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                status, _, _ = client.request("GET", "/api/health", timeout=2)
                if status == 200:
                    break
            except Exception:  # noqa: BLE001
                time.sleep(0.2)
        else:
            raise SystemExit("服务启动失败")

        seed_database(db_path)
        run_all(client, db_path, base)
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
        temp_dir.cleanup()

    order = {"PASS": 0, "WARN": 1, "FAIL": 2}
    RESULTS.sort(key=lambda item: order[item[0]])
    for state, name, detail in RESULTS:
        print(f"[{state}] {name}" + (f" — {detail}" if detail else ""))
    passed = sum(1 for state, *_ in RESULTS if state == "PASS")
    warned = sum(1 for state, *_ in RESULTS if state == "WARN")
    failed = sum(1 for state, *_ in RESULTS if state == "FAIL")
    print(f"\n合计 {len(RESULTS)} 项：PASS {passed} / WARN {warned} / FAIL {failed}")
    return 1 if failed else 0


def run_all(client, db_path, base):
    # ── 静态页面与资源 ────────────────────────────────────────────────
    def pages():
        for path, marker in [("/", "果真Server"), ("/about", "关于"), ("/account", "月度额度"),
                             ("/account/", "账户")]:
            status, raw, _ = client.request("GET", path)
            assert status == 200, f"{path} -> {status}"
            assert marker in raw.decode("utf-8"), f"{path} 缺少 {marker}"
        for path in ("/styles.css", "/account.js", "/app.js", "/logos/guozhen.svg",
                     "/logos/favicon-zh.svg", "/logos/favicon-en.svg"):
            status, _, _ = client.request("GET", path)
            assert status == 200, f"{path} -> {status}"
        status, _, _ = client.request("GET", "/no-such-file")
        assert status == 404, f"未知路径应为 404，实际 {status}"

    check("静态页面与资源全部可访问", pages)

    def static_cache():
        _, _, headers = client.request("GET", "/")
        assert headers.get("Cache-Control") == "no-cache", headers.get("Cache-Control")
        _, _, headers = client.request("GET", "/logos/guozhen.svg?v=20261129")
        assert headers.get("Cache-Control") == "no-cache"
        _, _, headers = client.request("GET", "/api/health")
        assert headers.get("Cache-Control") is None

    check("静态资源协商缓存、API 不缓存", static_cache)

    # ── 基础接口 ──────────────────────────────────────────────────────
    def health():
        status, data, _ = client.json("GET", "/api/health")
        assert status == 200
        assert data["version"].startswith("1."), data["version"]
        assert data["account_quota_monthly"] == 1000, data["account_quota_monthly"]
        assert data["mcp_endpoint"] == "/ai-mcp/streamable/mcp", data["mcp_endpoint"]
        assert data["started_at"]
        assert data["email_configured"] is False
        assert data["llm_provider"] in ("openrouter", "none")

    check("健康检查字段完整", health)

    def taxonomy():
        status, data, _ = client.json("GET", "/api/taxonomy")
        assert status == 200 and len(data["taxonomy"]) == 15, len(data.get("taxonomy", {}))

    check("学科目录 15 个一级分类", taxonomy)

    def coverage():
        status, data, _ = client.json("GET", "/api/coverage")
        assert status == 200
        assert any(row["subcategory"] == "线性代数" for row in data["coverage"])

    check("学科覆盖统计", coverage)

    def plans():
        status, data, _ = client.json("GET", "/api/plans")
        assert status == 200 and len(data["plans"]) == 4

    check("套餐列表", plans)

    def search():
        status, data, _ = client.json("GET", "/api/search?q=" + urllib.parse.quote("线性代数"))
        assert status == 200
        assert any(row["title"] == "MIT 线性代数" for row in data["results"])
        assert data["results"][0]["subtitle_segment_count"] == 1
        assert data["results"][0]["rating_value"] == 4.9

    check("课程搜索（含评分/字幕统计）", search)

    def subtitle_search():
        status, data, _ = client.json("GET", "/api/search_subtitles?q=" + urllib.parse.quote("特征值"))
        assert status == 200 and data["count"] == 1, data.get("count")
        assert data["results"][0]["time"] == "00:00:01"

    check("字幕搜索返回时间戳", subtitle_search)

    def bad_limit():
        status, _, _ = client.request("GET", "/api/search?limit=abc")
        assert status == 400, f"非法 limit 应返回 400，实际 {status}"

    check("非法 limit 参数被拒绝", bad_limit)

    def agent_card():
        for path in ("/.well-known/agent.json", "/.well-known/agent-card.json"):
            status, data, _ = client.json("GET", path)
            assert status == 200
            assert len(data["skills"]) == 8, len(data["skills"])
            assert data["url"].endswith("/a2a"), data["url"]
        for path in ("/mcp/manifest.json", "/mcp/openapi.json"):
            status, _, _ = client.request("GET", path)
            assert status == 404, f"{path} 应已下线，实际 {status}"

    check("A2A agent card（8 skills，两个发现路径）", agent_card)

    # ── 认证 ──────────────────────────────────────────────────────────
    state = {}

    def register():
        status, data, headers = client.json("POST", "/api/auth/register",
                                            {"email": "e2e@example.com", "password": "password123",
                                             "name": "E2E"})
        assert status == 200, data
        state["cookie"] = {"Cookie": headers["Set-Cookie"].split(";")[0]}

    check("注册并写入会话 Cookie", register)

    def auth_errors():
        status, _, _ = client.json("POST", "/api/auth/register",
                                   {"email": "e2e@example.com", "password": "password123"})
        assert status == 409, status
        status, _, _ = client.json("POST", "/api/auth/register",
                                   {"email": "bad", "password": "password123"})
        assert status == 400, status
        status, _, _ = client.json("POST", "/api/auth/register",
                                   {"email": "x@example.com", "password": "short"})
        assert status == 400, status
        status, _, _ = client.json("POST", "/api/auth/login",
                                   {"email": "e2e@example.com", "password": "wrong-pass"})
        assert status == 401, status

    check("注册/登录异常分支", auth_errors)

    def account_requires_login():
        status, _, _ = client.request("GET", "/api/account")
        assert status == 401, status

    check("未登录访问账户接口被拒绝", account_requires_login)

    def login_and_logout():
        status, data, headers = client.json("POST", "/api/auth/login",
                                            {"email": "e2e@example.com", "password": "password123"})
        assert status == 200 and data["user"]["email"] == "e2e@example.com"
        cookie = {"Cookie": headers["Set-Cookie"].split(";")[0]}
        status, _, _ = client.json("POST", "/api/auth/logout", {}, headers=cookie)
        assert status == 200
        status, _, _ = client.request("GET", "/api/account", headers=cookie)
        assert status == 401, "注销后会话仍有效"
        # 用首次注册的会话继续后续用例
        status, _, _ = client.request("GET", "/api/account", headers=state["cookie"])
        assert status == 200

    check("登录 / 注销会话失效", login_and_logout)

    # ── API Key 与额度 ────────────────────────────────────────────────
    def create_key():
        status, data, _ = client.json("POST", "/api/account/keys", {"name": "e2e-main"},
                                      headers=state["cookie"])
        assert status == 201 and data["key"].startswith("gzs_"), data
        state["key"] = data["key"]

    check("创建 API Key", create_key)

    def account_shape():
        status, data, _ = client.json("GET", "/api/account", headers=state["cookie"])
        assert status == 200 and len(data["keys"]) == 1
        key = data["keys"][0]
        assert key["qps"] == 2 and key["mcp_capabilities"] == [] and key["used_this_month"] == 0
        assert data["user"]["is_admin"] is True
        assert data["usage"]["quota_monthly"] == 1000
        assert len(data["mcp"]["tools"]) == 8
        assert data["mcp"]["endpoint"].endswith("/ai-mcp/streamable/mcp")

    check("账户结构（QPS / 能力 / 额度 / MCP 信息）", account_shape)

    def key_limit_and_quota_stability():
        for index in range(9):
            status, _, _ = client.json("POST", "/api/account/keys", {"name": f"k{index}"},
                                       headers=state["cookie"])
            assert status == 201, status
        status, _, _ = client.json("POST", "/api/account/keys", {"name": "overflow"},
                                   headers=state["cookie"])
        assert status == 400, f"第 11 个 Key 应被拒绝，实际 {status}"
        status, data, _ = client.json("GET", "/api/account", headers=state["cookie"])
        assert len(data["keys"]) == 10
        assert data["usage"]["quota_monthly"] == 1000, data["usage"]
        assert data["usage"]["used_this_month"] == 0

    check("Key 上限 10 个且额度不随 Key 增加", key_limit_and_quota_stability)

    def capabilities():
        status, data, _ = client.json("GET", "/api/account", headers=state["cookie"])
        key_id = next(k["id"] for k in data["keys"] if k["name"] == "e2e-main")
        state["key_id"] = key_id
        status, _, _ = client.json("POST", f"/api/account/keys/{key_id}/mcp",
                                   {"capabilities": ["nope"]}, headers=state["cookie"])
        assert status == 400, status
        status, data, _ = client.json("POST", f"/api/account/keys/{key_id}/mcp",
                                      {"capabilities": ["search_courses", "get_taxonomy"]},
                                      headers=state["cookie"])
        assert status == 200 and data["mcp_capabilities"] == ["search_courses", "get_taxonomy"]

    check("MCP 能力开通（含非法能力名）", capabilities)

    # ── REST API Key ──────────────────────────────────────────────────
    def rest_with_key():
        status, _, _ = client.request("GET", "/api/taxonomy",
                                      headers={"Authorization": f"Bearer {state['key']}"})
        assert status == 200
        status, _, _ = client.request("GET", "/api/taxonomy",
                                      headers={"Authorization": "Bearer gzs_invalid"})
        assert status == 401, status
        status, data, _ = client.json("GET", "/api/account/usage?days=7", headers=state["cookie"])
        assert status == 200 and data["totals"]["api_calls"] == 1, data["totals"]

    check("REST 调用计数与无效 Key 拒绝", rest_with_key)

    def ratings():
        status, data, _ = client.json("POST", "/api/courses/c-la/rating", {"value": 5},
                                      headers=state["cookie"])
        assert status == 200 and data["rating"]["value"] == 5.0, data
        status, data, _ = client.json(
            "GET", "/api/search?q=" + urllib.parse.quote("线性代数"), headers=state["cookie"])
        assert data["results"][0]["my_rating"] == 5, data["results"][0]
        status, _, _ = client.json("POST", "/api/courses/c-la/rating", {"value": 6},
                                   headers=state["cookie"])
        assert status == 400
        status, _, _ = client.json("POST", "/api/courses/c-la/rating", {"value": 3})
        assert status == 401

    check("站内评分：登录校验 / 1-5 范围 / 搜索回显", ratings)

    # ── MCP 协议 ──────────────────────────────────────────────────────
    def mcp_requires_key():
        status, data, _ = client.json("POST", "/ai-mcp/streamable/mcp",
                                      {"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert status == 401 and data["error"]["message"] == "unauthorized"

    check("MCP 未带 Key 返回 401", mcp_requires_key)

    def mcp_initialize():
        status, data, headers = client.json(
            "POST", "/ai-mcp/streamable/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18"}},
            headers={"x-api-key": state["key"]})
        assert status == 200 and data["result"]["protocolVersion"] == "2025-06-18"
        state["session"] = headers["Mcp-Session-Id"]

    check("MCP initialize 返回会话与协议版本", mcp_initialize)

    def mcp_tools_list():
        status, data, _ = client.json(
            "POST", "/ai-mcp/streamable/mcp",
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            headers={"x-api-key": state["key"], "Mcp-Session-Id": state["session"]})
        names = sorted(tool["name"] for tool in data["result"]["tools"])
        assert names == ["get_taxonomy", "search_courses"], names

    check("tools/list 只列出已开通能力", mcp_tools_list)

    def mcp_forbidden():
        status, data, _ = client.json(
            "POST", "/ai-mcp/streamable/mcp",
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "get_coverage", "arguments": {}}},
            headers={"x-api-key": state["key"], "Mcp-Session-Id": state["session"]})
        assert status == 403, status

    check("调用未开通能力返回 403", mcp_forbidden)

    state["all_tools"] = ["search_courses", "search_subtitles", "get_course", "get_taxonomy",
                          "get_coverage", "list_platforms", "recommend_courses", "ask_course_agent"]

    def mcp_call_all():
        status, _, _ = client.json("POST", f"/api/account/keys/{state['key_id']}/mcp",
                                   {"capabilities": state["all_tools"]}, headers=state["cookie"])
        assert status == 200
        arguments = {
            "search_courses": {"query": "线性代数"},
            "search_subtitles": {"query": "特征值"},
            "get_course": {"course_id": "c-la"},
            "get_taxonomy": {},
            "get_coverage": {},
            "list_platforms": {},
            "recommend_courses": {"goal": "零基础学机器学习"},
            "ask_course_agent": {"message": "有哪些线性代数公开课"},
        }
        request_id = 10
        for tool in state["all_tools"]:
            status, data, _ = client.json(
                "POST", "/ai-mcp/streamable/mcp",
                {"jsonrpc": "2.0", "id": request_id, "method": "tools/call",
                 "params": {"name": tool, "arguments": arguments[tool]}},
                headers={"x-api-key": state["key"], "Mcp-Session-Id": state["session"]},
                timeout=90)
            request_id += 1
            result = data.get("result", {})
            if tool == "ask_course_agent" and result.get("isError"):
                raise WarnResult(result.get("content", [{}])[0].get("text", "")[:120])
            assert status == 200 and result.get("isError") is False, f"{tool}: {data}"

    check("MCP 8 个工具全部可调用", mcp_call_all)

    def mcp_errors():
        headers = {"x-api-key": state["key"], "Mcp-Session-Id": state["session"]}
        status, data, _ = client.json(
            "POST", "/ai-mcp/streamable/mcp",
            {"jsonrpc": "2.0", "id": 30, "method": "tools/call",
             "params": {"name": "search_courses", "arguments": {}}}, headers=headers)
        assert data["result"]["isError"] is True and "query" in data["result"]["content"][0]["text"]
        status, data, _ = client.json(
            "POST", "/ai-mcp/streamable/mcp",
            {"jsonrpc": "2.0", "id": 31, "method": "tools/call",
             "params": {"name": "nope", "arguments": {}}}, headers=headers)
        assert status == 400 and data["error"]["code"] == -32602
        status, data, _ = client.json(
            "POST", "/ai-mcp/streamable/mcp",
            {"jsonrpc": "2.0", "id": 32, "method": "resources/list"}, headers=headers)
        assert status == 404 and data["error"]["code"] == -32601
        status, data, _ = client.json(
            "POST", "/ai-mcp/streamable/mcp",
            {"jsonrpc": "2.0", "id": 33, "method": "tools/list"},
            headers={"x-api-key": state["key"], "Mcp-Session-Id": "deadbeef"})
        assert status == 404 and data["error"]["message"] == "session not found"

    check("MCP 参数错误 / 未知工具 / 未知方法 / 无效会话", mcp_errors)

    def mcp_usage_and_terminate():
        status, data, _ = client.json("GET", "/api/account/usage", headers=state["cookie"])
        # 8 个工具各 1 次 + 1 次参数错误的调用（按规范每次工具调用都计 1 次）
        assert data["totals"]["mcp_calls"] >= 8, data["totals"]
        assert data["totals"]["protocol_calls"] >= 2
        assert data["mcp_tool_count"] == 8
        status, _, _ = client.request(
            "DELETE", "/ai-mcp/streamable/mcp",
            headers={"x-api-key": state["key"], "Mcp-Session-Id": state["session"]})
        assert status == 204
        status, _, _ = client.json(
            "POST", "/ai-mcp/streamable/mcp",
            {"jsonrpc": "2.0", "id": 40, "method": "tools/list"},
            headers={"x-api-key": state["key"], "Mcp-Session-Id": state["session"]})
        assert status == 404

    check("MCP 用量统计与会话终止", mcp_usage_and_terminate)

    # ── A2A / Agent ───────────────────────────────────────────────────
    def a2a_auth_and_task():
        legacy = {"id": "t1", "sessionId": "s1",
                  "message": {"parts": [{"type": "text", "text": "今天天气怎么样"}]}}
        status, _, _ = client.json("POST", "/a2a/tasks/send", legacy)
        assert status == 401, status
        status, data, _ = client.json("POST", "/a2a/tasks/send", legacy,
                                      headers={"x-api-key": state["key"]})
        assert status == 200 and data["status"]["state"] == "completed"

        rpc = {"jsonrpc": "2.0", "id": "rpc-1", "method": "message/send",
               "params": {"message": {"messageId": "m1", "role": "user",
                                      "parts": [{"kind": "text", "text": "今天天气怎么样"}]}}}
        status, _, _ = client.json("POST", "/a2a", rpc)
        assert status == 401, status
        status, data, _ = client.json("POST", "/a2a", rpc, headers={"x-api-key": state["key"]})
        assert status == 200 and data["result"]["status"]["state"] == "completed", data
        assert data["result"]["artifacts"][0]["parts"][0]["text"]

    check("A2A 鉴权 + 遗留 tasks/send + 标准 message/send", a2a_auth_and_task)

    def agent_offtopic():
        status, data, _ = client.json("POST", "/api/agent", {"message": "给我讲个笑话"})
        assert status == 200 and data["provider"] == "restricted" and data["courses"] == []

    check("Agent 话题限制（不调用模型）", agent_offtopic)

    def agent_course():
        status, data, _ = client.json("POST", "/api/agent",
                                      {"message": "推荐一门线性代数公开课",
                                       "conversation_id": "e2e-1"}, timeout=90)
        assert status == 200
        if data.get("provider") in ("restricted", None) or data["reply"].startswith("LLM 调用失败") \
                or "限流" in data["reply"] or "无法连接模型服务" in data["reply"]:
            raise WarnResult(data.get("reply", "")[:120])
        else:
            assert data["provider"] == "openrouter" and data["reply"]
            assert data["conversation_id"] == "e2e-1"

    check("Agent 课程问答（外部模型）", agent_course)

    # ── 申请接入 ──────────────────────────────────────────────────────
    def apply_validation():
        status, _, _ = client.json("POST", "/api/apply",
                                   {"type": "personal", "name": "x", "contact": "a@example.com",
                                    "plan": "nope"})
        assert status == 400, status
        status, _, _ = client.json("POST", "/api/apply",
                                   {"type": "personal", "name": "", "contact": "a@example.com",
                                    "plan": "personal_free"})
        assert status == 400, status
        status, _, _ = client.json("POST", "/api/apply",
                                   {"type": "personal", "name": "x", "contact": "bad",
                                    "plan": "personal_free"})
        assert status == 400, status
        status, _, _ = client.json("POST", "/api/apply",
                                   {"type": "personal", "name": "x", "contact": "a@example.com",
                                    "plan": "enterprise_free"})
        assert status == 400, status

    check("申请接入参数校验", apply_validation)

    def apply_ok():
        status, data, _ = client.json("POST", "/api/apply",
                                      {"type": "personal", "name": "E2E 测试", "contact": "a@example.com",
                                       "plan": "personal_free", "description": "e2e"})
        assert status == 200 and data["ok"] is True and data["app_id"]
        assert data["email"]["configured"] is False
        db = sqlite3.connect(db_path)
        row = db.execute("SELECT status FROM access_applications WHERE id=?", (data["app_id"],)).fetchone()
        db.close()
        assert row and row[0] == "pending"

    check("申请入库（未配置 SMTP 时标注未发信）", apply_ok)

    # ── 管理端审核 ────────────────────────────────────────────────────
    def admin_flow():
        status, data, _ = client.json("GET", "/api/admin/applications", headers=state["cookie"])
        assert status == 200, data
        target = next(row for row in data["applications"] if row["name"] == "E2E 测试")
        status, result, _ = client.json(
            "POST", f"/api/admin/applications/{target['id']}",
            {"status": "approved"}, headers=state["cookie"])
        assert status == 200 and result["status"] == "approved", result
        status, _, _ = client.json(
            "POST", f"/api/admin/applications/{target['id']}",
            {"status": "nope"}, headers=state["cookie"])
        assert status == 400

        status, _, headers = client.json("POST", "/api/auth/register", {
            "email": "viewer@example.com", "password": "password123", "name": "普通用户"})
        assert status == 200
        viewer_cookie = {"Cookie": headers["Set-Cookie"].split(";")[0]}
        status, body, _ = client.json("GET", "/api/admin/applications", headers=viewer_cookie)
        assert status == 403, body

    check("申请审核：管理员可审批、普通用户 403", admin_flow)

    # ── 边界与限流（放最后，避免影响前面的计数）──────────────────────
    def legal_pages():
        for path, marker in (("/terms", "服务条款"), ("/privacy", "隐私政策")):
            status, raw, _ = client.request("GET", path)
            assert status == 200 and marker in raw.decode("utf-8"), path
        status, raw, _ = client.request("GET", "/robots.txt")
        assert status == 200 and b"Disallow: /api/" in raw
        status, _, _ = client.request("GET", "/sitemap.xml")
        assert status == 200

    check("服务条款 / 隐私政策 / robots / sitemap", legal_pages)

    def method_not_allowed():
        status, _, _ = client.request("GET", "/ai-mcp/streamable/mcp")
        assert status == 405, status
        status, _, headers = client.request("OPTIONS", "/api/search")
        assert status == 204 and "x-api-key" in headers.get("Access-Control-Allow-Headers", "")

    check("MCP GET 405 / CORS 预检", method_not_allowed)

    def bad_json():
        status, _, _ = client.request("POST", "/api/agent", payload=None)
        assert status == 400
        request = urllib.request.Request(base + "/api/agent", data=b"[1,2]",
                                         headers={"Content-Type": "application/json"}, method="POST")
        try:
            urllib.request.urlopen(request, timeout=5)
            raise AssertionError("应返回 400")
        except urllib.error.HTTPError as error:
            assert error.code == 400

    check("非法 JSON / 非对象 body", bad_json)

    def qps_limit():
        db = sqlite3.connect(db_path)
        db.execute("UPDATE user_api_keys SET qps=1 WHERE id=?", (state["key_id"],))
        db.commit()
        db.close()
        headers = {"Authorization": f"Bearer {state['key']}"}
        # 用未被其他用例调用过的路由，避免 1 秒滑窗里残留同一 Key 的旧请求；
        # CI 上整套用例不到 1 秒，复用 /api/taxonomy 会让第一次请求就被限流。
        first, _, _ = client.request("GET", "/api/coverage", headers=headers)
        second, _, _ = client.request("GET", "/api/coverage", headers=headers)
        assert first == 200 and second == 429, (first, second)
        db = sqlite3.connect(db_path)
        db.execute("UPDATE user_api_keys SET qps=2 WHERE id=?", (state["key_id"],))
        db.commit()
        db.close()

    check("REST QPS 限流（按 Key）", qps_limit)

    def quota_shared():
        db = sqlite3.connect(db_path)
        # 先关掉 QPS（0 = 不限），确保下面命中的一定是额度而不是限流，
        # 否则 CI 上相邻用例落在 1 秒窗口内会返回“太频繁”。
        db.execute("UPDATE user_api_keys SET used_this_month=1000,qps=0 WHERE id=?",
                   (state["key_id"],))
        db.commit()
        db.close()
        status, data, _ = client.request("GET", "/api/taxonomy",
                                         headers={"Authorization": f"Bearer {state['key']}"})
        assert status == 429, status
        status, data, _ = client.json(
            "POST", "/ai-mcp/streamable/mcp",
            {"jsonrpc": "2.0", "id": 50, "method": "tools/call",
             "params": {"name": "get_taxonomy", "arguments": {}}},
            headers={"x-api-key": state["key"]})
        assert status == 429 and "quota" in data["error"]["message"]
        db = sqlite3.connect(db_path)
        db.execute("UPDATE user_api_keys SET used_this_month=0,qps=2 WHERE id=?",
                   (state["key_id"],))
        db.commit()
        db.close()

    check("账户额度用尽后 REST 与 MCP 均 429", quota_shared)

    def apply_rate_limit():
        # 前面的 4 次参数校验 + 1 次成功提交已用满每小时 5 次配额
        status, data, _ = client.json("POST", "/api/apply",
                                      {"type": "personal", "name": "rl6",
                                       "contact": "rl6@example.com",
                                       "plan": "personal_free"})
        assert status == 429, (status, data)
        assert "频繁" in data["error"]

    check("申请提交按 IP 限流（5 次/小时）", apply_rate_limit)

    def legacy_removed():
        for path in ("/mcp/manifest.json", "/mcp/openapi.json"):
            status, _, _ = client.request("GET", path)
            assert status == 404, (path, status)
        status, _, _ = client.json("POST", "/mcp/call",
                                   {"tool": "search_courses", "parameters": {"query": "线性代数"}})
        assert status == 404, status

    check("旧版 MCP 接口全部下线", legacy_removed)


if __name__ == "__main__":
    sys.exit(main())
