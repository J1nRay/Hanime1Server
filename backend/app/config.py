"""应用配置。

配置来源优先级：进程环境变量 > .env 文件 > 默认值。
运行期通过设置接口修改的配置会写回 .env 文件并热更新到内存。
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field

from app.core.schedule import parse_schedule

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

ROOT_ENV_FILE = PROJECT_DIR / ".env"
LOCAL_ENV_FILE = BACKEND_DIR / ".env"


def default_download_dir() -> Path:
    folder = Path.home() / "Downloads"
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                value, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
                folder = Path(os.path.expandvars(value))
        except OSError:
            pass
    return folder / "Hanime1Server"


def _resolve_env_file() -> Path:
    """根目录 .env 优先，否则使用 backend/.env。"""
    if path := os.getenv("H1_ENV_FILE"):
        return Path(path)
    return ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else LOCAL_ENV_FILE


def _env(key: str, default: str = "") -> str:
    value = os.getenv(key)
    if value is None or value.strip() == "":
        return default
    return value.strip()


def _env_bool(key: str, default: bool) -> bool:
    raw = os.getenv(key)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(key: str, default: int) -> int:
    raw = os.getenv(key)
    try:
        return int(raw) if raw not in (None, "") else default
    except ValueError:
        return default


def _env_float(key: str, default: float) -> float:
    raw = os.getenv(key)
    try:
        return float(raw) if raw not in (None, "") else default
    except ValueError:
        return default


def _env_list(key: str, default: list[str]) -> list[str]:
    raw = os.getenv(key)
    if raw is None or raw.strip() == "":
        return list(default)
    return [item.strip() for item in raw.split(",") if item.strip()]


class Settings(BaseModel):
    """全部运行期配置。字段名的大写形式即 .env 中的键名。"""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    # ---- 基础 ----
    app_name: str = "Hanime1Server"
    app_version: str = "1.0.0"
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "INFO"
    cors_origins: list[str] = Field(default_factory=list)
    # 访问密码（留空 = 不启用访问保护；仅能通过环境变量 / .env 配置）
    access_password: str = ""

    # ---- 上游站点 ----
    base_url: str = "https://hanime1.me"
    request_timeout: float = 25.0

    # ---- 抓取方式 / 代理 / Cloudflare 绕过 ----
    # auto: 配置了 CF Bypass 服务就走 bypass，否则直连
    fetch_mode: str = "auto"
    use_proxy: bool = False
    proxy_url: str = ""
    use_download_proxy: bool = False
    download_proxy_url: str = ""
    cf_bypass_url: str = ""
    cf_keepalive_enabled: bool = True
    cf_keepalive_interval: int = 600

    # ---- 下载 ----
    max_concurrent_downloads: int = 3
    download_speed_limit_kb: int = 0
    # 限速时段：启用后按本地时间命中时段取 limit_kb，否则回退到 download_speed_limit_kb
    speed_schedule_enabled: bool = False
    speed_schedule: list[dict[str, Any]] = Field(default_factory=list)
    download_segments: int = 4
    auto_group_by_series: bool = True
    default_quality: str = "1080p"
    # 全部下载完成后自动执行：none / sleep / shutdown（倒计时期间可取消）
    post_download_action: str = "none"
    post_download_delay_seconds: int = 60

    # ---- 通知（Webhook）----
    webhook_enabled: bool = False
    webhook_url: str = ""
    webhook_format: str = "generic"  # generic / dingtalk / wecom / feishu
    webhook_events: list[str] = Field(
        default_factory=lambda: ["completed", "failed", "all_completed", "schedule_failed"]
    )

    # ---- 目录 ----
    data_dir: Path = BACKEND_DIR / "data"
    download_dir: Path = Field(default_factory=default_download_dir)
    legacy_download_dir: Path | None = None
    frontend_dist: Path = PROJECT_DIR / "frontend" / "dist"
    env_file: Path = LOCAL_ENV_FILE

    # ---- 媒体代理白名单（按域名后缀匹配） ----
    media_allowed_hosts: list[str] = Field(
        default_factory=lambda: ["hembed.com", "hanime1.me"]
    )

    # ---- 便捷属性 ----
    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def image_cache_dir(self) -> Path:
        return self.data_dir / "cache" / "images"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "app.db"

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.download_dir, self.cache_dir, self.image_cache_dir):
            path.mkdir(parents=True, exist_ok=True)


def load_settings(env_file: Path | None = None) -> Settings:
    """加载配置。env_file 参数主要用于测试隔离。"""
    env_path = env_file or _resolve_env_file()
    if env_path.exists():
        load_dotenv(env_path, override=False)

    data_dir = Path(_env("DATA_DIR", str(BACKEND_DIR / "data")))
    download_dir = Path(_env("DOWNLOAD_DIR") or default_download_dir()).resolve()
    frontend_dist = Path(_env("FRONTEND_DIST", str(PROJECT_DIR / "frontend" / "dist")))

    fetch_mode = _env("FETCH_MODE", "auto").lower()
    if fetch_mode not in {"auto", "direct", "bypass"}:
        fetch_mode = "auto"

    quality = _env("DEFAULT_QUALITY", "1080p").lower()
    if quality not in {"1080p", "720p", "480p"}:
        quality = "1080p"

    webhook_format = _env("WEBHOOK_FORMAT", "generic").lower()
    if webhook_format not in {"generic", "dingtalk", "wecom", "feishu"}:
        webhook_format = "generic"
    webhook_events = [
        event
        for event in dict.fromkeys(
            item.lower()
            for item in _env_list(
                "WEBHOOK_EVENTS", ["completed", "failed", "all_completed", "schedule_failed"]
            )
        )
        if event in {"completed", "failed", "all_completed", "schedule_failed"}
    ]
    post_action = _env("POST_DOWNLOAD_ACTION", "none").lower()
    if post_action not in {"none", "sleep", "shutdown"}:
        post_action = "none"
    post_delay = min(3600, max(0, _env_int("POST_DOWNLOAD_DELAY_SECONDS", 60)))

    return Settings(
        app_name=_env("APP_NAME", "Hanime1Server"),
        app_version=_env("APP_VERSION", "1.0.0"),
        host=_env("HOST", "0.0.0.0"),
        port=_env_int("PORT", 8000),
        log_level=_env("LOG_LEVEL", "INFO").upper(),
        cors_origins=_env_list("CORS_ORIGINS", []),
        access_password=_env("ACCESS_PASSWORD", ""),
        base_url=_env("BASE_URL", "https://hanime1.me").rstrip("/"),
        request_timeout=_env_float("REQUEST_TIMEOUT", 25.0),
        fetch_mode=fetch_mode,
        use_proxy=_env_bool("USE_PROXY", False),
        proxy_url=_env("PROXY_URL", ""),
        use_download_proxy=_env_bool("USE_DOWNLOAD_PROXY", False),
        download_proxy_url=_env("DOWNLOAD_PROXY_URL", ""),
        cf_bypass_url=_env("CF_BYPASS_URL", "").rstrip("/"),
        cf_keepalive_enabled=_env_bool("CF_KEEPALIVE_ENABLED", True),
        cf_keepalive_interval=max(60, _env_int("CF_KEEPALIVE_INTERVAL", 600)),
        max_concurrent_downloads=max(1, _env_int("MAX_CONCURRENT_DOWNLOADS", 3)),
        download_speed_limit_kb=max(0, _env_int("DOWNLOAD_SPEED_LIMIT_KB", 0)),
        speed_schedule_enabled=_env_bool("SPEED_SCHEDULE_ENABLED", False),
        speed_schedule=parse_schedule(_env("SPEED_SCHEDULE", "")),
        download_segments=min(8, max(1, _env_int("DOWNLOAD_SEGMENTS", 4))),
        auto_group_by_series=_env_bool("AUTO_GROUP_BY_SERIES", True),
        default_quality=quality,
        post_download_action=post_action,
        post_download_delay_seconds=post_delay,
        webhook_enabled=_env_bool("WEBHOOK_ENABLED", False),
        webhook_url=_env("WEBHOOK_URL", ""),
        webhook_format=webhook_format,
        webhook_events=webhook_events,
        data_dir=data_dir,
        download_dir=download_dir,
        legacy_download_dir=None if _env("DOWNLOAD_DIR") else BACKEND_DIR / "downloads",
        frontend_dist=frontend_dist,
        env_file=env_path,
        media_allowed_hosts=_env_list("MEDIA_ALLOWED_HOSTS", ["hembed.com", "hanime1.me"]),
    )


def _format_env_value(key: str, value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if key == "DOWNLOAD_DIR":
        return "'" + Path(value).as_posix().replace("'", "\\'") + "'"
    if key == "SPEED_SCHEDULE":
        # JSON 用单引号包裹，避免 dotenv 解析双引号/逗号时出错
        return "'" + json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "'"
    if isinstance(value, (list, tuple)):
        return ",".join(str(v) for v in value)
    return str(value)


def persist_settings(settings: Settings, updates: dict[str, Any]) -> None:
    """把配置项写回 .env（保留已有注释与未修改的行）。键名使用大写字段名。"""
    env_path = settings.env_file
    lines: list[str] = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()

    pending = {key.upper(): _format_env_value(key.upper(), value) for key, value in updates.items()}
    result: list[str] = []
    written: set[str] = set()
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in pending:
                result.append(f"{key}={pending[key]}")
                written.add(key)
                continue
        result.append(line)

    for key, value in pending.items():
        if key not in written:
            result.append(f"{key}={value}")

    env_path.parent.mkdir(parents=True, exist_ok=True)
    target = env_path.resolve()
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        staged = Path(folder) / ".env"
        staged.write_text("\n".join(result) + "\n", encoding="utf-8")
        staged.chmod(target.stat().st_mode if target.exists() else 0o600)
        staged.replace(target)
