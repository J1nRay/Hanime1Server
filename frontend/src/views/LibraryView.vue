<script setup lang="ts">
import { confirmAction } from '@/components/ConfirmDialog.vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { isWatchFinished, loadAutoplayPrefs } from '@/utils/autoplay'
import { libraryApi, playlistApi } from '@/api'
import { getApiErrorMessage, isAbortError } from '@/api/http'
import type { FavoriteItem, HistoryItem, PlaylistSummary, WatchLaterItem, WatchLaterQueueItem } from '@/types'
import { formatClock, formatDateTime, relativeTime } from '@/utils/format'
import { useToast } from '@/stores/toast'
import AppIcon from '@/components/AppIcon.vue'
import VideoCard from '@/components/VideoCard.vue'
import SmartImage from '@/components/SmartImage.vue'
import EmptyState from '@/components/EmptyState.vue'
import ErrorState from '@/components/ErrorState.vue'
import LoadingGrid from '@/components/LoadingGrid.vue'

type TabKey = 'favorites' | 'watch-later' | 'playlists' | 'history'

const tabs: Array<{ key: TabKey; label: string; icon: string }> = [
  { key: 'favorites', label: '我的收藏', icon: 'heart' },
  { key: 'watch-later', label: '稍后观看', icon: 'bookmark' },
  { key: 'playlists', label: '播放列表', icon: 'playlist' },
  { key: 'history', label: '观看历史', icon: 'clock' },
]

const route = useRoute()
const router = useRouter()
const toast = useToast()

const tab = computed<TabKey>(() => {
  const value = String(route.query.tab || 'favorites')
  return (['favorites', 'watch-later', 'playlists', 'history'].includes(value) ? value : 'favorites') as TabKey
})

function setTab(next: TabKey) {
  router.replace({ path: '/library', query: { tab: next } })
}

const favorites = ref<FavoriteItem[]>([])
const watchLater = ref<WatchLaterQueueItem[]>([])

function playLater() {
  const first = loadAutoplayPrefs().skipWatched
    ? watchLater.value.find((item) => !isWatchFinished({
        position: item.watch_position, duration: item.watch_duration, finished: item.watch_finished,
      }))
    : watchLater.value[0]
  const start = first ?? watchLater.value[0]
  if (start) void router.push({ path: '/video/' + start.video_id, query: { queue: 'later', play: '1' } })
}

const playlists = ref<PlaylistSummary[]>([])
const history = ref<HistoryItem[]>([])
const loading = ref(true)
const error = ref('')
const busyId = ref('')

let controller: AbortController | null = null
let seq = 0

async function loadAll() {
  controller?.abort()
  controller = new AbortController()
  const current = ++seq
  loading.value = true
  error.value = ''
  try {
    const [fav, later, hist, pls] = await Promise.all([
      libraryApi.favorites(controller.signal),
      libraryApi.watchLater(controller.signal),
      libraryApi.history(controller.signal),
      playlistApi.list(controller.signal),
    ])
    if (current !== seq) return
    favorites.value = fav
    watchLater.value = later
    history.value = hist
    playlists.value = pls
    const existing = new Set(hist.map((item) => item.video_id))
    selectedHistory.value = selectedHistory.value.filter((id) => existing.has(id))
  } catch (e) {
    if (isAbortError(e) || current !== seq) return
    error.value = getApiErrorMessage(e, '收藏库加载失败')
  } finally {
    if (current === seq) loading.value = false
  }
}

onMounted(loadAll)
onBeforeUnmount(() => controller?.abort())

const counts = computed<Record<TabKey, number>>(() => ({
  favorites: favorites.value.length,
  'watch-later': watchLater.value.length,
  playlists: playlists.value.length,
  history: history.value.length,
}))

/* ------------------------------- 播放列表管理 ------------------------------- */
const creatingPlaylist = ref(false)
const newName = ref('')
const newDesc = ref('')
const creating = ref(false)
const deletingPlaylistId = ref<number | null>(null)

