"""备份与迁移接口：导出资料库 / 播放列表 / 设置、SQLite 快照、导入与备份概览。"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import ValidationError

from app.api.endpoints.settings_api import apply_settings_updates, normalize_settings_update
from app.container import backup_service
from app.core.errors import BadRequestError
from app.schemas.backup import (
    BackupImportRequest,
    BackupImportResult,
    BackupInfo,
)
from app.schemas.settings import SettingsUpdate

logger = logging.getLogger(__name__)
router = APIRouter()

_ALLOWED_SETTINGS_KEYS = set(SettingsUpdate.model_fields.keys())


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _normalize_backup_settings(raw: dict[str, Any]) -> dict:
    """把备份中的设置字段收窄为可更新字段，并复用设置接口的校验逻辑。"""
    patch = {key: value for key, value in raw.items() if key in _ALLOWED_SETTINGS_KEYS and value is not None}
    try:
        payload = SettingsUpdate(**patch)
    except ValidationError as exc:
        error = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(part) for part in error.get("loc", ())) or "settings"
        raise BadRequestError(f"备份中的设置项无效（{field}）：{error.get('msg', '格式错误')}") from exc
    return normalize_settings_update(payload)


@router.get("/info", response_model=BackupInfo, summary="备份概览与数据量统计")
async def backup_info() -> BackupInfo:
    return BackupInfo(**await backup_service.info())


@router.get("/export", summary="导出资料库 / 播放列表 / 设置（JSON 下载）")
async def export_backup(include_settings: bool = False) -> Response:
    payload = await backup_service.build_export(include_settings=include_settings)
    await backup_service.mark_exported()
    body = json.dumps(payload, ensure_ascii=False, indent=2)
    filename = f"hanime1server-backup-{_timestamp()}.json"
    return Response(
        content=body,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/database", summary="下载 SQLite 数据库快照")
async def export_database() -> Response:
    content = await backup_service.export_database_bytes()
    filename = f"hanime1server-db-{_timestamp()}.sqlite3"
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Database-Size": str(len(content)),
        },
    )


@router.post("/import", response_model=BackupImportResult, summary="从备份 JSON 导入（合并 / 覆盖）")
async def import_backup(payload: BackupImportRequest) -> BackupImportResult:
    normalized_settings: dict | None = None
    if payload.import_settings and payload.backup.data.settings:
        # 先校验设置，避免数据导入后才发现设置非法
        normalized_settings = _normalize_backup_settings(payload.backup.data.settings)

    async with backup_service.db.transaction():
        result = await backup_service.import_backup(payload)
        if normalized_settings is not None:
            await apply_settings_updates(normalized_settings)
            result.settings_applied = True
            result.message += "；已同时应用备份中的设置"
    return result
