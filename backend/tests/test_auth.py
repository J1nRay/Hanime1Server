"""访问保护（ACCESS_PASSWORD）测试：接口拦截、登录登出、伪造 Cookie、WebSocket 鉴权。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import container
from app.main import app

PASSWORD = "s3cret-pass"


def _isolate(tmp_path, monkeypatch):
    s = container.settings
    monkeypatch.setattr(s, "data_dir", tmp_path / "data")
    monkeypatch.setattr(s, "download_dir", tmp_path / "downloads")
    monkeypatch.setattr(s, "env_file", tmp_path / ".env")
    monkeypatch.setattr(s, "frontend_dist", tmp_path / "no_dist")
    monkeypatch.setattr(s, "fetch_mode", "direct")
    monkeypatch.setattr(s, "cf_bypass_url", "")
    container.video_service.clear_cache()


@pytest.fixture
def auth_client(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    monkeypatch.setattr(container.settings, "access_password", PASSWORD)
    with TestClient(app) as client:
        yield client
    container.video_service.clear_cache()


@pytest.fixture
def open_client(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    monkeypatch.setattr(container.settings, "access_password", "")
    with TestClient(app) as client:
        yield client
    container.video_service.clear_cache()


def test_auth_blocks_api_until_login(auth_client):
    c = auth_client
    assert c.get("/api/system/health").status_code == 200
    assert c.get("/api/auth/status").json() == {"enabled": True, "authenticated": False}

    for path in (
        "/api/videos/home",
        "/api/downloads",
        "/api/library/favorites",
        "/api/settings",
        "/api/backup/info",
        "/api/backup/export",
        "/api/backup/database",
        "/api/maintenance/report",
        "/api/schedules",
        "/api/schedules/runs",
        "/api/schedules/backups",
        "/api/system/stats",
    ):
        resp = c.get(path)
        assert resp.status_code == 401, path
        assert resp.json()["detail"] == "需要登录后访问"

    assert c.post("/api/settings/pick-directory").status_code == 401

    # 静态入口不拦截，由前端展示登录页
    assert c.get("/").status_code == 200


def test_login_logout_cycle(auth_client):
    c = auth_client

    bad = c.post("/api/auth/login", json={"password": "wrong"})
    assert bad.status_code == 401
    assert "密码" in bad.json()["detail"]
    assert c.get("/api/downloads").status_code == 401

    ok = c.post("/api/auth/login", json={"password": PASSWORD})
    assert ok.status_code == 200
    assert ok.json() == {"enabled": True, "authenticated": True}
    set_cookie = ok.headers.get("set-cookie", "")
    assert "h1_session=" in set_cookie
    assert "HttpOnly" in set_cookie

    assert c.get("/api/auth/status").json()["authenticated"] is True
    assert c.get("/api/downloads").json() == []
    assert c.get("/api/settings").json()["auth_enabled"] is True

    out = c.post("/api/auth/logout")
    assert out.status_code == 200
    assert out.json()["authenticated"] is False
    assert c.get("/api/downloads").status_code == 401


def test_forged_cookie_rejected(auth_client):
    auth_client.cookies.set("h1_session", "forged-token")
    assert auth_client.get("/api/downloads").status_code == 401


def test_websocket_requires_login(auth_client):
    c = auth_client
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/api/downloads/ws"):
            pass

    assert c.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    with c.websocket_connect("/api/downloads/ws") as ws:
        message = ws.receive_json()
        assert message["type"] == "snapshot"
        assert message["data"] == []


def test_auth_disabled_allows_everything(open_client):
    c = open_client
    assert c.get("/api/auth/status").json() == {"enabled": False, "authenticated": True}
    assert c.get("/api/downloads").status_code == 200
    assert c.get("/api/settings").json()["auth_enabled"] is False

    resp = c.post("/api/auth/login", json={"password": "anything"})
    assert resp.status_code == 200
    assert resp.json() == {"enabled": False, "authenticated": True}


def test_browser_origins(open_client, monkeypatch):
    monkeypatch.setattr(container.settings, "cors_origins", [])
    other = {"origin": "https://other.test"}
    assert open_client.post("/api/auth/logout", headers=other).status_code == 403
    assert open_client.post("/api/auth/logout", headers={"origin": "http://testserver"}).status_code == 200
    with pytest.raises(WebSocketDisconnect):
        with open_client.websocket_connect("/api/downloads/ws", headers=other):
            pytest.fail("unexpected cross-origin connection")
    monkeypatch.setattr(container.settings, "cors_origins", [other["origin"]])
    assert open_client.post("/api/auth/logout", headers=other).status_code == 200