async function createPlaylist() {
  const name = newName.value.trim()
  if (!name) {
    toast.error('请输入播放列表名称')
    return
  }
  if (creating.value) return
  creating.value = true
  try {
    const created = await playlistApi.create(name, newDesc.value.trim())
    playlists.value = [
      {
        id: created.id,
        name: created.name,
        description: created.description,
        item_count: created.item_count,
        covers: created.covers,
        created_at: created.created_at,
        updated_at: created.updated_at,
      },
      ...playlists.value,
    ]
    newName.value = ''
    newDesc.value = ''
    creatingPlaylist.value = false
    toast.success(`已创建播放列表「${created.name}」`)
  } catch (e) {
    toast.error(getApiErrorMessage(e, '创建播放列表失败'))
  } finally {
    creating.value = false
  }
}

async function deletePlaylist(item: PlaylistSummary) {
  if (deletingPlaylistId.value !== null) return
  if (!(await confirmAction(`确定删除播放列表「${item.name}」吗？\n仅删除合集关系，不会删除视频或已下载的文件。`))) return
  deletingPlaylistId.value = item.id
  try {
    await playlistApi.remove(item.id)
    playlists.value = playlists.value.filter((entry) => entry.id !== item.id)
    toast.info('已删除播放列表')
  } catch (e) {
    toast.error(getApiErrorMessage(e, '删除失败'))
  } finally {
    deletingPlaylistId.value = null
  }
}

function toVideoItem(item: FavoriteItem | WatchLaterItem) {
  return {
    video_id: item.video_id,
    title: item.title,
    cover_url: item.cover_url,
    duration: item.duration,
    view_count: item.view_count,
    like_rate: item.like_rate,
    studio: null,
  }
}

async function removeFavorite(item: FavoriteItem) {
  if (busyId.value) return
  busyId.value = item.video_id
  try {
    await libraryApi.removeFavorite(item.video_id)
    favorites.value = favorites.value.filter((entry) => entry.video_id !== item.video_id)
    toast.info('已取消收藏')
  } catch (e) {
    toast.error(getApiErrorMessage(e))
  } finally {
    busyId.value = ''
  }
}

async function removeWatchLater(item: WatchLaterItem) {
  if (busyId.value) return
  busyId.value = item.video_id
  try {
    await libraryApi.removeWatchLater(item.video_id)
    watchLater.value = watchLater.value.filter((entry) => entry.video_id !== item.video_id)
    toast.info('已移出稍后观看')
  } catch (e) {
    toast.error(getApiErrorMessage(e))
  } finally {
    busyId.value = ''
  }
}

async function removeHistory(item: HistoryItem) {
  if (busyId.value) return
  busyId.value = item.video_id
  try {
    await libraryApi.removeHistory(item.video_id)
    history.value = history.value.filter((entry) => entry.video_id !== item.video_id)
    selectedHistory.value = selectedHistory.value.filter((id) => id !== item.video_id)
    toast.info('已删除该条记录')
  } catch (e) {
    toast.error(getApiErrorMessage(e))
  } finally {
    busyId.value = ''
  }
}

async function clearHistory() {
  if (!history.value.length) return
  if (!(await confirmAction(`确定清空全部 ${history.value.length} 条观看历史吗？此操作不可撤销。`))) return
  try {
    await libraryApi.clearHistory()
    history.value = []
    selectedHistory.value = []
    toast.success('已清空观看历史')
  } catch (e) {
    toast.error(getApiErrorMessage(e))
  }
}

/* ------------------------------- 观看历史筛选 / 批量管理 ------------------------------- */
type HistoryFilter = 'all' | 'watching' | 'finished'

const historyFilters: Array<{ key: HistoryFilter; label: string }> = [
  { key: 'all', label: '全部' },
  { key: 'watching', label: '观看中' },
  { key: 'finished', label: '已看完' },
]
const historyQuery = ref('')
const historyFilter = ref<HistoryFilter>('all')
const selectedHistory = ref<string[]>([])
const historyBusy = ref(false)

const filteredHistory = computed<HistoryItem[]>(() => {
  const keyword = historyQuery.value.trim().toLowerCase()
  return history.value.filter((item) => {
    if (historyFilter.value === 'finished' && !item.finished) return false
    if (historyFilter.value === 'watching' && item.finished) return false
    if (!keyword) return true
    return (item.title || '').toLowerCase().includes(keyword) || item.video_id.toLowerCase().includes(keyword)
  })
})

function historyFilterCount(key: HistoryFilter) {
  if (key === 'all') return history.value.length
  if (key === 'finished') return history.value.filter((item) => item.finished).length
  return history.value.filter((item) => !item.finished).length
}

