/* Hanime1Server PWA Service Worker
 *
 * 策略（只缓存同源外壳，绝不缓存 /api 下的接口、媒体流与鉴权数据）：
 * - /assets/*（带指纹的构建产物）：缓存优先，命中直接返回，未命中请求后写入
 * - 页面导航：网络优先；请求失败（离线）时回退到缓存的 index.html
 * - 其它同源静态文件（图标、manifest 等）：网络优先，失败回退缓存
 * - /api/*：一律直连，不拦截、不缓存
 */

const SHELL_CACHE = 'h1-shell-v1'
const SHELL_URLS = [
  '/', '/index.html', '/manifest.webmanifest', '/favicon.svg?v=2',
  '/icons/icon-192.png?v=2', '/icons/icon-512.png?v=2', '/icons/icon-maskable-512.png?v=2',
  '/icons/apple-touch-icon.png', '/icons/badge.png',
]

self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(SHELL_CACHE)
      await Promise.allSettled(
        SHELL_URLS.map((url) => cache.add(new Request(url, { cache: 'reload' })).catch(() => undefined)),
      )
      await self.skipWaiting()
    })(),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys()
      await Promise.all(
        keys.filter((key) => key.startsWith('h1-shell-') && key !== SHELL_CACHE).map((key) => caches.delete(key)),
      )
      await self.clients.claim()
    })(),
  )
})

self.addEventListener('message', (event) => {
  if (event.data === 'SKIP_WAITING') self.skipWaiting()
})

async function networkFirst(request, fallbackKey) {
  const cache = await caches.open(SHELL_CACHE)
  try {
    const response = await fetch(request)
    if (response && response.ok) cache.put(fallbackKey || request, response.clone())
    return response
  } catch (error) {
    const cached = await cache.match(fallbackKey || request, { ignoreSearch: true })
    if (cached) return cached
    throw error
  }
}

async function cacheFirst(request) {
  const cache = await caches.open(SHELL_CACHE)
  const cached = await cache.match(request)
  if (cached) return cached
  const response = await fetch(request)
  if (response && response.ok) cache.put(request, response.clone())
  return response
}

self.addEventListener('fetch', (event) => {
  const { request } = event
  if (request.method !== 'GET') return
  const url = new URL(request.url)
  if (url.origin !== self.location.origin) return
  // 接口、媒体流、鉴权相关一律直连，不做任何缓存
  if (url.pathname.startsWith('/api/')) return
  // 带 Range 的请求交给浏览器原生处理
  if (request.headers.has('range')) return

  if (url.pathname.startsWith('/assets/')) {
    event.respondWith(cacheFirst(request))
    return
  }

  if (request.mode === 'navigate') {
    event.respondWith(
      (async () => {
        try {
          // 所有前端路由最终都返回 index.html，统一以 '/index.html' 作为离线回退键
          return await networkFirst(request, '/index.html')
        } catch {
          const cache = await caches.open(SHELL_CACHE)
          return (await cache.match('/index.html')) || (await cache.match('/')) || Response.error()
        }
      })(),
    )
    return
  }

  if (url.pathname === '/sw.js') return
  event.respondWith(networkFirst(request))
})
