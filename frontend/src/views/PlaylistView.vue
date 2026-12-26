<script setup lang="ts">
import { confirmAction } from '@/components/ConfirmDialog.vue'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { playlistApi } from '@/api'
import { getApiErrorMessage, isAbortError } from '@/api/http'
import type { PlaylistDetail, PlaylistItem } from '@/types'
import { formatClock, formatViews, parseDurationText, qualityLabel, relativeTime } from '@/utils/format'
import {
  AUTOPLAY_STORAGE_KEY,
  LOOP_MODE_OPTIONS,
  findFirstUnwatchedIndex,
  isWatchFinished,
  loadAutoplayPrefs,
  saveAutoplayPrefs,
  watchPercent,
} from '@/utils/autoplay'
import { useToast } from '@/stores/toast'
import { useDownloadsStore } from '@/stores/downloads'
import AppIcon from '@/components/AppIcon.vue'
import SmartImage from '@/components/SmartImage.vue'
import EmptyState from '@/components/EmptyState.vue'
import ErrorState from '@/components/ErrorState.vue'

const route = useRoute()
const router = useRouter()
const toast = useToast()
const downloads = useDownloadsStore()

const playlistId = computed(() => Number(route.params.id))
const detail = ref<PlaylistDetail | null>(null)
const loading = ref(true)
const error = ref('')
const notFound = ref(false)

let controller: AbortController | null = null
let seq = 0

async function load() {
  const id = playlistId.value
  if (!Number.isFinite(id) || id <= 0) {
    loading.value = false
    notFound.value = true
    error.value = '无效的播放列表 ID'
    return
  }
  controller?.abort()
  controller = new AbortController()
  const current = ++seq
  loading.value = true
  error.value = ''
  notFound.value = false
  try {
    const data = await playlistApi.get(id, controller.signal)
    if (current === seq) detail.value = data
  } catch (e) {
    if (isAbortError(e) || current !== seq) return
    notFound.value = (e as { status?: number }).status === 404
    error.value = getApiErrorMessage(e, '播放列表加载失败')
    detail.value = null
  } finally {
    if (current === seq) loading.value = false
  }
}

watch(
  playlistId,
  () => {
    void load()
  },
  { immediate: true },
)

/* ------------------------------- 连播偏好与观看进度 ------------------------------- */
const autoplayPrefs = reactive(loadAutoplayPrefs())
watch(
  autoplayPrefs,
  (value) => {
    saveAutoplayPrefs({
      autoplay: value.autoplay,
      loopMode: value.loopMode,
      skipWatched: value.skipWatched,
    })
  },
  { deep: true },
)

function onWindowStorage(event: StorageEvent) {
  if (event.key !== AUTOPLAY_STORAGE_KEY) return
  const next = loadAutoplayPrefs()
  autoplayPrefs.autoplay = next.autoplay
  autoplayPrefs.loopMode = next.loopMode
  autoplayPrefs.skipWatched = next.skipWatched
}

onBeforeUnmount(() => {
  controller?.abort()
  document.removeEventListener('click', onDocClick)
  window.removeEventListener('storage', onWindowStorage)
})

onMounted(() => window.addEventListener('storage', onWindowStorage))

function itemWatch(item: PlaylistItem) {
  return {
    position: item.watch_position || 0,
    duration: item.watch_duration || 0,
    finished: Boolean(item.watch_finished),
  }
}

function isPlaylistItemWatched(item: PlaylistItem): boolean {
  return isWatchFinished(itemWatch(item))
}

function isWatchedById(videoId: string): boolean {
  const found = detail.value?.items.find((item) => item.video_id === videoId)
  return found ? isPlaylistItemWatched(found) : false
}

function itemPercent(item: PlaylistItem): number {
  return watchPercent(itemWatch(item))
}

function watchStatusText(item: PlaylistItem): string {
  return `看到 ${formatClock(item.watch_position)}（${itemPercent(item)}%）`
}

const watchedCount = computed(() => (detail.value?.items || []).filter(isPlaylistItemWatched).length)
const firstUnwatchedIndex = computed(() =>
  findFirstUnwatchedIndex(detail.value?.items || [], isWatchedById),
)

