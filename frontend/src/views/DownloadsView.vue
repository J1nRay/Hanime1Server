<script setup lang="ts">
import { confirmAction } from '@/components/ConfirmDialog.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { downloadApi, localDesktop, systemApi } from '@/api'
import { localItem } from '@/utils/autoplay'
import { groupDownloads, useDownloadsStore } from '@/stores/downloads'
import { useToast } from '@/stores/toast'
import { ApiError, getApiErrorMessage } from '@/api/http'
import type { DownloadActionName, DownloadBatchAction, DownloadRecord, DownloadStatus, SystemStats } from '@/types'
import { formatBytes, formatEta, formatSpeed, qualityLabel, relativeTime } from '@/utils/format'
import AppIcon from '@/components/AppIcon.vue'
import SmartImage from '@/components/SmartImage.vue'
import EmptyState from '@/components/EmptyState.vue'

type FilterKey = keyof ReturnType<typeof groupDownloads>

const store = useDownloadsStore()
// Android 内置服务也在 localhost，但不能调用桌面文件管理器。
const canOpenFolder = localDesktop && !/Android/i.test(navigator.userAgent)
const toast = useToast()
const router = useRouter()

const filter = ref<FilterKey>('all')
const busy = ref<Record<string, boolean>>({})
const batchBusy = ref<DownloadBatchAction | ''>('')
const stats = ref<SystemStats | null>(null)

const filters: Array<{ key: FilterKey; label: string }> = [
  { key: 'all', label: '全部' },
  { key: 'active', label: '进行中' },
  { key: 'completed', label: '已完成' },
  { key: 'failed', label: '失败' },
]

const STATUS_LABEL: Record<DownloadStatus, string> = {
  queued: '排队中',
  downloading: '下载中',
  paused: '已暂停',
  completed: '已完成',
  failed: '失败',
}

const query = ref('')
const keyword = computed(() => query.value.trim())
const groups = computed(() => groupDownloads(store.list, keyword.value))
const filtered = computed(() => groups.value[filter.value])

/* ------------------------------- 下载队列排序 ------------------------------- */
const queueList = computed<DownloadRecord[]>(() =>
  store.list
    .filter((record) => record.status === 'queued' || record.status === 'paused')
    .sort(
      (a, b) =>
        b.priority - a.priority ||
        (a.queue_order || 0) - (b.queue_order || 0) ||
        (a.created_at || '').localeCompare(b.created_at || ''),
    ),
)

const dragId = ref('')
const dragOverId = ref('')
const reordering = ref(false)

function resetDrag() {
  dragId.value = ''
  dragOverId.value = ''
}

function formatIndex(index: number) {
  return String(index + 1).padStart(2, '0')
}

function samePriorityPeers(record: DownloadRecord) {
  return queueList.value.filter((item) => item.priority === record.priority)
}

function canMove(record: DownloadRecord, delta: number) {
  const peers = samePriorityPeers(record)
  const index = peers.findIndex((item) => item.video_id === record.video_id)
  return index >= 0 && index + delta >= 0 && index + delta < peers.length
}

async function applyReorder(ids: string[]) {
  if (reordering.value || ids.length < 2) return
  reordering.value = true
  try {
    const result = await store.reorder(ids)
    if (!result.success) toast.error(result.message || '队列排序失败')
  } catch (e) {
    toast.error(getApiErrorMessage(e, '队列排序失败'))
  } finally {
    reordering.value = false
  }
}

async function moveInQueue(record: DownloadRecord, delta: number) {
  if (reordering.value || !canMove(record, delta)) return
  const peers = samePriorityPeers(record)
  const index = peers.findIndex((item) => item.video_id === record.video_id)
  const peer = peers[index + delta]
  const order = queueList.value.map((item) => item.video_id)
  const from = order.indexOf(record.video_id)
  const to = order.indexOf(peer.video_id)
  if (from < 0 || to < 0) return
  ;[order[from], order[to]] = [order[to], order[from]]
  await applyReorder(order)
}

function onDragStart(event: DragEvent, record: DownloadRecord) {
  if (reordering.value) {
    event.preventDefault()
    return
  }
  dragId.value = record.video_id
  dragOverId.value = ''
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = 'move'
    event.dataTransfer.setData('text/plain', record.video_id)
  }
}

