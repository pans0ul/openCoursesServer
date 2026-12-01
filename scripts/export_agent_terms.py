#!/usr/bin/env python3
"""把 Agent 的话题词表从 scripts/server.py 导出成 Worker 可用的 ES 模块。

Worker 的 /api/agent 需要和源站保持同一套课程话题判定、检索词和系统提示，
手工复制容易漂移，因此以 server.py 为唯一来源生成。
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import server  # noqa: E402

TARGET = ROOT / "workers" / "guozhen-api" / "src" / "agent-terms.js"


def build():
    subjects = [
        name
        for category, names in server.TAXONOMY.items()
        for name in (category, *names)
        if name
    ]
    return {
        "courseTopicHints": list(server.COURSE_TOPIC_HINTS),
        "offTopicHints": list(server.OFF_TOPIC_HINTS),
        "offTopicRequestPatterns": list(server.OFF_TOPIC_REQUEST_PATTERNS),
        "codeWords": list(server._CODE_WORDS),
        "writeRequestPatterns": list(server._WRITE_REQUEST_PATTERNS),
        "subjectAliases": list(server.AGENT_SUBJECT_ALIASES),
        "queryStopwords": sorted(server._AGENT_TERM_STOPWORDS),
        "subjects": subjects,
        "courseOnlyReply": server.COURSE_ONLY_REPLY,
        "systemPrompt": server.COURSE_AGENT_SYSTEM_PROMPT,
    }


def main():
    payload = build()
    TARGET.write_text(
        "// 由 scripts/export_agent_terms.py 从 scripts/server.py 生成，请不要手工修改。\n"
        f"export const AGENT_TERMS = {json.dumps(payload, ensure_ascii=False, indent=2)};\n",
        encoding="utf-8",
    )
    print(f"写入 {TARGET}（{len(payload['subjects'])} 个学科词）")


if __name__ == "__main__":
    main()
