/* 按业务域组织的 API 调用函数 */

import { ApiError, apiDelete, apiGet, apiPost, apiPut } from './http'
import type {
  ActionResult,
  AppSettings,
  AuthStatus,
  BackupArchive,
  BackupImportPayload,
  BackupImportResult,
  BackupInfo,
  BatchDeleteResult,
  ClearCacheResult,
  CommentReply,
  DownloadActionName,
  DownloadBatchAction,
  DownloadBatchResult,
  DownloadRecord,
  DownloadReorderResult,
  ExternalPlayInfo,
  ExternalPlaySource,
  FavoriteItem,
  HistoryItem,
  HistoryUpdate,
  HomeData,
  LibraryStatus,
  MaintenanceAction,
  MaintenanceCleanupResult,
  MaintenanceReport,
  PlaylistDetail,
  PlaylistItemPayload,
  PlaylistSummary,
  PlaylistUpdatePayload,
  PowerCancelResult,
  PowerStatus,
  SearchOptions,
  SearchParams,
  SearchResult,
  ScheduledJob,
  ScheduledJobCreatePayload,
  ScheduleRunList,
  ScheduleRunResult,
  SystemHealth,
  SystemStats,
  TestResult,
  VideoComment,
  VideoDetail,
  VideoSnapshot,
  WatchLaterItem,
  WatchLaterQueueItem,
} from '@/types'

export const videoApi = {
  home: (signal?: AbortSignal) => apiGet<HomeData>('/videos/home', undefined, { signal }),
  searchOptions: (signal?: AbortSignal) => apiGet<SearchOptions>('/videos/search/options', undefined, { signal }),
  search: (params: SearchParams, signal?: AbortSignal) =>
    apiGet<SearchResult>('/videos/search', params as Record<string, unknown>, { signal }),
  detail: (videoId: string, signal?: AbortSignal) =>
    apiGet<VideoDetail>(`/videos/${encodeURIComponent(videoId)}`, undefined, { signal }),
  comments: (videoId: string, signal?: AbortSignal) =>
    apiGet<VideoComment[]>(`/videos/${encodeURIComponent(videoId)}/comments`, undefined, { signal }),
  replies: (commentId: string, signal?: AbortSignal) =>
    apiGet<CommentReply[]>(`/videos/comments/${encodeURIComponent(commentId)}/replies`, undefined, { signal }),
}

export const libraryApi = {
  status: (videoId: string, signal?: AbortSignal) =>
    apiGet<LibraryStatus>(`/library/status/${encodeURIComponent(videoId)}`, undefined, { signal }),

  favorites: (signal?: AbortSignal) => apiGet<FavoriteItem[]>('/library/favorites', undefined, { signal }),
  addFavorite: (videoId: string, snapshot: VideoSnapshot) =>
    apiPut<FavoriteItem>(`/library/favorites/${encodeURIComponent(videoId)}`, snapshot),
  removeFavorite: (videoId: string) => apiDelete(`/library/favorites/${encodeURIComponent(videoId)}`),

  watchLater: (signal?: AbortSignal) => apiGet<WatchLaterQueueItem[]>('/library/watch-later', undefined, { signal }),
  addWatchLater: (videoId: string, snapshot: VideoSnapshot) =>
    apiPut<WatchLaterItem>(`/library/watch-later/${encodeURIComponent(videoId)}`, snapshot),
  removeWatchLater: (videoId: string) => apiDelete(`/library/watch-later/${encodeURIComponent(videoId)}`),

  history: (signal?: AbortSignal) => apiGet<HistoryItem[]>('/library/history', undefined, { signal }),
  historyLookup: (videoIds: string[], signal?: AbortSignal) =>
    apiPost<HistoryItem[]>('/library/history/lookup', { video_ids: videoIds }, { signal }),
  recordHistory: (videoId: string, update: HistoryUpdate) =>
    apiPut<HistoryItem>(`/library/history/${encodeURIComponent(videoId)}`, update),
  removeHistory: (videoId: string) => apiDelete(`/library/history/${encodeURIComponent(videoId)}`),
  removeHistoryMany: (videoIds: string[]) =>
    apiPost<BatchDeleteResult>('/library/history/batch-delete', { video_ids: videoIds }),
  clearHistory: () => apiDelete('/library/history'),
}