function onDragOver(event: DragEvent, record: DownloadRecord) {
  if (!dragId.value || dragId.value === record.video_id) return
  const source = store.records[dragId.value]
  if (!source || source.priority !== record.priority) {
    if (dragOverId.value === record.video_id) dragOverId.value = ''
    return
  }
  event.preventDefault()
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
  dragOverId.value = record.video_id
}

function onDragLeave(record: DownloadRecord) {
  if (dragOverId.value === record.video_id) dragOverId.value = ''
}

function onDrop(event: DragEvent, target: DownloadRecord) {
  event.preventDefault()
  const sourceId = dragId.value
  const source = sourceId ? store.records[sourceId] : undefined
  if (!sourceId || !source || sourceId === target.video_id) {
    resetDrag()
    return
  }
  if (source.priority !== target.priority) {
    toast.info('只能在同一优先级内拖动排序')
    resetDrag()
    return
  }
  const originalOrder = queueList.value.map((item) => item.video_id)
  const fromIndex = originalOrder.indexOf(sourceId)
  const toIndex = originalOrder.indexOf(target.video_id)
  if (fromIndex < 0 || toIndex < 0) {
    resetDrag()
    return
  }
  const order = [...originalOrder]
  order.splice(fromIndex, 1)
  const targetIndex = order.indexOf(target.video_id)
  order.splice(fromIndex < toIndex ? targetIndex + 1 : targetIndex, 0, sourceId)
  resetDrag()
  void applyReorder(order)
}

const speedPillText = computed(() => {
  const info = stats.value?.speed_limit
  if (!info) return ''
  const base = info.effective_kb > 0 ? `当前限速 ${info.effective_kb} KB/s` : '当前不限速'
  if (info.schedule_enabled && info.active_window) {
    return `${base}（时段 ${info.active_window.start}–${info.active_window.end}）`
  }
  return base
})

const pendingCount = computed(() => store.counts.downloading + store.counts.queued)

const storageText = computed(() => {
  const storage = stats.value?.storage
  if (!storage) return ''
  return `下载目录 ${storage.downloads_file_count} 个文件 · 占用 ${formatBytes(storage.downloads_size_bytes)} · 磁盘剩余 ${formatBytes(storage.disk_free_bytes)}`
})

async function refreshStats() {
  try {
    stats.value = await systemApi.stats()
  } catch {
    /* 存储信息非关键，失败时静默 */
  }
}

let statsTimer: number | null = null

onMounted(() => {
  store.init()
  store.fetchAll().catch(() => undefined)
  void refreshStats()
  statsTimer = window.setInterval(() => {
    void refreshStats()
  }, 30000)
})

onBeforeUnmount(() => {
  if (statsTimer !== null) {
    window.clearInterval(statsTimer)
    statsTimer = null
  }
})

watch(
  () => store.counts.completed,
  () => {
    void refreshStats()
  },
)

async function act(record: DownloadRecord, action: DownloadActionName) {
  if (busy.value[record.video_id]) return
  if (action === 'delete') {
    const wasComplete = record.status === 'completed'
    const extra = wasComplete ? '已下载的本地文件也会一并删除。' : '已下载的临时文件会被清理。'
    if (!(await confirmAction(`确定删除任务「${record.title || record.video_id}」吗？\n${extra}`))) return
    if (!wasComplete && store.records[record.video_id]?.status === 'completed') {
      toast.info('下载状态已变化，请重新确认')
      return
    }
  }
  busy.value = { ...busy.value, [record.video_id]: true }
  try {
    const result = await store.act(record.video_id, action)
    if (!result.success) {
      toast.error(result.message || '操作失败')
    } else if (action === 'delete') {
      toast.success('已删除任务')
      void refreshStats()
    } else if (action === 'resume') {
      toast.info(result.message || '已恢复下载')
    } else if (action === 'priority_up' || action === 'priority_down') {
      toast.info(result.message || '优先级已调整')
    }
  } catch (e) {
    toast.error(getApiErrorMessage(e, '操作失败'))
  } finally {
    busy.value = { ...busy.value, [record.video_id]: false }
  }
}