const selectedVisibleHistory = computed(() =>
  filteredHistory.value.filter((item) => selectedHistory.value.includes(item.video_id)).map((item) => item.video_id),
)
const allVisibleSelected = computed(
  () => filteredHistory.value.length > 0 && selectedVisibleHistory.value.length === filteredHistory.value.length,
)

function toggleHistorySelect(videoId: string) {
  if (selectedHistory.value.includes(videoId)) {
    selectedHistory.value = selectedHistory.value.filter((id) => id !== videoId)
  } else {
    selectedHistory.value = [...selectedHistory.value, videoId]
  }
}

function toggleSelectAllVisible() {
  const visibleIds = filteredHistory.value.map((item) => item.video_id)
  if (allVisibleSelected.value) {
    selectedHistory.value = selectedHistory.value.filter((id) => !visibleIds.includes(id))
  } else {
    selectedHistory.value = Array.from(new Set([...selectedHistory.value, ...visibleIds]))
  }
}

function resetHistoryFilter() {
  historyQuery.value = ''
  historyFilter.value = 'all'
}

async function removeSelectedHistory() {
  if (historyBusy.value) return
  const ids = selectedHistory.value.filter((id) => history.value.some((item) => item.video_id === id))
  if (!ids.length) return
  if (!(await confirmAction(`确定删除选中的 ${ids.length} 条观看记录吗？`))) return
  historyBusy.value = true
  try {
    const result = await libraryApi.removeHistoryMany(ids)
    const removedIds = new Set(ids)
    history.value = history.value.filter((item) => !removedIds.has(item.video_id))
    selectedHistory.value = selectedHistory.value.filter((id) => !removedIds.has(id))
    toast.success(`已删除 ${result.removed} 条观看记录`)
  } catch (e) {
    toast.error(getApiErrorMessage(e, '批量删除失败'))
  } finally {
    historyBusy.value = false
  }
}

function historyPercent(item: HistoryItem) {
  if (item.finished) return 100
  if (!item.duration_seconds) return 0
  return Math.min(100, Math.max(0, Math.round((item.position / item.duration_seconds) * 100)))
}

function historyTotal(item: HistoryItem) {
  if (item.duration_seconds) return formatClock(item.duration_seconds)
  return item.duration || '--:--'
}

function resumeTo(item: HistoryItem) {
  return {
    path: `/video/${item.video_id}`,
    query: !item.finished && item.position > 5 ? { t: String(Math.floor(item.position)) } : {},
  }
}
</script>

