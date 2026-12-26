"""FastAPI 应用入口：生命周期、异常处理、API 路由与前端静态资源托管。"""

from __future__ import annotations

import logging
import re
import time
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.container import db, download_manager, fetcher, scheduler_service, settings, video_service
from app.core.auth import (
    COOKIE_NAME,
    is_valid_session,
    stream_token_secret,
    verify_stream_token,
)
from app.core.errors import AppError
from app.logging_config import setup_logging

logger = logging.getLogger(__name__)

# 启用访问保护时，这些接口无需登录即可访问
_PUBLIC_API_PATHS = {
    "/api/auth/status",
    "/api/auth/login",
    "/api/auth/logout",
    "/api/system/health",
}

_DOWNLOAD_FILE_PREFIX = "/api/downloads/file/"
_STREAM_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def _has_valid_media_signature(request: Request) -> bool:
    """外部播放器没有会话 Cookie：允许携带有效资源级签名访问对应的单个媒体流。"""
    path = request.url.path
    if path == "/api/media/stream":
        resource = "stream:" + (request.query_params.get("url") or "")
    elif path.startswith(_DOWNLOAD_FILE_PREFIX):
        video_id = path[len(_DOWNLOAD_FILE_PREFIX) :]
        if not _STREAM_VIDEO_ID_RE.match(video_id):
            return False
        resource = f"file:{video_id}"
    else:
        return False
    secret = stream_token_secret(settings.access_password)
    return verify_stream_token(
        secret,
        resource,
        request.query_params.get("exp"),
        request.query_params.get("sig"),
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(settings.log_level)
    settings.ensure_dirs()
    async with AsyncExitStack() as stack:
        stack.push_async_callback(db.close)
        await db.connect(settings.db_path)
        stack.push_async_callback(fetcher.close)
        stack.push_async_callback(video_service.shutdown)
        stack.push_async_callback(download_manager.shutdown)
        await download_manager.init()
        fetcher.start_keepalive()
        stack.push_async_callback(scheduler_service.shutdown)
        await scheduler_service.start()
        logger.info(
            "%s v%s 启动完成 | 监听 %s:%s | 抓取模式=%s | 下载目录=%s",
            settings.app_name,
            settings.app_version,
            settings.host,
            settings.port,
            fetcher.fetch_mode,
            settings.download_dir,
        )
        yield
        logger.info("正在关闭服务，保存下载进度...")
    logger.info("服务已安全退出")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        description="Hanime1Server：视频浏览、搜索、播放、下载与资料库管理服务",
        version=settings.app_version,
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        elapsed = (time.perf_counter() - started) * 1000
        if request.url.path.startswith("/api") and not request.url.path.startswith("/api/media"):
            logger.info("%s %s -> %d (%.0f ms)", request.method, request.url.path, response.status_code, elapsed)
        return response

    @app.middleware("http")
    async def backup_import_guard(request: Request, call_next):
        """限制备份导入请求体大小，避免超大 JSON 占用内存。"""
        if request.method == "POST" and request.url.path == "/api/backup/import":
            raw_length = request.headers.get("content-length") or ""
            if raw_length.isdigit() and int(raw_length) > 8 * 1024 * 1024:
                return JSONResponse(status_code=413, content={"detail": "备份文件过大（上限 8 MB）"})
        return await call_next(request)

    @app.middleware("http")
    async def auth_guard(request: Request, call_next):
        """可选访问保护：配置了 ACCESS_PASSWORD 后，除公开接口外都要求已登录。"""
        origin = request.headers.get("origin")
        if (
            request.url.path.startswith("/api/")
            and request.method not in {"GET", "HEAD", "OPTIONS"}
            and origin and origin != f"{request.url.scheme}://{request.headers.get('host')}"
            and origin not in settings.cors_origins and "*" not in settings.cors_origins
        ):
            return JSONResponse(status_code=403, content={"detail": "未允许此请求来源"})
        password = settings.access_password
        if (
            password
            and request.method != "OPTIONS"
            and request.url.path.startswith("/api")
            and request.url.path not in _PUBLIC_API_PATHS
            and not is_valid_session(request.cookies.get(COOKIE_NAME), password)
            and not _has_valid_media_signature(request)
        ):
            return JSONResponse(status_code=401, content={"detail": "需要登录后访问"})
        return await call_next(request)

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未处理的异常: %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "服务器内部错误，请稍后重试"})

    app.include_router(api_router, prefix="/api")

    # ---- 前端静态资源（构建产物存在时启用单页应用托管） ----
    dist = settings.frontend_dist
    index_file = dist / "index.html"
    if index_file.exists():
        assets_dir = dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        # PWA 入口文件：显式指定 MIME 与缓存策略
        @app.get("/sw.js", include_in_schema=False)
        async def service_worker():
            target = dist / "sw.js"
            if target.exists():
                return FileResponse(
                    target, media_type="application/javascript", headers={"Cache-Control": "no-cache"}
                )
            return JSONResponse(status_code=404, content={"detail": "未找到 sw.js"})

        @app.get("/manifest.webmanifest", include_in_schema=False)
        async def web_manifest():
            target = dist / "manifest.webmanifest"
            if target.exists():
                return FileResponse(
                    target, media_type="application/manifest+json", headers={"Cache-Control": "no-cache"}
                )
            return JSONResponse(status_code=404, content={"detail": "未找到 manifest.webmanifest"})

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa_fallback(full_path: str):
            if full_path.startswith("api/") or full_path == "api":
                return JSONResponse(status_code=404, content={"detail": "接口不存在"})
            if full_path:
                candidate = (dist / full_path).resolve()
                if candidate.is_file() and dist.resolve() in candidate.parents:
                    return FileResponse(candidate)
            return FileResponse(index_file, headers={"Cache-Control": "no-cache"})
    else:

        @app.get("/", include_in_schema=False)
        async def root_info() -> dict:
            return {
                "name": settings.app_name,
                "version": settings.app_version,
                "message": "前端尚未构建：请在 frontend 目录执行 npm install && npm run build 后重启服务",
                "docs": "/api/docs",
                "health": "/api/system/health",
            }

    return app


app = create_app()
