<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { libraryApi, playlistApi, videoApi } from '@/api'
import { getApiErrorMessage, isAbortError } from '@/api/http'
import type { HistoryItem, LibraryStatus, PlaylistItem, PlaylistSummary, VideoDetail, VideoItem, VideoStream, WatchLaterQueueItem } from '@/types'
import { formatClock, formatViews, qualityLabel } from '@/utils/format'
import {
  AUTOPLAY_STORAGE_KEY,
  LOOP_MODE_OPTIONS,
  isWatchFinished,
  loadAutoplayPrefs,
  localDetail,
  localItem,
  pickNextItem,
  saveAutoplayPrefs,
  watchPercent,
  type QueueDisplayEntry,
} from '@/utils/autoplay'
import { siteQueryToRoute } from '@/utils/siteQuery'
import { useToast } from '@/stores/toast'
import { useDownloadsStore } from '@/stores/downloads'
import AppIcon from '@/components/AppIcon.vue'
import SmartImage from '@/components/SmartImage.vue'
import RemotePair from '@/components/RemotePair.vue'
import VideoPlayer from '@/components/VideoPlayer.vue'
import VideoCard from '@/components/VideoCard.vue'
import ExternalPlayerButton from '@/components/ExternalPlayerButton.vue'
import CommentSection from '@/components/CommentSection.vue'
import ErrorState from '@/components/ErrorState.vue'

const route = useRoute()
const router = useRouter()
const toast = useToast()
const downloads = useDownloadsStore()

const videoId = computed(() => String(route.params.id || ''))
const isLocal = computed(() => route.query.local === '1')

const detail = ref<VideoDetail | null>(null)
const loading = ref(true)
const error = ref('')
const errorStatus = ref(0)

const favorited = ref(false)
const watchLater = ref(false)
const actionBusy = ref(false)
const history = ref<HistoryItem | null>(null)

const playerRef = ref<InstanceType<typeof VideoPlayer> | null>(null)
const resumeTime = ref(0)
const resumeResolved = ref(false)
const resumedNotice = ref<number | null>(null)
const latestPosition = ref(0)
const descriptionExpanded = ref(false)

const downloadMenuOpen = ref(false)
const downloadBusy = ref('')
const downloadBoxRef = ref<HTMLElement | null>(null)

const seriesBoxRef = ref<HTMLElement | null>(null)
const seriesMenuOpen = ref(false)
const seriesBusy = ref(false)

/* 播完自动连播下一集 */
const upNext = ref<VideoItem | null>(null)
const upNextCountdown = ref(0)
const upNextAuto = ref(true)
const upNextSkipped = ref(0)
let upNextTimer: number | null = null

/* 连播偏好（本地浏览器记忆，跨标签页同步） */
const laterQueue = computed(() => route.query.queue === 'later' && !isLocal.value)
const sessionQueue = computed(() => {
  const queue = downloads.playback
  return queue && queue.key === route.query.queue && queue.local === isLocal.value ? queue : null
})
const autoplayPrefs = reactive(loadAutoplayPrefs())
// 明确选择顺序播放只覆盖本轮偏好，切集时保留用户随后做的调整。
watch(sessionQueue, queue => {
  Object.assign(autoplayPrefs, queue
    ? { autoplay: true, loopMode: 'sequential', skipWatched: false }
    : loadAutoplayPrefs())
}, { immediate: true })
if (laterQueue.value && route.query.play === '1') {
  autoplayPrefs.autoplay = true
  autoplayPrefs.loopMode = 'sequential'
}
watch(
  autoplayPrefs,
  (value) => {
    if (sessionQueue.value) return
    saveAutoplayPrefs({
      autoplay: value.autoplay,
      loopMode: value.loopMode,
      skipWatched: value.skipWatched,
    })
  },
  { deep: true },
)

/* 播放列表（自定义合集） */
const playlistBoxRef = ref<HTMLElement | null>(null)
const playlistMenuOpen = ref(false)
const playlists = ref<PlaylistSummary[]>([])
const playlistsLoaded = ref(false)
const playlistBusyId = ref<number | null>(null)
const showNewPlaylist = ref(false)
const newPlaylistName = ref('')
const creatingPlaylist = ref(false)
/** 当前视频所属的播放列表上下文（?playlist=id），用于按列表顺序连播 */
const playlistId = ref<number | null>(null)
const playlistItems = ref<(PlaylistItem | WatchLaterQueueItem)[]>([])
const playlistName = ref('')
const playlistLoadedOk = ref(false)
const queueTrackRef = ref<HTMLElement | null>(null)
const seriesHistory = ref<Record<string, HistoryItem>>({})
const localWatch = ref<Record<string, { position: number; duration: number; finished: boolean }>>({})

let controller: AbortController | null = null
let seq = 0
let noticeTimer: number | null = null
let lastSavedAt = 0
let lastSavedPosition = -1
let lastDuration = 0

/* ------------------------------- 派生数据 ------------------------------- */
const streams = computed<VideoStream[]>(() => {
  if (!detail.value) return []
  if (isLocal.value) {
    return [{ quality: '本地', url: '', play_url: `/api/downloads/file/${encodeURIComponent(videoId.value)}` }]
  }
  return detail.value.streams
})

const snapshot = computed(() => ({
  title: detail.value?.title || '',
  cover_url: detail.value?.cover_url || '',
  duration: detail.value?.duration || '',
  view_count: detail.value?.view_count || 0,
  like_rate: detail.value?.like_rate || '',
}))

const studioLink = computed(() => {
  const query = detail.value?.studio?.query
  return query ? { path: '/search', query: siteQueryToRoute(query) } : null
})

const typeLink = computed(() => {
  const query = detail.value?.video_type?.query
  return query ? { path: '/search', query: siteQueryToRoute(query) } : null
})

const downloadRecord = computed(() => downloads.records[videoId.value] || null)

const downloadStateText = computed(() => {
  const record = downloadRecord.value
  if (!record) return ''
  switch (record.status) {
    case 'queued':
      return '排队中'
    case 'downloading': {
      const percent = record.total_size ? Math.min(100, Math.round((record.downloaded / record.total_size) * 100)) : 0
      return `下载中 ${percent}%`
    }
    case 'paused':
      return '已暂停 · 去下载页'
    case 'completed':
      return '已下载 · 查看'
    case 'failed':
      return '下载失败 · 查看'
    default:
      return ''
  }
})

/* ------------------------------- 数据加载 ------------------------------- */
async function load() {
  controller?.abort()
  controller = new AbortController()
  const current = ++seq
  const id = videoId.value
  loading.value = true
  error.value = ''
  errorStatus.value = 0
  detail.value = null
  history.value = null
  favorited.value = false
  watchLater.value = false
  resumeTime.value = 0
  resumeResolved.value = false
  latestPosition.value = 0
  resumedNotice.value = null
  descriptionExpanded.value = false
  downloadMenuOpen.value = false
  seriesMenuOpen.value = false
  playlistMenuOpen.value = false
  showNewPlaylist.value = false
  playlistItems.value = []
  playlistName.value = ''
  playlistLoadedOk.value = false
  seriesHistory.value = {}
  localWatch.value = {}
  playbackBlocked.value = false
  newPlaylistName.value = ''
  if (noticeTimer) window.clearTimeout(noticeTimer)
  const rawPlaylist = laterQueue.value || isLocal.value || sessionQueue.value ? 0 : Number(route.query.playlist)
  playlistId.value = Number.isFinite(rawPlaylist) && rawPlaylist > 0 ? rawPlaylist : null
  clearUpNext()
  lastSavedAt = 0
  lastSavedPosition = -1
  lastDuration = 0

  try {
    if (isLocal.value && !downloads.loaded) await downloads.fetchAll()
    if (current !== seq) return
    const record = downloadRecord.value
    if (isLocal.value && record?.status !== 'completed') throw new Error('本地下载未完成或已移除')
    // 本地文件直接起播，网络详情只补充简介等元数据。
    const data = isLocal.value && record ? localDetail(record) : await videoApi.detail(id, controller.signal)
    if (current !== seq) return
    detail.value = data
    void loadLibraryStatus(id, current)
    if (laterQueue.value || playlistId.value !== null) void loadPlaylistContext(playlistId.value, current)
    if (isLocal.value) {
      void videoApi.detail(id, controller.signal).then(full => {
        if (current === seq) detail.value = { ...full, series_title: data.series_title, default_quality: '本地' }
      }).catch(() => undefined)
    }
    if (!laterQueue.value && !playlistId.value) {
      void loadSeriesHistory(queueItems.value.map(item => item.video_id), current)
    }
  } catch (e) {
    if (isAbortError(e) || current !== seq) return
    errorStatus.value = (e as { status?: number }).status || 0
    error.value = getApiErrorMessage(e, '视频详情加载失败')
  } finally {
    if (current === seq) loading.value = false
  }
}

