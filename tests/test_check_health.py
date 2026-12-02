import unittest

from scripts.check_health import validate_health


def healthy(**overrides):
    payload = {
        "ok": True,
        "version": "1.13.0",
        "courses": 217,
        "subtitle_segments": 1588155,
        "capabilities": ["search", "agent"],
    }
    payload.update(overrides)
    return payload


class ValidateHealthTests(unittest.TestCase):
    def test_healthy_payload_has_no_errors(self):
        self.assertEqual(validate_health(healthy()), [])

    def test_rejects_failed_or_incomplete_payload(self):
        self.assertIn("ok 不为 true", validate_health(healthy(ok=False)))
        self.assertTrue(validate_health(healthy(courses=0)))
        self.assertTrue(validate_health(healthy(subtitle_segments=None)))
        self.assertTrue(validate_health(healthy(capabilities=[])))

    def test_version_and_minimums_are_checked(self):
        self.assertIn("version 不是 9.9.9（实际 1.13.0）",
                      validate_health(healthy(), expect_version="9.9.9"))
        self.assertTrue(validate_health(healthy(courses=10), min_courses=100))
        self.assertTrue(validate_health(healthy(subtitle_segments=10), min_subtitles=100))

    def test_non_object_payload_is_rejected(self):
        self.assertEqual(validate_health([])[0], "响应不是 JSON 对象")


if __name__ == "__main__":
    unittest.main()
