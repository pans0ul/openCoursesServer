#!/usr/bin/env python3
"""在线备份 SQLite 数据库（使用 sqlite3 备份 API，不影响正在运行的服务）。

用法：
    python3 scripts/backup_db.py                 # 备份到 data/backups，保留最近 14 份
    python3 scripts/backup_db.py --keep 30       # 保留 30 份
    python3 scripts/backup_db.py --dir /mnt/bak  # 备份到指定目录
"""

import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    import config as cfg
    DB_PATH = Path(cfg.DB_PATH)
except ImportError:
    DB_PATH = ROOT / "data" / "courses_catalog.db"


def backup(target_dir, keep):
    if not DB_PATH.exists():
        raise SystemExit(f"数据库不存在：{DB_PATH}")
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = target_dir / f"{DB_PATH.stem}-{stamp}.db"

    source = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    destination = sqlite3.connect(target)
    with destination:
        source.backup(destination)
    destination.close()
    source.close()

    backups = sorted(target_dir.glob(f"{DB_PATH.stem}-*.db"))
    for old in backups[:-keep] if keep > 0 else []:
        old.unlink(missing_ok=True)
    return target


def main():
    parser = argparse.ArgumentParser(description="备份课程数据库")
    parser.add_argument("--dir", default=str(DB_PATH.parent / "backups"), help="备份目录")
    parser.add_argument("--keep", type=int, default=14, help="保留最近几份，0 表示不清理")
    args = parser.parse_args()
    target = backup(Path(args.dir), args.keep)
    print(f"已备份：{target}（{target.stat().st_size / 1024 / 1024:.1f} MB）")


if __name__ == "__main__":
    main()
