<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { genreTitle } from '@/stores/channels'
import { useToast } from '@/stores/toast'
import { isWatchFinished } from '@/utils/autoplay'
import { libraryApi, videoApi } from '@/api'
import { getApiErrorMessage, isAbortError } from '@/api/http'
import type { OptionItem, SearchOptions, SearchResult, VideoItem } from '@/types'
import { buildSearchQuery, parseSearchRoute, prepareTagAliases, stateToApiParams, type SearchState } from '@/utils/siteQuery'
import { clearSearchHistory, loadSearchHistory, pushSearchHistory } from '@/utils/searchHistory'
import AppIcon from '@/components/AppIcon.vue'
import CoverShowcase from '@/components/CoverShowcase.vue'
import PageNav from '@/components/PageNav.vue'
import VideoCard from '@/components/VideoCard.vue'
import LoadingGrid from '@/components/LoadingGrid.vue'
import EmptyState from '@/components/EmptyState.vue'
import ErrorState from '@/components/ErrorState.vue'
import FormToggle from '@/components/FormToggle.vue'

const route = useRoute()
const router = useRouter()

const state = computed<SearchState>(() => parseSearchRoute(route.query))
const keywordInput = ref(state.value.q)
const recent = ref<string[]>(loadSearchHistory())
watch(
  () => state.value.q,
  (q) => {
    keywordInput.value = q
    if (q) recent.value = pushSearchHistory(q)
  },
  { immediate: true },
)

const options = ref<SearchOptions | null>(null)
const optionsError = ref(false)
const panelOpen = ref(false)
const expandedGroups = ref<Record<string, boolean>>({})
const tagSearch = ref('')
const visibleGroups = computed(() => {
  const term = tagSearch.value.trim().toLowerCase()
  const groups = options.value?.tags || []
  if (!term) return groups
  return groups.map(group => ({
    ...group, items: group.items.filter(item => [item.label, item.value].some(text => text.toLowerCase().includes(term))),
  })).filter(group => group.items.length)
})

// 部分布局只返回标签，排序和时长仍需提交原始繁体值。
function choices(items: OptionItem[] = [], defaults: Record<string, string>, selected: string) {
  const options = new Map(Object.entries(defaults))
  for (const item of items) {
    if (!options.has(item.value)) options.set(item.value, item.label)
  }
  if (selected && !options.has(selected)) options.set(selected, selected)
  return Array.from(options, ([value, label]) => ({ value, label }))
}
const sortChoices = computed(() => choices(options.value?.sorts, {
  最新上市: '最新上市', 最新上傳: '最新上传', 本日排行: '本日排行', 本週排行: '本周排行',
  本月排行: '本月排行', 觀看次數: '观看次数', 讚好比例: '好评率', 他們在看: '他们在看', 時長最長: '时长最长',
}, state.value.sort))
const durationChoices = computed(() => choices(options.value?.durations, {
  ...Object.fromEntries([1, 5, 10, 20, 30, 60].map(n => [n + ' 分鐘 +', n + ' 分钟以上'])),
  '0 - 10 分鐘': '10 分钟以内', '0 - 20 分鐘': '20 分钟以内',
}, state.value.duration))
const scope = computed(() => {
  const genre = state.value.genre
  return genreTitle(labelOf(options.value?.genres, genre)) || '搜索作品'
})

const result = ref<SearchResult | null>(null)
const toast = useToast()
const hideWatched = ref(false)
const watched = ref(new Set<string>())
const added = ref(new Set<string>())
const queueReady = ref(false)
const queueLoading = ref(false)
const queueController = new AbortController()

async function loadQueue() {
  queueLoading.value = true
  try {
    const items = await libraryApi.watchLater(queueController.signal)
    added.value = new Set(items.map(item => item.video_id))
    queueReady.value = true
  } catch (error) {
    if (!isAbortError(error)) toast.error(getApiErrorMessage(error, '稍后观看加载失败'))
  } finally {
    queueLoading.value = false
  }
}
const saving = ref(new Set<string>())
const visibleVideos = computed(() => (result.value?.videos || []).filter(
  (video) => !hideWatched.value || !watched.value.has(video.video_id),
))

