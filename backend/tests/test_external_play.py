"""外部播放器调用与签名媒体流鉴权测试。"""

from __future__ import annotations

import time
from types import SimpleNamespace
from urllib.parse import parse_qs, quote, urlparse

import httpx
import pytest
from fastapi import Response
from fastapi.testclient import TestClient

from app import container
from app.core.auth import (
    build_stream_token,
    make_stream_signature,
    stream_token_secret,
    verify_stream_token,
)
from app.main import app
from app.schemas.video import VideoDetail, VideoStream

PASSWORD = "ext-pass-2026"


def _fake_detail(video_id: str = "105001", with_streams: bool = True) -> VideoDetail:
    streams = []
    if with_streams:
        for q in ("1080p", "720p", "480p"):
            u = f"https://vdownload.hembed.com/{video_id}-{q}.mp4?secure=a"
            streams.append(VideoStream(quality=q, url=u, play_url=f"/api/media/stream?url={quote(u, safe='')}"))
    return VideoDetail(
        video_id=video_id,
        title="外部播放器测试片",
        default_quality="1080p",
        streams=streams,
    )


@pytest.fixture
def env(tmp_path, monkeypatch):
    s = container.settings
    monkeypatch.setattr(s, "data_dir", tmp_path / "data")
    monkeypatch.setattr(s, "download_dir", tmp_path / "downloads")
    monkeypatch.setattr(s, "env_file", tmp_path / ".env")
    monkeypatch.setattr(s, "frontend_dist", tmp_path / "no_dist")
    monkeypatch.setattr(s, "fetch_mode", "direct")
    monkeypatch.setattr(s, "access_password", PASSWORD)
    monkeypatch.setattr(s, "media_allowed_hosts", ["vdownload.hembed.com", "hembed.com", "hanime1.me"])
    container.video_service.clear_cache()

    state = {"detail": _fake_detail(), "ranges": [], "stream_urls": []}

    async def fake_get_detail(video_id: str):
        if state["detail"] is None or state["detail"].video_id != video_id:
            raise ValueError("not found")
        return state["detail"]

    async def fake_open_stream(url: str, range_header=None, method: str = "GET"):
        state["ranges"].append(range_header)
        state["stream_urls"].append(url)
        if method.upper() == "HEAD":
            return Response(content=b"", status_code=200, media_type="video/mp4")
        body = b"0123456789abcdef"
        return Response(content=body, status_code=206 if range_header else 200, media_type="video/mp4")

    monkeypatch.setattr(container.video_service, "get_detail", fake_get_detail)
    monkeypatch.setattr(container.media_service, "open_stream", fake_open_stream)

    with TestClient(app) as client:
        assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
        yield client, state, tmp_path

    container.video_service.clear_cache()


def _guest_client() -> TestClient:
    """不带任何 Cookie 的新客户端，模拟外部播放器进程。"""
    return TestClient(app, cookies=None)


# ------------------------------------------------------------------ 纯签名函数
def test_stream_token_pure_rules():
    secret = stream_token_secret(PASSWORD)
    now = 1_800_000_000
    exp, sig = build_stream_token(secret, "stream:https://a.example.com/v.mp4", 3600, now=now)

    assert exp == now + 3600
    assert verify_stream_token(secret, "stream:https://a.example.com/v.mp4", str(exp), sig, now=now + 10)
    # 过期
    assert not verify_stream_token(secret, "stream:https://a.example.com/v.mp4", str(exp), sig, now=exp + 1)
    # 篡改资源
    assert not verify_stream_token(secret, "stream:https://a.example.com/other.mp4", str(exp), sig, now=now)
    # 伪造签名 / 非法时间戳
    assert not verify_stream_token(secret, "stream:https://a.example.com/v.mp4", str(exp), "0" * 64, now=now)
    assert not verify_stream_token(secret, "stream:https://a.example.com/v.mp4", "abc", sig, now=now)
    assert not verify_stream_token(secret, "stream:https://a.example.com/v.mp4", None, sig, now=now)
    # 超出 24h 最大有效期的令牌直接拒绝（即使签名本身正确）
    far_exp = now + 25 * 3600
    far_sig = make_stream_signature(secret, "r", far_exp)
    assert not verify_stream_token(secret, "r", str(far_exp), far_sig, now=now)
    # 密码变更使旧签名失效
    assert not verify_stream_token(stream_token_secret("new-pass"), "stream:https://a.example.com/v.mp4", str(exp), sig, now=now)