async function runBatch(action: DownloadBatchAction) {
  if (batchBusy.value) return
  if (action === 'clear_completed') {
    const completedIds = () => store.list.filter(item => item.status === 'completed').map(item => item.video_id).sort()
    const before = completedIds()
    const count = before.length
    if (!count) return
    if (!(await confirmAction(`确定清理全部 ${count} 个已完成任务及其本地文件吗？此操作不可恢复。`))) return
    if (JSON.stringify(before) !== JSON.stringify(completedIds())) {
      toast.info('下载状态已变化，请重新确认')
      return
    }
  }
  batchBusy.value = action
  try {
    const result = await store.batch(action)
    if (result.affected > 0) toast.success(result.message)
    else toast.info(result.message)
    void refreshStats()
  } catch (e) {
    toast.error(getApiErrorMessage(e, '批量操作失败'))
  } finally {
    batchBusy.value = ''
  }
}

function percentOf(record: DownloadRecord) {
  if (record.status === 'completed') return 100
  if (!record.total_size) return record.downloaded > 0 ? 1 : 0
  return Math.min(100, Math.round((record.downloaded / record.total_size) * 100))
}

function statusText(record: DownloadRecord) {
  if (record.status === 'downloading') {
    return record.total_size ? `下载中 ${percentOf(record)}%` : '下载中'
  }
  return STATUS_LABEL[record.status]
}

function badgeClass(status: DownloadStatus) {
  return {
    queued: 'badge--info',
    downloading: 'badge--accent',
    paused: 'badge--warning',
    completed: 'badge--success',
    failed: 'badge--danger',
  }[status]
}

function progressTone(status: DownloadStatus) {
  return { downloading: '', queued: '', paused: 'warning', completed: 'success', failed: 'danger' }[status]
}

function segmentPercent(downloaded: number, start: number, end: number) {
  const length = Math.max(1, end - start + 1)
  return Math.min(100, Math.round((downloaded / length) * 100))
}

async function openFolder(record: DownloadRecord) {
  if (busy.value[record.video_id]) return
  busy.value[record.video_id] = true
  try {
    await downloadApi.openFolder(record.video_id)
  } catch (e) {
    toast.error(e instanceof ApiError && (e.status === 405 || (e.status === 404 && e.message === 'Not Found'))
      ? '请重启后端以启用下载目录功能' : getApiErrorMessage(e, '打开文件夹失败'))
  } finally {
    delete busy.value[record.video_id]
  }
}

const picked = ref<string[]>([])
const playable = computed(() => filtered.value.filter(item => item.status === 'completed'))
watch(playable, items => {
  if (!picked.value.length) return
  const ids = new Set(items.map(item => item.video_id))
  picked.value = picked.value.filter(id => ids.has(id))
})

function playLocal(record?: DownloadRecord) {
  const list = !record && picked.value.length
    ? picked.value.map(id => store.records[id]).filter(item => item?.status === 'completed')
    : playable.value
  if (!list.length) return
  void router.push(store.startQueue(list.map(localItem), record?.video_id || list[0].video_id, true))
}

const summary = computed(() => [
  { label: '下载中', value: String(store.counts.downloading), sub: formatSpeed(store.totalSpeed), icon: 'download', tone: 'accent' },
  { label: '排队 / 暂停', value: `${store.counts.queued} / ${store.counts.paused}`, sub: '等待空闲并发位', icon: 'clock', tone: 'info' },
  { label: '已完成', value: String(store.counts.completed), sub: '可离线播放', icon: 'check', tone: 'success' },
  { label: '失败', value: String(store.counts.failed), sub: '可重试或删除', icon: 'alert-circle', tone: 'danger' },
])
</script>