async function queueVideo(video: VideoItem) {
  const id = video.video_id
  if (!queueReady.value || saving.value.has(id)) return
  saving.value.add(id)
  try {
    if (added.value.has(id)) {
      await libraryApi.removeWatchLater(id)
      added.value.delete(id)
      toast.info('已移出稍后观看')
      return
    }
    const { title, cover_url, duration, view_count, like_rate } = video
    await libraryApi.addWatchLater(id, { title, cover_url, duration, view_count, like_rate })
    added.value.add(id)
    toast.success('已加入稍后观看')
  } catch (e) {
    toast.error(getApiErrorMessage(e, '操作失败'))
  } finally {
    saving.value.delete(id)
  }
}

async function loadWatched(videos: VideoItem[], current: number, signal: AbortSignal) {
  if (!videos.length) return
  try {
    const rows = await libraryApi.historyLookup(videos.map((video) => video.video_id), signal)
    if (current === seq) watched.value = new Set(rows.filter((row) =>
      isWatchFinished({ position: row.position, duration: row.duration_seconds, finished: row.finished }),
    ).map((row) => row.video_id))
  } catch {
    if (current === seq && !signal.aborted) toast.info('观看进度暂不可用')
  }
}
const loading = ref(false)
const error = ref('')
let controller: AbortController | null = null
let seq = 0

const currentYear = new Date().getFullYear()
const yearOptions = Array.from({ length: currentYear - 1999 }, (_, i) => currentYear - i)
const monthOptions = Array.from({ length: 12 }, (_, i) => i + 1)

const hasFilters = computed(() => {
  const s = state.value
  return Boolean(s.sort || s.duration || s.date || s.type || s.tags.length || s.year || s.month || s.broad)
})

const hasAnyCondition = computed(() => hasFilters.value || Boolean(state.value.q))

function apply(partial: Partial<SearchState>) {
  const next: SearchState = {
    ...state.value,
    ...partial,
    page: partial.page ?? 1,
  }
  router.push({ path: '/search', query: buildSearchQuery(next) })
}

const hotTags = computed<OptionItem[]>(() => {
  const seen = new Set<string>()
  const items: OptionItem[] = []
  for (const group of options.value?.tags || []) {
    for (const item of group.items) {
      if (seen.has(item.value)) continue
      seen.add(item.value)
      items.push(item)
      if (items.length >= 18) return items
    }
  }
  return items
})

function submitKeyword() {
  const value = keywordInput.value.trim()
  if (value) recent.value = pushSearchHistory(value)
  apply({ q: value })
}

function applyRecent(term: string) {
  keywordInput.value = term
  recent.value = pushSearchHistory(term)
  apply({ q: term })
}

function clearRecent() {
  clearSearchHistory()
  recent.value = []
}

function toggleTag(value: string) {
  const tags = state.value.tags.includes(value)
    ? state.value.tags.filter((tag) => tag !== value)
    : [...state.value.tags, value]
  apply({ tags })
}

function setGenre(value: string) {
  apply({ genre: state.value.genre === value ? '' : value })
}

function onYearChange(event: Event) {
  const value = Number((event.target as HTMLSelectElement).value)
  apply({ year: value || null, date: '' })
}

function onMonthChange(event: Event) {
  const value = Number((event.target as HTMLSelectElement).value)
  apply({ month: value || null, date: '' })
}

function clearAll() {
  keywordInput.value = ''
  tagSearch.value = ''
  panelOpen.value = false
  router.push({ path: '/search', query: state.value.genre ? { genre: state.value.genre } : {} })
}