async function loadLibraryStatus(id: string, current: number) {
  try {
    const status: LibraryStatus = await libraryApi.status(id, controller?.signal)
    if (current !== seq) return
    favorited.value = status.favorited
    watchLater.value = status.watch_later
    history.value = status.history

    // 续播位置优先级：URL 中的 t 参数 > 历史记录的未看完进度
    const queryT = Number(route.query.t)
    if (Number.isFinite(queryT) && queryT > 5) {
      resumeTime.value = queryT
    } else if (status.history && !status.history.finished && status.history.position > 10) {
      resumeTime.value = status.history.position
    } else {
      resumeTime.value = 0
    }
  } catch {
    /* 历史/收藏状态获取失败不影响观看 */
  } finally {
    if (current === seq) resumeResolved.value = true
  }
}

const playbackBlocked = ref(false)
async function requestPlay() {
  clearUpNext()
  const media = playerRef.value?.videoEl
  if (!media) return
  try {
    await media.play()
  } catch (e) {
    if (media === playerRef.value?.videoEl && (e as Error).name === 'NotAllowedError') {
      playbackBlocked.value = true
      playerRef.value?.notify('请先在桌面端点击播放')
    }
  }
}

watch(playerRef, (player, _, cleanup) => {
  const media = player?.videoEl
  if (!media) return
  const reset = () => {
    playbackBlocked.value = false
    clearUpNext()
  }
  media.addEventListener('playing', reset)
  cleanup(() => media.removeEventListener('playing', reset))
  if (route.query.play === '1') void requestPlay()
}, { flush: 'post' })

async function loadPlaylistContext(pid: number | null, current: number) {
  try {
    const data = pid === null
      ? { name: '稍后观看', items: await libraryApi.watchLater(controller?.signal) }
      : await playlistApi.get(pid, controller?.signal)
    if (current !== seq || playlistId.value !== pid) return
    playlistItems.value = data.items
    playlistName.value = data.name
    playlistLoadedOk.value = true
  } catch {
    if (current !== seq) return
    playlistItems.value = []
    playlistName.value = ''
    playlistLoadedOk.value = false
    toast.error('播放队列加载失败，请刷新重试')
  }
}

async function loadSeriesHistory(ids: string[], current: number) {
  try {
    const map: Record<string, HistoryItem> = {}
    for (let i = 0; i < ids.length; i += 500) {
      const list = await libraryApi.historyLookup(ids.slice(i, i + 500), controller?.signal)
      if (current !== seq) return
      for (const item of list) map[item.video_id] = item
    }
    seriesHistory.value = map
  } catch {
    /* 历史查询失败不影响连播 */
  }
}

/* ------------------------------- 连播队列与进度 ------------------------------- */
const baseWatchMap = computed(() => {
  const map: Record<string, { position: number; duration: number; finished: boolean }> = {}
  for (const item of playlistItems.value) {
    map[item.video_id] = {
      position: item.watch_position || 0,
      duration: item.watch_duration || 0,
      finished: Boolean(item.watch_finished),
    }
  }
  for (const [id, h] of Object.entries(seriesHistory.value)) {
    if (!map[id]) map[id] = { position: h.position, duration: h.duration_seconds, finished: h.finished }
  }
  return map
})

function getWatchState(id: string) {
  return (
    localWatch.value[id] ||
    baseWatchMap.value[id] || { position: 0, duration: 0, finished: false }
  )
}

function isItemWatched(id: string): boolean {
  return isWatchFinished(getWatchState(id))
}

const queueExpired = computed(() => !!route.query.queue && !laterQueue.value && !sessionQueue.value)
const hasPlaylistQueue = computed(() => playlistLoadedOk.value || (isLocal.value && !queueExpired.value) || !!sessionQueue.value)

interface QueueNavItem {
  video_id: string
  title: string
  cover_url: string
  duration: string
  view_count: number
  like_rate: string
}

const queueItems = computed<QueueNavItem[]>(() => {
  const queue = sessionQueue.value
  if (queue) {
    if (!isLocal.value) return queue.items
    return queue.items.filter(item => item.video_id === videoId.value || downloads.records[item.video_id]?.status === 'completed')
  }
  // 临时队列在刷新或退出登录后失效，不能改播未选择的作品。
  if (queueExpired.value) return []
  if (isLocal.value) return downloads.list.filter(item => item.status === 'completed').map(localItem)
  if (laterQueue.value || playlistId.value !== null) return playlistItems.value
  return detail.value?.series_videos || []
})

const queueTitle = computed(() => {
  if (isLocal.value) return '本地播放队列'
  if (sessionQueue.value) return '选播队列'
  if (hasPlaylistQueue.value) return playlistName.value || '播放列表'
  return detail.value?.series_title || '系列作品'
})

const currentQueueIndex = computed(() => queueItems.value.findIndex((item) => item.video_id === videoId.value))
const queuePositionText = computed(() =>
  currentQueueIndex.value >= 0 ? `${currentQueueIndex.value + 1} / ${queueItems.value.length}` : '',
)
const hasQueueNavigation = computed(() => queueItems.value.length > 1)

watch([queueTrackRef, currentQueueIndex], ([track]) => {
  const active = track?.querySelector<HTMLElement>('.queue-item.is-current')
  if (track && active) {
    track.scrollLeft += active.getBoundingClientRect().left - track.getBoundingClientRect().left
      - (track.clientWidth - active.offsetWidth) / 2
  }
}, { flush: 'post' })

const canPrevManual = computed(() => {
  if (!hasQueueNavigation.value) return false
  if (autoplayPrefs.loopMode === 'loop-all') return true
  return currentQueueIndex.value > 0
})

const canNextManual = computed(() => {
  if (!hasQueueNavigation.value) return false
  if (autoplayPrefs.loopMode === 'loop-all' || autoplayPrefs.loopMode === 'shuffle') return true
  return currentQueueIndex.value >= 0 && currentQueueIndex.value < queueItems.value.length - 1
})

const queueDisplayEntries = computed<QueueDisplayEntry[]>(() =>
  queueItems.value.map((item) => {
    const w = getWatchState(item.video_id)
    return {
      video_id: item.video_id,
      title: item.title,
      cover_url: item.cover_url,
      duration: item.duration,
      watched: isWatchFinished(w),
      percent: watchPercent(w),
    }
  }),
)

watch(
  () => [videoId.value, route.query.playlist, route.query.queue, isLocal.value] as const,
  () => {
    if (route.name === 'video') void load()
  },
  { immediate: true },
)

function seriesPercent(id: string): number {
  return watchPercent(getWatchState(id))
}

function seriesWatched(id: string): boolean {
  return isWatchFinished(getWatchState(id))
}

