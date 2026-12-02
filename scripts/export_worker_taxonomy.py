#!/usr/bin/env python3
"""把 taxonomy.py 的学科目录与标题分类规则导出成 Worker 可用的 ES 模块。

Worker 的 get_taxonomy / recommend_courses 需要与源站使用同一套分类，
手工复制容易漂移，因此以仓库根目录的 taxonomy.py 为唯一来源生成。
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import taxonomy  # noqa: E402

TARGET = ROOT / "workers" / "guozhen-api" / "src" / "taxonomy.js"

HEADER = (
    "/** 学科目录与标题分类规则：由 scripts/export_worker_taxonomy.py "
    "从 taxonomy.py 生成，请不要手工修改。 */\n\n"
)

CLASSIFY = '''/** 返回 [一级学科, 二级学科]；未命中时归入「跨学科与通识 / 其他/待分类」。 */
export function classifyCourse(title) {
  const text = String(title || "").toLowerCase();
  for (const [category, subcategory, keywords] of RULES) {
    if (keywords.some((keyword) => text.includes(String(keyword).toLowerCase()))) {
      return [category, subcategory];
    }
  }
  return ["跨学科与通识", "其他/待分类"];
}
'''


def build():
    body = HEADER
    body += "export const TAXONOMY = " + json.dumps(taxonomy.TAXONOMY, ensure_ascii=False, indent=2) + ";\n\n"
    body += "export const RULES = " + json.dumps(taxonomy._RULES, ensure_ascii=False, indent=2) + ";\n\n"
    body += CLASSIFY
    return body


def main():
    TARGET.write_text(build(), encoding="utf-8")
    print(f"写入 {TARGET}（{len(taxonomy.TAXONOMY)} 个一级学科，{len(taxonomy._RULES)} 条规则）")


if __name__ == "__main__":
    main()
