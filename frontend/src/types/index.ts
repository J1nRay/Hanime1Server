/* 与后端 Pydantic 模型一一对应的 TypeScript 类型定义 */

export interface VideoStudio {
  name: string
  query: string
  url: string
  icon_url: string
}

export interface VideoItem {
  video_id: string
  title: string
  cover_url: string
  duration: string
  view_count: number
  like_rate: string
  studio: VideoStudio | null
}

export interface VideoStream {
  quality: string
  url: string
  play_url: string
}

export interface VideoType {
  name: string
  query: string
}

export interface VideoTag {
  name: string
  query: string
}

export interface VideoDetail extends VideoItem {
  subtitle: string
  description: string
  upload_date: string
  video_type: VideoType | null
  tags: VideoTag[]
  streams: VideoStream[]
  default_quality: string
  series_title: string
  series_videos: VideoItem[]
  related_videos: VideoItem[]
}

export interface Banner {
  video_id: string
  title: string
  description: string
  cover_url: string
}

export interface HomeSection {
  key: string
  title: string
  query: string
  videos: VideoItem[]
}

export interface HomeData {
  banners: Banner[]
  sections: HomeSection[]
  daily_rank: VideoItem[]
  monthly_rank: VideoItem[]
}

export interface SearchResult {
  page: number
  total_pages: number
  has_next: boolean
  videos: VideoItem[]
}

export interface OptionItem {
  value: string
  label: string
}

export interface TagGroup {
  category: string
  items: OptionItem[]
}

export interface SearchOptions {
  genres: OptionItem[]
  sorts: OptionItem[]
  durations: OptionItem[]
  tags: TagGroup[]
}

export interface VideoComment {
  comment_id: string
  user_avatar: string
  username: string
  comment_time: string
  comment_content: string
  like_count: number
  reply_count: number
}

export interface CommentReply {
  user_avatar: string
  username: string
  reply_time: string
  reply_content: string
  like_count: number
}

/* ------------------------------- 搜索参数 ------------------------------- */
export interface SearchParams {
  duration?: string
  type?: string
  date?: string
  query?: string
  genre?: string
  tags?: string[]
  broad?: boolean
  sort?: string
  year?: number
  month?: number
  page?: number
}

/* ------------------------------- 下载 ------------------------------- */
export type DownloadStatus = 'queued' | 'downloading' | 'paused' | 'completed' | 'failed'
export type DownloadActionName = 'pause' | 'resume' | 'retry' | 'delete' | 'priority_up' | 'priority_down'

export interface DownloadSegment {
  start: number
  end: number
  downloaded: number
}

export interface DownloadRecord {
  video_id: string
  title: string
  cover_url: string
  series_title: string
  quality: string
  filename: string
  url: string
  status: DownloadStatus
  total_size: number
  downloaded: number
  speed: number
  error: string
  retries: number
  priority: number // -1 低 / 0 普通 / 1 高
  queue_order: number // 同优先级内的手动队列顺序（越小越先调度）
  segments: DownloadSegment[]
  created_at: string
  completed_at: string
  updated_at: string
}

/* ------------------------------- 播放列表 ------------------------------- */
export interface PlaylistItem extends VideoSnapshot {
  video_id: string
  position: number
  added_at: string
  watch_position: number
  watch_duration: number
  watch_finished: boolean
}

export interface PlaylistSummary {
  id: number
  name: string
  description: string
  item_count: number
  covers: string[]
  created_at: string
  updated_at: string
}

export interface PlaylistDetail extends PlaylistSummary {
  items: PlaylistItem[]
}

export interface PlaylistUpdatePayload {
  name?: string
  description?: string
}

export interface PlaylistItemPayload {
  video_id: string
  title: string
  cover_url: string
  duration: string
  view_count: number
  like_rate: string
}

/* ------------------------------- 资料库 ------------------------------- */
export interface VideoSnapshot {
  video_id?: string
  title: string
  cover_url: string
  duration: string
  view_count: number
  like_rate: string
}

export interface FavoriteItem extends VideoSnapshot {
  video_id: string
  added_at: string
}

export interface WatchLaterItem extends VideoSnapshot {
  video_id: string
  added_at: string
}