/** 「播放全部」起点：开启跳过已看完且存在未看条目时，从第一个未看完条目起播 */
const primaryPlayItem = computed(() => {
  const items = detail.value?.items || []
  if (!items.length) return null
  if (autoplayPrefs.skipWatched && firstUnwatchedIndex.value > 0) return items[firstUnwatchedIndex.value]
  return items[0]
})

const primaryPlayLabel = computed(() => {
  const items = detail.value?.items || []
  if (autoplayPrefs.skipWatched && firstUnwatchedIndex.value > 0) {
    return `继续播放（第 ${firstUnwatchedIndex.value + 1} 部）`
  }
  if (autoplayPrefs.skipWatched && firstUnwatchedIndex.value === -1 && items.length) {
    return '从头重播全部'
  }
  return '播放全部'
})

const showPlayFromStart = computed(() => {
  const items = detail.value?.items || []
  return Boolean(autoplayPrefs.skipWatched && firstUnwatchedIndex.value > 0 && items.length > 1)
})

/* ------------------------------- 汇总信息 ------------------------------- */
const totalText = computed(() => {
  const seconds = (detail.value?.items || []).reduce((sum, item) => sum + parseDurationText(item.duration), 0)
  if (!seconds) return ''
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.round((seconds % 3600) / 60)
  return hours > 0 ? `${hours} 小时 ${minutes} 分` : `${Math.max(1, Math.round(seconds / 60))} 分钟`
})

function playLink(videoId: string) {
  return { path: `/video/${videoId}`, query: { playlist: String(playlistId.value) } }
}

/* ------------------------------- 编辑信息 ------------------------------- */
const editing = ref(false)
const editName = ref('')
const editDesc = ref('')
const savingMeta = ref(false)

function startEdit() {
  if (!detail.value) return
  editing.value = true
  editName.value = detail.value.name
  editDesc.value = detail.value.description
}

async function saveMeta() {
  if (!detail.value || savingMeta.value) return
  const name = editName.value.trim()
  if (!name) {
    toast.error('名称不能为空')
    return
  }
  savingMeta.value = true
  try {
    detail.value = await playlistApi.update(detail.value.id, { name, description: editDesc.value.trim() })
    editing.value = false
    toast.success('播放列表信息已更新')
  } catch (e) {
    toast.error(getApiErrorMessage(e, '保存失败'))
  } finally {
    savingMeta.value = false
  }
}

/* ------------------------------- 删除合集 ------------------------------- */
const deleting = ref(false)

async function removePlaylist() {
  if (!detail.value || deleting.value) return
  if (!(await confirmAction(`确定删除播放列表「${detail.value.name}」吗？\n仅删除合集关系，不会删除视频或已下载的文件。`))) return
  deleting.value = true
  try {
    await playlistApi.remove(detail.value.id)
    toast.info('已删除播放列表')
    await router.push({ path: '/library', query: { tab: 'playlists' } })
  } catch (e) {
    toast.error(getApiErrorMessage(e, '删除失败'))
  } finally {
    deleting.value = false
  }
}

/* ------------------------------- 下载全部 ------------------------------- */
const qualityOptions = [
  { value: '1080p', label: '1080P' },
  { value: '720p', label: '720P' },
  { value: '480p', label: '480P' },
]
const downloadMenuOpen = ref(false)
const downloadBoxRef = ref<HTMLElement | null>(null)
const downloadBusy = ref('')

async function downloadAll(quality: string) {
  if (!detail.value || downloadBusy.value) return
  downloadBusy.value = quality
  try {
    const ids = detail.value.items.map((item) => item.video_id)
    const records = await downloads.startBatch(ids, quality)
    downloadMenuOpen.value = false
    toast.success(`已加入下载队列：${records.length} 个任务（${qualityLabel(quality)}）`)
  } catch (e) {
    toast.error(getApiErrorMessage(e, '批量下载失败'))
  } finally {
    downloadBusy.value = ''
  }
}

function onDocClick(event: MouseEvent) {
  if (!downloadMenuOpen.value) return
  const box = downloadBoxRef.value
  if (box && !box.contains(event.target as Node)) downloadMenuOpen.value = false
}