<template>
  <div class="page downloads-page">
    <div class="container">
      <header class="dl-head">
        <div>
          <span class="eyebrow">DOWNLOADS</span>
          <div class="dl-title">
            <h1>下载管理</h1>
            <router-link to="/settings#download" class="btn btn--ghost btn--sm">
              <AppIcon name="settings" :size="15" />下载设置
            </router-link>
          </div>
          <p>支持多连接分段、断点续传、自动重试与全局限速，进度实时同步。</p>
        </div>
        <div class="dl-head__side">
          <span class="sync-pill" :class="{ 'is-online': store.connected }">
            <i></i>{{ store.connected ? '实时同步已连接' : '实时同步重连中 · 已启用轮询兜底' }}
          </span>
          <span v-if="storageText" class="storage-pill" :title="storageText">
            <AppIcon name="hard-drive" :size="13" />{{ storageText }}
          </span>
          <span v-if="speedPillText" class="storage-pill" :title="`服务器时间 ${stats?.speed_limit?.server_time || ''}`">
            <AppIcon name="zap" :size="13" />{{ speedPillText }}
          </span>
        </div>
      </header>

      <div class="dl-summary">
        <div v-for="item in summary" :key="item.label" class="dl-stat card">
          <span class="dl-stat__icon" :class="`dl-stat__icon--${item.tone}`"><AppIcon :name="item.icon" :size="18" /></span>
          <div class="dl-stat__text">
            <span class="dl-stat__label">{{ item.label }}</span>
            <strong class="dl-stat__value">{{ item.value }}</strong>
            <span class="dl-stat__sub">{{ item.sub }}</span>
          </div>
        </div>
      </div>

      <div class="dl-toolbar">
        <div class="dl-tabs">
          <button
            v-for="item in filters"
            :key="item.key"
            type="button"
            class="chip"
            :class="{ 'is-active': filter === item.key }"
            :aria-pressed="filter === item.key"
            @click="filter = item.key"
          >
            {{ item.label }}
            <span class="dl-tabs__count">{{ groups[item.key].length }}</span>
          </button>
        </div>

        <label v-if="store.list.length" class="search-field dl-search">
          <AppIcon name="search" :size="16" />
          <input v-model="query" type="search" placeholder="搜索标题、系列、文件名或 ID" aria-label="搜索下载任务" />
        </label>

        <div v-if="store.list.length && !keyword" class="dl-batch">
          <button
            type="button"
            class="btn btn--ghost btn--sm"
            :disabled="batchBusy !== '' || pendingCount === 0"
            title="暂停所有进行中与排队中的任务"
            @click="runBatch('pause_all')"
          >
            <span v-if="batchBusy === 'pause_all'" class="spinner" style="width: 13px; height: 13px"></span>
            <AppIcon v-else name="pause" :size="13" />全部暂停
          </button>
          <button
            type="button"
            class="btn btn--ghost btn--sm"
            :disabled="batchBusy !== '' || store.counts.paused === 0"
            title="继续所有已暂停的任务"
            @click="runBatch('resume_all')"
          >
            <span v-if="batchBusy === 'resume_all'" class="spinner" style="width: 13px; height: 13px"></span>
            <AppIcon v-else name="play" :size="13" />全部继续
          </button>
          <button
            type="button"
            class="btn btn--ghost btn--sm dl-batch__danger"
            :disabled="batchBusy !== '' || store.counts.completed === 0"
            title="清理已完成任务及其本地文件"
            @click="runBatch('clear_completed')"
          >
            <span v-if="batchBusy === 'clear_completed'" class="spinner" style="width: 13px; height: 13px"></span>
            <AppIcon v-else name="trash" :size="13" />清理已完成
          </button>
        </div>
      </div>

      <div v-if="playable.length" class="dl-playback" :class="{ 'has-selection': picked.length }">
        <button class="btn btn--primary btn--sm" @click="playLocal()">
          <AppIcon name="play" :size="14" />{{ picked.length ? '按勾选顺序播放' : '播放全部' }}
          <span>{{ picked.length || playable.length }}</span>
        </button>
        <button v-if="picked.length" class="btn btn--ghost btn--sm" @click="picked = []">取消选择</button>
        <span v-else>点击封面从当前作品开始连播，或勾选作品自定义顺序</span>
      </div>

      <!-- 下载队列（可拖动调整顺序） -->
      <section v-if="!keyword && (filter === 'active' || filter === 'all') && queueList.length" class="card dl-queue" aria-label="下载队列">
        <header class="dl-queue__head">
          <div>
            <h2 class="dl-queue__title">
              <AppIcon name="playlist" :size="16" />下载队列
              <span class="dl-queue__count">{{ queueList.length }}</span>
            </h2>
            <p class="dl-queue__hint">同优先级内可拖动调整顺序，高优先级始终优先调度。</p>
          </div>
        </header>
        <ol class="dl-queue__list">
          <li
            v-for="(record, index) in queueList"
            :key="record.video_id"
            class="dl-queue__item"
            :class="{
              'is-dragging': dragId === record.video_id,
              'is-over': dragOverId === record.video_id && dragId !== record.video_id,
              'is-busy': reordering,
            }"
            draggable="true"
            @dragstart="onDragStart($event, record)"
            @dragover="onDragOver($event, record)"
            @dragleave="onDragLeave(record)"
            @drop="onDrop($event, record)"
            @dragend="resetDrag"
          >
            <span class="dl-queue__handle" title="拖动调整顺序"><AppIcon name="grip" :size="16" /></span>
            <span class="dl-queue__index">{{ formatIndex(index) }}</span>
            <div class="dl-queue__info">
              <span class="dl-queue__name">{{ record.title || record.video_id }}</span>
              <span class="dl-queue__meta">
                <span class="badge" :class="badgeClass(record.status)">{{ STATUS_LABEL[record.status] }}</span>
                <span v-if="record.priority > 0" class="badge badge--accent">高优先级</span>
                <span v-else-if="record.priority < 0" class="badge badge--info">低优先级</span>
                <span>{{ qualityLabel(record.quality) }}</span>
                <span>{{ formatBytes(record.downloaded) }}<template v-if="record.total_size"> / {{ formatBytes(record.total_size) }}</template></span>
              </span>
            </div>
            <div class="dl-queue__actions">
              <button
                type="button"
                class="btn btn--ghost btn--sm btn--icon"
                :disabled="reordering || !canMove(record, -1)"
                title="队列内上移"
                aria-label="队列内上移"
                @click="moveInQueue(record, -1)"
              >
                <AppIcon name="chevron-up" :size="15" />
              </button>
              <button
                type="button"
                class="btn btn--ghost btn--sm btn--icon"
                :disabled="reordering || !canMove(record, 1)"
                title="队列内下移"
                aria-label="队列内下移"
                @click="moveInQueue(record, 1)"
              >
                <AppIcon name="chevron-down" :size="15" />
              </button>
              <button
                v-if="record.status === 'paused'"
                type="button"
                class="btn btn--primary btn--sm"
                :disabled="busy[record.video_id]"
                @click="act(record, 'resume')"
              >
                <AppIcon name="play" :size="14" />继续
              </button>
              <button
                v-else
                type="button"
                class="btn btn--ghost btn--sm"
                :disabled="busy[record.video_id]"
                @click="act(record, 'pause')"
              >
                <AppIcon name="pause" :size="14" />暂停
              </button>
            </div>
          </li>
        </ol>
      </section>

      <EmptyState
        v-if="store.loaded && store.list.length === 0"
        icon="download"
        title="还没有下载任务"
        description="在视频详情页点击「下载」并选择清晰度，任务就会出现在这里；也可以在系列作品处「下载本系列」。"
        action-text="去发现作品"
        to="/"
      />

      <EmptyState
        v-else-if="store.loaded && filtered.length === 0"
        icon="filter"
        :title="keyword ? '没有匹配的下载任务' : '当前分类下没有任务'"
        description="切换上方的筛选条件查看其他任务。"
        action-text="查看全部任务"
        @action="filter = 'all'; query = ''"
      />

      <div v-else class="dl-list">
        <article v-for="record in filtered" :key="record.video_id" class="dl-card card">
          <button
            type="button"
            class="dl-card__cover"
            :class="{ 'is-playable': record.status === 'completed' }"
            :disabled="record.status !== 'completed'"
            :title="record.status === 'completed' ? '播放本地文件' : undefined"
            @click="playLocal(record)"
          >
            <SmartImage :src="record.cover_url" :alt="record.title" />
            <span class="dl-card__quality">{{ qualityLabel(record.quality) }}</span>
            <span v-if="record.status === 'completed'" class="dl-card__play"><AppIcon name="play" :size="20" /></span>
          </button>

          <div class="dl-card__body">
            <div class="dl-card__top">
              <div class="dl-card__titles">
                <h3 class="dl-card__title">{{ record.title || record.video_id }}</h3>
                <p class="dl-card__meta">
                  <span class="badge" :class="badgeClass(record.status)">{{ statusText(record) }}</span>
                  <span v-if="record.priority > 0" class="badge badge--accent"><AppIcon name="arrow-up" :size="11" />高优先级</span>
                  <span v-else-if="record.priority < 0" class="badge badge--info">低优先级</span>
                  <span v-if="record.series_title" class="badge"><AppIcon name="folder" :size="11" />{{ record.series_title }}</span>
                  <span>ID {{ record.video_id }}</span>
                  <span v-if="record.created_at">{{ relativeTime(record.created_at) }}</span>
                </p>
              </div>

              <div class="dl-card__actions">
                <template v-if="record.status === 'queued' || record.status === 'paused'">
                  <button
                    type="button"
                    class="btn btn--ghost btn--sm btn--icon"
                    :disabled="busy[record.video_id] || record.priority >= 1"
                    title="提高优先级（优先调度）"
                    aria-label="提高优先级"
                    @click="act(record, 'priority_up')"
                  >
                    <AppIcon name="chevron-up" :size="15" />
                  </button>
                  <button
                    type="button"
                    class="btn btn--ghost btn--sm btn--icon"
                    :disabled="busy[record.video_id] || record.priority <= -1"
                    title="降低优先级"
                    aria-label="降低优先级"
                    @click="act(record, 'priority_down')"
                  >
                    <AppIcon name="chevron-down" :size="15" />
                  </button>
                </template>
                <button
                  v-if="record.status === 'downloading' || record.status === 'queued'"
                  type="button"
                  class="btn btn--ghost btn--sm"
                  :disabled="busy[record.video_id]"
                  @click="act(record, 'pause')"
                >
                  <AppIcon name="pause" :size="14" />暂停
                </button>
                <button
                  v-if="record.status === 'paused'"
                  type="button"
                  class="btn btn--primary btn--sm"
                  :disabled="busy[record.video_id]"
                  @click="act(record, 'resume')"
                >
                  <AppIcon name="play" :size="14" />继续
                </button>
                <button
                  v-if="record.status === 'failed'"
                  type="button"
                  class="btn btn--soft btn--sm"
                  :disabled="busy[record.video_id]"
                  @click="act(record, 'retry')"
                >
                  <AppIcon name="refresh" :size="14" />重试
                </button>
                <template v-if="record.status === 'completed'">
                  <label class="btn btn--soft btn--sm">
                    <input v-model="picked" type="checkbox" :value="record.video_id"
                      :aria-label="'加入播放队列 ' + record.title" />
                    {{ picked.includes(record.video_id) ? picked.indexOf(record.video_id) + 1 : '选播' }}
                  </label>
                  <button type="button" class="btn btn--primary btn--sm" @click="playLocal(record)">
                    <AppIcon name="play" :size="14" />播放
                  </button>
                  <button v-if="canOpenFolder" type="button" class="btn btn--ghost btn--sm"
                    :disabled="busy[record.video_id]" @click="openFolder(record)">
                    <AppIcon name="folder" :size="15" />打开所在目录
                  </button>
                </template>
                <button
                  type="button"
                  class="btn btn--danger btn--sm btn--icon"
                  :disabled="busy[record.video_id]"
                  title="删除任务与本地文件"
                  @click="act(record, 'delete')"
                >
                  <AppIcon name="trash" :size="15" />
                </button>
              </div>
            </div>

            <div class="dl-card__progress">
              <div class="progress" :class="`progress--${progressTone(record.status)}`">
                <div class="progress__bar" :style="{ width: `${percentOf(record)}%` }"></div>
              </div>

              <div class="dl-card__stats">
                <span class="dl-card__size">
                  {{ formatBytes(record.downloaded) }}<template v-if="record.total_size"> / {{ formatBytes(record.total_size) }}</template>
                </span>
                <span v-if="record.status === 'downloading'" class="dl-card__speed">
                  <AppIcon name="zap" :size="13" />{{ formatSpeed(record.speed) }}
                  <template v-if="record.total_size && record.speed > 0">
                    · 剩余 {{ formatEta(record.total_size - record.downloaded, record.speed) }}
                  </template>
                </span>
                <span v-if="record.status === 'completed' && record.filename" class="dl-card__file" data-no-i18n :title="record.filename">
                  <AppIcon name="folder" :size="13" />{{ record.filename }}
                </span>
              </div>

              <div
                v-if="record.segments.length > 1 && ['downloading', 'paused', 'failed'].includes(record.status)"
                class="dl-card__segments"
                :title="`${record.segments.length} 个分段并行下载`"
              >
                <span v-for="(segment, index) in record.segments" :key="index" class="dl-card__segment">
                  <i :style="{ width: `${segmentPercent(segment.downloaded, segment.start, segment.end)}%` }"></i>
                </span>
              </div>

              <p v-if="record.status === 'failed' && record.error" class="dl-card__error">
                <AppIcon name="alert-circle" :size="14" /><span>{{ record.error }}</span>
              </p>
            </div>
          </div>
        </article>
      </div>
    </div>
  </div>