/* ------------------------------- 资料库操作 ------------------------------- */
async function toggleLibraryItem(kind: 'fav' | 'later') {
  if (!detail.value || actionBusy.value || !resumeResolved.value) return
  const current = seq
  const isFavorite = kind === 'fav'
  const selected = isFavorite ? favorited : watchLater
  const add = isFavorite ? libraryApi.addFavorite : libraryApi.addWatchLater
  const remove = isFavorite ? libraryApi.removeFavorite : libraryApi.removeWatchLater
  const adding = !selected.value
  actionBusy.value = true
  try {
    if (adding) await add(videoId.value, snapshot.value)
    else await remove(videoId.value)
    if (current !== seq) return
    selected.value = adding
    if (adding) toast.success(isFavorite ? '已加入收藏' : '已加入稍后观看')
    else toast.info(isFavorite ? '已取消收藏' : '已移出稍后观看')
  } catch (e) {
    if (current === seq) toast.error(getApiErrorMessage(e, '操作失败'))
  } finally {
    actionBusy.value = false
  }
}

/* ------------------------------- 观看进度 ------------------------------- */
function persistProgress(position: number, duration: number, finished = false, force = false) {
  const info = detail.value
  if (!info) return
  const current = seq
  const now = Date.now()
  if (!force && (now - lastSavedAt < 5000 || Math.abs(position - lastSavedPosition) < 3)) return
  lastSavedAt = now
  lastSavedPosition = position
  localWatch.value = {
    ...localWatch.value,
    [info.video_id]: { position: finished ? 0 : position, duration, finished },
  }
  libraryApi
    .recordHistory(info.video_id, {
      title: info.title,
      cover_url: info.cover_url,
      duration_text: info.duration,
      position,
      duration,
      finished,
    })
    .then((item) => {
      if (current === seq) history.value = item
    })
    .catch(() => undefined)
}

function onProgress(payload: { position: number; duration: number }) {
  if (Number.isFinite(payload.position)) latestPosition.value = Math.max(0, payload.position)
  if (!payload.duration || !Number.isFinite(payload.duration)) return
  lastDuration = payload.duration
  // 播放刚开始的前 0.5 秒不覆盖已有「已看完 / 续播进度」记录，真正进入播放后再落库
  if (payload.position <= 0.5) return
  persistProgress(payload.position, payload.duration, false)
}

function onEnded() {
  persistProgress(0, lastDuration, true, true)
  localWatch.value = {
    ...localWatch.value,
    [videoId.value]: { position: 0, duration: lastDuration, finished: true },
  }
  if (history.value) history.value = { ...history.value, finished: true, position: 0 }

  // 单集循环：播完立即重播本片（不受自动连播开关影响）
  if (autoplayPrefs.loopMode === 'loop-one') {
    playerRef.value?.seekTo(0)
    playerRef.value?.play()
    playerRef.value?.notify('单集循环：重新播放本片')
    return
  }

  const pick = pickNextItem(queueItems.value, videoId.value, 1, {
    loopMode: autoplayPrefs.loopMode,
    skipWatched: autoplayPrefs.skipWatched,
    manual: false,
    isWatched: isItemWatched,
  })

  if (!pick) {
    if (autoplayPrefs.skipWatched) {
      playerRef.value?.notify('没有更多未看完的作品了')
      toast.info('没有更多未看完的作品了')
    }
    return
  }

  const candidate: VideoItem = {
    video_id: pick.item.video_id,
    title: pick.item.title,
    cover_url: pick.item.cover_url,
    duration: pick.item.duration,
    view_count: pick.item.view_count || 0,
    like_rate: pick.item.like_rate || '',
    studio: null,
  }

  if (autoplayPrefs.autoplay) startUpNext(candidate, pick.skippedWatched)
  else showStaticUpNext(candidate, pick.skippedWatched)
}

function nextQuery(): Record<string, string> {
  if (sessionQueue.value || isLocal.value) {
    const query: Record<string, string> = { play: '1' }
    if (sessionQueue.value) query.queue = sessionQueue.value.key
    if (isLocal.value) query.local = '1'
    return query
  }
  if (laterQueue.value) return { queue: 'later', play: '1' }
  return playlistId.value !== null ? { playlist: String(playlistId.value), play: '1' } : { play: '1' }
}

watch(() => autoplayPrefs.autoplay, enabled => {
  if (!enabled && upNext.value) showStaticUpNext(upNext.value, upNextSkipped.value)
})

watch(queueItems, items => {
  if (isLocal.value && upNext.value && !items.some(item => item.video_id === upNext.value?.video_id)) {
    clearUpNext()
  }
})

function startUpNext(item: VideoItem, skipped = 0) {
  clearUpNext()
  upNext.value = item
  upNextAuto.value = true
  upNextSkipped.value = skipped
  upNextCountdown.value = 6
  upNextTimer = window.setInterval(() => {
    upNextCountdown.value -= 1
    if (upNextCountdown.value <= 0) {
      const next = upNext.value
      clearUpNext()
      if (next) navigateToVideo(next.video_id)
    }
  }, 1000)
}

function showStaticUpNext(item: VideoItem, skipped = 0) {
  clearUpNext()
  upNext.value = item
  upNextAuto.value = false
  upNextSkipped.value = skipped
}

function enableAndPlayUpNext() {
  autoplayPrefs.autoplay = true
  if (upNext.value) startUpNext(upNext.value, upNextSkipped.value)
}

function clearUpNext() {
  if (upNextTimer !== null) {
    window.clearInterval(upNextTimer)
    upNextTimer = null
  }
  upNext.value = null
  upNextCountdown.value = 0
  upNextSkipped.value = 0
}

function playUpNextNow() {
  const next = upNext.value
  clearUpNext()
  if (next) navigateToVideo(next.video_id)
}

function navigateToVideo(targetId: string) {
  clearUpNext()
  if (!targetId) return
  if (targetId === videoId.value) {
    playerRef.value?.seekTo(0)
    playerRef.value?.play()
    return
  }
  void router.push({ path: `/video/${targetId}`, query: nextQuery() })
}

function goManual(direction: 1 | -1) {
  clearUpNext()
  const pick = pickNextItem(queueItems.value, videoId.value, direction, {
    loopMode: autoplayPrefs.loopMode,
    skipWatched: autoplayPrefs.skipWatched,
    manual: true,
    isWatched: isItemWatched,
  })
  if (!pick) {
    toast.info(direction > 0 ? '已经是最后一部了' : '已经是第一部了')
    return
  }
  navigateToVideo(pick.item.video_id)
}

function onQualityFallback(payload: { from: string; to: string }) {
  toast.info(`「${qualityLabel(payload.from)}」播放失败，已自动切换至 ${qualityLabel(payload.to)}`)
}

function onResumed(position: number) {
  resumedNotice.value = position
  latestPosition.value = position
  if (noticeTimer) window.clearTimeout(noticeTimer)
  noticeTimer = window.setTimeout(() => {
    resumedNotice.value = null
  }, 7000)
}

function restartFromBeginning() {
  resumedNotice.value = null
  clearUpNext()
  playerRef.value?.seekTo(0)
  playerRef.value?.play()
}

async function startSeriesDownload(quality: string) {
  if (seriesBusy.value || !detail.value) return
  seriesBusy.value = true
  try {
    const ids = detail.value.series_videos.map((item) => item.video_id)
    const records = await downloads.startBatch(ids, quality)
    seriesMenuOpen.value = false
    toast.success(`已加入下载队列：${records.length} 个任务（${qualityLabel(quality)}）`)
  } catch (e) {
    toast.error(getApiErrorMessage(e, '批量下载失败'))
  } finally {
    seriesBusy.value = false
  }
}

/* ------------------------------- 播放列表 ------------------------------- */
async function togglePlaylistMenu() {
  playlistMenuOpen.value = !playlistMenuOpen.value
  if (playlistMenuOpen.value && !playlistsLoaded.value) {
    try {
      playlists.value = await playlistApi.list()
      playlistsLoaded.value = true
    } catch (e) {
      toast.error(getApiErrorMessage(e, '播放列表加载失败'))
    }
  }
}

function summarizeFromDetail(data: PlaylistSummary): PlaylistSummary {
  return {
    id: data.id,
    name: data.name,
    description: data.description,
    item_count: data.item_count,
    covers: data.covers,
    created_at: data.created_at,
    updated_at: data.updated_at,
  }
}