onMounted(() => document.addEventListener('click', onDocClick))

/* ------------------------------- 条目操作 ------------------------------- */
const busyVideoId = ref('')

async function removeItem(videoId: string) {
  if (!detail.value || busyVideoId.value) return
  busyVideoId.value = videoId
  try {
    detail.value = await playlistApi.removeItem(detail.value.id, videoId)
    toast.info('已从播放列表移除')
  } catch (e) {
    toast.error(getApiErrorMessage(e, '移除失败'))
  } finally {
    busyVideoId.value = ''
  }
}

async function moveItem(index: number, direction: -1 | 1) {
  if (!detail.value || busyVideoId.value) return
  const target = index + direction
  const current = detail.value
  if (target < 0 || target >= current.items.length) return
  const items = [...current.items]
  ;[items[index], items[target]] = [items[target], items[index]]
  const orderedIds = items.map((item) => item.video_id)
  busyVideoId.value = 'reorder'
  // 乐观更新，失败时回滚
  detail.value = { ...current, items: items.map((item, position) => ({ ...item, position })) }
  try {
    detail.value = await playlistApi.reorder(current.id, orderedIds)
  } catch (e) {
    detail.value = current
    toast.error(getApiErrorMessage(e, '调整顺序失败'))
  } finally {
    busyVideoId.value = ''
  }
}
</script>

