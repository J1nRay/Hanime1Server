import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { version } from '../../package.json'

const repository = 'J1nRay/Hanime1Server'
const key = 'h1.updates'
const day = 86_400_000
const release = /^v?(0|[1-9]\d{0,7})\.(0|[1-9]\d{0,7})\.(0|[1-9]\d{0,7})$/

export function newer(tag: string, installed: string) {
  const next = release.exec(tag)?.slice(1).map(Number)
  const current = release.exec(installed)?.slice(1).map(Number)
  if (!next || !current) return false
  const i = next.findIndex((part, i) => part !== current[i])
  return i >= 0 && next[i] > current[i]
}

function read() {
  try {
    const saved = JSON.parse(localStorage.getItem(key) || '{}')
    return {
      enabled: saved.enabled !== false, checked: Number(saved.checked) || 0,
      tag: typeof saved.tag === 'string' ? saved.tag : '', dismissed: saved.dismissed,
    }
  } catch { return null }
}

export const useUpdates = defineStore('updates', () => {
  const state = ref(read() ?? { enabled: true, checked: 0, tag: '', dismissed: '' })
  const busy = ref(false)
  const available = computed(() => newer(state.value.tag, version))
  const link = computed(() => 'https://github.com/' + repository + '/releases/tag/' + state.value.tag)
  let pending: AbortController | undefined

  function save() {
    try { localStorage.setItem(key, JSON.stringify(state.value)) } catch { /* 隐私模式仅在本次会话生效 */ }
  }

  function sync() {
    state.value = read() ?? state.value
    if (!state.value.enabled) pending?.abort()
  }

  async function check(manual = false) {
    if (busy.value || (!manual && document.hidden)) return
    sync()
    const now = Date.now()
    const elapsed = now - state.value.checked
    if (!manual && (!state.value.enabled || (elapsed >= 0 && elapsed < day))) return
    // 请求前记录时间，避免离线或多标签页反复请求。
    state.value.checked = now
    save()
    busy.value = true
    const controller = new AbortController()
    pending = controller
    const timer = window.setTimeout(() => controller.abort(), 10000)
    try {
      const res = await fetch('https://api.github.com/repos/' + repository + '/releases/latest', {
        signal: controller.signal, credentials: 'omit', referrerPolicy: 'no-referrer', cache: 'no-store',
      })
      if (!res.ok) throw Error()
      const data = await res.json()
      if (data.draft || data.prerelease || typeof data.tag_name !== 'string' || !release.test(data.tag_name)) throw Error()
      state.value.tag = data.tag_name
    } catch {
      state.value.tag = ''
    } finally {
      clearTimeout(timer)
      pending = undefined
      busy.value = false
      save()
    }
  }

  function toggle(enabled: boolean) {
    state.value.enabled = enabled
    save()
    if (enabled) void check()
    else pending?.abort()
  }

  function dismiss() {
    state.value.dismissed = state.value.tag
    save()
  }

  function start() {
    const auto = () => { void check() }
    const changed = (e: StorageEvent) => { if (e.key === key) sync() }
    window.addEventListener('storage', changed)
    document.addEventListener('visibilitychange', auto)
    const interval = window.setInterval(auto, 60_000)
    auto()
    return () => {
      clearInterval(interval)
      window.removeEventListener('storage', changed)
      document.removeEventListener('visibilitychange', auto)
      pending?.abort()
    }
  }

  return { state, busy, available, link, version, toggle, check, dismiss, start }
})
