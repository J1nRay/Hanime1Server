<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import type { VideoItem } from '@/types'
import AppIcon from './AppIcon.vue'
import VideoCard from './VideoCard.vue'

const props = defineProps<{
  title: string
  videos: VideoItem[]
  moreTo?: RouteLocationRaw
  moreLabel?: string
}>()

const scroller = ref<HTMLElement | null>(null)
const canLeft = ref(false)
const canRight = ref(false)

function updateArrows() {
  const el = scroller.value
  if (!el) return
  canLeft.value = el.scrollLeft > 8
  canRight.value = el.scrollLeft + el.clientWidth < el.scrollWidth - 8
}

function scrollByPage(direction: 1 | -1) {
  const el = scroller.value
  if (!el) return
  el.scrollBy({ left: direction * Math.round(el.clientWidth * 0.85), behavior: 'smooth' })
}

onMounted(() => {
  updateArrows()
  window.addEventListener('resize', updateArrows)
})

onBeforeUnmount(() => window.removeEventListener('resize', updateArrows))

watch(
  () => props.videos,
  () => nextTick(updateArrows),
)
</script>

<template>
  <section class="video-row">
    <div class="section-head">
      <h2>{{ title }}</h2>
      <slot />
      <router-link v-if="moreTo" :to="moreTo" class="section-head__more">
        {{ moreLabel || '查看全部' }}
        <AppIcon name="chevron-right" :size="15" />
      </router-link>
    </div>

    <div class="video-row__viewport">
      <button
        v-show="canLeft"
        type="button"
        class="video-row__arrow video-row__arrow--left"
        aria-label="向左滚动"
        @click="scrollByPage(-1)"
      >
        <AppIcon name="chevron-left" :size="20" :stroke-width="2.2" />
      </button>

      <div ref="scroller" class="video-row__scroller hide-scrollbar" @scroll.passive="updateArrows">
        <div v-for="video in videos" :key="video.video_id" class="video-row__item">
          <VideoCard :video="video" />
        </div>
      </div>

      <button
        v-show="canRight"
        type="button"
        class="video-row__arrow video-row__arrow--right"
        aria-label="向右滚动"
        @click="scrollByPage(1)"
      >
        <AppIcon name="chevron-right" :size="20" :stroke-width="2.2" />
      </button>
    </div>
  </section>
</template>

<style scoped>
.video-row {
  margin-bottom: 34px;
}

.video-row__viewport {
  position: relative;
}

.video-row__scroller {
  display: flex;
  gap: 16px;
  overflow-x: auto;
  padding: 4px 2px 12px;
  scroll-snap-type: x proximity;
  scroll-padding-left: 2px;
}

.video-row__item {
  flex: 0 0 var(--card-width);
  scroll-snap-align: start;
}

.video-row__arrow {
  position: absolute;
  top: 42%;
  z-index: 5;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border: 1px solid var(--border-strong);
  border-radius: 50%;
  background: var(--glass);
  color: var(--text);
  box-shadow: var(--shadow-card);
  cursor: pointer;
  backdrop-filter: blur(10px);
  transition: background-color var(--transition-fast), color var(--transition-fast), transform var(--transition-fast);
}

.video-row__arrow:hover {
  background: var(--accent);
  border-color: var(--accent);
  color: #fff;
}

.video-row__arrow:active {
  transform: scale(0.94);
}

.video-row__arrow--left {
  left: -16px;
}

.video-row__arrow--right {
  right: -16px;
}

@media (max-width: 1100px) {
  .video-row__item {
    flex-basis: 180px;
  }
}

@media (max-width: 760px) {
  .video-row {
    margin-bottom: 24px;
  }
  .video-row__scroller {
    gap: 12px;
  }
  .video-row__item {
    flex-basis: 148px;
  }
  .video-row__arrow {
    display: none !important;
  }
}
</style>