# ------------------------------------------------------------------ 接口与鉴权
def test_external_play_requires_login(env):
    _, _, _ = env
    guest = _guest_client()
    assert guest.post("/api/media/external-play", json={"video_id": "105001"}).status_code == 401


def test_online_external_play_quality_and_signed_stream(env):
    client, state, _ = env
    # 默认清晰度 1080p
    out = client.post("/api/media/external-play", json={"video_id": "105001"}).json()
    assert out["source"] == "online" and out["quality"] == "1080p"
    assert out["auth_protected"] is True
    assert out["ttl_seconds"] == 21600
    assert abs(out["expires_at"] - (time.time() + 21600)) < 10
    parsed = urlparse(out["stream_path"])
    assert parsed.path == "/api/media/stream"
    qs = parse_qs(parsed.query)
    target_upstream = qs["url"][0]
    assert "105001-1080p.mp4" in target_upstream

    # 无 Cookie 的外部播放器可拉流，Range 与上游目标完整转发
    guest = _guest_client()
    resp = guest.get(out["stream_path"], headers={"Range": "bytes=0-7"})
    assert resp.status_code == 206
    assert state["stream_urls"][-1] == target_upstream
    assert state["ranges"][-1] == "bytes=0-7"

    # HEAD 探测（VLC / PotPlayer 常用）同样放行
    head = guest.head(out["stream_path"])
    assert head.status_code in (200, 206)

    # 指定 480p 清晰度
    out480 = client.post("/api/media/external-play", json={"video_id": "105001", "quality": "480p"}).json()
    assert out480["quality"] == "480p"
    assert "480p.mp4" in parse_qs(urlparse(out480["stream_path"]).query)["url"][0]

    # 请求不存在的清晰度时回退默认清晰度
    out_fallback = client.post(
        "/api/media/external-play", json={"video_id": "105001", "quality": "9999p"}
    ).json()
    assert out_fallback["quality"] == "1080p"

    # 自定义 TTL 边界校验
    assert client.post("/api/media/external-play", json={"video_id": "105001", "ttl_seconds": 10}).status_code == 422
    assert client.post("/api/media/external-play", json={"video_id": "105001", "ttl_seconds": 999999}).status_code == 422


def test_signature_cannot_be_reused_for_other_resources(env):
    client, _, _ = env
    out = client.post("/api/media/external-play", json={"video_id": "105001"}).json()
    parsed = urlparse(out["stream_path"])
    qs = parse_qs(parsed.query)
    exp, sig = qs["exp"][0], qs["sig"][0]

    guest = _guest_client()
    # 同一签名换另一个上游 URL（即使也在白名单内）→ 401
    other_url = "https://vdownload.hembed.com/999999-1080p.mp4?secure=a"
    bad = guest.get(f"/api/media/stream?url={quote(other_url, safe='')}&exp={exp}&sig={sig}")
    assert bad.status_code == 401
    # 不带参数 → 401
    assert guest.get(f"/api/media/stream?url={quote(qs['url'][0], safe='')}").status_code == 401
    # 过期参数（重签旧时间戳由客户端伪造）→ 401
    old_exp = int(time.time()) - 60
    assert guest.get(
        f"/api/media/stream?url={quote(qs['url'][0], safe='')}&exp={old_exp}&sig={make_stream_signature(stream_token_secret(PASSWORD), 'stream:' + qs['url'][0], old_exp)}"
    ).status_code == 401
    # 其它 API 带这两个参数也不会绕过登录
    assert guest.get(f"/api/videos/105001?exp={exp}&sig={sig}").status_code == 401
    # 过期后访问被拦截（篡改 exp 使其过期 → 签名不匹配；直接用过期签名 → 也不匹配）
    expired_exp = int(time.time()) - 10
    expired_sig = make_stream_signature(stream_token_secret(PASSWORD), "stream:" + qs["url"][0], expired_exp)
    assert guest.get(
        f"/api/media/stream?url={quote(qs['url'][0], safe='')}&exp={expired_exp}&sig={expired_sig}"
    ).status_code == 401