</template>

<style scoped>
.eyebrow {
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.18em;
  color: var(--accent);
}

.dl-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px;
  margin-bottom: 20px;
}

.dl-title {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  margin-top: 4px;
}

.dl-head h1 {
  font-size: clamp(24px, 3vw, 30px);
  font-weight: 800;
  letter-spacing: -0.01em;
}

.dl-head p {
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 14px;
}

.dl-head__side {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 8px;
}

.sync-pill,
.storage-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 30px;
  padding: 4px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  background: var(--surface);
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
}

.storage-pill {
  font-variant-numeric: tabular-nums;
}

.sync-pill {
  color: var(--text-faint);
}

.sync-pill i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--warning);
}

.sync-pill.is-online {
  color: var(--success);
  border-color: rgba(52, 211, 153, 0.35);
}

.sync-pill.is-online i {
  background: var(--success);
  box-shadow: 0 0 0 4px var(--success-soft);
}

.dl-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 18px;
}

.dl-stat {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 16px;
}

.dl-stat__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border-radius: 12px;
  flex: none;
}

.dl-stat__icon--accent {
  background: var(--accent-soft);
  color: var(--accent);
}
.dl-stat__icon--info {
  background: var(--info-soft);
  color: var(--info);
}
.dl-stat__icon--success {
  background: var(--success-soft);
  color: var(--success);
}
.dl-stat__icon--danger {
  background: var(--danger-soft);
  color: var(--danger);
}

