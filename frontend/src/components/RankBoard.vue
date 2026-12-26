<script setup lang="ts">
import type { RouteLocationRaw } from 'vue-router'
import type { VideoItem } from '@/types'
import { formatViews } from '@/utils/format'
import AppIcon from './AppIcon.vue'
import SmartImage from './SmartImage.vue'

withDefaults(
  defineProps<{
    title: string
    videos: VideoItem[]
    moreTo?: RouteLocationRaw
    tone?: 'accent' | 'amber'
  }>(),
  { tone: 'accent' },
)
</script>

<template>
  <section class="rank card" :class="`rank--${tone}`">
    <div class="rank__head">
      <h2 class="rank__title">
        <span class="rank__title-icon"><AppIcon :name="tone === 'amber' ? 'flame' : 'zap'" :size="16" :stroke-width="2" /></span>
        {{ title }}
      </h2>
      <slot />
      <router-link v-if="moreTo" :to="moreTo" class="section-head__more">
        完整榜单 <AppIcon name="chevron-right" :size="15" />
      </router-link>
    </div>

    <ol class="rank__list">
      <li v-for="(video, index) in videos.slice(0, 10)" :key="video.video_id">
        <router-link :to="`/video/${video.video_id}`" class="rank__item">
          <span class="rank__index" :class="{ 'is-top': index < 3 }">{{ String(index + 1).padStart(2, '0') }}</span>
          <span class="rank__thumb"><SmartImage :src="video.cover_url" :alt="video.title" /></span>
          <span class="rank__info">
            <span class="rank__name">{{ video.title }}</span>
            <span class="rank__meta">
              <span v-if="video.studio?.name" class="rank__studio">{{ video.studio.name }}</span>
              <span class="rank__views"><AppIcon name="eye" :size="12" />{{ formatViews(video.view_count) }}</span>
            </span>
          </span>
        </router-link>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.rank {
  padding: 20px 22px 12px;
  min-width: 0;
}

.rank__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}

.rank__title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 18px;
  font-weight: 800;
}

.rank__title-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 10px;
  background: var(--accent-soft);
  color: var(--accent);
}

.rank--amber .rank__title-icon {
  background: var(--warning-soft);
  color: var(--warning);
}

.rank__item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 9px 8px;
  margin: 0 -8px;
  border-radius: 12px;
  transition: background-color var(--transition-fast);
}

.rank__item:hover {
  background: var(--surface-2);
}

.rank__index {
  width: 28px;
  flex: none;
  font-size: 17px;
  font-weight: 800;
  font-style: italic;
  font-variant-numeric: tabular-nums;
  color: var(--text-faint);
  text-align: center;
}

.rank__index.is-top {
  color: var(--accent);
}

.rank--amber .rank__index.is-top {
  color: var(--warning);
}

.rank__thumb {
  flex: none;
  width: 104px;
  aspect-ratio: 16 / 9;
  border-radius: 9px;
  overflow: hidden;
  background: var(--surface-2);
}

.rank__info {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  flex: 1;
}

.rank__name {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--text);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  transition: color var(--transition-fast);
}

.rank__item:hover .rank__name {
  color: var(--accent);
}

.rank__meta {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-faint);
  font-size: 12px;
}

.rank__studio {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rank__views {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  flex: none;
  margin-left: auto;
  font-variant-numeric: tabular-nums;
}

@media (max-width: 760px) {
  .rank {
    padding: 16px 16px 8px;
  }
  .rank__thumb {
    width: 88px;
  }
}
</style>
