#!/usr/bin/env python3
"""把 export_for_turso.py 生成的 SQL 分片通过 Turso HTTP API 导入。

不依赖 turso CLI，只用标准库；断点续传记录在 .progress.json。
免费额度按“写入行数”计费，重复导入前建议新建一个空库。

用法：
    export TURSO_URL="https://xxx-yyy.turso.io"
    export TURSO_TOKEN="..."
    python3 scripts/turso_import.py --dir data/turso
    python3 scripts/turso_import.py --dir data/turso --batch 20
    python3 scripts/turso_import.py --dir data/turso --dry-run

跨境单条往返约 1 秒，默认把 20 条语句合并到一个 /v2/pipeline 请求，
延迟立刻降到原来的 1/20 左右。
"""

import argparse
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.turso_credentials import clean_token  # noqa: E402

PROGRESS_NAME = ".progress.json"


def default_url():
    """优先 TURSO_URL；没有时用 TURSO_LIBSQL_URL，并把 libsql:// 换成 https://。"""
    url = os.environ.get("TURSO_URL", "").strip()
    if not url:
        url = os.environ.get("TURSO_LIBSQL_URL", "").strip()
    if url.startswith("libsql://"):
        url = "https://" + url[len("libsql://"):]
    return url


def iter_statements(path):
    """按 sqlite3.complete_statement 切分，能正确处理引号内的分号与换行。"""
    buf = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            buf.append(line)
            chunk = "".join(buf)
            if sqlite3.complete_statement(chunk):
                statement = chunk.strip()
                # 只含注释/空白的片段跳过
                stripped = "\n".join(l for l in statement.splitlines()
                                     if l.strip() and not l.strip().startswith("--"))
                if stripped:
                    yield statement
                buf = []


def turso_request(url, token, statements, timeout=180):
    """在一个 pipeline 请求里执行多条语句，逐条检查结果。"""
    body = json.dumps({
        "requests": [
            {"type": "execute", "stmt": {"sql": statement}}
            for statement in statements
        ] + [{"type": "close"}],
    }).encode()
    request = urllib.request.Request(
        url.rstrip("/") + "/v2/pipeline",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode())

    results = payload.get("results") or []
    if len(results) < len(statements):
        raise RuntimeError(f"返回结果不完整：{len(results)}/{len(statements)}")
    errors = []
    for statement, result in zip(statements, results):
        if result.get("type") == "ok":
            continue
        message = (result.get("error") or {}).get("message", "unknown error")
        # 断点续传重跑时可能撞主键，说明该语句其实已经写入
        if "UNIQUE constraint failed" in message:
            continue
        errors.append(f"{message} | {statement[:60]}")
    if errors:
        raise RuntimeError("; ".join(errors[:3]))
    return results


def send_with_retry(url, token, statements, retries=6):
    delay = 2
    for attempt in range(retries):
        try:
            return turso_request(url, token, statements)
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")[:300]
            if error.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(delay)
                delay = min(delay * 2, 60)
                continue
            raise RuntimeError(f"HTTP {error.code}: {detail}")
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt < retries - 1:
                time.sleep(delay)
                delay = min(delay * 2, 60)
                continue
            raise RuntimeError(f"网络错误：{error}")


def load_progress(directory):
    path = directory / PROGRESS_NAME
    if not path.exists():
        return 0, 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return int(data.get("file", 0)), int(data.get("statement", 0))
    except (ValueError, TypeError):
        return 0, 0


def save_progress(directory, file_index, statement_index):
    (directory / PROGRESS_NAME).write_text(
        json.dumps({"file": file_index, "statement": statement_index}),
        encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default="data/turso")
    parser.add_argument("--url", default=default_url())
    parser.add_argument("--token", default=os.environ.get("TURSO_TOKEN", ""))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--batch", type=int, default=20,
                        help="每个 HTTP 请求合并多少条语句（默认 20）")
    args = parser.parse_args()
    try:
        args.token = clean_token(args.token)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    directory = Path(args.dir)
    files = sorted(directory.glob("*.sql"))
    if not files:
        raise SystemExit(f"{directory} 下没有 .sql 文件，先运行 export_for_turso.py")

    if args.no_resume:
        (directory / PROGRESS_NAME).unlink(missing_ok=True)
    start_file, start_statement = load_progress(directory)

    if args.dry_run:
        total_statements = sum(1 for path in files for _ in iter_statements(path))
        print(f"{len(files)} 个文件，约 {total_statements:,} 条语句")
        for path in files:
            count = sum(1 for _ in iter_statements(path))
            print(f"  {path.name}: {count} 条")
        return

    if not args.url or not args.token:
        raise SystemExit("缺少 TURSO_URL / TURSO_TOKEN")

    if start_file or start_statement:
        print(f"{len(files)} 个文件，从 {files[start_file].name} 第 {start_statement} 条继续",
              flush=True)
    else:
        print(f"{len(files)} 个文件，开始导入（每批 {args.batch} 条）", flush=True)

    batch = []
    done = 0

    def flush_batch():
        nonlocal done
        if not batch:
            return
        send_with_retry(args.url, args.token, [item[2] for item in batch])
        done += len(batch)
        last_file, last_statement = batch[-1][0], batch[-1][1]
        save_progress(directory, last_file, last_statement + 1)
        print(f"  已执行 {done:,} 条（{files[last_file].name}）", end="\r", flush=True)
        batch.clear()

    for file_index, path in enumerate(files):
        if file_index < start_file:
            continue
        skip = start_statement if file_index == start_file else 0
        for statement_index, statement in enumerate(iter_statements(path)):
            if statement_index < skip:
                continue
            batch.append((file_index, statement_index, statement))
            if len(batch) >= max(1, args.batch):
                flush_batch()
    flush_batch()

    (directory / PROGRESS_NAME).unlink(missing_ok=True)
    print(f"\n完成：执行 {done:,} 条语句")


if __name__ == "__main__":
    main()