export const downloadApi = {
  list: (signal?: AbortSignal) => apiGet<DownloadRecord[]>('/downloads', undefined, { signal }),
  start: (videoId: string, quality?: string, force = false) =>
    apiPost<DownloadRecord>('/downloads/start', { video_id: videoId, quality, force }),
  startBatch: (videoIds: string[], quality?: string) =>
    apiPost<DownloadRecord[]>('/downloads/start-batch', { video_ids: videoIds, quality }),
  batch: (action: DownloadBatchAction) => apiPost<DownloadBatchResult>('/downloads/batch', { action }),
  action: (videoId: string, action: DownloadActionName) =>
    apiPost<ActionResult>('/downloads/action', { video_id: videoId, action }),
  reorder: (videoIds: string[]) => apiPut<DownloadReorderResult>('/downloads/order', { video_ids: videoIds }),
  power: (signal?: AbortSignal) => apiGet<PowerStatus>('/downloads/power', undefined, { signal }),
  cancelPower: () => apiPost<PowerCancelResult>('/downloads/power/cancel'),
  openFolder: (videoId: string) => apiPost<{ success: boolean }>(`/downloads/folder/${encodeURIComponent(videoId)}`),
}

export const playlistApi = {
  list: (signal?: AbortSignal) => apiGet<PlaylistSummary[]>('/playlists', undefined, { signal }),
  get: (id: number, signal?: AbortSignal) => apiGet<PlaylistDetail>(`/playlists/${id}`, undefined, { signal }),
  create: (name: string, description = '') => apiPost<PlaylistDetail>('/playlists', { name, description }),
  update: (id: number, payload: PlaylistUpdatePayload) => apiPut<PlaylistDetail>(`/playlists/${id}`, payload),
  remove: (id: number) => apiDelete(`/playlists/${id}`),
  addItem: (id: number, payload: PlaylistItemPayload) => apiPost<PlaylistDetail>(`/playlists/${id}/items`, payload),
  removeItem: (id: number, videoId: string) =>
    apiDelete<PlaylistDetail>(`/playlists/${id}/items/${encodeURIComponent(videoId)}`),
  reorder: (id: number, videoIds: string[]) => apiPut<PlaylistDetail>(`/playlists/${id}/order`, { video_ids: videoIds }),
}

export const authApi = {
  status: (signal?: AbortSignal) => apiGet<AuthStatus>('/auth/status', undefined, { signal }),
  login: (password: string) => apiPost<AuthStatus>('/auth/login', { password }),
  logout: () => apiPost<AuthStatus>('/auth/logout'),
}

export const mediaApi = {
  externalPlay: (payload: { video_id: string; source: ExternalPlaySource; quality?: string; ttl_seconds?: number }) =>
    apiPost<ExternalPlayInfo>('/media/external-play', payload),
}

export const localDesktop = typeof location !== 'undefined' && ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)

export const settingsApi = {
  get: (signal?: AbortSignal) => apiGet<AppSettings>('/settings', undefined, { signal }),
  update: (payload: Partial<AppSettings>) => apiPut<{ success: boolean; message: string; settings: AppSettings }>('/settings', payload),
  pickDirectory: (signal: AbortSignal) => apiPost<{ path: string | null }>('/settings/pick-directory', {}, { signal, timeout: 190000 }),
  testUpstream: () => apiPost<TestResult>('/settings/test-upstream'),
  testProxy: (proxyUrl?: string) => apiPost<TestResult>('/settings/test-proxy', { proxy_url: proxyUrl }),
  testWebhook: (url?: string) => apiPost<TestResult>('/settings/test-webhook', { url }),
  clearCache: () => apiPost<ClearCacheResult>('/settings/clear-cache'),
}

export const maintenanceApi = {
  report: (signal?: AbortSignal) => apiGet<MaintenanceReport>('/maintenance/report', undefined, { signal }),
  cleanup: (actions: MaintenanceAction[]) =>
    apiPost<MaintenanceCleanupResult>('/maintenance/cleanup', { actions }),
}

