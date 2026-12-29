"""Native shells share one loopback server and keep writable files outside the install."""
import errno
import os
import socket
import sys
import threading
import time
from pathlib import Path

from dotenv import load_dotenv
import uvicorn
import app as package

_server = None
_thread = None
_lock = threading.Lock()


def _bind(sock: socket.socket, address: tuple[str, int], mobile: bool) -> None:
    if not mobile:
        sock.bind(address)
        return

    # Android 旧版未启用地址复用，覆盖安装后需等旧连接的 TIME_WAIT 结束。
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    deadline = time.monotonic() + 65
    while True:
        try:
            sock.bind(address)
            return
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE or time.monotonic() >= deadline:
                raise
            time.sleep(1)


def start(directory: str, mobile: bool = False) -> str:
    global _server, _thread
    with _lock:
        root = Path(directory)
        root.mkdir(parents=True, exist_ok=True)
        os.environ["H1_ENV_FILE"] = str(root / ".env")
        load_dotenv(root / ".env")
        os.environ["DATA_DIR"] = str(root / "data")
        os.environ["FRONTEND_DIST"] = str(Path(package.__file__).resolve().parent / "ui")
        os.environ.setdefault("HOST", "127.0.0.1")
        os.environ.setdefault("PORT", "17801")
        if mobile:
            os.environ.update(HOST="127.0.0.1", PORT="17802", POWER_ACTION_DRY_RUN="true", HOME=str(root))
        if sys.stdout is None:
            sys.stdout = sys.stderr = open(os.devnull, "w")

        from app.main import app, settings
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        url = f"http://127.0.0.1:{settings.port}/"
        if _thread and _thread.is_alive():
            return url
        if settings.host == "127.0.0.1":
            app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
        sock = socket.socket()
        try:
            _bind(sock, (settings.host, settings.port), mobile)
            config = uvicorn.Config(app, log_config=None, access_log=False, timeout_graceful_shutdown=8)
            _server = uvicorn.Server(config)
            _thread = threading.Thread(target=_server.run, kwargs={"sockets": [sock]}, daemon=True)
            _thread.start()
            deadline = time.monotonic() + 45
            while not _server.started:
                if not _thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("本地服务启动失败，请检查数据目录与端口。")
                time.sleep(0.05)
        except Exception:
            sock.close()
            raise
        return url


def stop():
    if _server and _thread:
        _server.should_exit = True
        _thread.join(timeout=15)
