"""通知服务：下载事件与计划任务失败告警的 Webhook 推送。

事件：completed（单个完成）/ failed（单个失败）/ all_completed（全部完成）/
schedule_failed（定时计划任务执行失败）。
支持格式：generic（完整 JSON 载荷）、dingtalk / wecom（钉钉、企业微信机器人）、
feishu（飞书机器人）。
"""

from __future__ import annotations

import logging
import time
from typing import Any, Optional

import httpx

from app.config import Settings
from app.core.fetcher import USER_AGENT
from app.core.timeutil import now_iso
from app.schemas.download import DownloadRecord

logger = logging.getLogger(__name__)

VALID_EVENTS = ("completed", "failed", "all_completed", "schedule_failed")
VALID_FORMATS = ("generic", "dingtalk", "wecom", "feishu")
ACTION_LABELS = {
    "backup": "备份",
    "health_cleanup": "体检清理",
    "cache_cleanup": "缓存清理",
}
WEBHOOK_TIMEOUT = 6.0


class Notifier:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    # ------------------------------------------------------------------ 配置读取
    @property
    def subscribed_events(self) -> list[str]:
        return [event for event in (self.settings.webhook_events or []) if event in VALID_EVENTS]

    def build_payload(
        self,
        event: str,
        title: str,
        message: str,
        extra: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """按 webhook_format 构造请求体。"""
        fmt = (self.settings.webhook_format or "generic").lower()
        if fmt in ("dingtalk", "wecom"):
            return {"msgtype": "text", "text": {"content": f"{title}\n{message}"}}
        if fmt == "feishu":
            return {"msg_type": "text", "content": {"text": f"{title}\n{message}"}}
        payload: dict[str, Any] = {
            "event": event,
            "title": title,
            "message": message,
            "app": self.settings.app_name or "Hanime1Server",
            "timestamp": now_iso(),
        }
        if extra:
            payload.update(extra)
        return payload

    # ------------------------------------------------------------------ 发送
    async def send_webhook(
        self, url: str, payload: dict[str, Any], event: str
    ) -> tuple[bool, int, str]:
        """POST JSON 到 Webhook 地址，返回 (是否成功, 延迟毫秒, 结果描述)。"""
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=WEBHOOK_TIMEOUT, follow_redirects=True) as client:
                resp = await client.post(
                    url,
                    json=payload,
                    headers={"User-Agent": USER_AGENT, "X-Hanime1-Event": event},
                )
            latency = int((time.perf_counter() - started) * 1000)
            if resp.status_code >= 400:
                return False, latency, f"Webhook 返回 HTTP {resp.status_code}"
            return True, latency, f"HTTP {resp.status_code}"
        except httpx.HTTPError as exc:
            latency = int((time.perf_counter() - started) * 1000)
            return False, latency, f"Webhook 请求失败：{exc}"
        except Exception as exc:  # pragma: no cover - 兜底
            latency = int((time.perf_counter() - started) * 1000)
            return False, latency, f"Webhook 请求异常：{exc}"

    async def send_event(
        self,
        event: str,
        title: str,
        message: str,
        extra: Optional[dict[str, Any]] = None,
        *,
        force: bool = False,
        url: Optional[str] = None,
    ) -> tuple[bool, int, str]:
        """按配置发送事件。force=True 时忽略开关与事件订阅（用于测试）。"""
        target = (url or self.settings.webhook_url or "").strip()
        if not target:
            return False, 0, "未配置 Webhook 地址"
        if not force:
            if not self.settings.webhook_enabled:
                return False, 0, "Webhook 未启用"
            if event not in self.subscribed_events:
                return False, 0, "未订阅该事件"
        payload = self.build_payload(event, title, message, extra)
        return await self.send_webhook(target, payload, event)

    # ------------------------------------------------------------------ 事件封装
    async def notify_task_completed(self, record: DownloadRecord) -> tuple[bool, int, str]:
        display = record.title or record.video_id
        message = f"「{display}」已下载完成（{record.quality or '未知清晰度'}）"
        extra = {
            "video_id": record.video_id,
            "video_title": record.title,
            "quality": record.quality,
            "filename": record.filename,
            "size_bytes": int(record.total_size or record.downloaded or 0),
        }
        return await self.send_event("completed", "下载完成", message, extra)

    async def notify_task_failed(self, record: DownloadRecord) -> tuple[bool, int, str]:
        display = record.title or record.video_id
        error = (record.error or "未知错误").strip()
        message = f"「{display}」下载失败：{error[:200]}"
        extra = {
            "video_id": record.video_id,
            "video_title": record.title,
            "quality": record.quality,
            "error": error[:500],
        }
        return await self.send_event("failed", "下载失败", message, extra)

    async def notify_schedule_failed(
        self,
        *,
        job_id: int,
        job_name: str,
        action: str,
        source: str,
        run_id: int,
        message: str,
        consecutive_failures: int = 1,
    ) -> tuple[bool, int, str]:
        """计划任务执行失败告警（事件 schedule_failed）。"""
        action_label = ACTION_LABELS.get(action, action or "未知动作")
        display = job_name or f"计划任务 #{job_id}"
        streak = int(consecutive_failures or 1)
        streak_text = f"（已连续失败 {streak} 次）" if streak > 1 else ""
        reason = str(message or "").strip()
        if reason.startswith("执行失败："):
            reason = reason[len("执行失败：") :]
        content = f"计划任务「{display}」（{action_label}）执行失败{streak_text}：{reason}"
        extra = {
            "job_id": job_id,
            "job_name": job_name,
            "action": action,
            "source": source,
            "run_id": run_id,
            "consecutive_failures": streak,
            "error": reason,
        }
        return await self.send_event("schedule_failed", "计划任务失败", content, extra)

    async def notify_all_completed(
        self, count: int, action: str = "none", delay_seconds: int = 0
    ) -> tuple[bool, int, str]:
        message = f"共 {count} 个下载任务已全部完成"
        extra = {"count": count, "post_action": action, "delay_seconds": delay_seconds}
        return await self.send_event("all_completed", "全部下载完成", message, extra)

    async def test(self, url: Optional[str] = None) -> tuple[bool, int, str]:
        message = "这是一条来自 Hanime1Server 的测试通知，Webhook 配置正常。"
        ok, latency, detail = await self.send_event(
            "test", "Hanime1Server 测试通知", message, {"source": "settings"}, force=True, url=url
        )
        if ok:
            return True, latency, f"测试通知已发送（{detail} · {latency} ms）"
        return False, latency, f"测试通知发送失败：{detail}"
