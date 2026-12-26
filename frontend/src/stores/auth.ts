/* 访问保护状态：是否启用、当前会话是否已登录 */

import { defineStore } from 'pinia'
import { ref } from 'vue'
import { authApi } from '@/api'
import type { AuthStatus } from '@/types'

export const useAuthStore = defineStore('auth', () => {
  const enabled = ref(false)
  const authenticated = ref(true)
  const ready = ref(false)

  async function check() {
    try {
      const status: AuthStatus = await authApi.status()
      enabled.value = status.enabled
      authenticated.value = status.authenticated
    } catch {
      // 后端暂时不可达：按已认证处理，由各页面展示网络错误而不是误锁在登录页
      authenticated.value = true
    } finally {
      ready.value = true
    }
  }

  async function login(password: string) {
    const status = await authApi.login(password)
    enabled.value = status.enabled
    authenticated.value = status.authenticated
    return status
  }

  async function logout() {
    try {
      await authApi.logout()
    } finally {
      authenticated.value = false
    }
  }

  /** 任意接口返回 401 时由 http 层事件触发 */
  function markUnauthorized() {
    enabled.value = true
    authenticated.value = false
  }

  return { enabled, authenticated, ready, check, login, logout, markUnauthorized }
})
