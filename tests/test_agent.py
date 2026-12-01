"""Agent 测试：OpenRouter 接入、课程话题限制和多轮 reasoning_details 回传。"""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest import mock

from scripts import server


class EnvFileLoadingTests(unittest.TestCase):
    def test_dotenv_is_loaded_without_overriding_process_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, ".env").write_text(
                'OPENROUTER_API_KEY="sk-or-from-dotenv"\nPLAIN_VALUE=abc\nEXISTING=from_file\n',
                encoding="utf-8",
            )
            keys = ("OPENROUTER_API_KEY", "PLAIN_VALUE", "EXISTING")
            with mock.patch.object(server, "ROOT", Path(tmp)):
                for key in keys:
                    os.environ.pop(key, None)
                try:
                    server._load_env()
                    self.assertEqual(os.environ["OPENROUTER_API_KEY"], "sk-or-from-dotenv")
                    self.assertEqual(os.environ["PLAIN_VALUE"], "abc")
                    os.environ["EXISTING"] = "from_process"
                    server._load_env()
                    self.assertEqual(os.environ["EXISTING"], "from_process")
                finally:
                    for key in keys:
                        os.environ.pop(key, None)


class CourseTopicGuardTests(unittest.TestCase):
    def test_course_questions_are_allowed(self):
        for question in [
            "推荐一门入门线性代数的课程",
            "有哪些机器学习公开课",
            "MIT 18.06 这门课难吗",
            "B站上讲概率论的字幕视频有哪些",
            "想自学 Python，有什么网课",
        ]:
            with self.subTest(question=question):
                self.assertTrue(server._is_course_related(question))

    def test_clearly_off_topic_questions_are_rejected(self):
        for question in [
            "今天天气怎么样",
            "给我讲个笑话",
            "帮我写一首诗",
            "我最近失眠，吃什么药",
            "给我算一卦",
            "帮我翻译下面这段合同",
        ]:
            with self.subTest(question=question):
                self.assertFalse(server._is_course_related(question))

    def test_code_writing_requests_are_rejected_even_with_course_words(self):
        for question in [
            "帮我写一段爬虫代码",
            "帮我写一个 python 脚本",
            "帮我做作业，要答案",
            "帮我润色一下简历",
        ]:
            with self.subTest(question=question):
                self.assertFalse(server._is_course_related(question))

    def test_course_about_programming_is_still_allowed(self):
        for question in [
            "有没有教写代码的 Python 课程",
            "想学编程，推荐什么公开课",
            "数据结构与算法这门课难吗",
        ]:
            with self.subTest(question=question):
                self.assertTrue(server._is_course_related(question))

    def test_empty_message_is_rejected(self):
        self.assertFalse(server._is_course_related(""))
        self.assertFalse(server._is_course_related("   "))

    def test_a2a_off_topic_task_is_rejected_without_searching(self):
        result = server.handle_a2a_task({
            "id": "task-1", "sessionId": "session-1",
            "message": {"parts": [{"type": "text", "text": "今天天气怎么样"}]},
        }, "http://localhost:8000")
        self.assertEqual(result["status"]["state"], "completed")
        self.assertEqual(result["artifacts"][0]["parts"][0]["text"], server.COURSE_ONLY_REPLY)

    def test_agent_answers_off_topic_without_calling_llm(self):
        with mock.patch.object(server, "_pick_provider") as pick:
            provider, reply = server.agent_chat("今天天气怎么样")
        pick.assert_not_called()
        self.assertEqual(provider, "restricted")
        self.assertEqual(reply, server.COURSE_ONLY_REPLY)


class ProviderSelectionTests(unittest.TestCase):
    ALL_KEYS = (
        "OPENROUTER_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY",
        "DEEPSEEK_API_KEY", "MOONSHOT_API_KEY", "QWEN_API_KEY", "ZHIPU_API_KEY",
    )

    def _keys(self, **overrides):
        keys = {name: "" for name in self.ALL_KEYS}
        keys.update(overrides)
        return mock.patch.multiple(server.cfg, LLM_PROVIDER="auto", **keys)

    def test_openrouter_is_preferred_when_key_is_configured(self):
        with self._keys(OPENROUTER_API_KEY="sk-or-test", OPENAI_API_KEY="sk-test"):
            self.assertEqual(server._pick_provider(), "openrouter")

    def test_falls_back_to_next_provider_without_openrouter_key(self):
        with self._keys(OPENAI_API_KEY="sk-test"):
            self.assertEqual(server._pick_provider(), "openai")

    def test_explicit_provider_overrides_auto_selection(self):
        with self._keys(OPENROUTER_API_KEY="sk-or-test"), \
                mock.patch.object(server.cfg, "LLM_PROVIDER", "deepseek"):
            self.assertEqual(server._pick_provider(), "deepseek")