<template>
  <div class="page playlist-page">
    <div class="container">
      <div class="playlist-topbar">
        <router-link :to="{ path: '/library', query: { tab: 'playlists' } }" class="btn btn--ghost btn--sm">
          <AppIcon name="chevron-left" :size="15" />全部播放列表
        </router-link>
      </div>

      <!-- 加载骨架 -->
      <div v-if="loading" class="pl-skeleton" aria-hidden="true">
        <div class="skeleton" style="height: 196px; border-radius: 22px"></div>
        <div v-for="index in 3" :key="index" class="skeleton" style="height: 86px; border-radius: 16px; margin-top: 12px"></div>
      </div>

      <ErrorState
        v-else-if="error"
        :title="notFound ? '播放列表不存在' : '播放列表加载失败'"
        :message="notFound ? '这个播放列表可能已被删除，或者链接有误。' : error"
        @retry="load"
      >
        <router-link v-if="notFound" :to="{ path: '/library', query: { tab: 'playlists' } }" class="btn btn--ghost">
          返回播放列表
        </router-link>
      </ErrorState>

      <template v-else-if="detail">
        <!-- 合集头部 -->
        <header class="pl-hero card">
          <div
            class="pl-hero__mosaic"
            :class="{
              'is-single': detail.covers.length === 1,
              'is-double': detail.covers.length === 2,
              'is-triple': detail.covers.length === 3,
            }"
            aria-hidden="true"
          >
            <SmartImage v-for="(cover, index) in detail.covers.slice(0, 4)" :key="index" :src="cover" :alt="detail.name" icon="film" />
            <div v-if="!detail.covers.length" class="pl-hero__placeholder"><AppIcon name="playlist" :size="40" /></div>
          </div>

          <div class="pl-hero__main">
            <template v-if="!editing">
              <span class="eyebrow">PLAYLIST</span>
              <h1>{{ detail.name }}</h1>
              <p v-if="detail.description" class="pl-hero__desc">{{ detail.description }}</p>
              <p class="pl-hero__meta">
                {{ detail.item_count }} 部作品<template v-if="totalText"> · 总时长约 {{ totalText }}</template>
                <template v-if="watchedCount"> · 已看完 {{ watchedCount }} / {{ detail.item_count }} 部</template> · 更新于
                {{ relativeTime(detail.updated_at) }}
              </p>

              <div class="pl-hero__actions">
                <router-link v-if="primaryPlayItem" :to="playLink(primaryPlayItem.video_id)" class="btn btn--primary">
                  <AppIcon name="play" :size="16" />{{ primaryPlayLabel }}
                </router-link>
                <router-link
                  v-if="showPlayFromStart && detail.items.length"
                  :to="playLink(detail.items[0].video_id)"
                  class="btn btn--ghost btn--sm"
                  title="忽略观看进度，从第一部开始播放"
                >
                  从头播放
                </router-link>

                <div v-if="detail.items.length" ref="downloadBoxRef" class="download-box">
                  <button type="button" class="btn btn--soft" :disabled="downloadBusy !== ''" @click="downloadMenuOpen = !downloadMenuOpen">
                    <span v-if="downloadBusy" class="spinner" style="width: 15px; height: 15px"></span>
                    <AppIcon v-else name="download" :size="16" />下载全部
                    <AppIcon name="chevron-down" :size="14" />
                  </button>
                  <transition name="fade">
                    <div v-if="downloadMenuOpen" class="download-menu card">
                      <p class="download-menu__title">选择清晰度，批量加入队列</p>
                      <button
                        v-for="option in qualityOptions"
                        :key="option.value"
                        type="button"
                        class="download-menu__item"
                        :disabled="downloadBusy !== ''"
                        @click="downloadAll(option.value)"
                      >
                        <span class="download-menu__quality">{{ option.label }}</span>
                        <span class="download-menu__sub">{{ detail.items.length }} 个任务</span>
                      </button>
                    </div>
                  </transition>
                </div>

                <button type="button" class="btn btn--ghost" @click="startEdit">
                  <AppIcon name="pencil" :size="15" />编辑信息
                </button>
                <button type="button" class="btn btn--danger" :disabled="deleting" @click="removePlaylist">
                  <span v-if="deleting" class="spinner" style="width: 14px; height: 14px"></span>
                  <AppIcon v-else name="trash" :size="15" />删除
                </button>
              </div>

              <div v-if="detail.items.length" class="pl-playback-prefs">
                <span class="pl-playback-prefs__label">连播偏好</span>
                <label class="pl-pref-chip" :class="{ 'is-on': autoplayPrefs.autoplay }" title="播完后是否自动播放下一部">
                  <input v-model="autoplayPrefs.autoplay" type="checkbox" />自动连播
                </label>
                <select v-model="autoplayPrefs.loopMode" class="input pl-pref-select" aria-label="连播模式" title="连播模式">
                  <option v-for="opt in LOOP_MODE_OPTIONS" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
                </select>
                <label
                  class="pl-pref-chip"
                  :class="{ 'is-on': autoplayPrefs.skipWatched }"
                  title="自动连播与「播放全部」跳过已看完作品（手动切集不跳过）"
                >
                  <input v-model="autoplayPrefs.skipWatched" type="checkbox" />跳过已看完
                </label>
              </div>
            </template>

            <form v-else class="pl-edit" @submit.prevent="saveMeta">
              <label class="field">
                <span class="field__label">名称</span>
                <input v-model="editName" class="input" type="text" maxlength="60" />
              </label>
              <label class="field">
                <span class="field__label">简介（可选）</span>
                <input v-model="editDesc" class="input" type="text" maxlength="200" placeholder="给这个播放列表写一句备注" />
              </label>
              <div class="pl-edit__actions">
                <button type="submit" class="btn btn--primary btn--sm" :disabled="savingMeta">
                  <span v-if="savingMeta" class="spinner" style="width: 14px; height: 14px"></span>
                  <AppIcon v-else name="check" :size="15" />保存
                </button>
                <button type="button" class="btn btn--ghost btn--sm" :disabled="savingMeta" @click="editing = false">取消</button>
              </div>
            </form>
          </div>
        </header>

        <!-- 空合集 -->
        <EmptyState
          v-if="!detail.items.length"
          icon="playlist"
          title="这个播放列表还是空的"
          description="在视频详情页点击「加入播放列表」，把喜欢的作品收进来；之后可以在这里排序、连播与整单下载。"
          action-text="去发现作品"
          to="/search"
        />

        <!-- 条目列表 -->
        <ol v-else class="pl-items">
          <li v-for="(item, index) in detail.items" :key="item.video_id" class="pl-item card">
            <span class="pl-item__index">{{ String(index + 1).padStart(2, '0') }}</span>
            <router-link :to="playLink(item.video_id)" class="pl-item__thumb">
              <SmartImage :src="item.cover_url" :alt="item.title" />
              <span class="pl-item__play"><AppIcon name="play" :size="18" /></span>
              <span v-if="isPlaylistItemWatched(item)" class="pl-item__done">
                <AppIcon name="check" :size="11" />已看完
              </span>
              <i v-if="itemPercent(item) > 0" class="pl-item__bar">
                <b :style="{ width: itemPercent(item) + '%' }"></b>
              </i>
            </router-link>
            <div class="pl-item__body">
              <router-link :to="playLink(item.video_id)" class="pl-item__title">{{ item.title || item.video_id }}</router-link>
              <p class="pl-item__meta">
                <span v-if="item.duration">{{ item.duration }}</span>
                <span v-if="item.view_count">{{ formatViews(item.view_count) }} 次观看</span>
                <span v-if="item.like_rate">好评 {{ item.like_rate }}</span>
                <span v-if="isPlaylistItemWatched(item)" class="pl-item__state is-done">已看完</span>
                <span v-else-if="item.watch_position > 5" class="pl-item__state">{{ watchStatusText(item) }}</span>
              </p>
            </div>
            <div class="pl-item__actions">
              <button
                type="button"
                class="btn btn--ghost btn--sm btn--icon"
                :disabled="index === 0 || busyVideoId === 'reorder'"
                title="上移"
                aria-label="上移"
                @click="moveItem(index, -1)"
              >
                <AppIcon name="chevron-up" :size="15" />
              </button>
              <button
                type="button"
                class="btn btn--ghost btn--sm btn--icon"
                :disabled="index === detail.items.length - 1 || busyVideoId === 'reorder'"
                title="下移"
                aria-label="下移"
                @click="moveItem(index, 1)"
              >
                <AppIcon name="chevron-down" :size="15" />
              </button>
              <router-link :to="playLink(item.video_id)" class="btn btn--primary btn--sm">
                <AppIcon name="play" :size="14" />播放
              </router-link>
              <button
                type="button"
                class="btn btn--ghost btn--sm btn--icon"
                :disabled="busyVideoId === item.video_id"
                title="移出播放列表"
                aria-label="移出播放列表"
                @click="removeItem(item.video_id)"
              >
                <AppIcon name="x" :size="15" />
              </button>
            </div>
          </li>
        </ol>
      </template>
    </div>
  </div>
