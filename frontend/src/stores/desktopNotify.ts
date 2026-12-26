/* 浏览器桌面通知：开关持久化在 localStorage；标签页在后台或窗口未聚焦时弹出系统通知。
 * 需要浏览器授权，且仅在 localhost 或 HTTPS 安全上下文可用。 */

import { ref } from 'vue'

const STORAGE_KEY = 'h1:desktop-notify'

export const notifySupported = ref(typeof window !== 'undefined' && 'Notification' in window)
export const notifyPermission = ref<NotificationPermission>(
  notifySupported.value ? Notification.permission : 'denied',
)
export const notifyEnabled = ref(false)

function readEnabled(): boolean {
  try {
    return window.localStorage.getItem(STORAGE_KEY) === '1'
  } catch {
    return false
  }
}

export function initDesktopNotify(): void {
  if (typeof window === 'undefined') return
  notifySupported.value = 'Notification' in window
  if (notifySupported.value) notifyPermission.value = Notification.permission
  notifyEnabled.value = readEnabled() && notifyPermission.value === 'granted'
}

export async function requestNotifyPermission(): Promise<NotificationPermission> {
  if (!notifySupported.value) return 'denied'
  if (notifyPermission.value === 'granted') return 'granted'
  try {
    const result = await Notification.requestPermission()
    notifyPermission.value = result
    return result
  } catch {
    return notifyPermission.value
  }
}

/** 切换桌面通知开关；开启时会自动请求权限，失败返回 false。 */
export async function setNotifyEnabled(enabled: boolean): Promise<boolean> {
  if (!enabled) {
    notifyEnabled.value = false
    try {
      window.localStorage.removeItem(STORAGE_KEY)
    } catch {
      /* ignore */
    }
    return true
  }
  if (!notifySupported.value) return false
  let permission = notifyPermission.value
  if (permission !== 'granted') permission = await requestNotifyPermission()
  if (permission !== 'granted') {
    notifyPermission.value = permission
    notifyEnabled.value = false
    return false
  }
  notifyEnabled.value = true
  notifyPermission.value = 'granted'
  try {
    window.localStorage.setItem(STORAGE_KEY, '1')
  } catch {
    /* ignore */
  }
  return true
}

/** 仅在页面处于后台 / 窗口未聚焦且已授权开启时弹出系统通知。 */
export function showDesktopNotify(title: string, body: string, tag?: string): void {
  if (!notifySupported.value || !notifyEnabled.value || notifyPermission.value !== 'granted') return
  const inBackground = typeof document === 'undefined' || document.hidden || !document.hasFocus()
  if (!inBackground) return
  try {
    const notification = new Notification(title, {
      body,
      tag,
      icon: '/icons/icon-192.png?v=2',
      badge: '/icons/badge.png',
    })
    notification.onclick = () => {
      try {
        window.focus()
        notification.close()
      } catch {
        /* ignore */
      }
    }
  } catch {
    /* 某些环境创建通知会抛错，忽略 */
  }
}