function goPage(page: number) {
  if (page === state.value.page || page < 1) return
  const total = result.value?.total_pages || 0
  if (total && page > total) return
  apply({ page })
  window.scrollTo({ top: 0, behavior: 'smooth' })
}

function labelOf(items: OptionItem[] | undefined, value: string) {
  return items?.find((item) => item.value === value)?.label || value
}

function tagLabel(value: string) {
  for (const group of options.value?.tags || []) {
    const hit = group.items.find((item) => item.value === value)
    if (hit) return hit.label
  }
  return value
}

interface ActiveChip {
  key: string
  label: string
  remove: () => void
}

const activeChips = computed<ActiveChip[]>(() => {
  const s = state.value
  const chips: ActiveChip[] = []
  if (s.q) chips.push({ key: 'q', label: `关键词：${s.q}`, remove: () => apply({ q: '' }) })
  if (s.date) chips.push({ key: 'date', label: s.date, remove: () => apply({ date: '' }) })
  if (s.type) chips.push({ key: 'type', label: s.type, remove: () => apply({ type: '' }) })
  if (s.year) chips.push({ key: 'year', label: `${s.year} 年`, remove: () => apply({ year: null }) })
  if (s.month) chips.push({ key: 'month', label: `${s.month} 月`, remove: () => apply({ month: null }) })
  if (s.broad) chips.push({ key: 'broad', label: '宽泛匹配', remove: () => apply({ broad: false }) })
  for (const tag of s.tags) {
    chips.push({ key: `tag:${tag}`, label: `标签：${tagLabel(tag)}`, remove: () => toggleTag(tag) })
  }
  return chips
})

async function loadResult() {
  if (route.path !== '/search') return
  controller?.abort()
  controller = new AbortController()
  const current = ++seq
  loading.value = true
  error.value = ''
  try {
    if (state.value.tags.length) {
      const aliases = await tagAliases
      if (current !== seq || controller.signal.aborted) return
      const tags = state.value.tags.map(tag => aliases.get(tag) ?? tag)
      if (tags.some((tag, i) => tag !== state.value.tags[i])) {
        await router.replace({ query: buildSearchQuery({ ...state.value, tags: [...new Set(tags)] }) })
        return
      }
    }
    const data = await videoApi.search(stateToApiParams(state.value), controller.signal)
    if (current !== seq) return
    result.value = data
    watched.value.clear()
    void loadWatched(data.videos, current, controller.signal)
  } catch (e) {
    if (isAbortError(e) || current !== seq) return
    error.value = getApiErrorMessage(e, '搜索失败')
    result.value = null
  } finally {
    if (current === seq) loading.value = false
  }
}

async function loadOptions() {
  try {
    const data = await videoApi.searchOptions()
    const aliases = prepareTagAliases(data)
    options.value = data
    const open: Record<string, boolean> = {}
    data.tags.forEach((group, index) => {
      open[group.category] = index === 0
    })
    expandedGroups.value = open
    return aliases
  } catch {
    optionsError.value = true
    return new Map<string, string>()
  }
}

const tagAliases = loadOptions()
watch(() => route.query, loadResult, { immediate: true })
watch(() => state.value.genre, () => {
  panelOpen.value = false
  tagSearch.value = ''
  keywordInput.value = state.value.q
})

onMounted(() => {
  void loadQueue()
})
onBeforeUnmount(() => {
  controller?.abort()
  queueController.abort()
})
</script>

