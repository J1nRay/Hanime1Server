/* 轻量全局提示（Toast） */

import { ref } from 'vue'

export type ToastType = 'success' | 'error' | 'info'

export interface ToastItem {
  id: number
  type: ToastType
  message: string
}

const items = ref<ToastItem[]>([])
let seed = 0

function dismiss(id: number) {
  items.value = items.value.filter((item) => item.id !== id)
}

function push(message: string, type: ToastType = 'info', duration = 3200) {
  const id = ++seed
  items.value = [...items.value.slice(-3), { id, type, message }]
  if (duration > 0) {
    window.setTimeout(() => dismiss(id), duration)
  }
  return id
}

export function useToast() {
  return {
    items,
    dismiss,
    push,
    success: (message: string) => push(message, 'success'),
    error: (message: string) => push(message, 'error', 4200),
    info: (message: string) => push(message, 'info'),
  }
}