async function addToPlaylist(playlist: PlaylistSummary) {
  if (!detail.value || playlistBusyId.value !== null) return
  playlistBusyId.value = playlist.id
  try {
    const updated = await playlistApi.addItem(playlist.id, { video_id: videoId.value, ...snapshot.value })
    const index = playlists.value.findIndex((item) => item.id === playlist.id)
    if (index >= 0) playlists.value[index] = summarizeFromDetail(updated)
    playlistMenuOpen.value = false
    toast.success(`已加入播放列表「${updated.name}」`)
  } catch (e) {
    toast.error(getApiErrorMessage(e, '加入播放列表失败'))
  } finally {
    playlistBusyId.value = null
  }
}

async function createAndAddPlaylist() {
  const name = newPlaylistName.value.trim()
  if (!name) {
    toast.error('请输入播放列表名称')
    return
  }
  if (!detail.value || creatingPlaylist.value || playlistBusyId.value !== null) return
  creatingPlaylist.value = true
  try {
    const item = { video_id: videoId.value, ...snapshot.value }
    const created = await playlistApi.create(name)
    const updated = await playlistApi.addItem(created.id, item)
    playlists.value = [summarizeFromDetail(updated), ...playlists.value]
    playlistsLoaded.value = true
    newPlaylistName.value = ''
    showNewPlaylist.value = false
    playlistMenuOpen.value = false
    toast.success(`已新建「${updated.name}」并加入当前作品`)
  } catch (e) {
    toast.error(getApiErrorMessage(e, '新建播放列表失败'))
  } finally {
    creatingPlaylist.value = false
  }
}

/* ------------------------------- 下载 ------------------------------- */
async function startDownload(quality: string, force = false) {
  if (downloadBusy.value) return
  downloadBusy.value = quality
  try {
    const record = await downloads.startDownload(videoId.value, quality, force)
    downloadMenuOpen.value = false
    if (record.status === 'completed') {
      toast.info('该视频已下载完成，可直接播放本地文件')
    } else if (record.status === 'downloading' || record.status === 'queued') {
      toast.success(`已加入下载队列（${qualityLabel(record.quality || quality)}）`)
    } else {
      toast.info('任务已存在')
    }
  } catch (e) {
    toast.error(getApiErrorMessage(e, '创建下载任务失败'))
  } finally {
    downloadBusy.value = ''
  }
}

function onDocumentClick(event: MouseEvent) {
  const target = event.target as Node
  if (downloadMenuOpen.value) {
    const box = downloadBoxRef.value
    if (box && !box.contains(target)) downloadMenuOpen.value = false
  }
  if (seriesMenuOpen.value) {
    const box = seriesBoxRef.value
    if (box && !box.contains(target)) seriesMenuOpen.value = false
  }
  if (playlistMenuOpen.value) {
    const box = playlistBoxRef.value
    if (box && !box.contains(target)) playlistMenuOpen.value = false
  }
}

async function copyLink() {
  const url = `${window.location.origin}/video/${videoId.value}`
  try {
    await navigator.clipboard.writeText(url)
    toast.success('链接已复制到剪贴板')
  } catch {
    toast.error('复制失败，请手动复制地址栏链接')
  }
}

function onWindowStorage(event: StorageEvent) {
  if (sessionQueue.value || event.key !== AUTOPLAY_STORAGE_KEY) return
  const next = loadAutoplayPrefs()
  autoplayPrefs.autoplay = next.autoplay
  autoplayPrefs.loopMode = next.loopMode
  autoplayPrefs.skipWatched = next.skipWatched
}

onMounted(() => {
  document.addEventListener('click', onDocumentClick)
  window.addEventListener('storage', onWindowStorage)
})
onBeforeUnmount(() => {
  document.removeEventListener('click', onDocumentClick)
  window.removeEventListener('storage', onWindowStorage)
  seq++
  controller?.abort()
  if (noticeTimer) window.clearTimeout(noticeTimer)
  clearUpNext()
})
</script>