<template>
  <div class="page library-page">
    <div class="container">
      <header class="lib-head">
        <span class="eyebrow">LIBRARY</span>
        <h1>我的收藏库</h1>
        <p>收藏、稍后观看与观看历史都保存在本地数据库，随时续播。</p>
      </header>

      <div class="lib-tabs" role="tablist">
        <button
          v-for="item in tabs"
          :key="item.key"
          type="button"
          role="tab"
          class="lib-tab"
          :class="{ 'is-active': tab === item.key }"
          :aria-selected="tab === item.key"
          @click="setTab(item.key)"
        >
          <AppIcon :name="item.icon" :size="16" />
          {{ item.label }}
          <span class="lib-tab__count">{{ counts[item.key] }}</span>
        </button>
      </div>

      <ErrorState v-if="error" title="收藏库加载失败" :message="error" @retry="loadAll" />

      <template v-else-if="loading">
        <LoadingGrid v-if="tab !== 'history'" :count="8" />
        <div v-else class="lib-skeleton">
          <div v-for="index in 4" :key="index" class="skeleton lib-skeleton__row"></div>
        </div>
      </template>

      <!-- 我的收藏 -->
      <template v-else-if="tab === 'favorites'">
        <EmptyState
          v-if="!favorites.length"
          icon="heart"
          title="还没有收藏任何作品"
          description="在视频详情页点击「收藏」，喜欢的作品就会出现在这里。"
          action-text="去发现作品"
          to="/search"
        />
        <div v-else class="video-grid">
          <VideoCard
            v-for="item in favorites"
            :key="item.video_id"
            :video="toVideoItem(item)"
            show-remove
            @remove="removeFavorite(item)"
          />
        </div>
      </template>

      <!-- 稍后观看 -->
      <template v-else-if="tab === 'watch-later'">
        <EmptyState
          v-if="!watchLater.length"
          icon="bookmark"
          title="稍后观看列表是空的"
          description="看到感兴趣但暂时没空看的作品，点一下「稍后观看」收藏起来。"
          action-text="去发现作品"
          to="/search"
        />
        <button v-else class="btn btn--primary" style="margin-bottom: 18px" @click="playLater">
          <AppIcon name="play" :size="16" />连续播放稍后观看
        </button>
        <div v-if="watchLater.length" class="video-grid">
          <VideoCard
            v-for="item in watchLater"
            :key="item.video_id"
            :video="toVideoItem(item)"
            show-remove
            @remove="removeWatchLater(item)"
          />
        </div>
      </template>

      <!-- 播放列表（自定义合集） -->
      <template v-else-if="tab === 'playlists'">
        <div class="pl-toolbar">
          <span class="pl-toolbar__count">共 {{ playlists.length }} 个播放列表</span>
          <button type="button" class="btn btn--primary btn--sm" @click="creatingPlaylist = !creatingPlaylist">
            <AppIcon :name="creatingPlaylist ? 'x' : 'plus'" :size="15" />{{ creatingPlaylist ? '取消新建' : '新建播放列表' }}
          </button>
        </div>

        <transition name="fade">
          <form v-if="creatingPlaylist" class="pl-create card" @submit.prevent="createPlaylist">
            <label class="field pl-create__name">
              <span class="field__label">名称</span>
              <input v-model="newName" class="input" type="text" maxlength="60" placeholder="例如：周末精选 / 某社团作品集" autofocus />
            </label>
            <label class="field pl-create__desc">
              <span class="field__label">简介（可选）</span>
              <input v-model="newDesc" class="input" type="text" maxlength="200" placeholder="给这个播放列表写一句备注" />
            </label>
            <button type="submit" class="btn btn--primary pl-create__submit" :disabled="creating">
              <span v-if="creating" class="spinner" style="width: 15px; height: 15px"></span>
              <AppIcon v-else name="check" :size="16" />创建
            </button>
          </form>
        </transition>

        <EmptyState
          v-if="!playlists.length"
          icon="playlist"
          title="还没有播放列表"
          description="把想一起看的作品整理成合集：在视频详情页点「加入播放列表」即可添加，支持排序、连播与整单下载。"
          action-text="新建第一个播放列表"
          @action="creatingPlaylist = true"
        />

        <div v-else class="pl-grid">
          <div v-for="item in playlists" :key="item.id" class="pl-card card">
            <router-link :to="`/playlist/${item.id}`" class="pl-card__link">
              <div
                class="pl-card__cover"
                :class="{
                  'is-single': item.covers.length === 1,
                  'is-double': item.covers.length === 2,
                  'is-triple': item.covers.length === 3,
                }"
              >
                <SmartImage v-for="(cover, index) in item.covers.slice(0, 4)" :key="index" :src="cover" :alt="item.name" icon="film" />
                <div v-if="!item.covers.length" class="pl-card__placeholder"><AppIcon name="playlist" :size="34" /></div>
                <span class="pl-card__count"><AppIcon name="film" :size="12" />{{ item.item_count }} 部</span>
                <span class="pl-card__play"><AppIcon name="play" :size="20" /></span>
              </div>
              <div class="pl-card__body">
                <h3 class="pl-card__name">{{ item.name }}</h3>
                <p v-if="item.description" class="pl-card__desc">{{ item.description }}</p>
                <p class="pl-card__meta">更新于 {{ relativeTime(item.updated_at) }}</p>
              </div>
            </router-link>
            <button
              type="button"
              class="pl-card__delete"
              title="删除播放列表"
              aria-label="删除播放列表"
              :disabled="deletingPlaylistId === item.id"
              @click="deletePlaylist(item)"
            >
              <AppIcon name="trash" :size="15" />
            </button>
          </div>
        </div>
      </template>

      <!-- 观看历史 -->
      <template v-else>
        <EmptyState
          v-if="!history.length"
          icon="clock"
          title="还没有观看记录"
          description="播放过的视频会自动记录进度，下次打开可以接着看。"
          action-text="去发现作品"
          to="/search"
        />
        <template v-else>
          <div class="history-tools">
            <div class="history-tools__row">
              <label class="history-search search-field">
                <AppIcon name="search" :size="15" />
                <input v-model="historyQuery" type="search" placeholder="搜索观看记录…" aria-label="搜索观看记录…" />
                <button
                  v-if="historyQuery"
                  type="button"
                  class="history-search__clear"
                  title="清空"
                  aria-label="清空"
                  @click="historyQuery = ''"
                >
                  <AppIcon name="x" :size="13" />
                </button>
              </label>
              <div class="history-filters">
                <button
                  v-for="option in historyFilters"
                  :key="option.key"
                  type="button"
                  class="chip chip--sm"
                  :class="{ 'is-active': historyFilter === option.key }"
                  @click="historyFilter = option.key"
                >
                  {{ option.label }}
                  <span class="history-filter__count">{{ historyFilterCount(option.key) }}</span>
                </button>
              </div>
              <button type="button" class="btn btn--danger btn--sm" @click="clearHistory">
                <AppIcon name="trash" :size="14" />清空历史
              </button>
            </div>
            <div class="history-tools__row history-tools__row--select">
              <label class="history-check">
                <input
                  type="checkbox"
                  :checked="allVisibleSelected"
                  :disabled="!filteredHistory.length"
                  @change="toggleSelectAllVisible"
                />
                <span>全选当前 {{ filteredHistory.length }} 条</span>
              </label>
              <span v-if="selectedHistory.length" class="history-selected">已选 {{ selectedHistory.length }} 条</span>
              <button
                type="button"
                class="btn btn--danger btn--sm"
                :disabled="!selectedHistory.length || historyBusy"
                @click="removeSelectedHistory"
              >
                <span v-if="historyBusy" class="spinner" style="width: 13px; height: 13px"></span>
                <AppIcon v-else name="trash" :size="14" />删除所选
              </button>
              <span class="history-tools__count">共 {{ history.length }} 条观看记录</span>
            </div>
          </div>

          <EmptyState
            v-if="!filteredHistory.length"
            icon="filter"
            title="没有符合条件的历史记录"
            description="换个关键词或切换筛选条件试试。"
            action-text="清除筛选"
            @action="resetHistoryFilter"
          />

          <ul v-else class="history-list">
            <li
              v-for="item in filteredHistory"
              :key="item.video_id"
              class="history-item card"
              :class="{ 'is-selected': selectedHistory.includes(item.video_id) }"
            >
              <label
                class="history-check history-check--item"
                :title="selectedHistory.includes(item.video_id) ? '取消选择' : '选择这条记录'"
              >
                <input
                  type="checkbox"
                  :checked="selectedHistory.includes(item.video_id)"
                  :aria-label="`选择：${item.title || item.video_id}`"
                  @change="toggleHistorySelect(item.video_id)"
                />
              </label>
              <router-link :to="resumeTo(item)" class="history-item__cover">
                <SmartImage :src="item.cover_url" :alt="item.title" />
                <span class="history-item__play"><AppIcon name="play" :size="18" /></span>
                <span v-if="item.duration" class="history-item__duration">{{ item.duration }}</span>
              </router-link>

              <div class="history-item__body">
                <router-link :to="resumeTo(item)" class="history-item__title">{{ item.title || item.video_id }}</router-link>
                <div class="history-item__meta">
                  <span class="history-item__time">{{ formatDateTime(item.watched_at) }} · {{ relativeTime(item.watched_at) }}</span>
                  <span v-if="item.finished" class="badge badge--success">已看完</span>
                  <span v-else class="badge badge--accent">
                    看到 {{ formatClock(item.position) }} / {{ historyTotal(item) }}
                  </span>
                </div>
                <div class="progress" :class="{ 'progress--success': item.finished }">
                  <div class="progress__bar" :style="{ width: `${historyPercent(item)}%` }"></div>
                </div>
              </div>

              <div class="history-item__actions">
                <router-link :to="resumeTo(item)" class="btn btn--primary btn--sm">
                  <AppIcon name="play" :size="14" />{{ item.finished ? '重新观看' : '继续观看' }}
                </router-link>
                <button
                  type="button"
                  class="btn btn--ghost btn--sm btn--icon"
                  :disabled="busyId === item.video_id"
                  title="删除这条记录"
                  @click="removeHistory(item)"
                >
                  <AppIcon name="x" :size="15" />
                </button>
              </div>
            </li>
          </ul>
        </template>
      </template>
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