<template>
  <div class="page search-page">
    <div class="container">
      <CoverShowcase v-if="state.genre" class="channel-hero" :title="scope" :videos="loading ? [] : visibleVideos">
        <AppIcon name="film" :size="16" />
        <span>{{ sortChoices.find(item => item.value === state.sort)?.label || '作品速览' }}</span>
      </CoverShowcase>
      <header class="search-head">
        <div v-if="!state.genre" class="search-head__intro">
          <h1>{{ scope }}</h1>
        </div>

        <form class="search-box search-field" role="search" @submit.prevent="submitKeyword">
          <AppIcon name="search" :size="20" />
          <input
            v-model="keywordInput"
            class="search-box__input"
            type="search"
            :placeholder="state.genre ? '在当前栏目搜索' : '输入作品名、社团名或关键词…'"
            aria-label="搜索关键词"
          />
          <button class="btn btn--primary" type="submit">搜索</button>
        </form>

        <div class="search-tools">
          <select class="select quick-select" aria-label="排序方式" :value="state.sort"
            @change="apply({ sort: ($event.target as HTMLSelectElement).value })">
            <option value="">默认排序</option>
            <option v-for="item in sortChoices" :key="item.value" :value="item.value">{{ item.label }}</option>
          </select>
          <select class="select quick-select" aria-label="影片时长" :value="state.duration"
            @change="apply({ duration: ($event.target as HTMLSelectElement).value })">
            <option value="">全部时长</option>
            <option v-for="item in durationChoices" :key="item.value" :value="item.value">{{ item.label }}</option>
          </select>
          <button
            type="button"
            class="btn btn--ghost btn--sm"
            :class="{ 'is-active': panelOpen }"
            aria-label="高级筛选" title="高级筛选" :aria-expanded="panelOpen" aria-controls="search-filters"
            @click="panelOpen = !panelOpen"
          >
            <AppIcon name="filter" :size="16" /><span class="tool-text">高级筛选</span>
            <span v-if="state.tags.length || state.year || state.month || state.broad" class="search-tools__dot"></span>
            <AppIcon class="tool-text" :name="panelOpen ? 'chevron-up' : 'chevron-down'" :size="14" />
          </button>
          <button v-if="hasAnyCondition" type="button" class="btn btn--ghost btn--sm" aria-label="清空条件" title="清空条件" @click="clearAll">
            <AppIcon name="refresh" :size="15" /><span class="tool-text">清空条件</span>
          </button>
        </div>

        <div v-if="recent.length && (panelOpen || !state.genre)" class="recent-row">
          <span class="recent-row__label"><AppIcon name="clock" :size="13" />最近搜索</span>
          <div class="recent-row__chips">
            <button v-for="term in recent" :key="term" type="button" class="chip chip--sm" @click="applyRecent(term)">
              {{ term }}
            </button>
            <button type="button" class="recent-row__clear" @click="clearRecent">清空</button>
          </div>
        </div>
      </header>

      <!-- 高级筛选面板 -->
      <section id="search-filters" v-show="panelOpen" class="filter-panel card">
        <div v-if="options?.genres.length" class="filter-row">
          <span class="filter-row__label">影片类型</span>
          <div class="filter-row__chips">
            <button type="button" class="chip" :class="{ 'is-active': !state.genre }" @click="apply({ genre: '' })">全部</button>
            <button
              v-for="item in options.genres"
              :key="item.value"
              type="button"
              class="chip"
              :class="{ 'is-active': state.genre === item.value }"
              @click="setGenre(item.value)"
            >
              {{ item.label }}
            </button>
          </div>
        </div>

        <div class="filter-row">
          <span class="filter-row__label">发布年月</span>
          <div class="filter-row__chips filter-row__chips--year">
            <select class="select filter-select" :value="state.year ?? ''" aria-label="年份" @change="onYearChange">
              <option value="">全部年份</option>
              <option v-for="year in yearOptions" :key="year" :value="year">{{ year }} 年</option>
            </select>
            <select class="select filter-select" :value="state.month ?? ''" aria-label="月份" @change="onMonthChange">
              <option value="">全部月份</option>
              <option v-for="month in monthOptions" :key="month" :value="month">{{ month }} 月</option>
            </select>
            <FormToggle
              :model-value="state.broad"
              label="宽泛匹配"
              description="匹配任一所选标签"
              @update:model-value="(value) => apply({ broad: value })"
            />
          </div>
        </div>

        <div v-if="options?.tags.length" class="filter-tags">
          <input v-model="tagSearch" class="input tag-search" type="search" placeholder="查找标签" aria-label="查找标签" />
          <p v-if="!visibleGroups.length" class="filter-hint">未找到匹配标签</p>
          <div v-for="group in visibleGroups" :key="group.category" class="filter-group">
            <button type="button" class="filter-group__head" :disabled="!!tagSearch.trim()" :aria-expanded="!!tagSearch.trim() || !!expandedGroups[group.category]" @click="expandedGroups[group.category] = !expandedGroups[group.category]">
              <span>{{ group.category }}</span>
              <span class="filter-group__meta">
                {{ group.items.length }} 个
                <AppIcon v-if="!tagSearch.trim()" :name="expandedGroups[group.category] ? 'chevron-up' : 'chevron-down'" :size="14" />
              </span>
            </button>
            <div v-show="tagSearch.trim() || expandedGroups[group.category]" class="filter-group__chips">
              <button
                v-for="item in group.items"
                :key="item.value"
                type="button"
                class="chip chip--sm"
                :aria-pressed="state.tags.includes(item.value)" :class="{ 'is-active': state.tags.includes(item.value) }"
                @click="toggleTag(item.value)"
              >
                {{ item.label }}
              </button>
            </div>
          </div>
        </div>

        <button type="button" class="btn btn--soft btn--sm collapse" @click="panelOpen = false">
          <AppIcon name="chevron-up" :size="14" />收起筛选
        </button>
        <p v-if="optionsError" class="filter-hint">
          筛选选项暂时加载失败（上游可能不可达），仍可直接使用关键词搜索。
        </p>
        <p v-if="!options && !optionsError" class="filter-hint">正在加载筛选选项…</p>
      </section>

      <!-- 已选条件 -->
      <div v-if="activeChips.length" class="active-filters">
        <button
          v-for="chip in activeChips"
          :key="chip.key"
          type="button"
          class="chip is-active active-filters__chip"
          :title="`移除：${chip.label}`"
          @click="chip.remove()"
        >
          {{ chip.label }}
          <span class="chip__close"><AppIcon name="x" :size="10" :stroke-width="3" /></span>
        </button>
      </div>

      <!-- 热门标签（无关键词且未筛选时展示，帮助快速发现） -->
      <section v-if="hotTags.length && !state.genre && !state.q && !hasFilters && !panelOpen" class="hot-tags card">
        <div class="hot-tags__head">
          <h2><AppIcon name="flame" :size="16" />热门标签</h2>
          <span>点击标签即可快速筛选</span>
        </div>
        <div class="hot-tags__chips">
          <button
            v-for="item in hotTags"
            :key="item.value"
            type="button"
            class="chip"
            :aria-pressed="state.tags.includes(item.value)" :class="{ 'is-active': state.tags.includes(item.value) }"
            @click="toggleTag(item.value)"
          >
            <AppIcon name="tag" :size="12" />{{ item.label }}
          </button>
        </div>
      </section>

      <!-- 结果统计 -->
      <div class="search-summary">
        <template v-if="result && !loading">
          <span class="search-summary__title">
            <template v-if="state.q">“{{ state.q }}” 的搜索结果</template>
            <template v-else>筛选结果</template>
          </span>
          <span class="search-summary__meta">
            第 {{ state.page }} 页<template v-if="result.total_pages"> / 共 {{ result.total_pages }} 页</template>
            <template v-if="result.videos.length"> · 本页 {{ result.videos.length }} 部</template>
          </span>
          <div class="result-tools">
            <label><input v-model="hideWatched" type="checkbox" /> 隐藏已看完 ({{ watched.size }})</label>
            <button v-if="!queueReady && !queueLoading" class="btn btn--ghost btn--sm" @click="loadQueue">
              <AppIcon name="refresh" :size="14" />重试加载稍后观看
            </button>
            <router-link class="btn btn--ghost btn--sm" to="/library?tab=watch-later">
              <AppIcon name="bookmark" :size="14" />稍后观看
            </router-link>
          </div>
        </template>
        <span v-else-if="loading" class="search-summary__meta">正在搜索…</span>
      </div>

      <!-- 结果区域 -->
      <LoadingGrid v-if="loading" :count="12" />

      <ErrorState
        v-else-if="error"
        title="搜索失败"
        :message="error"
        hint="搜索需要访问上游站点，请检查网络，或在设置页配置代理 / CF Bypass 服务。"
        @retry="loadResult"
      />

      <EmptyState
        v-else-if="result && result.videos.length === 0"
        icon="search"
        title="没有找到符合条件的作品"
        description="试试更换关键词、减少标签筛选，或开启「宽泛匹配」。"
        :action-text="hasAnyCondition ? '清空条件' : ''"
        @action="clearAll"
      />

      <template v-else-if="result">
        <p v-if="!visibleVideos.length">本页作品均已看完</p>
        <div v-else class="video-grid">
          <div v-for="video in visibleVideos" :key="video.video_id" class="search-hit">
            <VideoCard :video="video" />
            <span v-if="watched.has(video.video_id)" class="done">已看完</span>
            <button
              class="save-later" :disabled="!queueReady || saving.has(video.video_id)"
              :aria-pressed="added.has(video.video_id)"
              :title="added.has(video.video_id) ? '取消稍后观看' : '加入稍后观看'"
              :aria-label="added.has(video.video_id) ? '取消稍后观看' : '加入稍后观看'"
              @click="queueVideo(video)"
            >
              <AppIcon :name="added.has(video.video_id) ? 'check' : 'bookmark'" :size="17" />
            </button>
          </div>
        </div>

        <PageNav :current="state.page" :total="result.total_pages" @page="goPage" />
      </template>
    </div>
  </div>
