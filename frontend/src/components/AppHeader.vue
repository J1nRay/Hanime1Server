<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from './AppIcon.vue'
import HeaderMenu from './HeaderMenu.vue'
import { useChannels, channelLink } from '@/stores/channels'
import LanguageSwitcher from './LanguageSwitcher.vue'
import { useThemeStore } from '@/stores/theme'
import { useDownloadsStore } from '@/stores/downloads'

const route = useRoute()
const router = useRouter()
const theme = useThemeStore()
const downloads = useDownloadsStore()

const keyword = ref('')
watch(
  () => route.path === '/search' && !route.query.genre ? route.query.q ?? route.query.query : '',
  (q) => { keyword.value = typeof q === 'string' ? q : '' },
  { immediate: true },
)

const channels = useChannels()
const links = computed(() => channels.pins.map(c => ({ ...c, to: channelLink(c.query) })))
const navBar = ref<HTMLElement>()
const capacity = ref(0)
const observer = new ResizeObserver(() => {
  const bar = navBar.value
  if (!bar) return
  const fixed = Array.from(bar.querySelectorAll<HTMLElement>(':scope > .nav-link:not(.channel)'))
  const labels = Array.from(bar.querySelectorAll<HTMLElement>('.measure .nav-link'))
  let space = bar.clientWidth - fixed.reduce((sum, el) => sum + el.getBoundingClientRect().width + 4, 0)
  capacity.value = labels.length
  for (const [index, label] of labels.entries()) {
    space -= label.getBoundingClientRect().width + 4
    if (space < (index === labels.length - 1 ? 0 : 74)) {
      capacity.value = index
      break
    }
  }
})
function measure() {
  observer.disconnect()
  if (!navBar.value) return
  observer.observe(navBar.value)
  navBar.value.querySelectorAll(':scope > .nav-link:not(.channel), .measure .nav-link').forEach(el => observer.observe(el))
}
onMounted(measure)
watch(links, measure, { flush: 'post' })
onBeforeUnmount(() => observer.disconnect())
const primary = computed(() => links.value.slice(0, capacity.value))
const overflow = computed(() => links.value.slice(capacity.value))
const activeKey = computed(() => {
  if (route.path === '/releases') return 'releases'
  if (route.path !== '/search' && route.path !== '/library') return
  const genre = route.query.genre
  if (route.path === '/search' && genre) {
    const channel = links.value.find(link => link.to.path === '/search' && link.to.query.genre === genre)
    if (channel) return channel.key
  }
  const { page, ...query } = route.query
  const current = router.resolve({ path: route.path, query }).fullPath
  return links.value.find(link => router.resolve(link.to).fullPath === current)?.key
})
const navs = [
  { to: '/', label: '首页' },
  { to: '/search', label: '搜索' },
  { to: '/downloads', label: '下载' },
  { to: '/library', label: '收藏库' },
]

function isActive(to: string) {
  if (to === '/') return route.path === '/'
  if (to === '/search') return (route.path === '/search' && !activeKey.value) || route.path.startsWith('/video/')
  return !activeKey.value && route.path.startsWith(to)
}

function submitSearch() {
  const q = keyword.value.trim()
  router.push({ path: '/search', query: { q: q || undefined } })
}

const badge = computed(() => (downloads.activeCount > 0 ? (downloads.activeCount > 99 ? '99+' : String(downloads.activeCount)) : ''))
</script>

<template>
  <header class="header">
    <div class="container header__inner">
      <router-link to="/" class="brand" aria-label="Hanime1Server 首页">
        <img class="brand__mark" src="/favicon.svg?v=2" width="34" height="34" alt="" />
        <span class="brand__name">Hanime<span>1</span>Server</span>
      </router-link>

      <nav ref="navBar" class="header__nav" aria-label="主导航">
        <div class="measure" aria-hidden="true">
          <span v-for="link in links" :key="link.key" class="nav-link">{{ link.title }}</span>
        </div>
        <template v-for="nav in navs" :key="nav.to">
          <template v-if="nav.to === '/downloads'">
            <router-link v-for="link in primary" :key="link.key" :to="link.to"
              :title="link.title" class="nav-link channel" :class="{ 'is-active': activeKey === link.key }">
              <span>{{ link.title }}</span>
            </router-link>
            <HeaderMenu v-if="overflow.length" label="更多栏目" icon="channels"
              :class="{ current: overflow.some(c => c.key === activeKey) }">
              <router-link v-for="link in overflow" :key="link.key" :to="link.to"
                :class="{ 'is-active': activeKey === link.key }">{{ link.title }}</router-link>
            </HeaderMenu>
          </template>
          <router-link :to="nav.to" class="nav-link" :class="{ 'is-active': isActive(nav.to) }">
            {{ nav.label }}
            <span v-if="nav.to === '/downloads' && badge" class="nav-link__badge">{{ badge }}</span>
          </router-link>
        </template>
      </nav>

      <div class="header__actions">
        <form class="header__search search-field" role="search" @submit.prevent="submitSearch">
          <AppIcon name="search" :size="16" />
          <input v-model="keyword" type="search" placeholder="搜索作品…" title="搜索作品、社团、标签…" aria-label="搜索" />
        </form>

        <HeaderMenu v-if="links.length" class="channels" :class="{ current: activeKey }" label="固定栏目" icon="channels">
          <router-link v-for="link in links" :key="link.key" :to="link.to"
            :class="{ 'is-active': activeKey === link.key }">{{ link.title }}</router-link>
        </HeaderMenu>
        <LanguageSwitcher />
        <button class="icon-btn" type="button" :title="theme.theme === 'dark' ? '切换到亮色主题' : '切换到暗色主题'" :aria-label="theme.theme === 'dark' ? '切换到亮色主题' : '切换到暗色主题'" @click="theme.toggle()">
          <AppIcon :name="theme.theme === 'dark' ? 'sun' : 'moon'" :size="18" />
        </button>
        <router-link to="/settings" class="icon-btn" title="设置" aria-label="设置">
          <AppIcon name="settings" :size="18" />
        </router-link>
      </div>
    </div>
  </header>