.lib-head {
  margin-bottom: 18px;
}

.lib-head h1 {
  margin-top: 4px;
  font-size: clamp(24px, 3vw, 30px);
  font-weight: 800;
  letter-spacing: -0.01em;
}

.lib-head p {
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 14px;
}

.lib-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 22px;
}

.lib-tab {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 40px;
  padding: 0 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  background: var(--surface);
  color: var(--text-muted);
  font-family: inherit;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: all var(--transition-fast);
}

.lib-tab:hover {
  color: var(--text);
  border-color: var(--border-strong);
}

.lib-tab.is-active {
  background: linear-gradient(135deg, var(--accent), var(--accent-strong));
  border-color: transparent;
  color: #fff;
  box-shadow: 0 10px 22px -12px var(--accent-glow);
}

.lib-tab__count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 20px;
  padding: 0 6px;
  border-radius: var(--radius-pill);
  background: var(--surface-3);
  color: var(--text-muted);
  font-size: 11px;
  font-weight: 700;
}

.lib-tab.is-active .lib-tab__count {
  background: rgba(255, 255, 255, 0.24);
  color: #fff;
}

.lib-skeleton {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.lib-skeleton__row {
  height: 112px;
  border-radius: 18px;
}

.history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.history-tools {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 14px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 16px;
  background: var(--surface);
}

.history-tools__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.history-tools__row--select {
  padding-top: 10px;
  border-top: 1px dashed var(--border);
}

.history-search {
  flex: 1 1 220px;
  max-width: 340px;
  height: 36px;
  font-size: 13px;
}

.history-search input::-webkit-search-cancel-button {
  display: none;
}

.history-search__clear {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border: none;
  border-radius: 50%;
  background: var(--surface-3);
  color: var(--text-muted);
  cursor: pointer;
}

.history-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.chip--sm {
  height: 30px;
  padding: 0 11px;
  font-size: 12px;
}

.history-filter__count {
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

.chip.is-active .history-filter__count {
  background: var(--accent);
  color: #fff;
}

.history-check {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--text-muted);
  font-size: 12.5px;
  cursor: pointer;
  user-select: none;
}

.history-check input[type='checkbox'] {
  width: 16px;
  height: 16px;
  margin: 0;
  accent-color: var(--accent);
  cursor: pointer;
}

.history-check--item {
  flex: none;
  padding: 4px;
}

.history-selected {
  color: var(--accent);
  font-size: 12.5px;
  font-weight: 700;
}

.history-tools__count {
  margin-left: auto;
  color: var(--text-faint);
  font-size: 12.5px;
}

.history-item.is-selected {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.history-head__count {
  color: var(--text-faint);
  font-size: 13px;
}

.history-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.history-item {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 12px 14px;
  border-radius: 18px;
  transition: border-color var(--transition-fast), background-color var(--transition-fast);
}

.history-item:hover {
  border-color: var(--border-strong);
  background: var(--surface-hover);
}

.history-item__cover {
  position: relative;
  flex: none;
  width: 176px;
  aspect-ratio: 16 / 9;
  border-radius: 12px;
  overflow: hidden;
  background: var(--surface-2);
}

.history-item__play {
  position: absolute;
  left: 50%;
  top: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  background: rgba(8, 8, 14, 0.62);
  color: #fff;
  opacity: 0;
  transform: translate(-50%, -50%) scale(0.8);
  transition: opacity var(--transition-base), transform var(--transition-base), background-color var(--transition-fast);
  backdrop-filter: blur(6px);
}

.history-item__cover:hover .history-item__play {
  opacity: 1;
  transform: translate(-50%, -50%) scale(1);
  background: var(--accent);
}

.history-item__duration {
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

.history-item__body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.history-item__title {
  font-size: 15px;
  font-weight: 700;
  line-height: 1.45;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  transition: color var(--transition-fast);
}

.history-item__title:hover {
  color: var(--accent);
}

.history-item__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
  color: var(--text-faint);
  font-size: 12px;
}

.history-item__actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
}

/* ------------------------------- 播放列表 ------------------------------- */
.pl-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.pl-toolbar__count {
  color: var(--text-faint);
  font-size: 13px;
}

.pl-create {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px;
  padding: 16px 18px;
  margin-bottom: 16px;
  border-radius: 18px;
}

.pl-create__name {
  flex: 1 1 220px;
}

.pl-create__desc {
  flex: 1 1 260px;
}

.pl-create__submit {
  height: 42px;
  padding: 0 20px;
}

.pl-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 16px;
}