</template>

<style scoped>
.result-tools { display: flex; align-items: center; margin-left: auto; gap: 14px; flex-wrap: wrap; }
.result-tools label { font-size: 14px; cursor: pointer; }
.result-tools input { accent-color: var(--accent); }
.search-hit { position: relative; min-width: 0; }
.save-later, .done { position: absolute; background: #090913dc; color: white; }
.save-later { border: none; cursor: pointer; top: 6px; right: 6px; width: 36px; height: 36px; border-radius: 50%; display: grid; place-items: center; }
.save-later[aria-pressed=true], .save-later:hover, .save-later:focus-visible { background: var(--accent); }
.search-hit:has(.done) :deep(.video-card__rate) { visibility: hidden; }
.done { top: 8px; left: 40px; border-radius: 6px; padding: 3px 6px; font-size: 12px; pointer-events: none; }

.channel-hero { margin-bottom: 18px; }
.search-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 14px 20px;
  margin-bottom: 18px;
}
.search-head__intro { display: flex; gap: 12px; align-items: center; min-width: 0; }
.search-head__intro h1 {
  font-size: clamp(22px, 1.8vw, 30px);
  line-height: 1.3;
  max-width: min(55vw, 350px);
  text-overflow: ellipsis;
  white-space: nowrap;
  overflow: hidden;
}
.search-tools .btn, .search-tools select { height: 40px; font-size: 13px; }
.search-tools .quick-select { width: auto; min-width: 128px; border-radius: var(--radius-pill); }
.search-tools [aria-expanded=true] { background: var(--accent-soft); color: var(--accent); border-color: var(--accent); }
.tag-search { max-width: 360px; margin-bottom: 8px; }
.collapse { align-self: center; }
.recent-row { flex-basis: 100%; }

