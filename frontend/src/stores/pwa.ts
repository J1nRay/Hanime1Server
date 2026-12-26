/* PWA 安装提示：捕获 beforeinstallprompt，供设置页「安装到本机」按钮触发 */

import { defineStore } from 'pinia'
import { ref } from 'vue'

interface InstallPromptEvent extends Event {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

let deferredPrompt: InstallPromptEvent | null = null
let listening = false

export const usePwaStore = defineStore('pwa', () => {
  const canInstall = ref(false)
  const installed = ref(false)

  function detectInstalled() {
    try {
      installed.value =
        window.matchMedia('(display-mode: standalone)').matches ||
        (navigator as unknown as { standalone?: boolean }).standalone === true
    } catch {
      installed.value = false
    }
  }

  function init() {
    detectInstalled()
    if (listening) return
    listening = true
    window.addEventListener('beforeinstallprompt', (event) => {
      event.preventDefault()
      deferredPrompt = event as InstallPromptEvent
      canInstall.value = true
    })
    window.addEventListener('appinstalled', () => {
      deferredPrompt = null
      canInstall.value = false
      installed.value = true
    })
  }

  /** 触发浏览器安装弹窗；返回用户是否接受安装 */
  async function install(): Promise<boolean> {
    if (!deferredPrompt) return false
    const prompt = deferredPrompt
    deferredPrompt = null
    canInstall.value = false
    try {
      await prompt.prompt()
      const choice = await prompt.userChoice
      return choice.outcome === 'accepted'
    } catch {
      return false
    }
  }

  return { canInstall, installed, init, install }
})