.pl-card {
  position: relative;
  border-radius: 18px;
  transition: transform var(--transition-base), border-color var(--transition-fast), background-color var(--transition-fast);
}

.pl-card:hover {
  transform: translateY(-4px);
  border-color: var(--border-strong);
  background: var(--surface-hover);
}

.pl-card__link {
  display: block;
  padding: 12px 12px 14px;
}

.pl-card__cover {
  position: relative;
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  grid-template-rows: repeat(2, 1fr);
  gap: 3px;
  aspect-ratio: 16 / 9;
  border-radius: 12px;
  overflow: hidden;
  background: var(--surface-2);
  box-shadow: var(--shadow-card);
  isolation: isolate;
}

.pl-card__cover.is-single {
  grid-template-columns: 1fr;
  grid-template-rows: 1fr;
}

.pl-card__cover.is-double {
  grid-template-columns: repeat(2, 1fr);
  grid-template-rows: 1fr;
}

.pl-card__cover.is-triple > :first-child {
  grid-row: span 2;
}

.pl-card__cover > :deep(.smart-image) {
  width: 100%;
  height: 100%;
  min-height: 0;
}

.pl-card__cover > :deep(.smart-image) {
  border-radius: 0;
}

.pl-card__placeholder {
  grid-column: 1 / -1;
  grid-row: 1 / -1;
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  color: var(--text-faint);
  background: linear-gradient(135deg, var(--surface-2), var(--surface-3));
}

