"""后端启动入口：python main.py

直接运行本文件即可启动服务；等价于：
    uvicorn app.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import uvicorn

from app.config import load_settings


def run() -> None:
    settings = load_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
        # Windows 上浏览器已断开时仍可能卡在 wait_closed，给应用留出保存进度的机会。
        timeout_graceful_shutdown=8,
        log_config=None,
        access_log=False,
    )


if __name__ == "__main__":
    run()