.search-box {
  flex: 0 1 400px;
  gap: 12px;
  padding: 4px 5px 4px 16px;
  font-size: 15px;
}
.search-box:not(:focus-within) {
  background: var(--surface);
  box-shadow: var(--shadow-card);
}
.search-box__input {
  height: 40px;
}

.search-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.search-tools__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
}

.filter-panel {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 20px 22px;
  margin-bottom: 18px;
}

.filter-row {
  display: flex;
  align-items: flex-start;
  gap: 16px;
}

.filter-row__label {
  flex: none;
  width: 64px;
  padding-top: 7px;
  color: var(--text-muted);
  font-size: 13px;
  font-weight: 700;
}

.filter-row__chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.filter-row__chips--year {
  gap: 10px;
}

.filter-select {
  width: 132px;
  height: 36px;
  font-size: 13px;
  border-radius: var(--radius-pill);
}

.filter-tags {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding-top: 14px;
  border-top: 1px dashed var(--border);
}

.filter-group__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 10px 2px;
  border: none;
  background: transparent;
  color: var(--text);
  font-family: inherit;
  font-size: 14px;
  font-weight: 700;
  cursor: pointer;
}

.filter-group__meta {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--text-faint);
  font-size: 12px;
  font-weight: 500;
}

.filter-group__chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 2px 0 12px;
}