.dl-stat__text {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.35;
}

.dl-stat__label {
  color: var(--text-faint);
  font-size: 12px;
}

.dl-stat__value {
  font-size: 20px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}

.dl-stat__sub {
  color: var(--text-faint);
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dl-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 16px;
}

.dl-search {
  height: 38px;
  flex: 1 1 220px;
  max-width: 310px;
  font-size: 13px;
  margin-right: auto;
}

.dl-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.dl-tabs__count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: var(--radius-pill);
  background: var(--surface-3);
  color: var(--text-muted);
  font-size: 11px;
  font-weight: 700;
}

.dl-tabs .chip.is-active .dl-tabs__count {
  background: var(--accent);
  color: #fff;
}

.dl-batch {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.dl-batch__danger:not(:disabled) {
  color: var(--danger);
}

.dl-batch__danger:hover:not(:disabled) {
  border-color: var(--danger);
  background: var(--danger-soft);
  color: var(--danger);
}

.dl-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

/* ------------------------------- 下载队列 ------------------------------- */
.dl-queue {
  margin-bottom: 16px;
  padding: 14px 16px;
  border-radius: 18px;
}

.dl-queue__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.dl-queue__title {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 14px;
  font-weight: 800;
}

.dl-queue__count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 20px;
  padding: 0 6px;
  border-radius: var(--radius-pill);
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 11px;
  font-weight: 700;
}

