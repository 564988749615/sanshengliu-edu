#!/bin/bash
# 数据刷新循环 —— 每 15 秒刷新一次看板数据
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INTERVAL=15

echo "🔄 三省六部·教育版 数据刷新循环已启动（每 ${INTERVAL}s）"
echo "   按 Ctrl+C 停止"

while true; do
    python3 "$REPO_DIR/scripts/refresh_live_data.py" 2>/dev/null
    sleep $INTERVAL
done