<template>
  <div class="page video-page">
    <div class="container">
      <div class="video-topbar">
        <button type="button" class="btn btn--ghost btn--sm" @click="router.back()">
          <AppIcon name="chevron-left" :size="15" />返回
        </button>
        <span v-if="isLocal" class="badge badge--success"><AppIcon name="hard-drive" :size="12" />正在播放本地文件</span>
        <RemotePair
          :media="playerRef?.videoEl" :video="detail?.video_id || ''" :title="detail?.title || ''"
          :prev="canPrevManual" :next="canNextManual" :blocked="playbackBlocked"
          @step="goManual" @play="requestPlay" @seek="clearUpNext(); playerRef?.seekTo($event)"
        />
      </div>

      <section class="video-stage" :data-video-id="videoId">
        <!-- 加载骨架 -->
        <div v-if="loading" class="video-skeleton" aria-hidden="true">
          <div class="skeleton video-skeleton__player"></div>
          <div class="skeleton" style="width: 62%; height: 26px; margin-top: 22px"></div>
          <div class="skeleton" style="width: 38%; height: 15px; margin-top: 12px"></div>
          <div class="skeleton" style="width: 100%; height: 46px; margin-top: 22px; border-radius: 18px"></div>
          <div class="skeleton" style="width: 100%; height: 120px; margin-top: 16px; border-radius: 18px"></div>
        </div>

        <ErrorState
          v-else-if="error"
          :title="errorStatus === 404 ? '视频不存在' : '视频加载失败'"
          :message="error"
          :hint="isLocal || errorStatus === 404 ? '' : '目标站点可能暂时不可达，或被 Cloudflare 拦截。可以在设置页配置代理 / CF Bypass 服务后重试。'"
          @retry="load"
        >
          <router-link v-if="isLocal" to="/downloads" class="btn btn--ghost">下载管理</router-link>
          <router-link v-else-if="errorStatus === 404" to="/" class="btn btn--ghost">返回首页</router-link>
        </ErrorState>

        <template v-else-if="detail">
          <!-- 播放器 -->
          <ErrorState v-if="!streams.length" title="没有可用的播放源"
            message="详情页未提供可识别的视频地址，请稍后重试。" @retry="load" />
          <VideoPlayer
            v-else-if="resumeResolved"
            ref="playerRef"
            :streams="streams"
            :default-quality="detail.default_quality"
            :poster="detail.cover_url"
            :title="detail.title"
            :resume-time="resumeTime"
            :video-id="videoId"
            :series-title="detail.series_title || ''"
            :has-prev="canPrevManual"
            :has-next="canNextManual"
            :temporary-queue="!!sessionQueue"
            :queue-title="queueTitle"
            :queue-position="queuePositionText"
            :autoplay-enabled="autoplayPrefs.autoplay"
            :loop-mode="autoplayPrefs.loopMode"
            :skip-watched="autoplayPrefs.skipWatched"
            :queue-entries="hasQueueNavigation ? queueDisplayEntries : []"
            @progress="onProgress"
            @ended="onEnded"
            @resumed="onResumed"
            @fallback="onQualityFallback"
            @prev="goManual(-1)"
            @next="goManual(1)"
            @update:autoplay="autoplayPrefs.autoplay = $event"
            @update:loop-mode="autoplayPrefs.loopMode = $event"
            @update:skip-watched="autoplayPrefs.skipWatched = $event"
            @select-queue="navigateToVideo"
          />
          <div v-else class="video-stage__placeholder">
            <span class="spinner"></span>
            <span>正在准备播放器…</span>
          </div>

          <transition name="fade">
            <div v-if="resumedNotice !== null" class="resume-tip">
              <AppIcon name="clock" :size="14" />
              <span>已从 {{ formatClock(resumedNotice) }} 继续播放</span>
              <button type="button" @click="restartFromBeginning">从头播放</button>
            </div>
          </transition>

          <!-- 自动连播下一集 / 待播卡片 -->
          <transition name="fade">
            <div v-if="upNext" class="up-next" role="dialog" aria-label="即将播放下一集">
              <div class="up-next__card">
                <span class="up-next__eyebrow">
                  <AppIcon name="skip-forward" :size="13" />{{ isLocal ? '本地播放 · 下一部' : sessionQueue ? '选播队列 · 下一部' : laterQueue ? '稍后观看 · 下一部' : hasPlaylistQueue ? '播放列表 · 下一部' : '系列作品 · 下一集' }}
                </span>
                <p class="up-next__title">{{ upNext.title }}</p>
                <p v-if="upNextSkipped > 0" class="up-next__skipped">
                  <AppIcon name="check" :size="12" />已自动跳过 {{ upNextSkipped }} 部已看完作品
                </p>
                <p class="up-next__count" :class="{ 'is-static': !upNextAuto }">
                  {{ upNextAuto ? `${upNextCountdown} 秒后自动播放` : '自动连播已关闭，可手动播放下一部' }}
                </p>
                <div class="up-next__actions">
                  <button type="button" class="btn btn--primary btn--sm" @click="playUpNextNow">
                    <AppIcon name="play" :size="13" />立即播放
                  </button>
                  <button v-if="upNextAuto" type="button" class="btn btn--sm up-next__cancel" @click="clearUpNext">取消</button>
                  <button v-else type="button" class="btn btn--sm up-next__cancel" @click="enableAndPlayUpNext">
                    <AppIcon name="repeat" :size="13" />开启倒计时连播
                  </button>
                </div>
              </div>
            </div>
          </transition>
        </template>
      </section>

      <template v-if="detail">
        <!-- 窄屏字幕/跳过面板停靠区（桌面端面板在播放器内弹出，此处保持为空） -->
        <div id="player-panel-dock" class="player-panel-dock"></div>

        <!-- 播放器工具条：触屏 / 鼠标可一键打开字幕、跳过与快捷键面板 -->
        <div class="player-assist card">
          <div class="player-assist__buttons">
            <button
              type="button"
              class="btn btn--ghost btn--sm"
              :disabled="loading || !detail"
              @click.stop="playerRef?.togglePanel('subtitle')"
            >
              <AppIcon name="subtitles" :size="15" />字幕与样式
              <kbd class="player-assist__kbd">S</kbd>
            </button>
            <button
              type="button"
              class="btn btn--ghost btn--sm"
              :disabled="loading || !detail"
              @click.stop="playerRef?.togglePanel('skip')"
            >
              <AppIcon name="skip-forward" :size="15" />步长与跳过
              <kbd class="player-assist__kbd">I</kbd>
            </button>
            <button
              type="button"
              class="btn btn--ghost btn--sm"
              :disabled="loading || !detail"
              @click.stop="playerRef?.togglePanel('queue')"
            >
              <AppIcon name="repeat" :size="15" />连播与队列
              <kbd class="player-assist__kbd">U</kbd>
            </button>
            <button
              type="button"
              class="btn btn--ghost btn--sm"
              :disabled="loading || !detail"
              @click.stop="playerRef?.togglePanel('shortcuts')"
            >
              <AppIcon name="keyboard" :size="15" />键盘快捷键
              <kbd class="player-assist__kbd">?</kbd>
            </button>
          </div>
          <p class="player-assist__hint">
            按 N / P 切换下一部 / 上一部；连播支持顺序、列表循环、单集循环、随机连播与跳过已看完
          </p>
        </div>

        <p v-if="queueExpired" class="queue-panel__empty">
          临时队列已失效，请重新勾选作品
        </p>
        <section v-if="hasPlaylistQueue" class="queue-panel card" aria-label="当前播放列表队列">
          <div class="queue-panel__head">
            <div class="queue-panel__title">
              <AppIcon name="playlist" :size="16" />
              <strong>{{ queueTitle }}</strong>
              <span class="badge">{{ queueItems.length }} 部</span>
              <span v-if="queuePositionText" class="queue-panel__pos">{{ queuePositionText }}</span>
            </div>
            <router-link v-if="isLocal" to="/downloads" class="queue-panel__link">
              下载管理<AppIcon name="chevron-right" :size="13" />
            </router-link>
            <router-link v-else-if="laterQueue" to="/library?tab=watch-later" class="queue-panel__link">
              稍后观看<AppIcon name="chevron-right" :size="13" />
            </router-link>
            <router-link v-else-if="playlistId" :to="{ path: '/playlist/' + playlistId }" class="queue-panel__link">
              管理合集<AppIcon name="chevron-right" :size="13" />
            </router-link>
          </div>

          <div class="queue-panel__controls">
            <div class="queue-panel__nav">
              <button type="button" class="btn btn--ghost btn--sm" :disabled="!canPrevManual" @click="goManual(-1)">
                <AppIcon name="skip-back" :size="14" />上一部
              </button>
              <button type="button" class="btn btn--ghost btn--sm" :disabled="!canNextManual" @click="goManual(1)">
                <AppIcon name="skip-forward" :size="14" />下一部
              </button>
            </div>

            <label class="queue-toggle" :class="{ 'is-on': autoplayPrefs.autoplay }" title="播完后是否自动连播下一部">
              <input v-model="autoplayPrefs.autoplay" type="checkbox" />自动连播
            </label>

            <select v-model="autoplayPrefs.loopMode" class="input queue-select" aria-label="连播模式" title="连播模式">
              <option v-for="opt in LOOP_MODE_OPTIONS" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
            </select>

            <label
              class="queue-toggle"
              :class="{ 'is-on': autoplayPrefs.skipWatched }"
              title="自动连播时跳过已看完的作品（手动切集不跳过）"
            >
              <input v-model="autoplayPrefs.skipWatched" type="checkbox" />跳过已看完
            </label>
          </div>

          <p v-if="!queueItems.length" class="queue-panel__empty">该播放列表暂无条目。</p>
          <p v-else-if="currentQueueIndex === -1" class="queue-panel__empty">
            当前作品不在该播放列表中；播完或点击下一部将从列表开始处连播。
          </p>
          <div v-else ref="queueTrackRef" class="queue-track hide-scrollbar">
            <router-link
              v-for="(item, idx) in queueDisplayEntries"
              :key="item.video_id"
              :to="{ path: `/video/${item.video_id}`, query: nextQuery() }"
              class="queue-item"
              :class="{ 'is-current': item.video_id === videoId, 'is-watched': item.watched }"
              @click="clearUpNext"
            >
              <span class="queue-item__thumb">
                <SmartImage :src="item.cover_url" :alt="item.title" />
                <span class="queue-item__idx">
                  <AppIcon v-if="item.video_id === videoId" name="play" :size="11" />
                  <template v-else>{{ idx + 1 }}</template>
                </span>
                <span v-if="item.watched" class="queue-item__done">
                  <AppIcon name="check" :size="10" />已看完
                </span>
                <i v-if="item.percent > 0" class="queue-item__bar">
                  <b :style="{ width: item.percent + '%' }"></b>
                </i>
              </span>
              <span class="queue-item__title">{{ item.title || item.video_id }}</span>
            </router-link>
          </div>
        </section>

        <!-- 标题与操作 -->
        <section class="video-head card">
          <div class="video-head__main">
            <h1 class="video-head__title">{{ detail.title }}</h1>
            <p v-if="detail.subtitle" class="video-head__subtitle">{{ detail.subtitle }}</p>
            <div class="video-head__meta">
              <span v-if="detail.view_count"><AppIcon name="eye" :size="14" />{{ formatViews(detail.view_count) }} 次观看</span>
              <span v-if="detail.like_rate"><AppIcon name="thumbs-up" :size="14" />好评 {{ detail.like_rate }}</span>
              <span v-if="detail.duration"><AppIcon name="clock" :size="14" />{{ detail.duration }}</span>
              <span v-if="detail.upload_date"><AppIcon name="calendar" :size="14" />{{ detail.upload_date }}</span>
              <router-link v-if="studioLink" :to="studioLink" class="video-head__link">
                <AppIcon name="user" :size="14" />{{ detail.studio?.name }}
              </router-link>
              <router-link v-if="typeLink" :to="typeLink" class="video-head__link">
                <AppIcon name="tag" :size="14" />{{ detail.video_type?.name }}
              </router-link>
            </div>
          </div>

          <div class="video-head__actions">
            <button
              type="button"
              class="btn"
              :class="favorited ? 'btn--primary' : 'btn--ghost'"
              :disabled="actionBusy || !resumeResolved"
              @click="toggleLibraryItem('fav')"
            >
              <AppIcon name="heart" :size="16" :stroke-width="favorited ? 0 : 1.8" :style="favorited ? { fill: 'currentColor' } : undefined" />
              {{ favorited ? '已收藏' : '收藏' }}
            </button>

            <button
              type="button"
              class="btn"
              :aria-pressed="watchLater"
              :title="watchLater ? '取消稍后观看' : '加入稍后观看'"
              :class="watchLater ? 'btn--soft' : 'btn--ghost'"
              :disabled="actionBusy || !resumeResolved"
              @click="toggleLibraryItem('later')"
            >
              <AppIcon name="bookmark" :size="16" />{{ watchLater ? '已加入稍后观看' : '稍后观看' }}
            </button>

            <div ref="playlistBoxRef" class="download-box">
              <button type="button" class="btn btn--ghost" @click="togglePlaylistMenu">
                <AppIcon name="playlist-plus" :size="16" />加入播放列表
                <AppIcon name="chevron-down" :size="14" />
              </button>
              <transition name="fade">
                <div v-if="playlistMenuOpen" class="download-menu playlist-menu card">
                  <p class="download-menu__title">加入播放列表</p>
                  <p v-if="!playlists.length" class="playlist-menu__empty">还没有播放列表，在下方新建一个并加入当前作品。</p>
                  <button
                    v-for="item in playlists"
                    :key="item.id"
                    type="button"
                    class="download-menu__item"
                    :disabled="playlistBusyId !== null"
                    @click="addToPlaylist(item)"
                  >
                    <span class="playlist-menu__name"><AppIcon name="playlist" :size="14" />{{ item.name }}</span>
                    <span class="download-menu__sub">{{ item.item_count }} 部</span>
                  </button>

                  <form v-if="showNewPlaylist" class="playlist-menu__form" @submit.prevent="createAndAddPlaylist">
                    <input
                      v-model="newPlaylistName"
                      class="input playlist-menu__input"
                      type="text"
                      maxlength="60"
                      placeholder="新播放列表名称"
                    />
                    <div class="playlist-menu__form-actions">
                      <button type="submit" class="btn btn--primary btn--xs" :disabled="creatingPlaylist">
                        <span v-if="creatingPlaylist" class="spinner" style="width: 11px; height: 11px"></span>
                        <AppIcon v-else name="check" :size="13" />创建并加入
                      </button>
                      <button type="button" class="btn btn--ghost btn--xs" :disabled="creatingPlaylist" @click="showNewPlaylist = false">
                        取消
                      </button>
                    </div>
                  </form>
                  <button
                    v-else
                    type="button"
                    class="download-menu__item download-menu__item--force"
                    @click="showNewPlaylist = true; newPlaylistName = ''"
                  >
                    <span class="playlist-menu__name"><AppIcon name="plus" :size="14" />新建播放列表</span>
                    <span class="download-menu__sub">并加入</span>
                  </button>
                </div>
              </transition>
            </div>

            <div v-if="!isLocal" ref="downloadBoxRef" class="download-box">
              <button type="button" class="btn btn--soft" :disabled="downloadBusy !== ''" @click="downloadMenuOpen = !downloadMenuOpen">
                <span v-if="downloadBusy" class="spinner" style="width: 15px; height: 15px"></span>
                <AppIcon v-else name="download" :size="16" />下载
                <AppIcon name="chevron-down" :size="14" />
              </button>
              <transition name="fade">
                <div v-if="downloadMenuOpen" class="download-menu card">
                  <p class="download-menu__title">选择下载清晰度</p>
                  <button
                    v-for="stream in isLocal ? [] : detail.streams"
                    :key="stream.quality"
                    type="button"
                    class="download-menu__item"
                    :disabled="downloadBusy !== ''"
                    @click="startDownload(stream.quality)"
                  >
                    <span class="download-menu__quality">{{ qualityLabel(stream.quality) }}</span>
                    <span class="download-menu__sub">{{ stream.quality === detail.default_quality ? '推荐' : 'MP4' }}</span>
                  </button>
                  <p v-if="!isLocal && !detail.streams.length" class="download-menu__empty">没有可用的清晰度</p>
                  <button
                    v-if="downloadRecord && !isLocal"
                    type="button"
                    class="download-menu__item download-menu__item--force"
                    :disabled="downloadBusy !== ''"
                    @click="startDownload(downloadRecord.quality || detail.default_quality, true)"
                  >
                    <span class="download-menu__quality">重新下载</span>
                    <span class="download-menu__sub">覆盖现有任务</span>
                  </button>
                </div>
              </transition>
            </div>

            <ExternalPlayerButton
              :video-id="videoId"
              :title="detail.title"
              :qualities="isLocal ? [] : detail.streams.map((s) => s.quality)"
              :current-quality="playerRef?.quality || detail.default_quality"
              :default-quality="detail.default_quality"
              :position="latestPosition"
              :get-position="() => playerRef?.getCurrentTime?.() ?? latestPosition"
              :is-local="isLocal"
            />

            <router-link
              v-if="downloadRecord"
              to="/downloads"
              class="btn btn--ghost download-state"
              :class="`is-${downloadRecord.status}`"
            >
              <span v-if="downloadRecord.status === 'downloading'" class="spinner" style="width: 14px; height: 14px"></span>
              <AppIcon
                v-else
                :name="downloadRecord.status === 'completed' ? 'check' : downloadRecord.status === 'failed' ? 'alert-circle' : 'download'"
                :size="15"
              />
              {{ downloadStateText }}
            </router-link>

            <button type="button" class="btn btn--ghost btn--icon" title="复制视频链接" aria-label="复制视频链接" @click="copyLink">
              <AppIcon name="link" :size="16" />
            </button>
          </div>
        </section>

        <!-- 标签与简介 -->
        <section class="video-info card">
          <div v-if="detail.tags.length" class="video-tags">
            <router-link
              v-for="tag in detail.tags"
              :key="tag.name"
              :to="tag.query ? { path: '/search', query: siteQueryToRoute(tag.query) } : { path: '/search', query: { q: tag.name } }"
              class="chip"
            >
              <AppIcon name="tag" :size="13" />{{ tag.name }}
            </router-link>
          </div>
          <div v-if="detail.description" class="video-desc">
            <p :class="{ 'is-clamped': !descriptionExpanded }">{{ detail.description }}</p>
            <button v-if="detail.description.length > 90" type="button" class="video-desc__toggle" @click="descriptionExpanded = !descriptionExpanded">
              {{ descriptionExpanded ? '收起' : '展开全部' }}
              <AppIcon :name="descriptionExpanded ? 'chevron-up' : 'chevron-down'" :size="14" />
            </button>
          </div>
          <p v-if="!detail.tags.length && !detail.description" class="video-info__empty">该作品暂无简介与标签</p>
        </section>

        <!-- 系列作品 -->
        <section v-if="detail.series_videos.length && !isLocal" class="video-series">
          <div class="section-head">
            <h2>{{ detail.series_title || '系列作品' }}</h2>
            <div class="series-head__tools">
              <span class="badge">{{ detail.series_videos.length }} 部</span>
              <div ref="seriesBoxRef" class="download-box">
                <button type="button" class="btn btn--ghost btn--sm" :disabled="seriesBusy" @click="seriesMenuOpen = !seriesMenuOpen">
                  <span v-if="seriesBusy" class="spinner" style="width: 13px; height: 13px"></span>
                  <AppIcon v-else name="download" :size="14" />下载本系列
                  <AppIcon name="chevron-down" :size="13" />
                </button>
                <transition name="fade">
                  <div v-if="seriesMenuOpen" class="download-menu card">
                    <p class="download-menu__title">选择清晰度，批量加入队列</p>
                    <button
                      v-for="stream in detail.streams"
                      :key="stream.quality"
                      type="button"
                      class="download-menu__item"
                      :disabled="seriesBusy"
                      @click="startSeriesDownload(stream.quality)"
                    >
                      <span class="download-menu__quality">{{ qualityLabel(stream.quality) }}</span>
                      <span class="download-menu__sub">{{ detail.series_videos.length }} 个任务</span>
                    </button>
                    <p v-if="!detail.streams.length" class="download-menu__empty">没有可用的清晰度</p>
                  </div>
                </transition>
              </div>
            </div>
          </div>
          <div class="series-track hide-scrollbar">
            <router-link
              v-for="item in detail.series_videos"
              :key="item.video_id"
              :to="`/video/${item.video_id}`"
              class="series-item"
              :class="{ 'is-current': item.video_id === detail.video_id }"
            >
              <span class="series-item__thumb">
                <SmartImage :src="item.cover_url" :alt="item.title" />
                <span v-if="item.duration" class="series-item__duration">{{ item.duration }}</span>
                <span v-if="item.video_id === detail.video_id" class="series-item__now">
                  <AppIcon name="play" :size="11" />播放中
                </span>
                <span v-else-if="seriesWatched(item.video_id)" class="series-item__done">
                  <AppIcon name="check" :size="10" />已看完
                </span>
                <i v-if="seriesPercent(item.video_id) > 0" class="series-item__bar">
                  <b :style="{ width: seriesPercent(item.video_id) + '%' }"></b>
                </i>
              </span>
              <span class="series-item__title">{{ item.title }}</span>
            </router-link>
          </div>
        </section>

        <!-- 相关推荐 -->
        <section v-if="detail.related_videos.length && !isLocal" class="video-related">
          <div class="section-head">
            <h2>相关推荐</h2>
          </div>
          <div class="video-grid">
            <VideoCard v-for="item in detail.related_videos" :key="item.video_id" :video="item" />
          </div>
        </section>

        <!-- 评论 -->
        <CommentSection v-if="!isLocal" :video-id="detail.video_id" />
      </template>
    </div>
  </div>
