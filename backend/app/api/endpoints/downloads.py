"""下载管理接口（REST + WebSocket 实时进度）。"""

from __future__ import annotations

from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

from app.container import download_manager, settings
from app.core.download_paths import open_folder, require_local
from app.core.auth import COOKIE_NAME, is_valid_session
from app.core.errors import BadRequestError, NotFoundError
from app.schemas.download import (
    DownloadActionRequest,
    DownloadActionResponse,
    DownloadBatchRequest,
    DownloadBatchResponse,
    DownloadRecord,
    DownloadReorderRequest,
    DownloadReorderResponse,
    DownloadStartBatchRequest,
    DownloadStartRequest,
    PowerCancelResponse,
    PowerStatus,
)
from app.services.media_service import range_file_response

router = APIRouter()


@router.get("", response_model=list[DownloadRecord], summary="全部下载任务")
async def list_downloads() -> list[DownloadRecord]:
    return [DownloadRecord(**item) for item in download_manager.snapshot()]


@router.post("/start", response_model=DownloadRecord, summary="创建下载任务")
async def start_download(payload: DownloadStartRequest) -> DownloadRecord:
    record = await download_manager.start(
        payload.video_id.strip(), quality=payload.quality, force=payload.force
    )
    return DownloadRecord(**record.model_dump())


@router.post("/start-batch", response_model=list[DownloadRecord], summary="批量创建下载任务（如整个系列）")
async def start_download_batch(payload: DownloadStartBatchRequest) -> list[DownloadRecord]:
    ids = [item.strip() for item in payload.video_ids if item and item.strip()]
    if not ids:
        raise BadRequestError("video_ids 不能为空")
    records = await download_manager.start_many(ids, quality=payload.quality)
    return [DownloadRecord(**record.model_dump()) for record in records]


@router.post("/batch", response_model=DownloadBatchResponse, summary="批量操作：全部暂停 / 全部继续 / 清理已完成")
async def download_batch_action(payload: DownloadBatchRequest) -> DownloadBatchResponse:
    affected, message = await download_manager.batch(payload.action)
    return DownloadBatchResponse(success=True, action=payload.action, affected=affected, message=message)


@router.put("/order", response_model=DownloadReorderResponse, summary="调整排队/暂停任务的队列顺序")
async def reorder_downloads(payload: DownloadReorderRequest) -> DownloadReorderResponse:
    success, message = await download_manager.reorder(payload.video_ids)
    records = [DownloadRecord(**item) for item in download_manager.snapshot()] if success else []
    return DownloadReorderResponse(success=success, message=message, records=records)


@router.get("/power", response_model=PowerStatus, summary="全部下载完成后的收尾动作状态")
async def get_power_status() -> PowerStatus:
    return PowerStatus(**download_manager.power_status())


@router.post("/power/cancel", response_model=PowerCancelResponse, summary="取消即将执行的自动关机 / 休眠")
async def cancel_power_action() -> PowerCancelResponse:
    success, message = await download_manager.cancel_power_action()
    return PowerCancelResponse(success=success, message=message)


@router.post("/action", response_model=DownloadActionResponse, summary="暂停/恢复/重试/删除")
async def download_action(payload: DownloadActionRequest) -> DownloadActionResponse:
    success, message = await download_manager.do_action(payload.video_id.strip(), payload.action)
    record = download_manager.get(payload.video_id.strip())
    return DownloadActionResponse(
        success=success,
        message=message,
        record=DownloadRecord(**record.model_dump()) if record is not None else None,
    )


@router.websocket("/ws")
async def downloads_websocket(websocket: WebSocket) -> None:
    """实时推送下载任务快照与进度。服务端推送：snapshot / download / removed。"""
    origin = websocket.headers.get("origin")
    scheme = "https" if websocket.url.scheme == "wss" else "http"
    if origin and origin != f"{scheme}://{websocket.headers.get('host')}" and origin not in settings.cors_origins:
        await websocket.close(code=1008)
        return
    password = settings.access_password
    if password and not is_valid_session(websocket.cookies.get(COOKIE_NAME), password):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    await download_manager.register_ws(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        download_manager.unregister_ws(websocket)


@router.post("/folder/{video_id}", summary="在本机打开已下载文件所在目录")
def reveal_download(video_id: str, request: Request) -> dict[str, bool]:
    require_local(request)
    record = download_manager.get(video_id)
    path = download_manager.file_path(video_id)
    if record is None or record.status != "completed" or path is None or not path.is_file():
        raise NotFoundError("本地文件不存在或尚未下载完成")
    open_folder(path.parent)
    return {"success": True}


@router.api_route(
    "/file/{video_id}", methods=["GET", "HEAD"], summary="播放/获取已下载的视频文件（支持 Range / HEAD）"
)
async def get_downloaded_file(video_id: str, request: Request) -> Response:
    record = download_manager.get(video_id)
    if record is None or record.status != "completed":
        raise NotFoundError("下载任务尚未完成或不存在")
    path = download_manager.file_path(video_id)
    if path is None or not path.exists():
        raise NotFoundError("本地文件不存在")
    if request.method == "HEAD":
        return Response(
            content=b"",
            status_code=200,
            media_type="video/mp4",
            headers={"Accept-Ranges": "bytes", "Content-Length": str(path.stat().st_size)},
        )
    return range_file_response(path, request, media_type="video/mp4")
