"""仅允许同源本机页面管理下载目录和调起文件管理器。"""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryFile
from threading import Lock

from fastapi import Request

from app.config import default_download_dir
from app.core.errors import AppError, BadRequestError


def require_local(request: Request) -> None:
    if (
        not request.client or request.client.host not in {"127.0.0.1", "::1"}
        or request.url.hostname not in {"localhost", "127.0.0.1", "::1"}
        or request.headers.get("origin") != f"{request.url.scheme}://{request.headers.get('host')}"
    ):
        raise AppError("请在服务器本机通过 localhost 打开页面后操作", status_code=403)


def prepare_directory(value: str, roots: set[Path]) -> Path:
    path = Path(value) if value else default_download_dir()
    if not path.is_absolute() or str(path).startswith(("\\\\", "//")) or "${" in value or ".." in path.parts:
        raise BadRequestError("请输入本机绝对路径")
    try:
        path = path.resolve()
        if path == Path(path.anchor) or any(root in path.parents or path in root.parents for root in roots):
            raise BadRequestError("请使用独立目录，不能与其他下载目录相互嵌套")
        if path not in roots and path.is_dir() and any(path.iterdir()):
            raise BadRequestError("为避免清理其他文件，请指定新目录或空目录")
        path.mkdir(exist_ok=True, parents=True)
        with TemporaryFile(dir=path):
            pass
        return path
    except (OSError, RuntimeError) as exc:
        raise BadRequestError("下载目录不可用，请检查路径和写入权限") from exc


def open_folder(directory: Path) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(str(directory))
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(directory)])
    except OSError as exc:
        raise AppError("无法打开文件夹，请确认服务器有桌面环境") from exc


_picker_lock = Lock()


def folder_picker_available() -> bool:
    if sys.platform == "win32":
        return os.environ.get("SESSIONNAME", "").lower() != "services"
    if sys.platform == "darwin":
        return True
    return bool((os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")) and shutil.which("zenity"))


def pick_directory(current: Path) -> str | None:
    """使用服务端桌面的系统对话框，只返回草稿路径，保存时再校验和创建。"""
    if not _picker_lock.acquire(blocking=False):
        raise AppError("已有文件夹选择窗口，请先完成选择", status_code=409)
    try:
        if not folder_picker_available():
            raise OSError
        flags = 0
        if sys.platform == "win32":
            # 目录单独传入，避免路径中的引号、$ 等字符被 PowerShell 解析。
            shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            flags = subprocess.CREATE_NO_WINDOW
            command = [str(shell), "-NoProfile", "-NonInteractive", "-STA", "-Command", """
                $ErrorActionPreference = 'Stop'
                Add-Type -AssemblyName System.Windows.Forms
                if (-not [Environment]::UserInteractive) { exit 2 }
                [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
                $dialog = [System.Windows.Forms.FolderBrowserDialog]::new()
                $dialog.Description = 'Hanime1Server'
                $dialog.SelectedPath = $env:H1_DIALOG_DIR
                $owner = [System.Windows.Forms.Form]::new()
                $owner.TopMost = $true
                if ($dialog.ShowDialog($owner) -eq 'OK') { [Console]::Write($dialog.SelectedPath) }
            """]
        elif sys.platform == "darwin":
            command = ["/usr/bin/osascript", "-e", """
                try
                    return POSIX path of (choose folder default location (POSIX file (system attribute "H1_DIALOG_DIR")))
                on error number -128
                    return ""
                end try
            """]
        else:
            command = ["zenity", "--file-selection", "--directory", f"--filename={current}/"]
        result = subprocess.run(
            command, env={**os.environ, "H1_DIALOG_DIR": str(current)},
            capture_output=True, creationflags=flags, timeout=180,
        )
        if result.returncode == 1 and command[0] == "zenity" and not result.stderr:
            return None
        result.check_returncode()
        value = result.stdout.decode("utf-8").rstrip("\r\n")
        return str(Path(value)) if value else None
    except subprocess.TimeoutExpired as exc:
        raise AppError("选择文件夹超时，请重新选择", status_code=408) from exc
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        raise AppError("无法打开系统选择窗口，请手动输入目录", status_code=503) from exc
    finally:
        _picker_lock.release()