</template>

<style scoped>
.video-topbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
}

.video-skeleton__player {
  aspect-ratio: 16 / 9;
  border-radius: 18px;
}

.video-stage {
  position: relative;
  --player-limit: max(180px, calc(100dvh - var(--header-height) - 100px));
}

@media (max-width: 760px) {
  .video-stage {
    --player-limit: max(160px, calc(100dvh - var(--header-height) - var(--tabbar-height) - 86px - env(safe-area-inset-bottom)));
  }
}

.video-stage__placeholder, .video-skeleton__player { max-height: var(--player-limit); }

.video-stage:is(:fullscreen, .plyr--fullscreen-fallback) {
  width: 100%;
  height: 100%;
  background: #000;
  overflow: hidden;
}

.video-stage:is(:fullscreen, .plyr--fullscreen-fallback) :deep(.player-shell),
.video-stage:is(:fullscreen, .plyr--fullscreen-fallback) .video-stage__placeholder {
  height: 100%;
  max-height: none;
  aspect-ratio: auto;
  border-radius: 0;
}

.video-stage:is(:fullscreen, .plyr--fullscreen-fallback) :deep(.icon--exit-fullscreen) { display: block; }
.video-stage:is(:fullscreen, .plyr--fullscreen-fallback) :deep(.icon--exit-fullscreen + svg) { display: none; }

