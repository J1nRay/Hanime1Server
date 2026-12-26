"""数据体检与清理接口。"""

from __future__ import annotations

from fastapi import APIRouter

from app.container import maintenance_service
from app.schemas.maintenance import (
    MaintenanceCleanupRequest,
    MaintenanceCleanupResult,
    MaintenanceReport,
)

router = APIRouter()


@router.get("/report", response_model=MaintenanceReport, summary="数据体检报告")
async def maintenance_report() -> MaintenanceReport:
    return MaintenanceReport(**await maintenance_service.report())


@router.post("/cleanup", response_model=MaintenanceCleanupResult, summary="按动作安全清理")
async def maintenance_cleanup(payload: MaintenanceCleanupRequest) -> MaintenanceCleanupResult:
    return MaintenanceCleanupResult(**await maintenance_service.cleanup(list(payload.actions)))