.dl-queue__hint {
  margin-top: 3px;
  color: var(--text-faint);
  font-size: 12px;
}

.dl-queue__list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.dl-queue__item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--surface-2);
  transition: border-color var(--transition-fast), background-color var(--transition-fast), opacity var(--transition-fast),
    transform var(--transition-fast);
}

.dl-queue__item:hover {
  border-color: var(--border-strong);
  background: var(--surface-hover);
}

.dl-queue__item.is-dragging {
  opacity: 0.45;
}

.dl-queue__item.is-over {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--accent-soft);
}

.dl-queue__item.is-busy {
  pointer-events: none;
  opacity: 0.7;
}

.dl-queue__handle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 30px;
  flex: none;
  color: var(--text-faint);
  cursor: grab;
}

.dl-queue__item:active .dl-queue__handle {
  cursor: grabbing;
}

.dl-queue__index {
  flex: none;
  min-width: 22px;
  color: var(--accent);
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.dl-queue__info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.dl-queue__name {
  font-size: 13px;
  font-weight: 700;
  line-height: 1.4;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dl-queue__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  color: var(--text-faint);
  font-size: 11.5px;
  font-variant-numeric: tabular-nums;
}

.dl-queue__actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex: none;
}

@media (max-width: 760px) {
  .dl-queue {
    padding: 12px;
  }
  .dl-queue__item {
    flex-wrap: wrap;
    gap: 6px 8px;
  }
  .dl-queue__info {
    flex: 1 1 calc(100% - 90px);
  }
  .dl-queue__actions {
    width: 100%;
    justify-content: flex-end;
  }
}