.video-stage__placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  aspect-ratio: 16 / 9;
  border-radius: 18px;
  background: #000;
  color: rgba(255, 255, 255, 0.72);
  font-size: 13px;
}

.resume-tip {
  position: absolute;
  left: 16px;
  bottom: 64px;
  z-index: 6;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px 8px 14px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: var(--radius-pill);
  background: rgba(12, 12, 18, 0.82);
  color: #fff;
  font-size: 13px;
  backdrop-filter: blur(10px);
  box-shadow: var(--shadow-card);
}

.resume-tip button {
  padding: 4px 10px;
  border: none;
  border-radius: var(--radius-pill);
  background: var(--accent);
  color: #fff;
  font-family: inherit;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
  transition: filter var(--transition-fast);
}

.resume-tip button:hover {
  filter: brightness(1.1);
}

.video-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  margin-top: 18px;
  padding: 20px 22px;
}

.video-head__main {
  min-width: 0;
  flex: 1;
}

.video-head__title {
  font-size: clamp(19px, 2.4vw, 25px);
  font-weight: 800;
  line-height: 1.3;
  letter-spacing: -0.01em;
  word-break: break-word;
}

.video-head__subtitle {
  margin-top: 6px;
  color: var(--text-muted);
  font-size: 14px;
}

.player-panel-dock:empty {
  display: none;
}

.player-assist {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  margin-top: 10px;
  padding: 9px 14px;
  border-radius: 14px;
}

.player-assist__buttons {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.player-assist__kbd {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 4px;
  border: 1px solid var(--border-strong);
  border-radius: 4px;
  background: var(--surface-2);
  color: var(--text-faint);
  font-family: var(--font-mono);
  font-size: 10.5px;
  font-weight: 700;
}

.player-assist__hint {
  color: var(--text-faint);
  font-size: 11.5px;
  line-height: 1.55;
}

@media (max-width: 760px) {
  .player-assist {
    padding: 10px 12px;
  }
  .player-assist__buttons {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    width: 100%;
    gap: 6px;
  }
  .player-assist__buttons .btn {
    width: 100%;
    justify-content: center;
    padding: 0 8px;
    font-size: 12px;
  }
  .player-assist__kbd {
    display: none;
  }
}

.video-head__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 16px;
  margin-top: 12px;
  color: var(--text-faint);
  font-size: 13px;
}

.video-head__meta > span,
.video-head__link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.video-head__link {
  color: var(--text-muted);
  font-weight: 600;
  transition: color var(--transition-fast);
}

.video-head__link:hover {
  color: var(--accent);
}

.video-head__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex: none;
  max-width: 420px;
}

.download-box {
  position: relative;
}

.download-menu {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 30;
  width: 208px;
  padding: 8px;
  background: var(--surface);
  box-shadow: var(--shadow-pop);
  border-color: var(--border-strong);
}

.download-menu__title {
  padding: 4px 10px 8px;
  color: var(--text-faint);
  font-size: 12px;
  font-weight: 600;
}

.download-menu__item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
  padding: 9px 10px;
  border: none;
  border-radius: 10px;
  background: transparent;
  color: var(--text);
  font-family: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color var(--transition-fast), color var(--transition-fast);
}

.download-menu__item:hover:not(:disabled) {
  background: var(--accent-soft);
  color: var(--accent);
}

.download-menu__item:disabled {
  opacity: 0.55;
  cursor: wait;
}

.download-menu__sub {
  color: var(--text-faint);
  font-size: 11px;
  font-weight: 500;
}

.download-menu__item--force {
  margin-top: 4px;
  border-top: 1px solid var(--border);
  border-radius: 0 0 10px 10px;
  color: var(--text-muted);
}

.download-menu__empty {
  padding: 8px 10px;
  color: var(--text-faint);
  font-size: 12px;
}

.playlist-menu {
  width: 252px;
  max-height: 360px;
  overflow-y: auto;
}

