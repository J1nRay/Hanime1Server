"""定时计划任务接口：任务 CRUD、立即执行、本地备份归档管理。"""

from __future__ import annotations

import asyncio

from typing import Literal, Optional

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.container import scheduler_service
from app.schemas.schedule import (
    BackupArchive,
    ScheduledJob,
    ScheduledJobCreate,
    ScheduledJobUpdate,
    ScheduleRunList,
    ScheduleRunResponse,
)

router = APIRouter()


@router.get("", response_model=list[ScheduledJob], summary="计划任务列表")
async def list_jobs() -> list[ScheduledJob]:
    return [ScheduledJob(**job) for job in await scheduler_service.list_jobs()]


@router.post("", response_model=ScheduledJob, summary="新建计划任务")
async def create_job(payload: ScheduledJobCreate) -> ScheduledJob:
    return ScheduledJob(**await scheduler_service.create_job(payload))


# ---- 执行历史（须声明在 /{job_id} 之前）----
@router.get("/runs", response_model=ScheduleRunList, summary="计划任务执行历史")
async def list_runs(
    job_id: Optional[int] = Query(default=None, ge=1, description="只看某个任务的执行记录"),
    status: Optional[Literal["success", "failed"]] = Query(default=None, description="按结果筛选"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ScheduleRunList:
    data = await scheduler_service.list_runs(
        job_id=job_id, status=status, limit=limit, offset=offset
    )
    return ScheduleRunList(**data)


@router.delete("/runs", summary="清空计划任务执行历史（可选按任务清空）")
async def clear_runs(job_id: Optional[int] = Query(default=None, ge=1)) -> dict:
    removed = await scheduler_service.clear_runs(job_id)
    return {"success": True, "removed": removed}


# ---- 备份归档（须声明在 /{job_id} 之前，避免路径被当作任务 ID）----
@router.get("/backups", response_model=list[BackupArchive], summary="本地备份归档列表")
async def list_backups() -> list[BackupArchive]:
    return [BackupArchive(**item) for item in await scheduler_service.list_archives()]


@router.get("/backups/{name}", summary="下载本地备份归档")
async def download_backup(name: str) -> Response:
    path = await scheduler_service.archive_path(name)
    content = await asyncio.to_thread(path.read_bytes)
    return Response(
        content=content,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.delete("/backups/{name}", summary="删除本地备份归档")
async def delete_backup(name: str) -> dict:
    removed = await scheduler_service.delete_archive(name)
    return {"success": True, "removed": removed}


@router.put("/{job_id}", response_model=ScheduledJob, summary="修改计划任务")
async def update_job(job_id: int, payload: ScheduledJobUpdate) -> ScheduledJob:
    return ScheduledJob(**await scheduler_service.update_job(job_id, payload))


@router.delete("/{job_id}", summary="删除计划任务")
async def delete_job(job_id: int) -> dict:
    removed = await scheduler_service.delete_job(job_id)
    return {"success": True, "removed": removed}


@router.post("/{job_id}/run", response_model=ScheduleRunResponse, summary="立即执行计划任务")
async def run_job(job_id: int) -> ScheduleRunResponse:
    return ScheduleRunResponse(**await scheduler_service.run_job(job_id))
