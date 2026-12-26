"""应用级单例容器：把配置、抓取器、服务组装在一起，供 API 层引用。"""

from __future__ import annotations

from app.config import load_settings
from app.core.fetcher import Fetcher
from app.db.database import Database
from app.scraper.client import HanimeClient
from app.services.backup_service import BackupService
from app.services.download_service import DownloadManager
from app.services.library_service import LibraryService
from app.services.maintenance_service import MaintenanceService
from app.services.media_service import MediaService
from app.services.notify_service import Notifier
from app.services.playlist_service import PlaylistService
from app.services.scheduler_service import SchedulerService
from app.services.video_service import VideoService

settings = load_settings()
fetcher = Fetcher(settings)
hanime_client = HanimeClient(fetcher, settings)
video_service = VideoService(hanime_client, settings)
db = Database()
library_service = LibraryService(db)
playlist_service = PlaylistService(db)
media_service = MediaService(settings, fetcher)
notifier = Notifier(settings)
download_manager = DownloadManager(settings, video_service, db, notifier=notifier)
backup_service = BackupService(db, settings)
maintenance_service = MaintenanceService(settings, db, download_manager)
scheduler_service = SchedulerService(
    settings,
    db,
    backup_service=backup_service,
    maintenance_service=maintenance_service,
    video_service=video_service,
    media_service=media_service,
    notifier=notifier,
)