.playlist-menu__name {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.playlist-menu__empty {
  padding: 6px 10px 8px;
  color: var(--text-faint);
  font-size: 12px;
  line-height: 1.6;
}

.playlist-menu__form {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 4px;
  padding: 8px 6px 4px;
  border-top: 1px solid var(--border);
}

.playlist-menu__input {
  height: 34px;
  font-size: 13px;
}

.playlist-menu__form-actions {
  display: flex;
  gap: 6px;
}

.download-state.is-completed {
  color: var(--success);
  border-color: rgba(52, 211, 153, 0.35);
}

.download-state.is-downloading,
.download-state.is-queued {
  color: var(--accent);
  border-color: var(--accent);
  background: var(--accent-soft);
}

.download-state.is-failed {
  color: var(--danger);
  border-color: rgba(248, 113, 113, 0.35);
}

.video-info {
  display: flex;
  flex-direction: column;
  gap: 14px;
  margin-top: 14px;
  padding: 18px 22px;
}

.video-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.video-tags .chip {
  height: 32px;
  padding: 0 12px;
  font-size: 13px;
}

.video-desc p {
  color: var(--text-muted);
  font-size: 14px;
  line-height: 1.85;
  white-space: pre-line;
  word-break: break-word;
}

.video-desc p.is-clamped {
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.video-desc__toggle {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-top: 6px;
  padding: 2px 0;
  border: none;
  background: transparent;
  color: var(--accent);
  font-family: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.video-info__empty {
  color: var(--text-faint);
  font-size: 13px;
}

.video-series,
.video-related {
  margin-top: 30px;
}

.series-track {
  display: flex;
  gap: 14px;
  overflow-x: auto;
  padding: 4px 2px 10px;
}

.series-item {
  flex: 0 0 184px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 8px;
  border: 1px solid transparent;
  border-radius: 14px;
  background: var(--surface);
  transition: border-color var(--transition-fast), transform var(--transition-base), background-color var(--transition-fast);
}

.series-item:hover {
  transform: translateY(-3px);
  background: var(--surface-2);
}

.series-item.is-current {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.series-item__thumb {
  position: relative;
  display: block;
  aspect-ratio: 16 / 9;
  border-radius: 10px;
  overflow: hidden;
  background: var(--surface-2);
}

.series-item__duration {
  position: absolute;
  right: 6px;
  bottom: 6px;
  padding: 1px 6px;
  border-radius: 6px;
  background: rgba(8, 8, 14, 0.72);
  color: #fff;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.5;
}

.series-item__now {
  position: absolute;
  left: 6px;
  top: 6px;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 7px;
  border-radius: 6px;
  background: var(--accent);
  color: #fff;
  font-size: 11px;
  font-weight: 700;
  line-height: 1.5;
}

.series-item__title {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.45;
  color: var(--text);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  min-height: 2.9em;
  padding: 0 2px 2px;
}

.series-head__tools {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: none;
}

.series-item__done {
  position: absolute;
  top: 6px;
  right: 6px;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 6px;
  border-radius: 6px;
  background: rgba(16, 122, 87, 0.88);
  color: #fff;
  font-size: 10.5px;
  font-weight: 700;
}

.series-item__bar {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  height: 3px;
  background: rgba(255, 255, 255, 0.2);
}

.series-item__bar b {
  display: block;
  height: 100%;
  background: var(--accent);
}

/* 播放列表队列卡片 */
.queue-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 10px;
  padding: 13px 16px 14px;
  border-radius: 14px;
}

.queue-panel__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.queue-panel__title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  color: var(--text);
  font-size: 14px;
}

.queue-panel__title > .app-icon {
  color: var(--accent);
  flex: none;
}

.queue-panel__title strong {
  max-width: 360px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.queue-panel__pos {
  color: var(--text-faint);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.queue-panel__link {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  color: var(--accent);
  font-size: 12px;
  font-weight: 600;
}

.queue-panel__controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.queue-panel__nav {
  display: inline-flex;
  gap: 4px;
}

.queue-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 11px;
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  background: var(--control-bg);
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  user-select: none;
  transition: border-color var(--transition-fast), color var(--transition-fast), background-color var(--transition-fast);
}

.queue-toggle input {
  accent-color: var(--accent);
  margin: 0;
}

.queue-toggle.is-on {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
}

.queue-select {
  width: auto;
  height: 32px;
  padding: 0 28px 0 10px;
  border-radius: var(--radius-pill);
  font-size: 12px;
  font-weight: 600;
}

.queue-panel__empty {
  color: var(--text-faint);
  font-size: 12px;
}

.queue-track {
  display: flex;
  gap: 10px;
  overflow-x: auto;
  padding: 2px 1px 6px;
}

.queue-item {
  flex: 0 0 168px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 6px;
  border: 1px solid transparent;
  border-radius: 12px;
  background: var(--surface-2);
  transition: border-color var(--transition-fast), background-color var(--transition-fast);
}

.queue-item:hover {
  border-color: var(--border-strong);
}

.queue-item.is-current {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.queue-item__thumb {
  position: relative;
  display: block;
  aspect-ratio: 16 / 9;
  border-radius: 8px;
  overflow: hidden;
  background: var(--surface-3);
}

.queue-item__idx {
  position: absolute;
  top: 5px;
  left: 5px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 19px;
  padding: 0 5px;
  border-radius: 5px;
  background: rgba(8, 8, 14, 0.78);
  color: #fff;
  font-size: 10.5px;
  font-weight: 700;
}

.queue-item.is-current .queue-item__idx {
  background: var(--accent);
}

.queue-item__done {
  position: absolute;
  top: 5px;
  right: 5px;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 1px 5px;
  border-radius: 5px;
  background: rgba(16, 122, 87, 0.88);
  color: #fff;
  font-size: 10px;
  font-weight: 700;
}

.queue-item__bar {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  height: 3px;
  background: rgba(255, 255, 255, 0.2);
}

.queue-item__bar b {
  display: block;
  height: 100%;
  background: var(--accent);
}

.queue-item__title {
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--text);
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  min-height: 2.8em;
}

.up-next__skipped {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  border-radius: var(--radius-pill);
  background: rgba(52, 211, 153, 0.14);
  color: #6ee7b7;
  font-size: 12px;
  font-weight: 600;
}

.up-next__count.is-static {
  color: #ffd7a3;
}

.up-next {
  position: absolute;
  inset: 0;
  z-index: 50;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 18px;
  border-radius: 18px;
  background: rgba(6, 6, 10, 0.76);
  backdrop-filter: blur(8px);
}

.up-next__card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  width: min(430px, 100%);
  max-height: 100%;
  overflow: auto;
  padding: 22px 24px;
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 18px;
  background: rgba(18, 18, 26, 0.94);
  color: #fff;
  text-align: center;
  box-shadow: var(--shadow-pop);
}

.up-next__eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: #ffd7a3;
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.16em;
}

.up-next__title {
  font-size: 17px;
  font-weight: 700;
  line-height: 1.45;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.up-next__count {
  color: rgba(255, 255, 255, 0.7);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

.up-next__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
}

.up-next__cancel {
  background: rgba(255, 255, 255, 0.12);
  border-color: rgba(255, 255, 255, 0.2);
  color: #fff;
}

.up-next__cancel:hover {
  background: rgba(255, 255, 255, 0.22);
  border-color: rgba(255, 255, 255, 0.32);
}

@media (max-width: 900px) {
  .video-head {
    flex-direction: column;
  }
  .series-head__tools {
    gap: 6px;
  }
  .video-head__actions {
    justify-content: flex-start;
    max-width: none;
  }
}

@media (max-width: 760px), (max-height: 480px) {
  .up-next { padding: 4px; }
  .up-next__card { padding: 8px; gap: 4px; }
  .up-next__title { font-size: 14px; flex-shrink: 0; }
  .up-next__actions { flex-wrap: wrap; justify-content: center; margin-top: 0; }
}

@media (max-width: 760px) {
  .video-head,
  .video-info {
    padding: 16px;
    margin-top: 12px;
  }
  .video-head__actions {
    gap: 6px;
  }
  .video-head__actions .btn {
    height: 36px;
    padding: 0 13px;
    font-size: 13px;
  }
  .resume-tip {
    left: 10px;
    bottom: 54px;
    font-size: 12px;
  }
  .series-item {
    flex-basis: 156px;
  }
  .video-series,
  .video-related {
    margin-top: 22px;
  }
}
</style>