.pl-card__count {
  position: absolute;
  left: 8px;
  bottom: 8px;
  z-index: 2;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 7px;
  background: rgba(8, 8, 14, 0.72);
  color: #fff;
  font-size: 11px;
  font-weight: 700;
  line-height: 1.5;
  backdrop-filter: blur(6px);
}

.pl-card__play {
  position: absolute;
  left: 50%;
  top: 50%;
  z-index: 2;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border-radius: 50%;
  background: var(--accent);
  color: #fff;
  box-shadow: 0 10px 26px -8px rgba(0, 0, 0, 0.6);
  opacity: 0;
  transform: translate(-50%, -50%) scale(0.75);
  transition: opacity var(--transition-base), transform var(--transition-base);
}

.pl-card:hover .pl-card__play {
  opacity: 1;
  transform: translate(-50%, -50%) scale(1);
}

.pl-card__body {
  padding: 11px 4px 0;
}

.pl-card__name {
  font-size: 15px;
  font-weight: 800;
  line-height: 1.4;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  transition: color var(--transition-fast);
}

.pl-card:hover .pl-card__name {
  color: var(--accent);
}

.pl-card__desc {
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.55;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.pl-card__meta {
  margin-top: 6px;
  color: var(--text-faint);
  font-size: 12px;
}

.pl-card__delete {
  position: absolute;
  top: 20px;
  right: 20px;
  z-index: 3;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border: none;
  border-radius: 50%;
  background: rgba(8, 8, 14, 0.72);
  color: #fff;
  cursor: pointer;
  opacity: 0;
  backdrop-filter: blur(6px);
  transition: opacity var(--transition-fast), background-color var(--transition-fast), transform var(--transition-fast);
}

.pl-card:hover .pl-card__delete,
.pl-card__delete:focus-visible {
  opacity: 1;
}

.pl-card__delete:hover {
  background: var(--danger);
  transform: scale(1.08);
}

@media (hover: none) {
  .pl-card__delete {
    opacity: 1;
  }
  .pl-card__play {
    display: none;
  }
}

@media (max-width: 760px) {
  .history-search {
    max-width: none;
  }
  .history-tools__count {
    margin-left: 0;
  }
  .history-item {
    flex-wrap: wrap;
    gap: 12px;
    padding: 12px;
  }
  .history-item__cover {
    width: 128px;
  }
  .history-item__body {
    flex: 1 1 55%;
  }
  .history-item__actions {
    width: 100%;
    justify-content: flex-end;
  }
}
</style>
