"""系统设置接口：读取、修改（持久化到 .env 并热生效）、连通性测试、缓存清理。"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
import time

import httpx
from fastapi import APIRouter, Body, Request

from app.config import default_download_dir, persist_settings
from app.core.download_paths import folder_picker_available, pick_directory, prepare_directory, require_local
from app.container import db, download_manager, fetcher, media_service, notifier, settings, video_service
from app.core.errors import AppError, BadRequestError
from app.core.fetcher import USER_AGENT
from app.core.schedule import MAX_WINDOWS, windows_overlap
from app.logging_config import setup_logging
from app.schemas.settings import (
    LocalSettingsUpdate,
    SettingsOut,
    SettingsUpdate,
    SettingsUpdateResponse,
    SpeedScheduleWindow,
    TestProxyRequest,
    TestResult,
    TestWebhookRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter()


def _to_out() -> SettingsOut:
    return SettingsOut(
        app_name=settings.app_name,
        app_version=settings.app_version,
        base_url=settings.base_url,
        fetch_mode=settings.fetch_mode,
        effective_mode=fetcher.fetch_mode,
        use_proxy=settings.use_proxy,
        proxy_url=settings.proxy_url,
        use_download_proxy=settings.use_download_proxy,
        download_proxy_url=settings.download_proxy_url,
        cf_bypass_url=settings.cf_bypass_url,
        cf_keepalive_enabled=settings.cf_keepalive_enabled,
        cf_keepalive_interval=settings.cf_keepalive_interval,
        max_concurrent_downloads=settings.max_concurrent_downloads,
        download_speed_limit_kb=settings.download_speed_limit_kb,
        speed_schedule_enabled=settings.speed_schedule_enabled,
        speed_schedule=[SpeedScheduleWindow(**item) for item in (settings.speed_schedule or [])],
        effective_speed_limit_kb=download_manager.effective_speed_limit_kb(),
        download_segments=settings.download_segments,
        auto_group_by_series=settings.auto_group_by_series,
        default_quality=settings.default_quality,
        post_download_action=settings.post_download_action,
        post_download_delay_seconds=settings.post_download_delay_seconds,
        webhook_enabled=settings.webhook_enabled,
        webhook_url=settings.webhook_url,
        webhook_format=settings.webhook_format,
        webhook_events=list(settings.webhook_events or []),
        data_dir=str(settings.data_dir),
        download_dir=str(settings.download_dir),
        default_download_dir=str(default_download_dir()),
        folder_picker_available=folder_picker_available(),
        db_path=str(settings.db_path),
        cache_dir=str(settings.cache_dir),
        media_allowed_hosts=list(settings.media_allowed_hosts),
        log_level=settings.log_level,
        auth_enabled=bool(settings.access_password),
    )


@router.get("", response_model=SettingsOut, summary="获取当前配置")
async def get_settings() -> SettingsOut:
    return _to_out()


def normalize_settings_update(payload: SettingsUpdate) -> dict:
    """校验并归一化设置补丁（不落盘、不应用），供设置接口与备份导入复用。"""
    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    normalized: dict = {}
    for key, value in updates.items():
        if isinstance(value, str):
            if len(value.splitlines()) > 1 or "\x00" in value:
                raise BadRequestError("设置项不能包含换行符或空字符")
            value = value.strip()
        if key in ("base_url", "cf_bypass_url", "proxy_url", "download_proxy_url"):
            value = str(value).rstrip("/")
        normalized[key] = value

    if "base_url" in normalized and not str(normalized["base_url"]).startswith(("http://", "https://")):
        raise BadRequestError("站点地址必须以 http:// 或 https:// 开头")
    for key in ("proxy_url", "download_proxy_url"):
        if normalized.get(key) and not str(normalized[key]).startswith(("http://", "https://", "socks5://", "socks5h://")):
            raise BadRequestError("代理地址必须以 http://、https:// 或 socks5:// 开头")

    if "speed_schedule" in normalized:
        windows = [
            {
                "start": str(item["start"]),
                "end": str(item["end"]),
                "limit_kb": int(item["limit_kb"]),
            }
            for item in (normalized["speed_schedule"] or [])
        ]
        if len(windows) > MAX_WINDOWS:
            raise BadRequestError(f"限速时段最多 {MAX_WINDOWS} 条")
        for index, window in enumerate(windows):
            if window["start"] == window["end"]:
                raise BadRequestError(f"第 {index + 1} 条限速时段的开始与结束时间不能相同")
            for other in windows[index + 1 :]:
                if windows_overlap(window, other):
                    raise BadRequestError(
                        f"限速时段「{window['start']}–{window['end']}」与「{other['start']}–{other['end']}」时间重叠"
                    )
        normalized["speed_schedule"] = windows

    if "webhook_url" in normalized and normalized["webhook_url"]:
        if not str(normalized["webhook_url"]).startswith(("http://", "https://")):
            raise BadRequestError("Webhook 地址必须以 http:// 或 https:// 开头")
    if "webhook_events" in normalized:
        normalized["webhook_events"] = list(dict.fromkeys(normalized["webhook_events"] or []))
    if "webhook_enabled" in normalized and normalized["webhook_enabled"]:
        effective_url = normalized.get("webhook_url", settings.webhook_url)
        if not str(effective_url or "").strip():
            raise BadRequestError("启用 Webhook 前请先填写 Webhook 地址")
    return normalized


async def apply_settings_updates(normalized: dict) -> SettingsOut:
    """应用已校验的设置补丁：写回 .env、更新内存 并热重载依赖组件。"""
    if not normalized:
        return _to_out()
    try:
        persist_settings(settings, normalized)
    except OSError as exc:
        raise AppError("无法保存配置，请检查配置目录和文件权限") from exc
    if normalized.get("base_url", settings.base_url) != settings.base_url:
        video_service.clear_cache()
    elif normalized.get("default_quality", settings.default_quality) != settings.default_quality:
        video_service.detail_cache.invalidate()
    for key, value in normalized.items():
        setattr(settings, key, value)
    setup_logging(settings.log_level)

    # 热重载抓取器（代理 / 模式 / Bypass 地址可能发生变化）与下载队列并发数
    await fetcher.reload()
    download_manager.on_settings_changed()
    logger.info("配置已更新: %s", ", ".join(sorted(normalized.keys())))
    return _to_out()


@router.put("", response_model=SettingsUpdateResponse, summary="更新配置（热生效）")
async def update_settings(payload: LocalSettingsUpdate, request: Request) -> SettingsUpdateResponse:
    normalized = normalize_settings_update(payload)
    if "download_dir" in normalized:
        require_local(request)
        rows = await db.fetchall("SELECT DISTINCT download_root FROM downloads WHERE download_root != ''")
        roots = {Path(row["download_root"]) for row in rows} | {settings.download_dir.resolve()}
        normalized["download_dir"] = await asyncio.to_thread(prepare_directory, normalized["download_dir"], roots)
    if not normalized:
        return SettingsUpdateResponse(success=True, message="没有需要修改的配置", settings=_to_out())
    out = await apply_settings_updates(normalized)
    return SettingsUpdateResponse(success=True, message="配置已保存并生效", settings=out)


@router.post("/pick-directory", summary="选择本机下载目录（不保存）")
def pick_download_directory(request: Request) -> dict[str, str | None]:
    require_local(request)
    return {"path": pick_directory(settings.download_dir)}


@router.post("/test-upstream", response_model=TestResult, summary="测试上游站点连通性")
async def test_upstream() -> TestResult:
    started = time.perf_counter()
    try:
        text = await fetcher.get_text(settings.base_url + "/")
        latency = int((time.perf_counter() - started) * 1000)
        if not text.strip():
            return TestResult(success=False, latency_ms=latency, message="上游返回了空内容")
        return TestResult(
            success=True,
            latency_ms=latency,
            message=f"连接成功（{fetcher.fetch_mode} 模式 · {latency} ms · 页面 {len(text)} 字符）",
        )
    except Exception as exc:
        latency = int((time.perf_counter() - started) * 1000)
        return TestResult(success=False, latency_ms=latency, message=str(exc))


@router.post("/test-proxy", response_model=TestResult, summary="测试代理连通性")
async def test_proxy(payload: TestProxyRequest) -> TestResult:
    proxy = (payload.proxy_url or settings.proxy_url or "").strip()
    if not proxy:
        raise BadRequestError("请先填写代理地址")
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(
            proxy=proxy,
            timeout=12.0,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        ) as client:
            resp = await client.get(settings.base_url + "/")
        latency = int((time.perf_counter() - started) * 1000)
        if resp.status_code < 500:
            return TestResult(
                success=True,
                latency_ms=latency,
                message=f"代理可用，已连通上游（HTTP {resp.status_code} · {latency} ms）",
            )
        return TestResult(
            success=False,
            latency_ms=latency,
            message=f"代理已连通，但上游返回 HTTP {resp.status_code}",
        )
    except Exception as exc:
        latency = int((time.perf_counter() - started) * 1000)
        return TestResult(success=False, latency_ms=latency, message=f"代理连接失败：{exc}")


@router.post("/test-webhook", response_model=TestResult, summary="发送测试 Webhook 通知")
async def test_webhook(payload: TestWebhookRequest = Body(default=TestWebhookRequest())) -> TestResult:
    target = (payload.url or settings.webhook_url or "").strip()
    if not target:
        raise BadRequestError("请先填写 Webhook 地址")
    if not target.startswith(("http://", "https://")):
        raise BadRequestError("Webhook 地址必须以 http:// 或 https:// 开头")
    ok, latency, message = await notifier.test(url=target)
    return TestResult(success=ok, latency_ms=latency, message=message)


@router.post("/clear-cache", summary="清理内存缓存与图片缓存")
async def clear_cache() -> dict:
    removed = video_service.clear_cache()
    images = media_service.clear_image_cache()
    total = sum(removed.values()) + images
    return {
        "success": True,
        "message": f"已清理 {total} 项缓存",
        "removed": {**removed, "images": images},
    }