</template>

<style scoped>
.playlist-topbar {
  margin-bottom: 14px;
}

.eyebrow {
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.18em;
  color: var(--accent);
}

.pl-skeleton {
  display: flex;
  flex-direction: column;
}

.pl-hero {
  display: flex;
  gap: 22px;
  padding: 20px 22px;
  border-radius: 22px;
}

.pl-hero__mosaic {
  position: relative;
  flex: none;
  width: 232px;
  aspect-ratio: 16 / 10;
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  grid-template-rows: repeat(2, 1fr);
  gap: 3px;
  border-radius: 16px;
  overflow: hidden;
  background: var(--surface-2);
  box-shadow: var(--shadow-card);
}

.pl-hero__mosaic.is-single {
  grid-template-columns: 1fr;
}

.pl-hero__mosaic.is-double {
  grid-template-rows: 1fr;
}

.pl-hero__mosaic.is-triple > :first-child {
  grid-row: span 2;
}

.pl-hero__mosaic > :deep(.smart-image) {
  width: 100%;
  height: 100%;
  min-height: 0;
}

.pl-hero__placeholder {
  grid-column: 1 / -1;
  grid-row: 1 / -1;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text-faint);
  background: linear-gradient(135deg, var(--surface-2), var(--surface-3));
}

.pl-hero__main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  justify-content: center;
}

.pl-hero__main h1 {
  margin-top: 4px;
  font-size: clamp(21px, 2.6vw, 28px);
  font-weight: 800;
  line-height: 1.3;
  letter-spacing: -0.01em;
  word-break: break-word;
}

.pl-hero__desc {
  margin-top: 6px;
  color: var(--text-muted);
  font-size: 14px;
  line-height: 1.7;
  white-space: pre-line;
  word-break: break-word;
}

.pl-hero__meta {
  margin-top: 8px;
  color: var(--text-faint);
  font-size: 13px;
}