class OpenRouterCallTests(unittest.TestCase):
    def test_payload_limits_provider_enables_reasoning_and_returns_details(self):
        calls = []

        def fake_urlopen(req, timeout=0):
            calls.append((req, timeout))
            body = {"choices": [{"message": {
                "content": "推荐 MIT 18.06",
                "reasoning_details": [{"type": "reasoning.text", "text": "先看基础"}],
            }}]}
            return io.BytesIO(json.dumps(body).encode())

        with mock.patch.object(server.cfg, "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"), \
                mock.patch.object(server.cfg, "OPENROUTER_PROVIDER", "baidu"), \
                mock.patch.object(server.cfg, "OPENROUTER_REASONING", True), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=fake_urlopen):
            content, details = server._call_openrouter(
                "sk-or-test", "baidu/ernie-5.5-flash-preview:free",
                [{"role": "user", "content": "推荐线性代数课程"}])

        self.assertEqual(content, "推荐 MIT 18.06")
        self.assertEqual(details, [{"type": "reasoning.text", "text": "先看基础"}])
        req, timeout = calls[0]
        self.assertEqual(req.full_url, "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(req.get_header("Authorization"), "Bearer sk-or-test")
        payload = json.loads(req.data.decode())
        self.assertEqual(payload["model"], "baidu/ernie-5.5-flash-preview:free")
        self.assertEqual(payload["provider"], {"only": ["baidu"], "allow_fallbacks": False})
        self.assertEqual(payload["reasoning"], {"enabled": True})
        self.assertEqual(timeout, 60)

    def test_provider_restriction_is_optional(self):
        def fake_urlopen(req, timeout=0):
            return io.BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}')

        with mock.patch.object(server.cfg, "OPENROUTER_PROVIDER", ""), \
                mock.patch.object(server.cfg, "OPENROUTER_REASONING", False), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=fake_urlopen) as opener:
            content, details = server._call_openrouter("key", "model", [{"role": "user", "content": "hi"}])

        payload = json.loads(opener.call_args[0][0].data.decode())
        self.assertEqual(content, "ok")
        self.assertIsNone(details)
        self.assertNotIn("provider", payload)
        self.assertNotIn("reasoning", payload)

    def test_http_error_includes_status_and_response_body(self):
        error = server.urllib.error.HTTPError(
            "https://openrouter.ai/api/v1/chat/completions", 429, "Too Many Requests", {},
            io.BytesIO(b'{"error":{"message":"rate limited"}}'))
        with mock.patch.object(server.urllib.request, "urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, r"HTTP 429.*rate limited"):
                server._call_openrouter("key", "model", [{"role": "user", "content": "hi"}])


class AgentContextSearchTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = server.DB_PATH
        server.DB_PATH = Path(self.temp_dir.name) / "courses_catalog.db"

    def tearDown(self):
        server.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def _insert_course(self, course_id, title, subcategory, summary=""):
        with server.connect() as db:
            db.execute("""INSERT INTO courses(
                id,platform,title,category,subcategory,course_type,access_type,url,summary,updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)""", (
                course_id, "测试平台", title, "数学与统计", subcategory, "课程", "free",
                "https://example.test/course", summary, "2026-01-01"))

    def test_full_sentence_falls_back_to_subject_keyword(self):
        self._insert_course("la", "MIT Linear Algebra", "线性代数")
        with server.connect() as db:
            courses, subtitles = server._search_agent_context(db, "推荐一门入门线性代数的公开课")
        self.assertEqual([course["title"] for course in courses], ["MIT Linear Algebra"])
        self.assertEqual(subtitles, [])

    def test_direct_match_is_used_first(self):
        self._insert_course("prob", "概率论入门", "概率论")
        with server.connect() as db:
            courses, _ = server._search_agent_context(db, "概率论入门")
        self.assertEqual([course["title"] for course in courses], ["概率论入门"])

    def test_subject_outside_taxonomy_falls_back_to_bigram(self):
        # 「国学」不在学科词表里，整句 LIKE 命中 0 条时要用 2 字片段兜底
        self._insert_course("gx", "《论语》导读：国学入门", "中国哲学")
        with server.connect() as db:
            courses, _ = server._search_agent_context(db, "国学入门课程")
        self.assertEqual([course["title"] for course in courses], ["《论语》导读：国学入门"])

    def test_bigram_terms_skip_stopwords(self):
        # 跨停用词边界的片段会被掩码掉，避免「学入」命中「伦理学入门」
        self.assertEqual(server._agent_bigram_terms("国学入门课程"), ["国学"])
        self.assertEqual(server._agent_bigram_terms("我想学国学"), ["国学"])

    def test_bigram_fallback_does_not_widen_known_subject_matches(self):
        self._insert_course("la", "MIT Linear Algebra", "线性代数")
        self._insert_course("gx", "国学概论", "中国哲学")
        with server.connect() as db:
            courses, _ = server._search_agent_context(db, "推荐一门线性代数课程")
        self.assertEqual([course["title"] for course in courses], ["MIT Linear Algebra"])

    def test_subject_terms_are_extracted_from_question(self):
        terms = server._subject_terms("想自学 python 和机器学习，有什么课程")
        self.assertIn("python", terms)
        self.assertIn("机器学习", terms)

    def test_courses_that_only_mention_keyword_in_subtitles_are_not_in_context(self):
        self._insert_course("ml", "机器学习入门", "人工智能")
        self._insert_course("phil", "中国哲学史", "哲学")
        with server.connect() as db:
            db.execute("""INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms)
                          VALUES('phil','v1','这里顺带提到了机器学习',0,1000)""")
            db.execute("""INSERT INTO subtitle_search(text,course_id,video_id,start_ms,end_ms)
                          VALUES('这里顺带提到了机器学习','phil','v1',0,1000)""")
        with server.connect() as db:
            courses, _ = server._search_agent_context(db, "推荐入门机器学习的课程")
        self.assertEqual([course["title"] for course in courses], ["机器学习入门"])

    def test_title_match_outranks_summary_mention(self):
        self._insert_course("ml", "机器学习入门", "人工智能")
        self._insert_course("ds", "数据科学导论", "数据科学", summary="课程会介绍机器学习的基础")
        with server.connect() as db:
            courses, _ = server._search_agent_context(db, "推荐机器学习的课程")
        self.assertEqual([course["title"] for course in courses], ["机器学习入门", "数据科学导论"])

    def test_topic_phrase_falls_back_to_caption_search(self):
        self._insert_course("dl", "深度学习入门", "人工智能")
        with server.connect() as db:
            db.execute("""INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms)
                          VALUES('dl','v1','本节讲解梯度下降',1000,2000)""")
            db.execute("""INSERT INTO subtitle_search(text,course_id,video_id,start_ms,end_ms)
                          VALUES('本节讲解梯度下降','dl','v1',1000,2000)""")
        self.assertIn("梯度下降", server._agent_query_terms("什么是梯度下降"))
        with server.connect() as db:
            _, subtitles = server._search_agent_context(db, "什么是梯度下降")
        self.assertEqual([hit["text"] for hit in subtitles], ["本节讲解梯度下降"])


class AgentConversationTests(unittest.TestCase):
    def setUp(self):
        with server._AGENT_CONVERSATIONS_LOCK:
            server._AGENT_CONVERSATIONS.clear()

    def tearDown(self):
        with server._AGENT_CONVERSATIONS_LOCK:
            server._AGENT_CONVERSATIONS.clear()

    def test_conversation_id_is_reused_and_context_is_kept(self):
        with mock.patch.object(server, "_pick_provider", return_value="openrouter"), \
                mock.patch.object(server, "_call_openrouter",
                                  return_value=("第一轮回答", [{"type": "reasoning.text", "text": "推理"}])):
            conversation_id, conversation = server._agent_conversation("")
            provider, reply = server.agent_chat("推荐线性代数课程", "课程：MIT 18.06", conversation)

        self.assertEqual(provider, "openrouter")
        self.assertEqual(reply, "第一轮回答")
        self.assertEqual(len(conversation), 2)
        self.assertEqual(conversation[1]["reasoning_details"], [{"type": "reasoning.text", "text": "推理"}])

        with mock.patch.object(server, "_pick_provider", return_value="openrouter"), \
                mock.patch.object(server, "_call_openrouter", return_value=("第二轮回答", None)) as call:
            reused_id, reused = server._agent_conversation(conversation_id)
            server.agent_chat("这门课需要什么基础", "", reused)

        self.assertEqual(reused_id, conversation_id)
        messages = call.call_args[0][2]
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("公开课", messages[0]["content"])
        self.assertEqual(messages[1]["content"], "用户问题：推荐线性代数课程\n\n相关课程检索结果：\n课程：MIT 18.06")
        self.assertEqual(messages[2]["reasoning_details"], [{"type": "reasoning.text", "text": "推理"}])
        self.assertEqual(messages[-1]["content"], "这门课需要什么基础")

    def test_history_is_trimmed_to_last_turns(self):
        with mock.patch.object(server, "_pick_provider", return_value="openrouter"), \
                mock.patch.object(server, "_call_openrouter", return_value=("回答", None)):
            _, conversation = server._agent_conversation("trim-test")
            for index in range(10):
                server.agent_chat(f"第{index}个课程问题", "", conversation)

        self.assertEqual(len(conversation), server.MAX_AGENT_HISTORY)
        self.assertEqual(conversation[-2]["content"], "第9个课程问题")

    def test_history_drops_reasoning_details_for_other_providers(self):
        conversation = [
            {"role": "user", "content": "推荐课程"},
            {"role": "assistant", "content": "推荐 MIT 18.06", "reasoning_details": [{"type": "x"}]},
        ]
        with mock.patch.object(server, "_pick_provider", return_value="openai"), \
                mock.patch.object(server, "_call_openai_compat", return_value="回答") as call:
            server.agent_chat("这门课难吗", "", conversation)

        messages = call.call_args[0][3]
        self.assertTrue(all("reasoning_details" not in message for message in messages))

    def test_conversation_count_is_capped(self):
        with mock.patch.object(server, "MAX_AGENT_CONVERSATIONS", 2):
            server._agent_conversation("first")
            server._agent_conversation("second")
            server._agent_conversation("third")
        with server._AGENT_CONVERSATIONS_LOCK:
            self.assertEqual(list(server._AGENT_CONVERSATIONS), ["second", "third"])

    def test_llm_error_is_reported_as_reply(self):
        with mock.patch.object(server, "_pick_provider", return_value="openrouter"), \
                mock.patch.object(server, "_call_openrouter", side_effect=RuntimeError("boom")), \
                redirect_stderr(StringIO()):
            provider, reply = server.agent_chat("推荐线性代数课程")
        self.assertEqual(provider, "openrouter")
        self.assertIn("LLM 调用失败", reply)

    def test_openrouter_falls_back_to_secondary_model(self):
        calls = []

        def fake(api_key, model, messages, **kwargs):
            calls.append(model)
            if len(calls) == 1:
                raise RuntimeError("HTTP 429: rate limited")
            return "备用模型回答", None

        with mock.patch.object(server, "_pick_provider", return_value="openrouter"), \
                mock.patch.object(server.cfg, "OPENROUTER_MODEL", "primary-model"), \
                mock.patch.object(server.cfg, "OPENROUTER_FALLBACK_MODELS", "fallback-a,fallback-b"), \
                mock.patch.object(server, "_call_openrouter", side_effect=fake):
            provider, reply = server.agent_chat("推荐线性代数课程")
        self.assertEqual(calls, ["primary-model", "fallback-a"])
        self.assertEqual(reply, "备用模型回答")

    def test_all_openrouter_models_failing_returns_friendly_error(self):
        with mock.patch.object(server, "_pick_provider", return_value="openrouter"), \
                mock.patch.object(server.cfg, "OPENROUTER_FALLBACK_MODELS", "fallback-a"), \
                mock.patch.object(server, "_call_openrouter",
                                  side_effect=RuntimeError('HTTP 429: {"error":"rate"}')), \
                redirect_stderr(StringIO()):
            provider, reply = server.agent_chat("推荐线性代数课程")
        self.assertIn("限流", reply)

    def test_rate_limit_error_is_reported_in_plain_language(self):
        with mock.patch.object(server, "_pick_provider", return_value="openrouter"), \
                mock.patch.object(server, "_call_openrouter",
                                  side_effect=RuntimeError('HTTP 429: {"error":"rate"}')), \
                redirect_stderr(StringIO()):
            provider, reply = server.agent_chat("推荐线性代数课程")
        self.assertEqual(provider, "openrouter")
        self.assertIn("限流", reply)
        self.assertNotIn("429", reply)


if __name__ == "__main__":
    unittest.main()
