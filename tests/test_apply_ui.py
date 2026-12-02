"""申请弹窗的初始状态：成功页在提交前必须保持隐藏。"""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ApplyDialogTests(unittest.TestCase):
    def test_success_panel_starts_hidden_and_has_a_css_rule(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('class="apply-success hidden"', html)
        self.assertIn("#applySuccess.hidden{display:none}", html)

    def test_success_is_shown_only_after_a_successful_response(self):
        script = (ROOT / "app.js").read_text(encoding="utf-8")
        submit = script.split("document.querySelector('#applySubmit').addEventListener", 1)[1]
        submit = submit.split("// ── Agent 对话", 1)[0]
        self.assertIn("if (!res.ok)", submit)
        self.assertLess(submit.index("if (!res.ok)"), submit.index("classList.remove('hidden')"))


if __name__ == "__main__":
    unittest.main()