def test_external_play_input_and_upstream_errors(env, monkeypatch):
    client, state, _ = env
    assert client.post("/api/media/external-play", json={"video_id": "bad id!"}).status_code == 400

    # 不在白名单的流地址提前拒绝
    state["detail"] = VideoDetail(
        video_id="105001",
        title="t",
        default_quality="1080p",
        streams=[VideoStream(quality="1080p", url="https://evil.example.com/a.mp4", play_url="")],
    )
    assert client.post("/api/media/external-play", json={"video_id": "105001"}).status_code == 400

    # 无流 → 400
    state["detail"] = _fake_detail(with_streams=False)
    assert client.post("/api/media/external-play", json={"video_id": "105001"}).status_code == 400


def test_local_external_play_with_range_under_password(env, monkeypatch):
    client, _, tmp_path = env
    clip = tmp_path / "local-clip.mp4"
    clip.write_bytes(bytes(range(200)))

    record = SimpleNamespace(status="completed")
    monkeypatch.setattr(container.download_manager, "get", lambda vid: record if vid == "9001" else None)
    monkeypatch.setattr(
        container.download_manager, "file_path", lambda vid: clip if vid == "9001" else None
    )

    # 未完成下载不允许生成
    not_done = client.post("/api/media/external-play", json={"video_id": "9002", "source": "local"})
    assert not_done.status_code == 404

    out = client.post(
        "/api/media/external-play", json={"video_id": "9001", "source": "local"}
    ).json()
    assert out["quality"] == "本地文件"
    assert out["stream_path"].startswith("/api/downloads/file/9001?")

    # 外部播放器无 Cookie 访问本地文件并拖动进度（Range）
    guest = _guest_client()
    full = guest.get(out["stream_path"])
    assert full.status_code == 200 and len(full.content) == 200
    part = guest.get(out["stream_path"], headers={"Range": "bytes=10-19"})
    assert part.status_code == 206
    assert part.content == bytes(range(10, 20))
    assert part.headers.get("content-range", "").endswith("/200")

    # 把本地文件签名换到其它文件 ID 上无效
    assert guest.get(out["stream_path"].replace("/9001", "/9002")).status_code in (401, 404)


def test_password_change_invalidates_issued_links(env, monkeypatch):
    client, _, _ = env
    out = client.post("/api/media/external-play", json={"video_id": "105001"}).json()
    guest = _guest_client()
    assert guest.get(out["stream_path"]).status_code == 200
    # 修改密码后旧链接立即失效
    monkeypatch.setattr(container.settings, "access_password", "brand-new-password")
    assert guest.get(out["stream_path"]).status_code == 401


async def test_head_fallback_reports_whole_file_size(monkeypatch):
    async def reply(self, request, **kwargs):
        if request.method == "HEAD":
            return httpx.Response(405)
        assert request.headers["range"] == "bytes=0-0"
        return httpx.Response(206, headers={"content-range": "bytes 0-0/12345"}, content=b"x")

    monkeypatch.setattr(httpx.AsyncClient, "send", reply)
    response = await container.media_service.open_stream("https://vdownload.hembed.com/video", None, "HEAD")
    assert response.status_code == 200 and response.headers["content-length"] == "12345"
