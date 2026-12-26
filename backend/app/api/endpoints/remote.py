"""单进程播放器遥控。配对凭据仅通过 WebSocket 帧交换。"""

from __future__ import annotations

import asyncio
import secrets
import socket
import time
from contextlib import suppress
from dataclasses import dataclass
from ipaddress import IPv4Address
from typing import Literal

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field

from app.container import settings
from app.core.auth import COOKIE_NAME, is_valid_session

router = APIRouter()
PAIR_TTL = 120


class Frame(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    video: str = Field(max_length=64)


class Playback(Frame):
    type: Literal["state"]
    title: str = Field(max_length=256)
    position: float = Field(ge=0)
    duration: float = Field(ge=0)
    volume: float = Field(ge=0, le=1)
    muted: bool
    rate: float = Field(gt=0, le=16)
    paused: bool
    prev: bool
    next: bool
    blocked: bool


class Command(Frame):
    type: Literal["play", "pause", "prev", "next", "seek", "volume", "rate", "mute"]
    value: float | None = None

    def valid(self) -> bool:
        if not self.video:
            return False
        if self.type == "rate":
            return self.value in (0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 3)
        if self.type in ("seek", "volume"):
            return self.value is not None and 0 <= self.value <= (1 if self.type == "volume" else 1e8)
        return self.value is None


@dataclass
class Pair:
    host: WebSocket
    token: str
    expires: float
    phone: WebSocket | None = None


_pairs: dict[str, Pair] = {}


def _local_addresses() -> list[str]:
    try:
        addresses = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return []
    ips = {IPv4Address(row[4][0]) for row in addresses}
    return sorted(str(ip) for ip in ips if ip.is_private and not ip.is_loopback and not ip.is_link_local)


def _same_origin(ws: WebSocket) -> bool:
    scheme = "https" if ws.url.scheme == "wss" else "http"
    return ws.headers.get("origin") == f"{scheme}://{ws.headers.get('host')}"


async def _read(ws: WebSocket) -> str:
    message = await ws.receive()
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(code=message["code"])
    text = message.get("text")
    if not text or len(text) > 2048:
        raise ValueError()
    return text


async def _close(ws: WebSocket, code: int = 1008) -> None:
    with suppress(RuntimeError, OSError, WebSocketDisconnect):
        await ws.close(code=code)


@router.websocket("/host")
async def host(ws: WebSocket) -> None:
    password = settings.access_password
    if not _same_origin(ws) or (password and not is_valid_session(ws.cookies.get(COOKIE_NAME), password)):
        await ws.close(code=1008)
        return
    await ws.accept()
    if len(_pairs) >= 64:
        await _close(ws, 1013)
        return
    pair = Pair(ws, secrets.token_urlsafe(24), time.monotonic() + PAIR_TTL)
    _pairs[pair.token] = pair
    try:
        loopback = ws.url.hostname in {"localhost", "127.0.0.1", "0.0.0.0", "::1"}
        ips = await asyncio.to_thread(_local_addresses) if loopback else []
        await ws.send_json({"type": "pair", "token": pair.token, "ips": ips, "ttl": PAIR_TTL})
        while True:
            frame = Playback.model_validate_json(await asyncio.wait_for(_read(ws), timeout=90))
            if settings.access_password != password:
                break
            if pair.phone:
                with suppress(WebSocketDisconnect, OSError, RuntimeError):
                    await pair.phone.send_json(frame.model_dump())
            elif time.monotonic() >= pair.expires:
                break
    except (WebSocketDisconnect, OSError, RuntimeError, asyncio.TimeoutError, ValueError):
        pass
    finally:
        _pairs.pop(pair.token, None)
        if pair.phone:
            await _close(pair.phone, 4001)
        await _close(ws)


@router.websocket("/control")
async def control(ws: WebSocket) -> None:
    if not _same_origin(ws):
        await ws.close(code=1008)
        return
    await ws.accept()
    pair = None
    ended = False
    try:
        token = await asyncio.wait_for(_read(ws), timeout=8)
        pair = _pairs.get(token)
        if not pair or pair.phone or time.monotonic() >= pair.expires:
            return
        # 首次扫码及每次重连均轮换凭据，在下一次 await 前完成唯一领取。
        del _pairs[token]
        pair.token = secrets.token_urlsafe(24)
        _pairs[pair.token] = pair
        pair.phone = ws
        await ws.send_json({"type": "paired", "token": pair.token})
        await pair.host.send_json({"type": "connected"})
        while True:
            command = Command.model_validate_json(await _read(ws))
            if not command.valid() or _pairs.get(pair.token) is not pair:
                break
            await pair.host.send_json(command.model_dump(exclude_none=True))
    except WebSocketDisconnect as exc:
        ended = exc.code == 4000
    except (OSError, RuntimeError, ValueError, asyncio.TimeoutError):
        pass
    finally:
        if pair and pair.phone is ws:
            pair.phone = None
            if ended:
                _pairs.pop(pair.token, None)
            pair.expires = time.monotonic() + (0 if ended else 60)
            with suppress(WebSocketDisconnect, RuntimeError, OSError):
                await pair.host.send_json({"type": "ended" if ended else "disconnected"})
        await _close(ws)