export interface WatchLaterQueueItem extends WatchLaterItem {
  watch_position: number
  watch_duration: number
  watch_finished: boolean
}

export interface HistoryItem extends VideoSnapshot {
  video_id: string
  position: number
  duration_seconds: number
  finished: boolean
  watched_at: string
}

export interface LibraryStatus {
  favorited: boolean
  watch_later: boolean
  history: HistoryItem | null
}

export interface HistoryUpdate {
  title?: string
  cover_url?: string
  duration_text?: string
  position: number
  duration: number
  finished: boolean
}

/* ------------------------------- 外部播放器 ------------------------------- */
export type ExternalPlaySource = 'online' | 'local'

export interface ExternalPlayInfo {
  video_id: string
  source: ExternalPlaySource
  quality: string
  stream_path: string
  expires_at: number
  ttl_seconds: number
  auth_protected: boolean
}

/* ------------------------------- 设置 / 系统 ------------------------------- */
export type FetchMode = 'auto' | 'direct' | 'bypass'
export type PostDownloadAction = 'none' | 'sleep' | 'shutdown'
export type WebhookEvent = 'completed' | 'failed' | 'all_completed' | 'schedule_failed'
export type WebhookFormat = 'generic' | 'dingtalk' | 'wecom' | 'feishu'

export interface SpeedScheduleWindow {
  start: string // HH:MM
  end: string // HH:MM
  limit_kb: number // 0 = 不限速
}

export interface AppSettings {
  app_name: string
  app_version: string
  base_url: string
  fetch_mode: FetchMode
  effective_mode: string
  use_proxy: boolean
  proxy_url: string
  use_download_proxy: boolean
  download_proxy_url: string
  cf_bypass_url: string
  cf_keepalive_enabled: boolean
  cf_keepalive_interval: number
  max_concurrent_downloads: number
  download_speed_limit_kb: number
  speed_schedule_enabled: boolean
  speed_schedule: SpeedScheduleWindow[]
  effective_speed_limit_kb: number
  download_segments: number
  auto_group_by_series: boolean
  default_quality: string
  post_download_action: PostDownloadAction
  post_download_delay_seconds: number
  webhook_enabled: boolean
  webhook_url: string
  webhook_format: WebhookFormat
  webhook_events: WebhookEvent[]
  data_dir: string
  download_dir: string
  default_download_dir?: string
  folder_picker_available?: boolean
  db_path: string
  cache_dir: string
  media_allowed_hosts: string[]
  log_level: string
  auth_enabled: boolean
}

export interface TestResult {
  success: boolean
  latency_ms: number
  message: string
}

export interface SystemHealth {
  status: string
  app: string
  version: string
  mode: string
  auth_enabled: boolean
  uptime_seconds: number
}

export interface StorageStats {
  downloads_size_bytes: number
  downloads_file_count: number
  disk_total_bytes: number
  disk_free_bytes: number
  disk_used_percent: number
}

export interface SpeedLimitStatus {
  base_kb: number
  effective_kb: number
  schedule_enabled: boolean
  active_window: SpeedScheduleWindow | null
  server_time: string
}

export interface SystemStats {
  mode: string
  uptime_seconds: number
  downloads: Record<string, number>
  speed_limit?: SpeedLimitStatus
  image_cache: { count: number; size_bytes: number }
  video_cache: Array<{ name: string; entries: number; hits: number; misses: number }>
  storage: StorageStats
}

export interface AuthStatus {
  enabled: boolean
  authenticated: boolean
}

export type DownloadBatchAction = 'pause_all' | 'resume_all' | 'clear_completed'

export interface DownloadBatchResult {
  success: boolean
  action: DownloadBatchAction | string
  affected: number
  message: string
}

export interface ClearCacheResult {
  success: boolean
  message: string
  removed: Record<string, number>
}

export interface ActionResult {
  success: boolean
  message: string
  record?: DownloadRecord | null
}

export interface DownloadReorderResult {
  success: boolean
  message: string
  records: DownloadRecord[]
}

export interface BatchDeleteResult {
  success: boolean
  removed: number
}

export interface PowerStatus {
  action: PostDownloadAction
  delay_seconds: number
  pending: boolean
  pending_action: Exclude<PostDownloadAction, 'none'> | null
  deadline: string | null
  remaining_seconds: number
  supported_actions: PostDownloadAction[]
}

