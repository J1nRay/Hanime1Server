/* 主题状态：dark / light，持久化到 localStorage，作用于 <html data-theme> */

import { defineStore } from 'pinia'
import { ref } from 'vue'

export type ThemeName = 'dark' | 'light'

const STORAGE_KEY = 'h1:theme'

export const useThemeStore = defineStore('theme', () => {
  const theme = ref<ThemeName>('dark')
  const initialized = ref(false)

  function apply() {
    const root = document.documentElement
    root.dataset.theme = theme.value
    root.style.colorScheme = theme.value
    const meta = document.querySelector('meta[name="theme-color"]')
    if (meta) meta.setAttribute('content', theme.value === 'dark' ? '#0a0a10' : '#f6f3f0')
  }

  function init() {
    if (initialized.value) return
    // 支持通过 URL 参数临时指定主题：?theme=light / ?theme=dark
    const param = new URLSearchParams(window.location.search).get('theme')
    const saved = param === 'light' || param === 'dark' ? param : localStorage.getItem(STORAGE_KEY)
    theme.value = saved === 'light' ? 'light' : 'dark'
    if (param === 'light' || param === 'dark') localStorage.setItem(STORAGE_KEY, param)
    apply()
    initialized.value = true
  }

  function set(name: ThemeName) {
    theme.value = name
    localStorage.setItem(STORAGE_KEY, name)
    apply()
  }

  function toggle() {
    set(theme.value === 'dark' ? 'light' : 'dark')
  }

  return { theme, init, set, toggle }
})
