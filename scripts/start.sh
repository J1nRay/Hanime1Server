#!/usr/bin/env bash
# Hanime1Server 一键启动脚本（Linux / macOS / NAS）
#
# 用法：bash scripts/start.sh
# 脚本会：检查/创建 Python 虚拟环境 → 安装后端依赖 → 安装并构建前端 → 启动服务（默认 8000 端口）

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
PY="$BACKEND/.venv/bin/python"

if [ ! -x "$PY" ]; then
    echo "[1/4] 创建 Python 虚拟环境并安装后端依赖..."
    python3 -m venv "$BACKEND/.venv"
    "$PY" -m pip install --upgrade pip -q
    "$PY" -m pip install -r "$BACKEND/requirements.txt"
else
    echo "[1/4] 后端虚拟环境已就绪"
fi

if [ ! -d "$FRONTEND/node_modules" ]; then
    echo "[2/4] 安装前端依赖..."
    (cd "$FRONTEND" && npm install --no-audit --no-fund)
else
    echo "[2/4] 前端依赖已就绪"
fi

if [ ! -f "$FRONTEND/dist/index.html" ]; then
    echo "[3/4] 构建前端..."
    (cd "$FRONTEND" && npm run build)
else
    echo "[3/4] 前端已构建（修改前端代码后请重新执行 npm run build）"
fi

echo "[4/4] 启动服务：http://localhost:${PORT:-8000}  （Ctrl+C 停止）"
cd "$BACKEND"
exec "$PY" main.py