export interface PowerCancelResult {
  success: boolean
  message: string
}

/* ------------------------------- 备份与迁移 ------------------------------- */
export interface BackupCounts {
  favorites: number
  watch_later: number
  history: number
  playlists: number
  playlist_items: number
}

export interface BackupInfo {
  version: number
  counts: BackupCounts
  last_export_at: string
  last_import_at: string
  db_size_bytes: number
  db_path: string
}

export interface BackupImportResult {
  success: boolean
  mode: 'merge' | 'replace'
  message: string
  imported: BackupCounts
  skipped: BackupCounts
  settings_applied: boolean
}

export interface BackupImportPayload {
  mode: 'merge' | 'replace'
  import_settings: boolean
  backup: Record<string, unknown>
}

/* ------------------------------- 数据体检与清理 ------------------------------- */
export type MaintenanceAction =
  | 'missing_download_records'
  | 'temp_files'
  | 'orphan_files'
  | 'unused_image_cache'
  | 'orphan_playlist_items'
  | 'broken_records'

export interface MaintenanceSample {
  name: string
  detail: string
  size_bytes: number
}

export interface MaintenanceSamples {
  missing_downloads: MaintenanceSample[]
  temp_files: MaintenanceSample[]
  orphan_files: MaintenanceSample[]
  unused_images: MaintenanceSample[]
  broken_records: MaintenanceSample[]
}

export interface MaintenanceCounts {
  downloads_total: number
  downloads_completed: number
  missing_download_records: number
  temp_files: number
  temp_bytes: number
  orphan_files: number
  orphan_bytes: number
  orphan_playlist_items: number
  broken_records: number
  unused_image_cache: number
  unused_image_bytes: number
  image_cache_files: number
  image_cache_bytes: number
  download_files: number
  download_dir_bytes: number
  db_size_bytes: number
}

export interface MaintenanceReport {
  checked_at: string
  healthy: boolean
  issue_count: number
  reclaimable_bytes: number
  last_cleanup_at: string
  counts: MaintenanceCounts
  samples: MaintenanceSamples
}

export interface MaintenanceRemoved {
  missing_download_records: number
  temp_files: number
  orphan_files: number
  unused_image_cache: number
  orphan_playlist_items: number
  broken_records: number
}

export interface MaintenanceCleanupResult {
  success: boolean
  message: string
  removed: MaintenanceRemoved
  freed_bytes: number
  report: MaintenanceReport
}

/* ------------------------------- 定时计划任务 ------------------------------- */
export type ScheduleAction = 'backup' | 'health_cleanup' | 'cache_cleanup'
export type ScheduleTrigger = 'daily' | 'interval'

export interface ScheduledJob {
  id: number
  name: string
  action: ScheduleAction
  trigger: ScheduleTrigger
  time: string
  interval_minutes: number
  enabled: boolean
  backup_keep: number
  backup_include_settings: boolean
  next_run_at: string
  last_run_at: string
  last_status: '' | 'success' | 'failed'
  last_message: string
  created_at: string
  updated_at: string
}

export interface ScheduledJobCreatePayload {
  name?: string
  action: ScheduleAction
  trigger: ScheduleTrigger
  time?: string
  interval_minutes?: number
  enabled?: boolean
  backup_keep?: number
  backup_include_settings?: boolean
}

export interface BackupArchive {
  name: string
  size_bytes: number
  created_at: string
}

export interface ScheduleRun {
  id: number
  job_id: number
  job_name: string
  action: string
  source: 'manual' | 'schedule'
  status: 'success' | 'failed'
  message: string
  started_at: string
  finished_at: string
  duration_ms: number
  alert_sent: boolean
  alert_detail: string
}

export interface ScheduleRunSummary {
  total: number
  success: number
  failed: number
  last_failure_at: string
}

export interface ScheduleRunList {
  items: ScheduleRun[]
  total: number
  limit: number
  offset: number
  summary: ScheduleRunSummary
}

export interface ScheduleRunResult {
  success: boolean
  message: string
  job: ScheduledJob
  run?: ScheduleRun | null
}
