#!/usr/bin/env python3
"""把站点静态文件复制到 Worker 的 public/ 目录。

Workers 静态资源如果直接指向仓库根目录，会把 514MB 数据库和 .env 一并上传，
因此这里只复制真正需要公开的页面与品牌资源。
"""

from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "workers" / "guozhen-api" / "public"

FILES = [
    "index.html", "about.html", "account.html", "account.js", "app.js",
    "styles.css", "privacy.html", "terms.html", "404.html", "robots.txt", "sitemap.xml",
]
DIRS = ["logos"]


def main():
    if TARGET.exists():
        shutil.rmtree(TARGET)
    TARGET.mkdir(parents=True)

    missing = [name for name in FILES if not (ROOT / name).is_file()]
    if missing:
        raise SystemExit(f"缺少静态文件: {', '.join(missing)}")

    for name in FILES:
        shutil.copy2(ROOT / name, TARGET / name)
    for name in DIRS:
        shutil.copytree(ROOT / name, TARGET / name)

    total = sum(path.stat().st_size for path in TARGET.rglob("*") if path.is_file())
    print(f"已复制 {len(FILES)} 个文件 + {len(DIRS)} 个目录到 {TARGET}（{total / 1024:.0f} KB）")


if __name__ == "__main__":
    main()
