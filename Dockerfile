# syntax=docker/dockerfile:1

# ---------------- 阶段 1：构建前端 ----------------
FROM node:22-alpine AS frontend-build
WORKDIR /app/frontend

COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build

# ---------------- 阶段 2：后端运行环境（同时托管前端静态文件） ----------------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LANG=C.UTF-8 \
    TZ=Asia/Shanghai

WORKDIR /app/backend

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && (pip install --no-cache-dir "curl_cffi>=0.7" || echo "curl_cffi 可选依赖安装失败，已跳过")

COPY backend/ ./
COPY --from=frontend-build /app/frontend/dist /app/frontend/dist

ENV DATA_DIR=/app/backend/data \
    DOWNLOAD_DIR=/app/backend/downloads \
    FRONTEND_DIST=/app/frontend/dist \
    HOST=0.0.0.0 \
    PORT=8000

VOLUME ["/app/backend/data", "/app/backend/downloads"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/system/health', timeout=3)"

CMD ["python", "main.py"]
