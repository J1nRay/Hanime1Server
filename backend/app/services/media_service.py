"""媒体服务：图片代理缓存、视频流转发、本地文件 Range 响应。"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Iterator
from urllib.parse import quote, urlparse

import httpx
from fastapi import Request
from fastapi.responses import Response, StreamingResponse

from app.config import Settings
from app.core.errors import BadRequestError, UpstreamError
from app.core.fetcher import USER_AGENT, Fetcher

logger = logging.getLogger(__name__)

_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
    "image/svg+xml": ".svg",
}
_SUFFIX_TYPES = {v: k for k, v in _IMAGE_TYPES.items()}


class MediaService:
    def __init__(self, settings: Settings, fetcher: Fetcher) -> None:
        self.settings = settings
        self.fetcher = fetcher

    # ------------------------------------------------------------------ 白名单
    def is_allowed(self, url: str) -> bool:
        """只允许代理白名单内的域名，防止被当作任意 SSRF 跳板。"""
        try:
            parsed = urlparse(url)
        except ValueError:
            return False
        if parsed.scheme not in ("http", "https"):
            return False
        host = (parsed.hostname or "").lower()
        if not host:
            return False
        for allowed in self.settings.media_allowed_hosts:
            allowed = allowed.lower().lstrip(".")
            if host == allowed or host.endswith("." + allowed):
                return True
        return False

    # ------------------------------------------------------------------ 图片代理 + 磁盘缓存
    async def fetch_image(self, url: str) -> tuple[bytes, str]:
        if not self.is_allowed(url):
            raise BadRequestError("该图片地址不在允许代理的域名列表内")
        cache_dir = self.settings.image_cache_dir
        cache_dir.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha1(url.encode("utf-8")).hexdigest()

        for cached in cache_dir.glob(f"{key}.*"):
            try:
                return cached.read_bytes(), _SUFFIX_TYPES.get(cached.suffix, "image/jpeg")
            except OSError:
                continue

        data, content_type = await self.fetcher.get_bytes(url)
        if content_type not in _IMAGE_TYPES:
            # 有些 CDN 返回 octet-stream，按内容嗅探常见图片格式
            if data[:3] == b"\xff\xd8\xff":
                content_type = "image/jpeg"
            elif data[:8] == b"\x89PNG\r\n\x1a\n":
                content_type = "image/png"
            elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                content_type = "image/webp"
            elif data[:6] in (b"GIF87a", b"GIF89a"):
                content_type = "image/gif"
            else:
                content_type = "image/jpeg"
        suffix = _IMAGE_TYPES.get(content_type, ".jpg")
        try:
            (cache_dir / f"{key}{suffix}").write_bytes(data)
        except OSError as exc:  # pragma: no cover
            logger.warning("写入图片缓存失败: %s", exc)
        return data, content_type

    def clear_image_cache(self) -> int:
        cache_dir = self.settings.image_cache_dir
        if not cache_dir.exists():
            return 0
        removed = 0
        for item in cache_dir.iterdir():
            if item.is_file():
                try:
                    item.unlink()
                    removed += 1
                except OSError:
                    continue
        return removed

    def image_cache_info(self) -> dict[str, int]:
        cache_dir = self.settings.image_cache_dir
        if not cache_dir.exists():
            return {"count": 0, "size_bytes": 0}
        files = [item for item in cache_dir.iterdir() if item.is_file()]
        return {"count": len(files), "size_bytes": sum(item.stat().st_size for item in files)}

    # ------------------------------------------------------------------ 视频流转发
    async def open_stream(
        self, url: str, range_header: str | None, method: str = "GET"
    ) -> Response | StreamingResponse:
        if not self.is_allowed(url):
            raise BadRequestError("该视频地址不在允许代理的域名列表内")

        headers = {
            "User-Agent": USER_AGENT,
            "Referer": self.settings.base_url + "/",
            "Accept": "*/*",
            "Accept-Encoding": "identity",
        }
        if range_header:
            headers["Range"] = range_header

        client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=15.0, read=120.0, write=30.0),
            proxy=self.fetcher.metadata_proxy,
            follow_redirects=True,
            limits=httpx.Limits(max_connections=16, max_keepalive_connections=4),
        )

        # HEAD 探测只取响应头并立即关闭连接，避免外部播放器探测时拉取整段视频流
        if method.upper() == "HEAD":
            try:
                async with client:
                    upstream = await client.send(client.build_request("HEAD", url, headers=headers), stream=True)
                    try:
                        status_code = upstream.status_code
                        head_headers: dict[str, str] = {"Accept-Ranges": "bytes", "Cache-Control": "no-store"}
                        if status_code in (405, 501):
                            # 少数 CDN 不支持 HEAD：回退 1 字节 Range GET 只读响应头并立即关闭
                            fallback_headers = {**headers, "Range": "bytes=0-0"}
                            fb = await client.send(
                                client.build_request("GET", url, headers=fallback_headers), stream=True
                            )
                            try:
                                if fb.status_code >= 400:
                                    raise UpstreamError(f"视频源返回 HTTP {fb.status_code}")
                                status_code = 200
                                for name in ("content-length", "content-type", "last-modified", "etag"):
                                    value = fb.headers.get(name)
                                    if value:
                                        head_headers[name] = value
                                if fb.status_code == 206:
                                    size = fb.headers.get("content-range", "").rpartition("/")[2]
                                    if not size.isdigit():
                                        raise UpstreamError("视频源未返回完整文件大小")
                                    head_headers["content-length"] = size
                            finally:
                                await fb.aclose()
                        else:
                            if status_code >= 400:
                                raise UpstreamError(f"视频源返回 HTTP {status_code}")
                            for name in ("content-length", "content-range", "content-type", "last-modified", "etag"):
                                value = upstream.headers.get(name)
                                if value:
                                    head_headers[name] = value
                    finally:
                        await upstream.aclose()
            except httpx.HTTPError as exc:
                raise UpstreamError(f"视频源请求失败: {exc}") from exc
            head_headers.setdefault("content-type", "video/mp4")
            return Response(content=b"", status_code=status_code, headers=head_headers)

        try:
            request = client.build_request("GET", url, headers=headers)
            upstream = await client.send(request, stream=True)
        except httpx.HTTPError as exc:
            await client.aclose()
            raise UpstreamError(f"视频源请求失败: {exc}") from exc

        if upstream.status_code >= 400:
            status_code = upstream.status_code
            await upstream.aclose()
            await client.aclose()
            raise UpstreamError(f"视频源返回 HTTP {status_code}")

        response_headers: dict[str, str] = {"Accept-Ranges": "bytes", "Cache-Control": "no-store"}
        for name in ("content-length", "content-range", "content-type", "last-modified", "etag"):
            value = upstream.headers.get(name)
            if value:
                response_headers[name] = value
        response_headers.setdefault("content-type", "video/mp4")

        async def body():
            try:
                async for chunk in upstream.aiter_bytes(64 * 1024):
                    yield chunk
            finally:
                await upstream.aclose()
                await client.aclose()

        return StreamingResponse(
            body(), status_code=upstream.status_code, headers=response_headers
        )


def range_file_response(path: Path, request: Request, media_type: str = "video/mp4") -> Response:
    """为本地文件提供带 Range 支持的响应，供浏览器播放/拖动进度。"""
    file_size = path.stat().st_size
    range_header = (request.headers.get("range") or "").strip()
    start, end = 0, file_size - 1
    status_code = 200
    headers: dict[str, str] = {
        "Accept-Ranges": "bytes",
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(path.name)}",
    }

    if range_header and file_size > 0:
        import re

        match = re.match(r"bytes=(\d*)-(\d*)$", range_header)
        if match and (match.group(1) or match.group(2)):
            if match.group(1):
                start = int(match.group(1))
                end = int(match.group(2)) if match.group(2) else file_size - 1
            else:
                length = int(match.group(2))
                start = max(file_size - length, 0)
                end = file_size - 1
            if start >= file_size or start > end:
                return Response(
                    status_code=416, headers={"Content-Range": f"bytes */{file_size}"}
                )
            end = min(end, file_size - 1)
            status_code = 206
            headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"

    headers["Content-Length"] = str(max(end - start + 1, 0))

    def iterator() -> Iterator[bytes]:
        with open(path, "rb") as file:
            file.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = file.read(min(64 * 1024, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    return StreamingResponse(
        iterator(), status_code=status_code, headers=headers, media_type=media_type
    )
