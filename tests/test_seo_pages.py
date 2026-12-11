"""SEO 基础信息测试：可收录页面的描述/规范链接/结构化数据与站点配置一致。

覆盖：
- 每个可收录页面都有 description、canonical、OG 与 JSON-LD
- canonical、sitemap、Open Graph URL 指向同一地址
- 账户页与 404 页不被收录
- 404 页面进入部署白名单，并配置为 Worker 的 404-page
- 外部封面图统一 HTTPS 并带 referrerpolicy
"""

import json
import re
import struct
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORIGIN = "https://openeduserver.kamaday.me"
SITE = f"{ORIGIN}/"
PAGES = [
    ("index.html", SITE, "WebSite"),
    ("about.html", f"{ORIGIN}/about", "AboutPage"),
    ("terms.html", f"{ORIGIN}/terms", "WebPage"),
    ("privacy.html", f"{ORIGIN}/privacy", "WebPage"),
]


class HeadParser(HTMLParser):
    """只收集 <head> 里的 SEO 相关内容。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.canonical = []
        self.jsonld = []
        self._buffer = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            key = attrs.get("name") or attrs.get("property")
            if key:
                self.meta[key] = attrs.get("content", "")
        elif tag == "link" and attrs.get("rel") == "canonical":
            self.canonical.append(attrs.get("href", ""))
        elif tag == "script" and attrs.get("type") == "application/ld+json":
            self._buffer = []

    def handle_endtag(self, tag):
        if tag == "script" and self._buffer is not None:
            self.jsonld.append("".join(self._buffer))
            self._buffer = None

    def handle_data(self, data):
        if self._buffer is not None:
            self._buffer.append(data)


def parse_head(page):
    parser = HeadParser()
    parser.feed((ROOT / page).read_text(encoding="utf-8"))
    return parser


def png_size(path):
    header = (ROOT / path).read_bytes()[:24]
    if header[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError(f"{path} 不是 PNG")
    return struct.unpack(">II", header[16:24])


class SeoHeadTests(unittest.TestCase):
    def test_indexable_pages_have_complete_head_metadata(self):
        for page, url, _ in PAGES:
            with self.subTest(page=page):
                head = parse_head(page)
                description = head.meta.get("description", "")
                self.assertGreaterEqual(len(description), 40, "description 太短")
                self.assertLessEqual(len(description), 160, "description 会被截断")
                self.assertEqual(head.canonical, [url])
                self.assertEqual(head.meta.get("og:url"), url)
                self.assertEqual(head.meta.get("og:type"), "website" if page != "about.html" else "article")
                self.assertTrue(head.meta.get("og:title"))
                self.assertTrue(head.meta.get("og:description"))
                self.assertEqual(head.meta.get("og:site_name"), "果真Server")
                self.assertEqual(head.meta.get("twitter:card"), "summary_large_image")

    def test_jsonld_parses_and_matches_page_type(self):
        for page, url, page_type in PAGES:
            with self.subTest(page=page):
                head = parse_head(page)
                self.assertEqual(len(head.jsonld), 1, f"{page} 应有且只有一个 JSON-LD")
                data = json.loads(head.jsonld[0])
                self.assertEqual(data["@context"], "https://schema.org")
                nodes = data.get("@graph", [data])
                self.assertIn(page_type, [node.get("@type") for node in nodes])
                dumped = json.dumps(nodes, ensure_ascii=False)
                self.assertIn(url, dumped)

    def test_no_aggregate_rating_without_real_ratings(self):
        # 当前 217 门课没有任何评分，输出 aggregateRating 会让富媒体校验直接报错。
        for page, _, _ in PAGES:
            with self.subTest(page=page):
                self.assertNotIn("aggregateRating", parse_head(page).jsonld[0])

    def test_private_pages_are_noindex(self):
        account = parse_head("account.html")
        self.assertIn("noindex", account.meta.get("robots", ""))
        notfound = parse_head("404.html")
        self.assertIn("noindex", notfound.meta.get("robots", ""))
        self.assertNotIn(f"{ORIGIN}/404.html", (ROOT / "sitemap.xml").read_text(encoding="utf-8"))


class SocialImageTests(unittest.TestCase):
    def test_og_image_exists_at_declared_size(self):
        self.assertEqual(png_size("logos/og-cover.png"), (1200, 630))
        for page, _, _ in PAGES:
            with self.subTest(page=page):
                head = parse_head(page)
                self.assertTrue(head.meta.get("og:image", "").endswith("/logos/og-cover.png"))
                self.assertEqual(head.meta.get("og:image:width"), "1200")
                self.assertEqual(head.meta.get("og:image:height"), "630")
                self.assertTrue(head.meta.get("og:image:alt"))
                self.assertTrue(head.meta.get("twitter:image", "").endswith("/logos/og-cover.png"))

    def test_apple_touch_icon_exists_and_is_linked(self):
        self.assertEqual(png_size("logos/apple-touch-icon.png"), (180, 180))
        for page in ("index.html", "about.html", "account.html",
                     "terms.html", "privacy.html", "404.html"):
            with self.subTest(page=page):
                html = (ROOT / page).read_text(encoding="utf-8")
                self.assertIn('rel="apple-touch-icon"', html)
                self.assertIn('sizes="180x180"', html)


class FooterGithubTests(unittest.TestCase):
    REPO = "https://github.com/pans0ul/openCoursesServer"
    PAGES_WITH_FOOTER = ("index.html", "about.html", "account.html",
                         "terms.html", "privacy.html", "404.html")

    def test_every_footer_links_to_the_public_repo(self):
        for page in self.PAGES_WITH_FOOTER:
            with self.subTest(page=page):
                html = (ROOT / page).read_text(encoding="utf-8")
                footer = html.split("<footer", 1)[1]
                self.assertIn(f'href="{self.REPO}"', footer)
                self.assertIn('class="footer-github"', footer)
                self.assertIn('target="_blank"', footer)
                self.assertIn('rel="noopener"', footer)
                self.assertIn("GitHub 开源", footer)

    def test_footer_link_reuses_the_shared_github_icon(self):
        icon = (ROOT / "logos" / "github.svg").read_text(encoding="utf-8")
        self.assertIn('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"', icon)
        self.assertIn("<path", icon)
        css = (ROOT / "styles.css").read_text(encoding="utf-8")
        self.assertIn('mask:url("/logos/github.svg")', css)
        for page in self.PAGES_WITH_FOOTER:
            with self.subTest(page=page):
                footer = (ROOT / page).read_text(encoding="utf-8").split("<footer", 1)[1]
                self.assertIn('class="footer-github-icon"', footer)
                self.assertNotIn('<svg viewBox="0 0 16 16"', footer,
                                 "图标应引用 logos/github.svg，而不是每页复制路径")

    def test_footer_github_label_follows_language_switch(self):
        legal = (ROOT / "legal.js").read_text(encoding="utf-8")
        self.assertIn("footerGithub", legal)
        about = (ROOT / "about.html").read_text(encoding="utf-8")
        self.assertIn("footerGithub", about)
        self.assertIn("Open source on GitHub", about)

    def test_organization_schema_mentions_the_repo(self):
        head = parse_head("index.html")
        data = json.loads(head.jsonld[0])
        organization = next(node for node in data["@graph"]
                            if node["@type"] == "Organization")
        self.assertEqual(organization["sameAs"], [self.REPO])


class SitemapTests(unittest.TestCase):
    def test_sitemap_matches_canonical_urls_and_has_lastmod(self):
        namespace = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        tree = ET.parse(ROOT / "sitemap.xml")
        entries = tree.getroot().findall("s:url", namespace)
        locs = [entry.findtext("s:loc", namespaces=namespace) for entry in entries]
        self.assertEqual(locs, [url for _, url, _ in PAGES])
        for entry, (page, _, _) in zip(entries, PAGES):
            with self.subTest(page=page):
                self.assertRegex(entry.findtext("s:lastmod", namespaces=namespace) or "",
                                 r"^\d{4}-\d{2}-\d{2}$")


class NotFoundPageTests(unittest.TestCase):
    def test_worker_serves_the_site_404_page(self):
        config = (ROOT / "workers/guozhen-api/wrangler.jsonc").read_text(encoding="utf-8")
        self.assertIn('"not_found_handling": "404-page"', config)

    def test_404_page_is_published_by_both_servers(self):
        assets = (ROOT / "scripts/build_worker_assets.py").read_text(encoding="utf-8")
        self.assertIn('"404.html"', assets)
        server = (ROOT / "scripts/server.py").read_text(encoding="utf-8")
        self.assertIn('"/404.html"', server)


class CoverImageTests(unittest.TestCase):
    def test_external_covers_are_upgraded_to_https(self):
        script = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn("const httpsUrl = url =>", script)
        cover_tags = [
            tag for tag in re.findall(r"<img\b[^>]*>", script)
            if "cover_url" in tag
        ]
        self.assertGreaterEqual(len(cover_tags), 4, "课程封面、字幕命中、Agent 引用都应覆盖")
        for tag in cover_tags:
            with self.subTest(tag=tag[:60]):
                self.assertIn("httpsUrl(", tag)
                self.assertIn('referrerpolicy="no-referrer"', tag)


if __name__ == "__main__":
    unittest.main()
