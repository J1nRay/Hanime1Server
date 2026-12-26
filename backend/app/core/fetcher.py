"""上游抓取器：统一处理直连 / 代理 / CF Bypass 服务 / 浏览器指纹回退。

抓取模式（FETCH_MODE）：
- auto   ：配置了 CF_BYPASS_URL 时走 Bypass 服务，否则直连（默认）
- direct ：直连上游站点，可用 USE_PROXY + PROXY_URL 走代理；被 Cloudflare 拦截时尝试 curl_cffi 指纹伪装
- bypass ：经由外部 CF Bypass 服务（如 cloudflarebypassforscraping）转发请求
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from app.config import Settings
from app.core.errors import CloudflareChallengeError, UpstreamError

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

CHALLENGE_MARKERS = (
    "Just a moment...",
    "challenges.cloudflare.com",
    "cf-browser-verification",
    "cf_chl_opt",
    "_cf_chl_tk",
    "cf-challenge",
    "Enable JavaScript and cookies to continue",
    "Attention Required! | Cloudflare",
)


def looks_like_challenge(text: str | None) -> bool:
    """判断响应内容是否是 Cloudflare 验证/挑战页。"""
    if not text:
        return False
    head = text[:6000]
    return any(marker in head for marker in CHALLENGE_MARKERS)


def merge_params(url: str, params: Any) -> str:
    """把 dict 或 (k, v) 列表形式的查询参数合并进 URL（保留原有参数，不覆盖）。"""
    if not params:
        return url
    items = list(params.items()) if isinstance(params, dict) else list(params)
    items = [(k, v) for k, v in items if v is not None]
    if not items:
        return url
    parsed = urlparse(url)
    query = parse_qsl(parsed.query, keep_blank_values=True) + [(str(k), str(v)) for k, v in items]
    return urlunparse(parsed._replace(query=urlencode(query)))


class Fetcher:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._direct_client: httpx.AsyncClient | None = None
        self._bypass_client: httpx.AsyncClient | None = None
        self._keepalive_task: asyncio.Task | None = None
        self._client_lock = asyncio.Lock()

    # ------------------------------------------------------------------ 配置解析
    @property
    def metadata_proxy(self) -> str | None:
        s = self.settings
        if s.use_proxy and s.proxy_url:
            return s.proxy_url
        return None

    @property
    def fetch_mode(self) -> str:
        s = self.settings
        if s.fetch_mode == "bypass":
            return "bypass"
        if s.fetch_mode == "direct":
            return "direct"
        return "bypass" if s.cf_bypass_url else "direct"

    def describe(self) -> dict[str, Any]:
        return {
            "mode": self.fetch_mode,
            "cf_bypass_url": self.settings.cf_bypass_url or "",
            "proxy": self.metadata_proxy or "",
        }

    # ------------------------------------------------------------------ 客户端管理
    async def _direct(self) -> httpx.AsyncClient:
        async with self._client_lock:
            if self._direct_client is None or self._direct_client.is_closed:
                self._direct_client = httpx.AsyncClient(
                    timeout=httpx.Timeout(self.settings.request_timeout, connect=10.0),
                    proxy=self.metadata_proxy,
                    follow_redirects=True,
                    headers={
                        "User-Agent": USER_AGENT,
                        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
                        "Accept-Language": "zh-CN,zh;q=0.9,zh-TW;q=0.8,en;q=0.6",
                    },
                )
            return self._direct_client

    async def _bypass(self) -> httpx.AsyncClient:
        async with self._client_lock:
            if self._bypass_client is None or self._bypass_client.is_closed:
                # 请求发给 Bypass 服务本身，不走代理（上游代理通过 x-proxy 头传递）
                self._bypass_client = httpx.AsyncClient(
                    timeout=httpx.Timeout(max(60.0, self.settings.request_timeout), connect=10.0),
                    follow_redirects=True,
                    headers={"User-Agent": USER_AGENT},
                )
            return self._bypass_client

    async def reset_clients(self) -> None:
        async with self._client_lock:
            for attr in ("_direct_client", "_bypass_client"):
                client = getattr(self, attr)
                if client is not None and not client.is_closed:
                    try:
                        await client.aclose()
                    except Exception:  # pragma: no cover
                        pass
                setattr(self, attr, None)

    # ------------------------------------------------------------------ 对外接口
    async def get_text(self, url: str, params: Any = None) -> str:
        """获取页面/JSON 文本；失败抛出 UpstreamError。"""
        target = merge_params(url, params)
        if self.fetch_mode == "bypass":
            if not self.settings.cf_bypass_url:
                raise UpstreamError("当前为 Bypass 模式但尚未配置 CF Bypass 服务地址")
            return await self._fetch_via_bypass(target)
        return await self._fetch_direct(target)

    async def get_json(self, url: str, params: Any = None) -> Any:
        text = await self.get_text(url, params)
        try:
            return json.loads(text)
        except (ValueError, TypeError) as exc:
            raise UpstreamError("上游返回了无法解析的内容（非 JSON）") from exc

    async def get_bytes(
        self, url: str, *, referer: str | None = None, timeout: float = 20.0
    ) -> tuple[bytes, str]:
        """下载二进制内容（图片等）。返回 (内容, Content-Type)。"""
        client = await self._direct()
        headers = {"Referer": referer or (self.settings.base_url + "/")}
        try:
            resp = await client.get(url, headers=headers, timeout=timeout)
        except httpx.HTTPError as exc:
            raise UpstreamError(f"媒体资源下载失败: {exc}") from exc
        if resp.status_code >= 400:
            raise UpstreamError(f"媒体资源返回 HTTP {resp.status_code}")
        content_type = resp.headers.get("content-type", "application/octet-stream").split(";")[0].strip()
        return resp.content, content_type

    # ------------------------------------------------------------------ 直连实现
    async def _fetch_direct(self, url: str) -> str:
        last_error = ""
        for attempt in (1, 2):
            client = await self._direct()
            try:
                resp = await client.get(url)
            except httpx.TimeoutException:
                last_error = "请求超时"
                continue
            except httpx.HTTPError as exc:
                last_error = f"网络错误: {exc}"
                await self.reset_clients()
                continue

            text = resp.text
            if looks_like_challenge(text) or (resp.status_code in (403, 503) and "cloudflare" in text.lower()):
                logger.warning("直连上游被 Cloudflare 拦截，尝试浏览器指纹回退")
                fallback = await self._fetch_with_curl_cffi(url)
                if fallback is not None:
                    return fallback
                raise CloudflareChallengeError(
                    "上游站点被 Cloudflare 拦截。请配置代理或 CF Bypass 服务后重试（设置页 → 上游访问）。"
                )
            if resp.status_code >= 500:
                last_error = f"上游返回 HTTP {resp.status_code}"
                continue
            if resp.status_code >= 400:
                raise UpstreamError(f"上游返回 HTTP {resp.status_code}")
            return text
        raise UpstreamError(
            f"请求上游站点失败：{last_error or '未知错误'}。"
            "如果所在网络无法直接访问上游，可在设置页配置代理或 CF Bypass 服务后重试。"
        )

    async def _fetch_with_curl_cffi(self, url: str) -> str | None:
        """可选的 TLS 指纹伪装回退（需要安装 curl_cffi）。"""
        try:
            from curl_cffi.requests import AsyncSession  # type: ignore
        except Exception:
            return None
        proxies = None
        if self.metadata_proxy:
            proxies = {"http": self.metadata_proxy, "https": self.metadata_proxy}
        try:
            async with AsyncSession(
                impersonate="chrome", timeout=self.settings.request_timeout, proxies=proxies
            ) as session:
                resp = await session.get(url)
                if resp.status_code >= 400 or looks_like_challenge(resp.text):
                    return None
                logger.info("已通过 curl_cffi 浏览器指纹回退获取页面")
                return resp.text
        except Exception as exc:  # pragma: no cover - 依赖网络环境
            logger.debug("curl_cffi 回退失败: %s", exc)
            return None

    # ------------------------------------------------------------------ Bypass 服务实现
    async def _fetch_via_bypass(self, url: str) -> str:
        parsed = urlparse(url)
        base = self.settings.cf_bypass_url.rstrip("/")
        target = f"{base}{parsed.path or '/'}"
        if parsed.query:
            target = f"{target}?{parsed.query}"

        last_error = ""
        for attempt in (1, 2, 3):
            client = await self._bypass()
            headers: dict[str, str] = {"x-hostname": parsed.netloc}
            if self.metadata_proxy:
                headers["x-proxy"] = self.metadata_proxy
            if attempt > 1:
                headers["x-bypass-cache"] = "true"  # 强制 Bypass 服务刷新浏览器上下文

            try:
                resp = await client.get(target, headers=headers)
            except httpx.TimeoutException:
                last_error = "Bypass 服务请求超时"
                continue
            except httpx.HTTPError as exc:
                last_error = f"无法连接 Bypass 服务: {exc}"
                await self.reset_clients()
                continue

            if resp.status_code >= 500:
                last_error = f"Bypass 服务返回 HTTP {resp.status_code}"
                continue
            text = resp.text
            if looks_like_challenge(text):
                last_error = "Bypass 服务返回了 Cloudflare 验证页（过盾未完成）"
                logger.warning("%s，第 %d 次重试", last_error, attempt)
                continue
            return text

        raise UpstreamError(f"通过 CF Bypass 服务获取页面失败：{last_error or '未知错误'}")

    # ------------------------------------------------------------------ 保活与生命周期
    def start_keepalive(self) -> None:
        if self._keepalive_task and not self._keepalive_task.done():
            return
        if not (self.settings.cf_keepalive_enabled and self.fetch_mode == "bypass" and self.settings.cf_bypass_url):
            logger.info("CF Bypass 保活未启用（未配置 Bypass 服务、处于直连模式或保活已关闭）")
            return
        self._keepalive_task = asyncio.create_task(self._keepalive_loop(), name="cf-keepalive")
        logger.info("CF Bypass 保活任务已启动，周期 %d 秒", max(60, self.settings.cf_keepalive_interval))

    def stop_keepalive(self) -> None:
        task = self._keepalive_task
        self._keepalive_task = None
        if task and not task.done():
            task.cancel()

    async def _keepalive_loop(self) -> None:
        try:
            await asyncio.sleep(3)
            while True:
                try:
                    text = await self.get_text(self.settings.base_url)
                    if text and not looks_like_challenge(text):
                        logger.info("[keepalive] CF Bypass 凭证保活成功")
                    else:
                        logger.warning("[keepalive] 探活返回异常内容")
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("[keepalive] 探活失败: %s", exc)
                await asyncio.sleep(max(60, self.settings.cf_keepalive_interval))
        except asyncio.CancelledError:
            pass

    async def reload(self) -> None:
        """配置变更后热重载：重置连接池并重启保活任务。"""
        self.stop_keepalive()
        await self.reset_clients()
        self.start_keepalive()
        logger.info("抓取器已重载：%s", self.describe())

    async def close(self) -> None:
        self.stop_keepalive()
        await self.reset_clients()
