<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { libraryApi, videoApi } from '@/api'
import { getApiErrorMessage, isAbortError } from '@/api/http'
import type { HistoryItem, HomeData } from '@/types'
import { channelLink, useChannels } from '@/stores/channels'
import ChannelPin from '@/components/ChannelPin.vue'
import { useToast } from '@/stores/toast'
import HeroBanner from '@/components/HeroBanner.vue'
import ContinueWatching from '@/components/ContinueWatching.vue'
import VideoRow from '@/components/VideoRow.vue'
import RankBoard from '@/components/RankBoard.vue'
import ErrorState from '@/components/ErrorState.vue'

const toast = useToast()
const channels = useChannels()
const data = ref<HomeData | null>(null)
const continueItems = ref<HistoryItem[]>([])
const loading = ref(true)
const error = ref('')

let controller: AbortController | null = null
let seq = 0

async function load() {
  controller?.abort()
  controller = new AbortController()
  const current = ++seq
  loading.value = true
  error.value = ''
  try {
    const result = await videoApi.home(controller.signal)
    if (current === seq) {
      data.value = result
      channels.refresh(result.sections)
    }
  } catch (e) {
    if (isAbortError(e) || current !== seq) return
    error.value = getApiErrorMessage(e, '首页加载失败')
  } finally {
    if (current === seq) loading.value = false
  }
}

async function loadContinue() {
  try {
    const items = await libraryApi.history()
    continueItems.value = items
      .filter((item) => !item.finished && item.position > 10 && item.duration_seconds > 0)
      .slice(0, 12)
  } catch {
    continueItems.value = []
  }
}

async function removeContinue(item: HistoryItem) {
  try {
    await libraryApi.removeHistory(item.video_id)
    continueItems.value = continueItems.value.filter((entry) => entry.video_id !== item.video_id)
    toast.info('已从观看历史移除')
  } catch (e) {
    toast.error(getApiErrorMessage(e))
  }
}

onMounted(() => {
  void load()
  void loadContinue()
})
onBeforeUnmount(() => controller?.abort())

</script>

<template>
  <div class="page home">
    <div class="container">
      <HeroBanner :banners="data?.banners || []" :loading="loading && !data" />

      <!-- 继续观看（来自本地观看历史） -->
      <ContinueWatching v-if="continueItems.length" :items="continueItems" @remove="removeContinue" />

      <!-- 首次加载骨架 -->
      <div v-if="loading && !data" class="home-skeleton" aria-hidden="true">
        <div v-for="row in 2" :key="row" class="home-skeleton__row">
          <div class="home-skeleton__head">
            <div class="skeleton" style="width: 150px; height: 24px"></div>
            <div class="skeleton" style="width: 72px; height: 16px"></div>
          </div>
          <div class="home-skeleton__cards">
            <div v-for="index in 6" :key="index" class="home-skeleton__card">
              <div class="skeleton home-skeleton__thumb"></div>
              <div class="skeleton" style="height: 13px; width: 92%; margin-top: 11px"></div>
              <div class="skeleton" style="height: 13px; width: 58%; margin-top: 7px"></div>
            </div>
          </div>
        </div>
      </div>

      <!-- 错误态 -->
      <ErrorState
        v-else-if="error && !data"
        title="首页加载失败"
        :message="error"
        hint="目标站点可能暂时不可达，或被 Cloudflare 拦截。可以在设置页配置代理或 CF Bypass 服务后重试。"
        @retry="load"
      />

      <template v-else-if="data">
        <!-- 内容分区 -->
        <VideoRow
          v-for="section in data.sections"
          :key="section.key"
          :title="section.title"
          :videos="section.videos"
          :more-to="channelLink(section.query)"
        >
          <ChannelPin :section="section" />
        </VideoRow>

        <!-- 排行榜 -->
        <div v-if="data.daily_rank.length || data.monthly_rank.length" class="home-ranks">
          <RankBoard
            v-if="data.daily_rank.length"
            title="本日排行"
            tone="accent"
            :videos="data.daily_rank"
            :more-to="channelLink('sort=本日排行')"
          >
            <ChannelPin :section="{ key: 'daily', title: '本日排行', query: 'sort=本日排行' }" />
          </RankBoard>
          <RankBoard
            v-if="data.monthly_rank.length"
            title="本月排行"
            tone="amber"
            :videos="data.monthly_rank"
            :more-to="channelLink('sort=本月排行')"
          >
            <ChannelPin :section="{ key: 'monthly', title: '本月排行', query: 'sort=本月排行' }" />
          </RankBoard>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.home-ranks {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
  margin-top: 8px;
}

.home-skeleton__row {
  margin-bottom: 32px;
}

.home-skeleton__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.home-skeleton__cards {
  display: flex;
  gap: 16px;
  overflow: hidden;
}

.home-skeleton__card {
  flex: 0 0 var(--card-width);
}

.home-skeleton__thumb {
  aspect-ratio: 16 / 9;
  border-radius: 12px;
}

@media (max-width: 980px) {
  .home-ranks {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 760px) {
  .home-skeleton__card {
    flex-basis: 148px;
  }
  .home-skeleton__cards {
    gap: 12px;
  }
}
</style>
