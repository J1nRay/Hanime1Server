"""媒体代理接口：图片缓存代理、视频流转发、外部播放器签名播放地址。"""

from __future__ import annotations

import re
from urllib.parse import quote

from fastapi import APIRouter, Query, Request, Response

from app.container import media_service, settings, video_service
from app.core.auth import build_stream_token, stream_token_secret
from app.core.errors import BadRequestError, NotFoundError
from app.schemas.media import ExternalPlayOut, ExternalPlayRequest

router = APIRouter()
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


@router.get("/image", summary="图片代理（带本地缓存）")
async def proxy_image(url: str = Query(..., max_length=2048)) -> Response:
    data, content_type = await media_service.fetch_image(url)
    return Response(
        content=data,
        media_type=content_type,
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.api_route("/stream", methods=["GET", "HEAD"], summary="视频流转发（支持 Range / HEAD）")
async def proxy_stream(request: Request, url: str = Query(..., max_length=2048)) -> Response:
    return await media_service.open_stream(url, request.headers.get("range"), request.method)


@router.post("/external-play", response_model=ExternalPlayOut, summary="生成外部播放器签名播放地址")
async def create_external_play(payload: ExternalPlayRequest) -> ExternalPlayOut:
    """生成绑定单一资源的短时签名地址，供 PotPlayer / VLC / MPV 等外部播放器直接拉流。

    外部播放器不会携带浏览器的会话 Cookie；启用 ACCESS_PASSWORD 时，
    签名地址可在有效期内免登录访问对应的单个流或单个已下载文件。
    """
    video_id = payload.video_id.strip()
    if not _VIDEO_ID_RE.match(video_id):
        raise BadRequestError("无效的视频 ID")

    secret = stream_token_secret(settings.access_password)

    if payload.source == "local":
        from app.container import download_manager

        record = download_manager.get(video_id)
        if record is None or record.status != "completed":
            raise NotFoundError("本地视频尚未下载完成，请先在下载管理中完成下载")
        path = download_manager.file_path(video_id)
        if path is None or not path.exists():
            raise NotFoundError("本地视频文件不存在，可能已被移动或删除")

        exp, sig = build_stream_token(secret, f"file:{video_id}", payload.ttl_seconds)
        return ExternalPlayOut(
            video_id=video_id,
            source="local",
            quality="本地文件",
            stream_path=f"/api/downloads/file/{quote(video_id, safe='')}?exp={exp}&sig={sig}",
            expires_at=exp,
            ttl_seconds=payload.ttl_seconds,
            auth_protected=bool(settings.access_password),
        )

    detail = await video_service.get_detail(video_id)
    streams = list(detail.streams or [])
    if not streams:
        raise BadRequestError("该作品暂时没有可用的播放源")

    chosen = None
    wanted = (payload.quality or "").strip().lower()
    if wanted:
        chosen = next((s for s in streams if s.quality.lower() == wanted), None)
    if chosen is None:
        preferred = (detail.default_quality or "").strip().lower()
        chosen = next((s for s in streams if s.quality.lower() == preferred), streams[0])

    if not media_service.is_allowed(chosen.url):
        raise BadRequestError("该视频源域名不在允许代理的域名列表内")

    exp, sig = build_stream_token(secret, f"stream:{chosen.url}", payload.ttl_seconds)
    stream_path = f"/api/media/stream?url={quote(chosen.url, safe='')}&exp={exp}&sig={sig}"
    return ExternalPlayOut(
        video_id=video_id,
        source="online",
        quality=chosen.quality,
        stream_path=stream_path,
        expires_at=exp,
        ttl_seconds=payload.ttl_seconds,
        auth_protected=bool(settings.access_password),
    )
