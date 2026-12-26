"""全部下载完成后的收尾动作：关机 / 休眠。

命令由后端按操作系统固定生成，不接受用户自定义命令，降低误用风险。
调试时可设置环境变量 POWER_ACTION_DRY_RUN=true：只记录日志，不真正执行。
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys

logger = logging.getLogger(__name__)

SUPPORTED_ACTIONS = ("shutdown", "sleep")


def build_power_command(action: str, system: str | None = None) -> list[str]:
    """返回对应平台的关机 / 休眠命令。"""
    name = (system or sys.platform).lower()
    if action == "shutdown":
        if name.startswith("win"):
            return ["shutdown", "/s", "/t", "0"]
        if name == "darwin":
            return ["osascript", "-e", 'tell application "System Events" to shut down']
        return ["systemctl", "poweroff"]
    if action == "sleep":
        if name.startswith("win"):
            return ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]
        if name == "darwin":
            return ["pmset", "sleepnow"]
        return ["systemctl", "suspend"]
    raise ValueError(f"未知的收尾动作: {action}")


def dry_run_enabled() -> bool:
    return os.getenv("POWER_ACTION_DRY_RUN", "").strip().lower() in {"1", "true", "yes", "on"}


def execute_power_action(action: str) -> None:
    """同步执行收尾命令（由调用方放到线程中执行）。"""
    command = build_power_command(action)
    if dry_run_enabled():
        logger.warning("POWER_ACTION_DRY_RUN 调试模式：跳过执行收尾命令: %s", " ".join(command))
        return
    logger.warning("全部下载完成，执行系统收尾命令: %s", " ".join(command))
    subprocess.run(command, check=False, timeout=20)
