"""本地模拟上游站点（仅供离线演示、UI 开发与联调测试使用）。

它用 tests/fixtures 下的页面夹具作为"上游站点"，并动态生成封面 SVG 与
支持 Range 的占位 MP4，从而在没有真实网络的环境里也能完整体验：
浏览首页 → 搜索筛选 → 播放代理 → 创建下载（分段/续传）→ 收藏/历史。

用法：
    python tools/mock_upstream.py --port 8901

然后把后端的环境变量指向它即可：
    BASE_URL=http://127.0.0.1:8901
    MEDIA_ALLOWED_HOSTS=hembed.com,hanime1.me,127.0.0.1
"""

from __future__ import annotations

import argparse
import json
import re
import struct
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BACKEND_DIR = Path(__file__).resolve().parent.parent
FIXTURES = BACKEND_DIR / "tests" / "fixtures"
DEMO_VIDEO = BACKEND_DIR / "tools" / "demo_assets" / "demo.mp4"

MEDIA_SIZE = 18 * 1024 * 1024  # 18MB，足以触发多分段下载


def _build_media_bytes() -> bytes:
    """构造演示用的"视频字节"。

    优先使用 demo_assets/demo.mp4（真实可播放的 6 秒 H.264 测试画面），并在末尾
    追加一个 free box 把文件填充到 18MB：浏览器可以正常解码播放，下载器仍会走
    多分段 Range 下载。若演示视频缺失则退回为不可播放的确定性字节。
    """
    if DEMO_VIDEO.exists():
        base = DEMO_VIDEO.read_bytes()
        padding = MEDIA_SIZE - len(base)
        if padding >= 8:
            return base + struct.pack(">I", padding) + b"free" + b"\x00" * (padding - 8)
        return base
    return (bytes(range(256)) * (MEDIA_SIZE // 256 + 1))[:MEDIA_SIZE]


_MEDIA_BYTES = _build_media_bytes()


def load_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def cover_svg(label: str, seed: int, width: int = 640, height: int = 360) -> str:
    hue = (seed * 47) % 360
    hue2 = (hue + 48) % 360
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="hsl({hue},62%,40%)"/>
      <stop offset="1" stop-color="hsl({hue2},68%,22%)"/>
    </linearGradient>
  </defs>
  <rect width="{width}" height="{height}" fill="url(#g)"/>
  <circle cx="{width - 80}" cy="70" r="{int(height * 0.42)}" fill="hsla({hue2},85%,68%,.26)"/>
  <circle cx="80" cy="{height - 40}" r="{int(height * 0.36)}" fill="hsla({hue},85%,72%,.22)"/>
  <text x="36" y="{height - int(height * 0.26)}" font-family="Arial, Helvetica, sans-serif" font-size="{int(height * 0.26)}" font-weight="800" fill="rgba(255,255,255,.94)">{label}</text>
  <text x="40" y="{height - int(height * 0.1)}" font-family="Arial, Helvetica, sans-serif" font-size="{int(height * 0.07)}" letter-spacing="3" fill="rgba(255,255,255,.7)">DEMO COVER</text>
</svg>"""


def avatar_svg(label: str, seed: int) -> str:
    hue = (seed * 67) % 360
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">
  <rect width="128" height="128" rx="64" fill="hsl({hue},55%,42%)"/>
  <text x="64" y="82" text-anchor="middle" font-family="Arial, sans-serif" font-size="56" font-weight="800" fill="rgba(255,255,255,.94)">{label[:1]}</text>
</svg>"""


class MockUpstreamHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "MockHanimeUpstream/1.0"

    def log_message(self, *args):  # 静默
        return

    # ------------------------------------------------------------------ 工具
    @property
    def base_url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def _send(self, status: int, body: bytes, content_type: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        try:
            if self.command != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        self.close_connection = True

    def _send_html(self, html: str, status: int = 200) -> None:
        self._send(status, html.encode("utf-8"), "text/html; charset=utf-8")

    def _send_json(self, payload: dict) -> None:
        self._send(200, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _rewrite(self, html: str) -> str:
        base = self.base_url
        html = re.sub(
            r"https://vdownload\.hembed\.com/image/thumbnail/(\d+)[^\"']*",
            lambda m: f"{base}/cover/{m.group(1)}.svg",
            html,
        )
        html = re.sub(
            r"https://vdownload\.hembed\.com/avatar/([^\"']+)\.jpg",
            lambda m: f"{base}/avatar/{m.group(1)}.svg",
            html,
        )
        html = re.sub(
            r"https://vdownload\.hembed\.com/(\d+)-(\d+)p\.mp4\?secure=[a-z]",
            lambda m: f"{base}/media/{m.group(1)}-{m.group(2)}p.mp4",
            html,
        )
        return html

    def _serve_media(self) -> None:
        data = _MEDIA_BYTES
        size = len(data)
        range_header = self.headers.get("Range")
        start, end = 0, size - 1
        status = 200
        if range_header:
            match = re.match(r"bytes=(\d*)-(\d*)", range_header)
            if match and (match.group(1) or match.group(2)):
                if match.group(1):
                    start = int(match.group(1))
                    end = int(match.group(2)) if match.group(2) else size - 1
                else:
                    length = int(match.group(2) or 0)
                    start = max(size - length, 0)
                end = min(end, size - 1)
                if start > end or start >= size:
                    self._send(416, b"", "video/mp4", {"Content-Range": f"bytes */{size}"})
                    return
                status = 206
        body = data[start : end + 1]
        headers = {"Accept-Ranges": "bytes"}
        if status == 206:
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        self._send(status, body, "video/mp4", headers)

    # ------------------------------------------------------------------ 路由
    def do_HEAD(self):  # noqa: N802
        """支持外部播放器与下载器的 HEAD 探测（复用 GET 路由但只回响应头）。"""
        self.do_GET()

    def do_GET(self):  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            self._send_html(self._rewrite(load_fixture("home.html")))
            return
        if path == "/search":
            invalid_tag_key = any(key.startswith("tags") and key != "tags[]" for key in query)
            if invalid_tag_key or (query.get("query") or [""])[0] == "nothing":
                self._send_html(load_fixture("search_empty.html"))
            else:
                self._send_html(self._rewrite(load_fixture("search.html")))
            return
        if path == "/watch":
            video_id = (query.get("v") or [""])[0]
            if not video_id.isdigit() or len(video_id) > 8:
                self._send_html("<html><body><h1>404 Not Found</h1></body></html>", status=404)
                return
            self._send_html(self._rewrite(load_fixture("detail.html")))
            return
        if path == "/loadComment":
            payload = json.loads(load_fixture("comments.json"))
            payload["comments"] = self._rewrite(payload.get("comments", ""))
            self._send_json(payload)
            return
        if path == "/loadReplies":
            payload = json.loads(load_fixture("replies.json"))
            payload["replies"] = self._rewrite(payload.get("replies", ""))
            self._send_json(payload)
            return

        cover = re.fullmatch(r"/cover/(\d+)\.svg", path)
        if cover:
            seed = int(cover.group(1))
            svg = cover_svg(cover.group(1)[-3:], seed)
            self._send(200, svg.encode("utf-8"), "image/svg+xml", {"Cache-Control": "public, max-age=3600"})
            return
        avatar = re.fullmatch(r"/avatar/([^/]+)\.svg", path)
        if avatar:
            name = avatar.group(1)
            svg = avatar_svg(name, sum(ord(ch) for ch in name))
            self._send(200, svg.encode("utf-8"), "image/svg+xml")
            return
        if re.fullmatch(r"/media/\d+-\d+p\.mp4", path):
            self._serve_media()
            return

        self._send_html("<html><body><h1>404 Not Found</h1></body></html>", status=404)


def main() -> None:
    parser = argparse.ArgumentParser(description="Hanime1Server 本地模拟上游站点")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8901)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), MockUpstreamHandler)
    server.daemon_threads = True
    print(f"[mock-upstream] 模拟上游站点已启动: http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
