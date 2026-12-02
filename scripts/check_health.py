#!/usr/bin/env python3
"""检查线上 /api/health 是否可用，适合 cron 或外部监控调用。

用法：
    python3 scripts/check_health.py
    python3 scripts/check_health.py --url https://openeduserver.kamaday.me
    python3 scripts/check_health.py --expect-version 1.12.0 --min-courses 200
"""

import argparse
import json
import sys
import urllib.request


def validate_health(payload, expect_version="", min_courses=1, min_subtitles=1):
    """返回错误列表；空列表表示健康。"""
    if not isinstance(payload, dict):
        return ["响应不是 JSON 对象"]
    errors = []
    if payload.get("ok") is not True:
        errors.append("ok 不为 true")
    try:
        courses = int(payload.get("courses"))
    except (TypeError, ValueError):
        courses = 0
    if courses < max(1, min_courses):
        errors.append(f"courses 少于 {min_courses}（实际 {payload.get('courses')}）")
    try:
        subtitles = int(payload.get("subtitle_segments"))
    except (TypeError, ValueError):
        subtitles = 0
    if subtitles < max(1, min_subtitles):
        errors.append(f"subtitle_segments 少于 {min_subtitles}（实际 {payload.get('subtitle_segments')}）")
    capabilities = payload.get("capabilities")
    if not isinstance(capabilities, list) or not capabilities:
        errors.append("capabilities 缺失或为空")
    if expect_version and payload.get("version") != expect_version:
        errors.append(f"version 不是 {expect_version}（实际 {payload.get('version')}）")
    return errors


def fetch_health(url, timeout=15):
    request = urllib.request.Request(
        url.rstrip("/") + "/api/health",
        headers={"User-Agent": "guozhen-health-check/1.0", "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description="检查线上健康接口")
    parser.add_argument("--url", default="https://openeduserver.kamaday.me")
    parser.add_argument("--timeout", type=float, default=15)
    parser.add_argument("--expect-version", default="")
    parser.add_argument("--min-courses", type=int, default=1)
    parser.add_argument("--min-subtitles", type=int, default=1)
    args = parser.parse_args()

    try:
        payload = fetch_health(args.url, args.timeout)
    except Exception as exc:
        print(f"健康检查失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    errors = validate_health(payload, args.expect_version, args.min_courses, args.min_subtitles)
    if errors:
        for error in errors:
            print(f"健康检查失败：{error}", file=sys.stderr)
        return 1

    print(
        f"健康：{payload.get('project', 'unknown')} {payload.get('version', '')} · "
        f"{payload.get('courses')} 门课程 / {payload.get('subtitle_segments')} 条字幕"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
