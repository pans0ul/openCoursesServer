#!/usr/bin/env bash
# bootstrap.sh — 从零复现知课索引（含字幕）
# 运行前提：Python 3.10+，已安装 requests
# 用法：bash scripts/bootstrap.sh

set -e
cd "$(dirname "$0")/.."

echo "=== 知课索引 · 一键复现 ==="
echo ""

# ── 1. 检查 Python ────────────────────────────────────────────────────────
if ! command -v python3 &>/dev/null; then
    echo "错误：未找到 python3，请先安装 Python 3.10+"
    exit 1
fi
PYVER=$(python3 -c "import sys; print(sys.version_info >= (3,10))")
if [ "$PYVER" != "True" ]; then
    echo "错误：需要 Python 3.10+，当前版本：$(python3 --version)"
    exit 1
fi

# ── 2. 检查依赖 ───────────────────────────────────────────────────────────
echo "检查依赖…"
python3 -c "import requests" 2>/dev/null || {
    echo "  安装 requests…"
    pip install requests --break-system-packages -q
}
python3 -c "import youtube_transcript_api" 2>/dev/null || {
    echo "  安装 youtube-transcript-api（用于 YouTube 字幕）…"
    pip install youtube-transcript-api --break-system-packages -q
}
echo "  依赖检查完成"
echo ""

# ── 3. 检查 .env ──────────────────────────────────────────────────────────
if [ ! -f .env ]; then
    echo "创建 .env 文件…"
    cat > .env <<'EOF'
BILIBILI_SESSDATA=
YOUTUBE_API_KEY=
EOF
fi

# 检查 SESSDATA
source_env() {
    while IFS='=' read -r key val; do
        [[ "$key" =~ ^#.*$ || -z "$key" ]] && continue
        export "$key"="$val"
    done < .env
}
source_env

if [ -z "$BILIBILI_SESSDATA" ]; then
    echo "⚠️  未设置 BILIBILI_SESSDATA（B站字幕需要登录态）"
    echo "   获取方式：浏览器登录 bilibili.com → F12 → Application → Cookies → 复制 SESSDATA 的值"
    echo "   填入 .env 文件后重新运行此脚本，或手动运行："
    echo "   export BILIBILI_SESSDATA=你的值 && python3 scripts/ingest_bilibili.py --bvids <BV号>"
    echo ""
else
    echo "✓ BILIBILI_SESSDATA 已配置"
fi

if [ -z "$YOUTUBE_API_KEY" ]; then
    echo "⚠️  未设置 YOUTUBE_API_KEY（YouTube 搜索/播放列表需要）"
    echo "   获取方式：console.cloud.google.com → 启用 YouTube Data API v3 → 创建 API 密钥"
    echo ""
else
    echo "✓ YOUTUBE_API_KEY 已配置"
fi
echo ""

# ── 4. 同步课程元数据（网易公开课等，不需要账号）────────────────────────
echo "=== Step 1: 同步公开目录课程元数据 ==="
python3 scripts/ingest.py
echo ""

# ── 5. 从 courses_list.txt 批量抓 B站字幕 ────────────────────────────────
if [ -n "$BILIBILI_SESSDATA" ]; then
    echo "=== Step 2: 抓取 B站公开课字幕 ==="
    BVIDS=$(grep -v '^\s*#' courses_list.txt | grep -v '^\s*$' | awk '{print $1}' | tr '\n' ' ')
    COUNT=$(echo $BVIDS | wc -w)
    echo "  courses_list.txt 中共 $COUNT 个视频"
    echo "  开始抓取（可能需要几分钟）…"
    python3 scripts/ingest_bilibili.py --bvids $BVIDS
    echo ""
else
    echo "=== Step 2: 跳过 B站字幕（未配置 BILIBILI_SESSDATA）==="
    echo ""
fi

# ── 6. 显示结果 ────────────────────────────────────────────────────────────
echo "=== 索引构建完成 ==="
python3 -c "
from scripts.server import connect
with connect() as db:
    c = db.execute('SELECT count(*) FROM courses').fetchone()[0]
    s = db.execute('SELECT count(*) FROM subtitles').fetchone()[0]
    print(f'课程：{c} 门')
    print(f'字幕：{s:,} 条')
"
echo ""
echo "启动服务："
echo "  python3 scripts/server.py"
echo "访问：http://127.0.0.1:8000"
