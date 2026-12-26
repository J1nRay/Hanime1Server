<script setup lang="ts">
import type { HistoryItem } from '@/types'
import { formatClock } from '@/utils/format'
import AppIcon from './AppIcon.vue'
import ChannelPin from './ChannelPin.vue'
import SmartImage from './SmartImage.vue'

defineProps<{ items: HistoryItem[] }>()
defineEmits<{ remove: [item: HistoryItem] }>()

function percentOf(item: HistoryItem) {
  if (!item.duration_seconds) return 0
  return Math.min(100, Math.max(2, Math.round((item.position / item.duration_seconds) * 100)))
}

function resumeTo(item: HistoryItem) {
  return {
    path: `/video/${item.video_id}`,
    query: item.position > 5 ? { t: String(Math.floor(item.position)) } : {},
  }
}
</script>

<template>
  <section v-if="items.length" class="continue">
    <div class="section-head">
      <h2>继续观看</h2>
      <ChannelPin :section="{ key: 'history', title: '继续观看', query: 'tab=history' }" />
      <span class="continue__hint">已记录上次播放位置</span>
    </div>

    <div class="continue__scroller hide-scrollbar">
      <router-link
        v-for="item in items"
        :key="item.video_id"
        :to="resumeTo(item)"
        class="continue-card"
        :title="item.title"
      >
        <span class="continue-card__thumb">
          <SmartImage :src="item.cover_url" :alt="item.title" />
          <span class="continue-card__play"><AppIcon name="play" :size="18" /></span>
          <span class="continue-card__bar"><i :style="{ width: `${percentOf(item)}%` }"></i></span>
        </span>
        <span class="continue-card__body">
          <span class="continue-card__title">{{ item.title }}</span>
          <span class="continue-card__meta">
            <AppIcon name="clock" :size="12" />看到 {{ formatClock(item.position) }} / {{ formatClock(item.duration_seconds) }}
          </span>
        </span>
        <button
          type="button"
          class="continue-card__remove"
          title="从观看历史移除"
          aria-label="从观看历史移除"
          @click.prevent.stop="$emit('remove', item)"
        >
          <AppIcon name="x" :size="13" :stroke-width="2.2" />
        </button>
      </router-link>
    </div>
  </section>
</template>

<style scoped>
.continue {
  margin-bottom: 30px;
}

.continue__hint {
  color: var(--text-faint);
  font-size: 12px;
}

.continue__scroller {
  display: flex;
  gap: 16px;
  overflow-x: auto;
  padding: 4px 2px 12px;
  scroll-snap-type: x proximity;
}

.continue-card {
  position: relative;
  flex: 0 0 210px;
  display: flex;
  flex-direction: column;
  border-radius: 14px;
  scroll-snap-align: start;
  transition: transform var(--transition-base);
}

.continue-card:hover {
  transform: translateY(-4px);
}

.continue-card__thumb {
  position: relative;
  display: block;
  aspect-ratio: 16 / 9;
  border-radius: 12px;
  overflow: hidden;
  background: var(--surface-2);
  box-shadow: var(--shadow-card);
}

.continue-card__play {
  position: absolute;
  left: 50%;
  top: 50%;
  z-index: 2;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 42px;
  height: 42px;
  border-radius: 50%;
  background: var(--accent);
  color: #fff;
  box-shadow: 0 10px 24px -8px rgba(0, 0, 0, 0.6);
  opacity: 0;
  transform: translate(-50%, -50%) scale(0.75);
  transition: opacity var(--transition-base), transform var(--transition-base);
}

.continue-card:hover .continue-card__play {
  opacity: 1;
  transform: translate(-50%, -50%) scale(1);
}

.continue-card__bar {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 1;
  height: 4px;
  background: rgba(8, 8, 14, 0.62);
}

.continue-card__bar i {
  display: block;
  height: 100%;
  border-radius: 0 4px 4px 0;
  background: linear-gradient(90deg, var(--accent), var(--accent-2));
}

.continue-card__body {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 9px 2px 0;
}

.continue-card__title {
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

.continue-card:hover .continue-card__title {
  color: var(--accent);
}

.continue-card__meta {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--text-faint);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.continue-card__remove {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 3;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border: none;
  border-radius: 50%;
  background: rgba(8, 8, 14, 0.72);
  color: #fff;
  cursor: pointer;
  opacity: 0;
  backdrop-filter: blur(6px);
  transition: opacity var(--transition-fast), background-color var(--transition-fast), transform var(--transition-fast);
}

.continue-card:hover .continue-card__remove,
.continue-card__remove:focus-visible {
  opacity: 1;
}

.continue-card__remove:hover {
  background: var(--accent);
  transform: scale(1.08);
}

@media (hover: none) {
  .continue-card__remove {
    opacity: 1;
  }
  .continue-card__play {
    display: none;
  }
}

@media (max-width: 760px) {
  .continue {
    margin-bottom: 22px;
  }
  .continue__hint {
    display: none;
  }
  .continue__scroller {
    gap: 12px;
  }
  .continue-card {
    flex-basis: 168px;
  }
  .continue-card__title {
    font-size: 13px;
  }
}
</style>