export const scheduleApi = {
  list: (signal?: AbortSignal) => apiGet<ScheduledJob[]>('/schedules', undefined, { signal }),
  create: (payload: ScheduledJobCreatePayload) => apiPost<ScheduledJob>('/schedules', payload),
  update: (id: number, payload: Partial<ScheduledJobCreatePayload>) =>
    apiPut<ScheduledJob>(`/schedules/${id}`, payload),
  remove: (id: number) => apiDelete(`/schedules/${id}`),
  run: (id: number) => apiPost<ScheduleRunResult>(`/schedules/${id}/run`),
  runs: (
    params: { job_id?: number; status?: 'success' | 'failed'; limit?: number; offset?: number } = {},
    signal?: AbortSignal,
  ) => apiGet<ScheduleRunList>('/schedules/runs', params, { signal }),
  clearRuns: (jobId?: number) =>
    apiDelete<{ success: boolean; removed: number }>(
      `/schedules/runs${jobId ? `?job_id=${jobId}` : ''}`,
    ),
  archives: (signal?: AbortSignal) => apiGet<BackupArchive[]>('/schedules/backups', undefined, { signal }),
  deleteArchive: (name: string) =>
    apiDelete(`/schedules/backups/${encodeURIComponent(name)}`),
  /** 下载本地备份归档；失败时抛出带后端说明的 ApiError。 */
  downloadArchive: async (name: string): Promise<{ blob: Blob; filename: string }> => {
    const response = await fetch(`/api/schedules/backups/${encodeURIComponent(name)}`, {
      credentials: 'same-origin',
    })
    if (!response.ok) {
      let detail = `下载备份归档失败（HTTP ${response.status}）`
      try {
        const payload = await response.json()
        if (payload && typeof payload.detail === 'string') detail = payload.detail
      } catch {
        /* 非 JSON 错误体：保留默认提示 */
      }
      if (response.status === 401) window.dispatchEvent(new CustomEvent('h1:unauthorized'))
      throw new ApiError(response.status, detail)
    }
    return { blob: await response.blob(), filename: name }
  },
}

export const systemApi = {
  health: (signal?: AbortSignal) => apiGet<SystemHealth>('/system/health', undefined, { signal }),
  stats: (signal?: AbortSignal) => apiGet<SystemStats>('/system/stats', undefined, { signal }),
}

function backupStamp(): string {
  const now = new Date()
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`
}

export const backupApi = {
  info: (signal?: AbortSignal) => apiGet<BackupInfo>('/backup/info', undefined, { signal }),
  importBackup: (payload: BackupImportPayload) => apiPost<BackupImportResult>('/backup/import', payload),
  /** 下载备份文件（JSON 备份 / SQLite 快照）；失败时抛出带后端说明的 ApiError。 */
  download: async (
    kind: 'export' | 'database',
    includeSettings = false,
  ): Promise<{ blob: Blob; filename: string }> => {
    const suffix = kind === 'export' && includeSettings ? '?include_settings=true' : ''
    const path = kind === 'database' ? '/api/backup/database' : `/api/backup/export${suffix}`
    const response = await fetch(path, { credentials: 'same-origin' })
    if (!response.ok) {
      let detail = `导出失败（HTTP ${response.status}）`
      try {
        const payload = await response.json()
        if (payload && typeof payload.detail === 'string') detail = payload.detail
      } catch {
        /* 非 JSON 错误体：保留默认提示 */
      }
      if (response.status === 401) window.dispatchEvent(new CustomEvent('h1:unauthorized'))
      throw new ApiError(response.status, detail)
    }
    const disposition = response.headers.get('content-disposition') || ''
    const match = /filename="?([^";]+)"?/i.exec(disposition)
    const fallback =
      kind === 'database'
        ? `hanime1server-db-${backupStamp()}.sqlite3`
        : `hanime1server-backup-${backupStamp()}.json`
    return { blob: await response.blob(), filename: match?.[1] || fallback }
  },
}
