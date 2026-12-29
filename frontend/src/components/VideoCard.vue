<script setup lang="ts">
import { computed } from 'vue'
import { useDownloadsStore } from '@/stores/downloads'
import type { VideoItem } from '@/types'
import { formatViews } from '@/utils/format'
import AppIcon from './AppIcon.vue'
import SmartImage from './SmartImage.vue'

const props = withDefaults(defineProps<{ video: VideoItem; showRemove?: boolean; eager?: boolean }>(), {
  showRemove: false,
  eager: false,
})

defineEmits<{ remove: [] }>()
const downloads = useDownloadsStore()
const order = computed(() => downloads.selected.findIndex(item => item.video_id === props.video.video_id) + 1)

function toggleSelection() {
  if (order.value) downloads.selected.splice(order.value - 1, 1)
  else downloads.selected.push(props.video)
}
</script>

<template>
  <article class="video-card" :class="{ selected: order > 0 }">
    <router-link :to="`/video/${video.video_id}`" :title="video.title">
      <div class="video-card__thumb">
        <SmartImage :src="video.cover_url" :alt="video.title" :eager="eager" />
        <span v-if="video.like_rate" class="video-card__rate">
          <AppIcon name="thumbs-up" :size="11" :stroke-width="2" />{{ video.like_rate }}
        </span>
        <span v-if="video.duration" class="video-card__duration">{{ video.duration }}</span>
        <span class="video-card__play"><AppIcon name="play" :size="20" /></span>
      </div>

      <div class="video-card__body">
        <h3 class="video-card__title">{{ video.title }}</h3>
        <div class="video-card__meta">
          <span v-if="video.studio?.name" class="video-card__studio">{{ video.studio.name }}</span>
          <span v-if="video.view_count" class="video-card__views">
            <AppIcon name="eye" :size="12" />{{ formatViews(video.view_count) }}
          </span>
        </div>
      </div>
    </router-link>
    <label class="pick" title="勾选播放或下载">
      <input type="checkbox" :checked="order > 0" @change="toggleSelection"
        :aria-label="'勾选播放或下载 ' + video.title" :disabled="downloads.submitting" />
      <b v-if="order">{{ order }}</b>
      <AppIcon v-else name="check" :size="15" />
    </label>
    <button
      v-if="showRemove"
      type="button"
      class="video-card__remove"
      title="移除"
      aria-label="移除"
      @click.prevent.stop="$emit('remove')"
    >
      <AppIcon name="x" :size="14" :stroke-width="2.2" />
    </button>
  </article>
</template>

<style scoped>
.video-card {
  position: relative;
  display: flex;
  flex-direction: column;
  min-width: 0;
  border-radius: 14px;
  transition: transform var(--transition-base);
}

.pick { position: absolute; top: 2px; left: 2px; width: 36px; height: 36px; display: grid; place-items: center; cursor: pointer; }
.pick input { position: absolute; appearance: none; cursor: pointer; width: 21px; height: 21px; margin: 0; border-radius: 7px; border: 2px solid #fffd; background: #14132280; box-shadow: 0 1px 5px #0005; }
.pick input:checked { background: var(--accent); border-color: var(--accent); }
.pick b { position: relative; pointer-events: none; color: white; font-size: 11px; }
.pick svg { position: relative; color: white; pointer-events: none; opacity: 0; }
.pick input:checked + svg, .pick:hover svg { opacity: 1; }
.selected .video-card__thumb { outline: 3px solid var(--accent); outline-offset: -2px; }
.video-card:hover {
  transform: translateY(-4px);
}

.video-card__thumb {
  position: relative;
  aspect-ratio: 16 / 9;
  border-radius: 12px;
  overflow: hidden;
  background: var(--surface-2);
  box-shadow: var(--shadow-card);
  isolation: isolate;
}

.video-card__thumb:has([data-shape="portrait"]) { aspect-ratio: 3 / 4; }
.video-card__thumb:has([data-shape="square"]) { aspect-ratio: 1; }
.video-card__thumb:has([data-shape="classic"]) { aspect-ratio: 4 / 3; }

.video-card__thumb::after {
  content: '';
  position: absolute;
  inset: 0;
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.28) 0%, transparent 32%, transparent 58%, rgba(0, 0, 0, 0.62) 100%);
  opacity: 0;
  transition: opacity var(--transition-base);
  pointer-events: none;
}

.video-card:hover .video-card__thumb::after {
  opacity: 1;
}

.video-card__thumb :deep(.smart-image) {
  border-radius: 12px;
}

.video-card__rate {
  position: absolute;
  bottom: 8px;
  left: 8px;
  z-index: 1;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  height: 22px;
  padding: 0 7px;
  border-radius: 7px;
  background: rgba(8, 8, 14, 0.62);
  color: #ffd9df;
  font-size: 11px;
  font-weight: 700;
  line-height: 1;
  backdrop-filter: blur(6px);
}

.video-card__duration {
  position: absolute;
  right: 8px;
  bottom: 8px;
  z-index: 1;
  padding: 2px 7px;
  border-radius: 7px;
  background: rgba(8, 8, 14, 0.72);
  color: #fff;
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  line-height: 1.5;
  backdrop-filter: blur(6px);
}

.video-card__play {
  position: absolute;
  left: 50%;
  top: 50%;
  z-index: 2;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  border-radius: 50%;
  background: var(--accent);
  color: #fff;
  box-shadow: 0 10px 26px -8px rgba(0, 0, 0, 0.6);
  opacity: 0;
  transform: translate(-50%, -50%) scale(0.7);
  transition: opacity var(--transition-base), transform var(--transition-base);
  pointer-events: none;
}

.video-card:hover .video-card__play {
  opacity: 1;
  transform: translate(-50%, -50%) scale(1);
}

.video-card__body {
  padding: 10px 2px 0;
}

.video-card__title {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.45;
  color: var(--text);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  min-height: 2.9em;
  transition: color var(--transition-fast);
}

.video-card:hover .video-card__title {
  color: var(--accent);
}

.video-card__meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 5px;
  color: var(--text-faint);
  font-size: 12px;
  line-height: 1.4;
}

.video-card__studio {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.video-card__views {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  flex: none;
  font-variant-numeric: tabular-nums;
}

.video-card__remove {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 3;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 50%;
  background: rgba(8, 8, 14, 0.72);
  color: #fff;
  cursor: pointer;
  opacity: 0;
  transition: opacity var(--transition-fast), background-color var(--transition-fast), transform var(--transition-fast);
  backdrop-filter: blur(6px);
}

.video-card:hover .video-card__remove,
.video-card__remove:focus-visible {
  opacity: 1;
}

.video-card__remove:hover {
  background: var(--accent);
  transform: scale(1.08);
}

@media (hover: none) {
  .video-card__remove {
    opacity: 1;
  }
  .video-card__play {
    display: none;
  }
}

@media (max-width: 760px) {
  .video-card__title {
    font-size: 13px;
    min-height: 2.9em;
  }
  .video-card__meta {
    font-size: 11px;
  }
}
</style>