.filter-hint {
  color: var(--text-faint);
  font-size: 13px;
}

.active-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 16px;
}

.active-filters__chip {
  max-width: 100%; white-space: normal; overflow-wrap: anywhere;
  height: auto; min-height: 30px;
  padding: 4px 8px 4px 12px;
  font-size: 12px;
}

.search-summary {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 16px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border);
}

.search-summary__title {
  overflow-wrap: anywhere;
  font-size: 15px;
  font-weight: 700;
}

.search-summary__meta {
  color: var(--text-faint);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

.chip--sm {
  height: 30px;
  padding: 0 12px;
  font-size: 12px;
}

.recent-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.recent-row__label {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 30px;
  color: var(--text-faint);
  font-size: 12px;
  font-weight: 600;
}

.recent-row__chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.recent-row__clear {
  padding: 4px 6px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-faint);
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
  transition: color var(--transition-fast), background-color var(--transition-fast);
}

.recent-row__clear:hover {
  color: var(--danger);
  background: var(--danger-soft);
}

.hot-tags {
  padding: 16px 20px;
  margin-bottom: 18px;
}

.hot-tags__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.hot-tags__head h2 {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 15px;
  font-weight: 800;
}

.hot-tags__head h2 :deep(.app-icon) {
  color: var(--accent-2);
}

.hot-tags__head span {
  color: var(--text-faint);
  font-size: 12px;
}

.hot-tags__chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

@media (max-width: 1100px) {
  .search-tools { flex-basis: 100%; }
}
@media (max-width: 760px) {
  .search-head { gap: 10px; margin-bottom: 12px; }
  .search-box { flex-basis: 100%; }
  .search-tools { flex-wrap: nowrap; gap: 6px; }
  .search-tools .quick-select {
    flex: 1; min-width: 0; padding-inline: 10px 22px; background-position: right 8px center;
    text-overflow: ellipsis; font-size: 12px;
  }
  .search-tools .btn { position: relative; width: 38px; padding: 0; flex: none; }
  .search-tools__dot { position: absolute; right: 4px; top: 4px; }
  .tool-text { display: none; }
  .result-tools { margin: 0; width: 100%; justify-content: space-between; gap: 6px; }
  .search-summary { gap: 6px; padding-bottom: 8px; margin-bottom: 12px; }
  .filter-select { flex: 1 1 100px; }
  .search-summary__title { display: none; }
  .search-summary__meta { font-size: 12px; }
  .hot-tags {
    padding: 14px 16px;
  }
  .recent-row {
    flex-direction: column;
    gap: 6px;
  }
  .filter-panel {
    padding: 16px;
  }
  .filter-row {
    flex-direction: column;
    gap: 8px;
  }
  .filter-row__label {
    width: auto;
    padding-top: 0;
  }
  .search-box {
    padding-left: 16px;
  }
  .search-box .btn {
    padding: 0 16px;
  }
}
</style>
