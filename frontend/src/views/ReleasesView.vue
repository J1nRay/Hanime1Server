<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { videoApi } from '@/api'
import { getApiErrorMessage, isAbortError } from '@/api/http'
import { genreTitle } from '@/stores/channels'
import { releaseParams } from '@/utils/siteQuery'
import type { SearchResult } from '@/types'
import AppIcon from '@/components/AppIcon.vue'
import CoverShowcase from '@/components/CoverShowcase.vue'
import VideoCard from '@/components/VideoCard.vue'
import PageNav from '@/components/PageNav.vue'
import LoadingGrid from '@/components/LoadingGrid.vue'
import EmptyState from '@/components/EmptyState.vue'
import ErrorState from '@/components/ErrorState.vue'

const route = useRoute()
const router = useRouter()
const today = new Date()
const year = today.getFullYear()
const month = today.getMonth() + 1
const state = computed(() => releaseParams(route.query, today))
const isCurrent = computed(() => state.value.year === year && state.value.month === month)
const result = ref<SearchResult | null>(null)
const loading = ref(false)
const error = ref('')
const genres = ref(['裏番', '泡麵番', 'Motion Anime', '3DCG', '2.5D', '2D動畫', 'AI生成', 'MMD', 'Cosplay', '新番預告'])
const options = new AbortController()
videoApi.searchOptions(options.signal).then(data => {
  if (!options.signal.aborted && data.genres.length) genres.value = data.genres.map(item => item.value)
}).catch(() => { /* 旧版后端或离线时仍可切换已知类型 */ })
onBeforeUnmount(() => options.abort())

function change(patch: Partial<typeof state.value>) {
  const next = { ...state.value, page: 1, ...patch }
  router.push({ path: '/releases', query: {
    year: next.year, month: next.month, genre: next.genre || 'all', page: next.page > 1 ? next.page : undefined,
  } })
  window.scrollTo({ top: 0, behavior: 'instant' })
}

function changeYear(event: Event) {
  const value = Number((event.target as HTMLSelectElement).value)
  change({ year: value, month: value === year ? Math.min(state.value.month, month) : state.value.month })
}

