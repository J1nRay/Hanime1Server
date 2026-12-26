#!/usr/bin/env bash
# Hanime1Server 开发模式启动脚本（Linux / macOS）
#
# 同时启动：
#   - 后端热重载服务：http://127.0.0.1:8000
#   - 前端 Vite 开发服务器：http://localhost:5173（已代理 /api 到后端）
#
# 用法：bash scripts/dev.sh

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
PY="$BACKEND/.venv/bin/python"

if [ ! -x "$PY" ]; then
    echo "未找到虚拟环境，请先执行一次 bash scripts/start.sh 完成依赖安装。"
    exit 1
fi
if [ ! -d "$FRONTEND/node_modules" ]; then
    (cd "$FRONTEND" && npm install --no-audit --no-fund)
fi

cleanup() {
    if [ -n "${BACKEND_PID:-}" ] && kill -0 "$BACKEND_PID" 2>/dev/null; then
        kill "$BACKEND_PID" 2>/dev/null || true
    fi
}
trap cleanup EXIT INT TERM

(cd "$BACKEND" && exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload) &
BACKEND_PID=$!

sleep 2
echo "后端: http://127.0.0.1:8000/api/docs    前端: http://localhost:5173"
cd "$FRONTEND"
npm run dev
