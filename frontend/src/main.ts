import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import router from './router'
import { initI18n } from './i18n'
import './styles/tokens.css'
import './styles/base.css'

// 遥控页只连接配对通道，不启动资料库、登录或下载订阅。
if (location.pathname === '/remote') {
  void import('./views/RemoteView.vue').then(({ default: RemoteView }) => createApp(RemoteView).mount('#app'))
} else {
  createApp(App).use(createPinia()).use(router).mount('#app')
}

// i18n：首次挂载后翻译界面并监听后续 DOM 更新（支持 ?lang=en / zh-TW 与本地持久化）
initI18n()

// 生产构建下注册 Service Worker（PWA：离线外壳 + 静态资源缓存；不缓存 /api 数据）
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => {
      /* 注册失败不影响正常使用（例如非安全上下文 / http 局域网 IP） */
    })
  })
}