let controller: AbortController | undefined
async function load() {
  controller?.abort()
  if (route.path !== '/releases') return
  controller = new AbortController()
  const { signal } = controller
  loading.value = true
  result.value = null
  error.value = ''
  try {
    const data = await videoApi.search(state.value, signal)
    if (!signal.aborted) result.value = data
  } catch (e) {
    if (!isAbortError(e) && !signal.aborted) error.value = getApiErrorMessage(e, '新番列表加载失败')
  } finally {
    if (!signal.aborted) loading.value = false
  }
}
watch(state, load, { immediate: true })
onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <div class="page releases-page">
    <div class="container">
      <CoverShowcase class="releases-hero" title="新番速览" :videos="result?.videos || []">
        <AppIcon name="calendar" :size="16" />
        <span>{{ state.year }}.{{ String(state.month).padStart(2, '0') }}</span>
        <span>{{ state.genre ? genreTitle(state.genre) : '全部类型' }}</span>
      </CoverShowcase>

      <div class="filters card">
        <nav class="months" aria-label="选择月份">
          <select class="select" :value="state.year" aria-label="年份" @change="changeYear">
            <option v-for="i in year - 1999" :key="i" :value="year + 1 - i">{{ year + 1 - i }} 年</option>
          </select>
          <button class="btn btn--soft btn--sm" :disabled="isCurrent" @click="change({ year, month })">回到本月</button>
          <div class="month-grid">
            <button v-for="m in 12" :key="m" class="month-tab" :aria-pressed="state.month === m"
              :disabled="state.year === year && m > month" @click="change({ month: m })">{{ m }} 月</button>
          </div>
        </nav>
        <nav class="genres" aria-label="视频类型">
          <button v-for="genre in [...genres, '']" :key="genre" class="chip" :class="{ 'is-active': state.genre === genre }"
            :aria-pressed="state.genre === genre" @click="change({ genre })">{{ genre ? genreTitle(genre) : '全部类型' }}</button>
          <router-link class="advanced" :to="{ path: '/search', query: { ...state, genre: state.genre || undefined } }">
            <AppIcon name="filter" :size="15" />高级筛选
          </router-link>
        </nav>
      </div>

      <div class="summary section-head">
        <h2>{{ state.year }} 年 {{ state.month }} 月新作</h2>
        <span v-if="result?.videos.length" role="status">本页 {{ result.videos.length }} 部</span>
        <div v-if="result && result.total_pages > 1" class="quick-pages">
          <button class="btn btn--ghost btn--icon btn--sm" aria-label="上一页" :disabled="state.page <= 1" @click="change({ page: state.page - 1 })">
            <AppIcon name="chevron-left" :size="16" />
          </button>
          {{ state.page }} / {{ result.total_pages }}
          <button class="btn btn--ghost btn--icon btn--sm" aria-label="下一页" :disabled="!result.has_next" @click="change({ page: state.page + 1 })">
            <AppIcon name="chevron-right" :size="16" />
          </button>
        </div>
      </div>
      <LoadingGrid v-if="loading" :count="10" />
      <ErrorState v-else-if="error" title="新番列表加载失败" :message="error" @retry="load" />
      <EmptyState v-else-if="!result?.videos.length" icon="calendar"
        :title="state.page > 1 ? '这一页暂无作品' : '当月暂无此类作品'"
        :action-text="state.page > 1 ? '返回第一页' : state.genre ? '查看当月全部' : '去搜索'"
        :to="state.page === 1 && !state.genre ? '/search' : ''"
        @action="change(state.page > 1 ? { page: 1 } : { genre: '' })" />
      <template v-else>
        <div class="video-grid">
          <VideoCard v-for="video in result.videos" :key="video.video_id" :video="video" />
        </div>
        <PageNav :current="state.page" :total="result.total_pages" @page="change({ page: $event })" />
      </template>
    </div>
  </div>
</template>

<style scoped>
.advanced { display: inline-flex; align-items: center; gap: 6px; margin-left: auto; padding: 6px; color: var(--text-muted); font-size: 13px; }
.advanced:hover { color: var(--accent); }
.quick-pages, .months, .genres { display: flex; align-items: center; gap: 10px; }
.filters { margin: 18px 0 24px; padding: 14px 18px; }
.months .select { width: 114px; height: 36px; }
.month-grid { display: grid; grid-template-columns: repeat(12, 1fr); flex: 1; gap: 4px; }
.months .btn { order: 1; }
.month-tab {
  background: none; color: var(--text-muted); border: none; border-radius: 10px;
  height: 36px; font-size: 14px; font-weight: 600; cursor: pointer;
}
.month-tab:disabled { opacity: .36; cursor: default; }
.month-tab:enabled:hover:not([aria-pressed="true"]) { background: var(--surface-2); }
.month-tab[aria-pressed="true"] { background: var(--accent); color: white; }
.genres { flex-wrap: wrap; gap: 8px; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--border); }
.summary { justify-content: flex-start; flex-wrap: wrap; font-size: 13px; color: var(--text-muted); }
.summary h2 { color: var(--text); }
.quick-pages { margin-left: auto; font-variant-numeric: tabular-nums; }
@media (max-width: 1100px) {
  .months { flex-wrap: wrap; justify-content: space-between; }
  .month-grid { order: 2; flex-basis: 100%; grid-template-columns: repeat(6, 1fr); }
}
@media (max-width: 760px) {
  .filters { padding: 12px; margin: 12px 0 16px; }
  .month-grid { gap: 2px; }
  .month-tab { padding: 0; font-size: 13px; }
  .genres { gap: 6px; }
  .genres .chip { height: 32px; padding-inline: 10px; font-size: 12px; }
  .summary { gap: 8px; }
  .summary h2 { font-size: 16px; }
}
@media (max-width: 430px) {
  .releases-hero .app-icon { display: none; }
}
</style>
