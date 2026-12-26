<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import ConfirmDialog from './components/ConfirmDialog.vue'
import BatchDownload from '@/components/BatchDownload.vue'
import AppHeader from '@/components/AppHeader.vue'
import MobileTabBar from '@/components/MobileTabBar.vue'
import PowerCountdown from '@/components/PowerCountdown.vue'
import ToastHost from '@/components/ToastHost.vue'
import LoginView from '@/views/LoginView.vue'
import { useThemeStore } from '@/stores/theme'
import { useDownloadsStore } from '@/stores/downloads'
import { useAuthStore } from '@/stores/auth'
import { useUpdates } from '@/stores/updates'
import { usePwaStore } from '@/stores/pwa'

const route = useRoute()
const theme = useThemeStore()
const downloads = useDownloadsStore()
const auth = useAuthStore()
const pwa = usePwaStore()
const updates = useUpdates()
let stopUpdates: (() => void) | undefined

const booting = ref(true)

theme.init()

function onUnauthorized() {
  downloads.disconnect()
  auth.markUnauthorized()
}

async function onLoggedIn() {
  downloads.init()
}

onMounted(async () => {
  pwa.init()
  stopUpdates = updates.start()
  window.addEventListener('h1:unauthorized', onUnauthorized)
  await auth.check()
  booting.value = false
  if (!auth.enabled || auth.authenticated) downloads.init()
})

onBeforeUnmount(() => {
  stopUpdates?.()
  downloads.disconnect()
  window.removeEventListener('h1:unauthorized', onUnauthorized)
})
</script>

<template>
  <div class="app-shell">
    <!-- 启动检查 -->
    <div v-if="booting" class="boot" aria-label="正在加载">
      <img class="boot__mark" src="/favicon.svg?v=2" width="60" height="60" alt="Hanime1Server" />
      <span class="spinner"></span>
    </div>

    <!-- 访问保护：登录页 -->
    <LoginView v-else-if="auth.enabled && !auth.authenticated" @success="onLoggedIn" />

    <!-- 主界面 -->
    <template v-else>
      <AppHeader />
      <div v-if="updates.state.enabled && updates.available && updates.state.dismissed !== updates.state.tag" class="update-notice" role="status">
        <a :href="updates.link" target="_blank" rel="noopener noreferrer"><span>发现新版本</span> {{ updates.state.tag }} ↗</a>
        <button class="btn btn--ghost btn--sm" @click="updates.dismiss">暂不提醒</button>
      </div>
      <PowerCountdown />
      <BatchDownload />
      <ConfirmDialog />

      <main class="app-main">
        <router-view v-slot="{ Component }">
          <transition name="page" mode="out-in">
            <component :is="Component" :key="route.name === 'video' ? 'video' : route.path" />
          </transition>
        </router-view>
      </main>

      <footer class="app-footer">
        <div class="container app-footer__inner">
          <p>Hanime1Server · 自托管视频浏览与下载面板 · 仅供学习研究使用</p>
          <nav class="app-footer__links">
            <router-link to="/settings">设置</router-link>
            <a href="/api/docs" target="_blank" rel="noopener">API 文档</a>
          </nav>
        </div>
      </footer>

      <MobileTabBar />
    </template>

    <ToastHost />
  </div>
</template>

<style scoped>
.update-notice { display: flex; align-items: center; justify-content: center; gap: 16px; padding: 6px; background: var(--surface-2); }
.update-notice a { font-weight: 700; color: var(--accent); }

.app-shell {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
}

.app-main {
  flex: 1;
}

.boot {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 18px;
  min-height: 100vh;
  color: var(--accent);
}

.boot__mark {
  border-radius: 14px;
  box-shadow: 0 14px 30px -12px var(--accent-glow);
}

.app-footer {
  margin-top: 28px;
  padding: 22px 0;
  border-top: 1px solid var(--border);
  color: var(--text-faint);
  font-size: 13px;
}

.app-footer__inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

.app-footer__links {
  display: flex;
  align-items: center;
  gap: 18px;
}

.app-footer__links a {
  color: var(--text-muted);
  transition: color var(--transition-fast);
}

.app-footer__links a:hover {
  color: var(--accent);
}

@media (max-width: 760px) {
  .app-footer {
    margin-bottom: calc(var(--tabbar-height) + env(safe-area-inset-bottom, 0px));
    padding: 18px 0;
  }
  .app-footer__inner {
    flex-direction: column;
    gap: 8px;
    text-align: center;
  }
}
</style>