.dl-playback {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 14px;
  color: var(--text-muted);
  font-size: 13px;
}

.dl-playback.has-selection {
  position: sticky;
  top: calc(var(--header-height) + 8px);
  z-index: 5;
  background: var(--surface);
  padding: 8px;
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-card);
}

.dl-card {
  display: flex;
  gap: 16px;
  padding: 14px;
  border-radius: 18px;
  transition: border-color var(--transition-fast), background-color var(--transition-fast);
}

.dl-card:hover {
  border-color: var(--border-strong);
  background: var(--surface-hover);
}

.dl-card__cover {
  position: relative;
  flex: none;
  width: 184px;
  aspect-ratio: 16 / 9;
  padding: 0;
  border: none;
  border-radius: 12px;
  overflow: hidden;
  background: var(--surface-2);
  cursor: default;
}

.dl-card__cover.is-playable {
  cursor: pointer;
}

.dl-card__play {
  position: absolute;
  left: 50%;
  top: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 42px;
  height: 42px;
  border-radius: 50%;
  background: rgba(8, 8, 14, 0.6);
  color: #fff;
  backdrop-filter: blur(6px);
  opacity: 0;
  transform: translate(-50%, -50%) scale(0.8);
  transition: opacity var(--transition-base), transform var(--transition-base), background-color var(--transition-fast);
}

.dl-card__cover.is-playable:hover .dl-card__play {
  opacity: 1;
  transform: translate(-50%, -50%) scale(1);
  background: var(--accent);
}

.dl-card__quality {
  position: absolute;
  top: 8px;
  left: 8px;
  z-index: 1;
  padding: 2px 7px;
  border-radius: 6px;
  background: rgba(8, 8, 14, 0.7);
  color: #fff;
  font-size: 11px;
  font-weight: 700;
  line-height: 1.5;
}

.dl-card__body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.dl-card__top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
}

.dl-card__titles {
  min-width: 0;
}

.dl-card__title {
  font-size: 15px;
  font-weight: 700;
  line-height: 1.45;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dl-card__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
  margin-top: 6px;
  color: var(--text-faint);
  font-size: 12px;
}

.dl-card__actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px;
  flex: none;
}

.dl-card__progress {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.dl-card__stats {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px 16px;
  color: var(--text-muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.dl-card__size {
  font-weight: 600;
}

.dl-card__speed,
.dl-card__file {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--text-faint);
  min-width: 0;
}

.dl-card__speed {
  color: var(--accent);
  font-weight: 600;
}

.dl-card__file {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 60%;
}

.dl-card__segments {
  display: flex;
  gap: 4px;
}

.dl-card__segment {
  flex: 1;
  height: 4px;
  border-radius: var(--radius-pill);
  background: var(--surface-3);
  overflow: hidden;
}

.dl-card__segment i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--accent-2);
  transition: width 0.3s linear;
}

.dl-card__error {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  color: var(--danger);
  font-size: 12px;
  line-height: 1.6;
  word-break: break-word;
}

.dl-card__error :deep(.app-icon) {
  margin-top: 2px;
}

@media (max-width: 1000px) {
  .dl-summary {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 760px) {
  .dl-head p, .dl-head .eyebrow { display: none; }
  .dl-head { gap: 10px; margin-bottom: 14px; }
  .dl-head__side { flex-flow: row wrap; gap: 6px; }
  .storage-pill, .sync-pill { font-size: 11px; padding: 4px 9px; min-height: 26px; }
  .dl-summary { gap: 8px; margin-bottom: 12px; }
  .dl-search { flex-basis: 100%; max-width: none; }
  .dl-tabs { gap: 6px; }
  .dl-tabs .chip { font-size: 12px; padding-inline: 7px; gap: 4px; }
  .dl-batch .btn { font-size: 12px; padding-inline: 9px; }
  .dl-card {
    flex-direction: column;
    gap: 12px;
    padding: 12px;
  }
  .dl-card__cover {
    width: 100%;
  }
  .dl-card__top {
    flex-direction: column;
    gap: 10px;
  }
  .dl-card__actions {
    justify-content: flex-start;
  }
  .dl-card__file {
    max-width: 100%;
  }
  .dl-stat {
    padding: 10px;
    gap: 8px;
  }
  .dl-stat__value {
    font-size: 18px;
  }
  .dl-stat__icon {
    width: 34px;
    height: 34px;
  }
}
</style>
