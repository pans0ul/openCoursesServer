"""品牌资源测试：logo 与 favicon 使用同一份路径图标（不依赖系统字体）。"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGO = ROOT / "logos" / "guozhen.svg"
FAVICONS = [ROOT / "logos" / "favicon-zh.svg", ROOT / "logos" / "favicon-en.svg"]


def _paths(svg):
    return re.findall(r'<path d="([^"]+)"', svg)


class BrandAssetTests(unittest.TestCase):
    def test_logo_is_path_based_not_font_dependent(self):
        svg = LOGO.read_text(encoding="utf-8")
        self.assertIn('viewBox="0 0 96 96"', svg)
        self.assertIn('fill="#ffd02f"', svg)
        self.assertTrue(_paths(svg), "logo 里应有 <path> 字形")
        self.assertNotIn("<text", svg)

    def test_favicons_reuse_the_same_glyph(self):
        logo_paths = _paths(LOGO.read_text(encoding="utf-8"))
        self.assertTrue(logo_paths)
        for favicon in FAVICONS:
            with self.subTest(favicon=favicon.name):
                svg = favicon.read_text(encoding="utf-8")
                self.assertEqual(_paths(svg), logo_paths)
                self.assertNotIn("<text", svg)

    def test_pages_reference_the_shared_logo(self):
        for page in ("index.html", "about.html", "account.html"):
            with self.subTest(page=page):
                html = (ROOT / page).read_text(encoding="utf-8")
                self.assertIn("/logos/guozhen.svg", html)
                # 带版本号，替换图标后不会被浏览器旧缓存挡住
                self.assertRegex(html, r"/logos/guozhen\.svg\?v=\d+")
                self.assertRegex(html, r"/logos/favicon-zh\.svg\?v=\d+")


if __name__ == "__main__":
    unittest.main()
