"""申请接入邮件通知测试：SMTP 发送、管理员通知、邮箱校验与提交限流。"""

import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest import mock

from scripts import server


class ApplyValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = server.DB_PATH
        server.DB_PATH = Path(self.temp_dir.name) / "courses_catalog.db"

    def tearDown(self):
        server.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def _submit(self, **overrides):
        payload = {"type": "personal", "name": "张三", "contact": "zhang@example.com",
                   "plan": "personal_free", "platform": "", "description": ""}
        payload.update(overrides)
        with server.connect() as db:
            return server.submit_application(db, payload)

    def test_valid_application_is_saved(self):
        app_id, error = self._submit()
        self.assertIsNone(error)
        self.assertTrue(app_id)
        with server.connect() as db:
            row = db.execute("SELECT name,contact,plan,status FROM access_applications WHERE id=?",
                             (app_id,)).fetchone()
        self.assertEqual(tuple(row), ("张三", "zhang@example.com", "personal_free", "pending"))

    def test_invalid_email_is_rejected(self):
        for contact in ["not-an-email", "a@b", "zhang@example.com\nBcc: evil@example.com",
                        "name <zhang@example.com>"]:
            with self.subTest(contact=contact):
                app_id, error = self._submit(contact=contact)
                self.assertIsNone(app_id)
                self.assertIn("有效", error)

    def test_oversized_fields_are_trimmed(self):
        app_id, error = self._submit(name="名" * 200, description="用" * 5000)
        self.assertIsNone(error)
        with server.connect() as db:
            row = db.execute("SELECT name,description FROM access_applications WHERE id=?",
                             (app_id,)).fetchone()
        self.assertEqual(len(row["name"]), 80)
        self.assertEqual(len(row["description"]), 2000)


class SmtpSendingTests(unittest.TestCase):
    def setUp(self):
        self.smtp_patch = mock.patch.multiple(
            server.cfg,
            SMTP_HOST="smtp.example.com", SMTP_PORT=465, SMTP_USER="bot@example.com",
            SMTP_PASSWORD="secret", SMTP_FROM="bot@example.com", SMTP_USE_SSL=True,
            APPLY_NOTIFY_EMAIL="admin@example.com",
        )
        self.smtp_patch.start()
        self.addCleanup(self.smtp_patch.stop)

    def test_missing_configuration_reports_not_configured(self):
        with mock.patch.object(server.cfg, "SMTP_HOST", ""):
            self.assertFalse(server.email_configured())
            ok, error = server.send_mail("a@example.com", "subject", "body")
        self.assertFalse(ok)
        self.assertIn("未配置", error)

    def test_ssl_connection_logs_in_and_sends_message(self):
        with mock.patch.object(server.smtplib, "SMTP_SSL") as smtp_ssl:
            ok, error = server.send_mail("a@example.com", "主题", "正文")

        self.assertTrue(ok, error)
        self.assertEqual(error, "")
        smtp_ssl.assert_called_once_with("smtp.example.com", 465, timeout=10)
        client = smtp_ssl.return_value
        client.login.assert_called_once_with("bot@example.com", "secret")
        message = client.send_message.call_args[0][0]
        self.assertEqual(message["From"], "bot@example.com")
        self.assertEqual(message["To"], "a@example.com")
        self.assertEqual(message["Subject"], "主题")
        self.assertIn("正文", message.get_content())

    def test_starttls_connection_when_ssl_disabled(self):
        with mock.patch.object(server.cfg, "SMTP_USE_SSL", False), \
                mock.patch.object(server.smtplib, "SMTP") as smtp_plain:
            ok, _ = server.send_mail("a@example.com", "主题", "正文")

        self.assertTrue(ok)
        smtp_plain.assert_called_once_with("smtp.example.com", 465, timeout=10)
        smtp_plain.return_value.starttls.assert_called_once()

    def test_smtp_failure_is_reported(self):
        with mock.patch.object(server.smtplib, "SMTP_SSL", side_effect=OSError("connection refused")), \
                redirect_stderr(StringIO()):
            ok, error = server.send_mail("a@example.com", "主题", "正文")
        self.assertFalse(ok)
        self.assertIn("connection refused", error)


class ApplicationNotificationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = server.DB_PATH
        server.DB_PATH = Path(self.temp_dir.name) / "courses_catalog.db"
        self.config_patch = mock.patch.multiple(
            server.cfg,
            SMTP_HOST="smtp.example.com", SMTP_USER="bot@example.com", SMTP_FROM="bot@example.com",
            SMTP_PASSWORD="secret", SMTP_PORT=465, SMTP_USE_SSL=True,
            APPLY_NOTIFY_EMAIL="admin@example.com",
        )
        self.config_patch.start()
        with server.connect() as db:
            self.app_id, _ = server.submit_application(db, {
                "type": "enterprise", "name": "示例公司", "contact": "dev@example.com",
                "plan": "enterprise_free", "platform": "示例平台", "description": "接入课程索引",
            })
        with server.connect() as db:
            self.row = db.execute("SELECT * FROM access_applications WHERE id=?",
                                  (self.app_id,)).fetchone()

    def tearDown(self):
        self.config_patch.stop()
        server.DB_PATH = self.original_db_path
        self.temp_dir.cleanup()

    def test_applicant_and_admin_both_receive_mail(self):
        with mock.patch.object(server, "send_mail", return_value=(True, "")) as send:
            result = server.notify_application(self.row)

        self.assertEqual(result, {"configured": True, "applicant_sent": True, "admin_sent": True})
        self.assertEqual(send.call_count, 2)
        applicant_call, admin_call = send.call_args_list
        self.assertEqual(applicant_call[0][0], "dev@example.com")
        self.assertIn(f"#{self.app_id}", applicant_call[0][1])
        self.assertIn("企业免费版", applicant_call[0][2])
        self.assertEqual(admin_call[0][0], "admin@example.com")
        self.assertEqual(admin_call[1]["reply_to"], "dev@example.com")
        self.assertIn("示例平台", admin_call[0][2])

    def test_admin_mail_skipped_without_admin_address(self):
        with mock.patch.object(server.cfg, "APPLY_NOTIFY_EMAIL", ""), \
                mock.patch.object(server, "send_mail", return_value=(True, "")) as send:
            result = server.notify_application(self.row)
        self.assertEqual(send.call_count, 1)
        self.assertFalse(result["admin_sent"])

    def test_not_configured_does_not_send_anything(self):
        with mock.patch.object(server.cfg, "SMTP_HOST", ""), \
                mock.patch.object(server, "send_mail") as send:
            result = server.notify_application(self.row)
        send.assert_not_called()
        self.assertEqual(result, {"configured": False, "applicant_sent": False, "admin_sent": False})


class ApplyRateLimitTests(unittest.TestCase):
    def setUp(self):
        with server._APPLY_RATE_LOCK:
            server._APPLY_RATE.clear()
        self.addCleanup(self._clear)

    def _clear(self):
        with server._APPLY_RATE_LOCK:
            server._APPLY_RATE.clear()

    def test_sixth_submission_from_same_ip_is_limited(self):
        results = [server._apply_rate_limited("1.2.3.4") for _ in range(server.APPLY_RATE_LIMIT)]
        self.assertEqual(results, [False] * server.APPLY_RATE_LIMIT)
        self.assertTrue(server._apply_rate_limited("1.2.3.4"))

    def test_other_ip_is_not_affected(self):
        for _ in range(server.APPLY_RATE_LIMIT):
            server._apply_rate_limited("1.2.3.4")
        self.assertFalse(server._apply_rate_limited("5.6.7.8"))

    def test_window_expiry_allows_new_submission(self):
        clock = [1000.0]
        with mock.patch.object(server.time, "monotonic", lambda: clock[0]):
            for _ in range(server.APPLY_RATE_LIMIT):
                server._apply_rate_limited("1.2.3.4")
            self.assertTrue(server._apply_rate_limited("1.2.3.4"))
            clock[0] += server.APPLY_RATE_WINDOW
            self.assertFalse(server._apply_rate_limited("1.2.3.4"))


if __name__ == "__main__":
    unittest.main()