.pl-hero__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 16px;
}

.pl-edit {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.pl-edit__actions {
  display: flex;
  gap: 8px;
}

.pl-playback-prefs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
}

.pl-playback-prefs__label {
  color: var(--text-faint);
  font-size: 12px;
  font-weight: 600;
}

.pl-pref-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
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

.pl-pref-chip input {
  accent-color: var(--accent);
  margin: 0;
}

.pl-pref-chip.is-on {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
}

.pl-pref-select {
  width: auto;
  height: 30px;
  padding: 0 28px 0 10px;
  border-radius: var(--radius-pill);
  font-size: 12px;
  font-weight: 600;
}

/* 下载菜单（与详情页风格一致） */
.download-box {
  position: relative;
}

.download-menu {
  position: absolute;
  top: calc(100% + 8px);
  left: 0;
  z-index: 30;
  width: 210px;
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

/* 条目列表 */
.pl-items {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 18px;
}

.pl-item {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 12px 14px;
  border-radius: 16px;
  transition: border-color var(--transition-fast), background-color var(--transition-fast);
}

.pl-item:hover {
  border-color: var(--border-strong);
  background: var(--surface-hover);
}

.pl-item__index {
  flex: none;
  width: 30px;
  text-align: center;
  color: var(--text-faint);
  font-size: 17px;
  font-weight: 800;
  font-style: italic;
  font-variant-numeric: tabular-nums;
}

.pl-item__thumb {
  position: relative;
  flex: none;
  width: 132px;
  aspect-ratio: 16 / 9;
  border-radius: 10px;
  overflow: hidden;
  background: var(--surface-2);
}

.pl-item__play {
  position: absolute;
  left: 50%;
  top: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border-radius: 50%;
  background: rgba(8, 8, 14, 0.62);
  color: #fff;
  opacity: 0;
  transform: translate(-50%, -50%) scale(0.8);
  transition: opacity var(--transition-base), transform var(--transition-base), background-color var(--transition-fast);
  backdrop-filter: blur(6px);
}

.pl-item__done {
  position: absolute;
  top: 5px;
  right: 5px;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px 6px;
  border-radius: 6px;
  background: rgba(16, 122, 87, 0.9);
  color: #fff;
  font-size: 10.5px;
  font-weight: 700;
}

.pl-item__bar {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  height: 3px;
  background: rgba(255, 255, 255, 0.24);
}

.pl-item__bar b {
  display: block;
  height: 100%;
  background: var(--accent);
}

.pl-item__state {
  color: var(--text-muted);
  font-weight: 600;
}

.pl-item__state.is-done {
  color: var(--success, #10b981);
}

.pl-item__thumb:hover .pl-item__play {
  opacity: 1;
  transform: translate(-50%, -50%) scale(1);
  background: var(--accent);
}

.pl-item__body {
  flex: 1;
  min-width: 0;
}

.pl-item__title {
  display: block;
  font-size: 15px;
  font-weight: 700;
  line-height: 1.45;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  transition: color var(--transition-fast);
}

.pl-item__title:hover {
  color: var(--accent);
}

.pl-item__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 12px;
  margin-top: 5px;
  color: var(--text-faint);
  font-size: 12px;
}

.pl-item__actions {
  display: flex;
  align-items: center;
  gap: 5px;
  flex: none;
}

@media (hover: none) {
  .pl-item__play {
    display: none;
  }
}

@media (max-width: 760px) {
  .pl-hero {
    flex-direction: column;
    padding: 16px;
    gap: 14px;
  }
  .pl-hero__mosaic {
    width: 100%;
    aspect-ratio: 16 / 8;
  }
  .pl-hero__actions .btn {
    height: 36px;
    padding: 0 14px;
    font-size: 13px;
  }
  .pl-item {
    flex-wrap: wrap;
    gap: 10px;
    padding: 12px;
  }
  .pl-item__index {
    display: none;
  }
  .pl-item__thumb {
    width: 120px;
  }
  .pl-item__body {
    flex: 1 1 50%;
  }
  .pl-item__actions {
    width: 100%;
    justify-content: flex-end;
  }
}
</style>
