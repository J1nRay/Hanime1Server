"""遥控协议的权限、生命周期和消息边界。"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.endpoints import remote
from app.core.auth import COOKIE_NAME, session_token

ORIGIN = {"origin": "http://testserver"}
STATE = dict(type="state", video="a", title="测试", position=3, duration=30, volume=1,
             muted=False, rate=1, paused=True, prev=False, next=True, blocked=False)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(remote.settings, "access_password", "")
    app = FastAPI()
    app.include_router(remote.router)
    with TestClient(app) as client:
        yield client
    assert not remote._pairs


def test_permissions(client, monkeypatch):
    for path in ("/host", "/control"):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(path, headers={"origin": "http://other"}):
                pytest.fail("cross origin")
    monkeypatch.setattr(remote.settings, "access_password", "private")
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/host", headers=ORIGIN):
            pytest.fail("anonymous host")


def test_pair_and_reconnect(client):
    with client.websocket_connect("/host", headers=ORIGIN) as desktop:
        code = desktop.receive_json()
        assert code["ips"] == []
        with client.websocket_connect("/control", headers=ORIGIN) as phone:
            phone.send_text(code["token"])
            resume = phone.receive_json()["token"]
            assert desktop.receive_json()["type"] == "connected"
            desktop.send_json(STATE)
            assert phone.receive_json() == STATE
            for action in ("prev", "next", "play", "pause", "mute"):
                cmd = {"video": "a", "type": action}
                phone.send_json(cmd)
                assert desktop.receive_json() == cmd
            for action, value in (("rate", 1.5), ("volume", 0.6), ("seek", 14)):
                cmd = {"video": "a", "type": action, "value": value}
                phone.send_json(cmd)
                assert desktop.receive_json() == cmd
        assert desktop.receive_json()["type"] == "disconnected"
        with client.websocket_connect("/control", headers=ORIGIN) as replay:
            replay.send_text(code["token"])
            assert replay.receive()["code"] == 1008
        with client.websocket_connect("/control", headers=ORIGIN) as phone:
            phone.send_text(resume)
            assert phone.receive_json()["token"] != resume
            assert desktop.receive_json()["type"] == "connected"
            desktop.close()
            assert phone.receive()["code"] == 4001


@pytest.mark.parametrize("cmd", [
    {"type": "volume", "value": 2}, {"type": "rate", "value": 9}, {"type": "seek", "value": -2},
    {"type": "next", "url": "extra"}, {"type": "seek"}, {"type": "unlisted"},
])
def test_invalid_command(client, cmd):
    with client.websocket_connect("/host", headers=ORIGIN) as desktop:
        with client.websocket_connect("/control", headers=ORIGIN) as phone:
            phone.send_text(desktop.receive_json()["token"])
            assert phone.receive_json()["type"] == "paired"
            assert desktop.receive_json()["type"] == "connected"
            phone.send_json({**cmd, "video": "v"})
            assert phone.receive()["code"] == 1008
            assert desktop.receive_json()["type"] == "disconnected"


def test_expired(client, monkeypatch):
    monkeypatch.setattr(remote, "PAIR_TTL", 0)
    with client.websocket_connect("/host", headers=ORIGIN) as desktop:
        with client.websocket_connect("/control", headers=ORIGIN) as phone:
            phone.send_text(desktop.receive_json()["token"])
            assert phone.receive()["code"] == 1008


def test_protected_host_and_explicit_disconnect(client, monkeypatch):
    monkeypatch.setattr(remote.settings, "access_password", "private")
    monkeypatch.setattr(remote, "_local_addresses", lambda: ["192.168.1.2"])
    headers = {"origin": "http://localhost", "host": "localhost",
               "cookie": f"{COOKIE_NAME}={session_token('private')}"}
    with client.websocket_connect("/host", headers=headers) as desktop:
        code = desktop.receive_json()
        assert code["ips"] == ["192.168.1.2"]
        with client.websocket_connect("/control", headers=ORIGIN) as phone:
            phone.send_text(code["token"])
            resume = phone.receive_json()["token"]
            assert desktop.receive_json()["type"] == "connected"
            phone.close(code=4000)
            assert desktop.receive_json()["type"] == "ended"
        with client.websocket_connect("/control", headers=ORIGIN) as replay:
            replay.send_text(resume)
            assert replay.receive()["code"] == 1008
