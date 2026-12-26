<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import AppIcon from './AppIcon.vue'
import { useDownloadsStore } from '@/stores/downloads'

const route = useRoute()
const downloads = useDownloadsStore()

const tabs = [
  { to: '/', label: '首页', icon: 'home' },
  { to: '/search', label: '搜索', icon: 'search' },
  { to: '/releases', label: '新番', icon: 'calendar' },
  { to: '/downloads', label: '下载', icon: 'download' },
  { to: '/library', label: '收藏库', icon: 'bookmark' },
]

function isActive(to: string) {
  if (to === '/') return route.path === '/'
  if (to === '/search') return route.path === '/search' || route.path.startsWith('/video/')
  return route.path.startsWith(to)
}

const badge = computed(() => (downloads.activeCount > 0 ? (downloads.activeCount > 9 ? '9+' : String(downloads.activeCount)) : ''))
</script>

<template>
  <nav class="tabbar" aria-label="底部导航">
    <router-link
      v-for="tab in tabs"
      :key="tab.to"
      :to="tab.to"
      class="tabbar__item"
      :class="{ 'is-active': isActive(tab.to) }"
    >
      <span class="tabbar__icon">
        <AppIcon :name="tab.icon" :size="21" />
        <span v-if="tab.to === '/downloads' && badge" class="tabbar__badge">{{ badge }}</span>
      </span>
      <span class="tabbar__label">{{ tab.label }}</span>
    </router-link>
  </nav>
</template>

<style scoped>
.tabbar {
  display: none;
}

@media (max-width: 760px) {
  .tabbar {
    position: fixed;
    left: 0;
    right: 0;
    bottom: 0;
    z-index: 60;
    display: flex;
    align-items: stretch;
    height: calc(var(--tabbar-height) + env(safe-area-inset-bottom, 0px));
    padding-bottom: env(safe-area-inset-bottom, 0px);
    background: var(--glass);
    backdrop-filter: saturate(160%) blur(18px);
    -webkit-backdrop-filter: saturate(160%) blur(18px);
    border-top: 1px solid var(--border);
  }

  .tabbar__item {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 3px;
    color: var(--text-faint);
    font-size: 11px;
    font-weight: 600;
    transition: color var(--transition-fast);
  }

  .tabbar__item.is-active {
    color: var(--accent);
  }

  .tabbar__icon {
    position: relative;
    display: inline-flex;
  }

  .tabbar__badge {
    position: absolute;
    top: -5px;
    right: -11px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 16px;
    height: 16px;
    padding: 0 4px;
    border-radius: var(--radius-pill);
    background: var(--accent);
    color: #fff;
    font-size: 10px;
    font-weight: 700;
    line-height: 1;
  }
}
</style>