</template>

<style scoped>
.header {
  position: sticky;
  top: 0;
  z-index: 50;
  height: var(--header-height);
  background: var(--glass);
  backdrop-filter: saturate(160%) blur(18px);
  -webkit-backdrop-filter: saturate(160%) blur(18px);
  border-bottom: 1px solid var(--border);
}

.header__inner {
  display: flex;
  align-items: center;
  gap: 22px;
  height: 100%;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  flex: none;
}

.brand__mark {
  flex: none;
  border-radius: 11px;
  box-shadow: 0 6px 18px -6px var(--accent-glow);
}

.brand__name {
  font-size: 17px;
  font-weight: 800;
  letter-spacing: -0.02em;
  white-space: nowrap;
}

.brand__name span {
  color: var(--accent);
  margin: 0 1px;
}

.header__nav {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-left: 8px;
}

.nav-link {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 38px;
  padding: 0 10px;
  border-radius: var(--radius-pill);
  color: var(--text-muted);
  font-size: 14px;
  font-weight: 600;
  white-space: nowrap;
  transition: color var(--transition-fast), background-color var(--transition-fast);
}

.nav-link:hover {
  color: var(--text);
  background: var(--surface-2);
}

.nav-link.is-active {
  color: var(--accent);
  background: var(--accent-soft);
}

.nav-link__badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: var(--radius-pill);
  background: var(--accent);
  color: #fff;
  font-size: 11px;
  font-weight: 700;
  line-height: 1;
}

.header__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.header__search {
  width: clamp(120px, 16vw, 220px);
  height: 38px;
  padding: 0 14px;
  margin-right: 6px;
  font-size: 13px;
}

.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border: 1px solid var(--border);
  border-radius: 50%;
  background: var(--surface);
  color: var(--text-muted);
  cursor: pointer;
  transition: color var(--transition-fast), border-color var(--transition-fast), background-color var(--transition-fast),
    transform var(--transition-fast);
}

.icon-btn:hover {
  color: var(--accent);
  border-color: var(--border-strong);
  background: var(--surface-2);
}

.icon-btn:active {
  transform: scale(0.94);
}

.icon-btn.router-link-active {
  color: var(--accent);
  background: var(--accent-soft);
  border-color: var(--accent);
}
.channels { display: none; }
.measure { position: absolute; visibility: hidden; display: flex; width: 0; overflow: hidden; pointer-events: none; }
.nav-link { flex: none; }
.header__nav { min-width: 0; flex: 1; }
@media (max-width: 1540px) {
  .header__inner { gap: 10px; }
  .header__nav { margin-left: 0; gap: 3px; }
  .nav-link { padding: 0 7px; }
  .header__search { width: 168px; }
  .header__actions :deep(.lang-switch .trigger span) { display: none; }
}
@media (min-width: 761px) and (max-width: 1220px) {
  .brand__name { display: none; }
}
@media (max-width: 980px) {
  .header__search { display: none; }
}
@media (min-width: 761px) and (max-width: 850px) {
  .nav-link { padding: 0 5px; font-size: 13px; }
  .header__actions { gap: 4px; }
}
@media (max-width: 760px) {
  .header__nav { display: none; }
  .channels { display: block; }
  .header__actions { gap: 4px; }
}
@media (max-width: 410px) {
  .brand__name { font-size: 14px; }
  .brand { gap: 6px; }
}
@media (max-width: 360px) {
  .brand__name { display: none; }
}
</style>
