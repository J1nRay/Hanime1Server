/* 下载任务状态：WebSocket 实时同步 + 断线自动重连 + 轮询兜底 + 完成/失败全局提示 */

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { downloadApi } from '@/api'
import { translate } from '@/i18n'
import { showDesktopNotify } from '@/stores/desktopNotify'
import { useToast } from '@/stores/toast'
import type {
  ActionResult,
  DownloadActionName,
  DownloadBatchAction,
  DownloadBatchResult,
  DownloadRecord,
  DownloadReorderResult,
  DownloadStatus,
  VideoItem,
  PowerCancelResult,
  PowerStatus,
} from '@/types'

interface AllCompletedPayload {
  title: string
  message: string
  count: number
  action: PowerStatus['action']
  delay_seconds: number
  deadline: string | null
}

interface PowerEventPayload {
  action?: string
  success?: boolean
  message?: string
}

interface WsMessage {
  type: 'snapshot' | 'download' | 'removed' | 'power' | 'all_completed' | 'power_cancelled' | 'power_executed'
  data: DownloadRecord[] | DownloadRecord | { video_id: string } | PowerStatus | AllCompletedPayload | PowerEventPayload
}

export function groupDownloads(records: DownloadRecord[], keyword: string) {
  const groups: Record<'all' | 'active' | 'completed' | 'failed', DownloadRecord[]> = {
    all: [], active: [], completed: [], failed: [],
  }
  const term = keyword.trim().toLowerCase()
  for (const item of records) {
    if (term && ![item.title, item.series_title, item.filename, item.video_id].some(text => text?.toLowerCase().includes(term))) continue
    groups.all.push(item)
    const key = item.status === 'failed' || item.status === 'completed' ? item.status : 'active'
    groups[key].push(item)
  }
  return groups
}

export const useDownloadsStore = defineStore('downloads', () => {
  const toast = useToast()

  const selected = ref<VideoItem[]>([])
  // 只保留当次队列。独立标识避免返回旧页面时误播新队列。
  const playback = ref<{ key: string; items: VideoItem[]; local: boolean } | null>(null)

  function startQueue(items: VideoItem[], first: string, local = false) {
    const key = String(Date.now())
    playback.value = { key, items, local }
    return { path: `/video/${first}`, query: { queue: key, play: '1', local: local ? '1' : undefined } }
  }

  const submitting = ref(false)
  const records = ref<Record<string, DownloadRecord>>(Object.create(null))
  const connected = ref(false)
  const loaded = ref(false)
  const power = ref<PowerStatus | null>(null)

  // 会话切换丢弃所有旧请求，实时推送优先于更早发出的轮询。
  let session = 0
  let listVersion = 0
  let powerVersion = 0
  let socket: WebSocket | null = null
  let reconnectTimer: number | null = null
  let pollTimer: number | null = null

  const powerPending = computed(() => Boolean(power.value?.pending && power.value?.pending_action))

  const list = computed<DownloadRecord[]>(() =>
    Object.values(records.value).sort((a, b) => (b.created_at || '').localeCompare(a.created_at || '')),
  )

  const counts = computed(() => {
    const result: Record<DownloadStatus, number> = { queued: 0, downloading: 0, paused: 0, completed: 0, failed: 0 }
    for (const record of list.value) result[record.status] += 1
    return result
  })

  const activeCount = computed(() => counts.value.queued + counts.value.downloading)
  const totalSpeed = computed(() =>
    list.value.filter((record) => record.status === 'downloading').reduce((sum, record) => sum + (record.speed || 0), 0),
  )

  function applySnapshot(items: DownloadRecord[]) {
    const map: Record<string, DownloadRecord> = Object.create(null)
    for (const item of items) map[item.video_id] = item
    records.value = map
    loaded.value = true
  }

  function handleMessage(message: WsMessage) {
    if (message.type === 'snapshot' || message.type === 'download' || message.type === 'removed') {
      listVersion++
    } else {
      powerVersion++
    }
    if (message.type === 'snapshot') {
      applySnapshot(message.data as DownloadRecord[])
    } else if (message.type === 'download') {
      const record = message.data as DownloadRecord
      const previous = records.value[record.video_id]
      records.value[record.video_id] = record
      // 仅在任务状态真实跃迁时提示，避免进度刷新造成刷屏
      if (previous && previous.status !== record.status) {
        const display = record.title || record.video_id
        if (record.status === 'completed') {
          toast.success(`下载完成：${display}`)
          showDesktopNotify(translate('下载完成'), translate(`下载完成：${display}`), `done-${record.video_id}`)
        } else if (record.status === 'failed') {
          toast.error(`下载失败：${display}`)
          showDesktopNotify(translate('下载失败'), translate(`下载失败：${display}`), `fail-${record.video_id}`)
        }
      }
    } else if (message.type === 'removed') {
      const { video_id } = message.data as { video_id: string }
      delete records.value[video_id]
    } else if (message.type === 'power') {
      power.value = message.data as PowerStatus
    } else if (message.type === 'all_completed') {
      const data = message.data as AllCompletedPayload
      const messageText = data.message || `共 ${data.count} 个下载任务已全部完成`
      toast.success(messageText)
      showDesktopNotify(translate('全部下载完成'), translate(messageText), 'all-completed')
      if (data.action && data.action !== 'none' && data.deadline) {
        power.value = {
          action: data.action,
          delay_seconds: data.delay_seconds || 0,
          pending: true,
          pending_action: data.action,
          deadline: data.deadline,
          remaining_seconds: data.delay_seconds || 0,
          supported_actions: ['none', 'sleep', 'shutdown'],
        }
      } else if (power.value) {
        power.value = { ...power.value, pending: false, pending_action: null, deadline: null, remaining_seconds: 0 }
      }
      void refreshPower()
    } else if (message.type === 'power_cancelled') {
      const data = message.data as PowerEventPayload
      if (power.value) {
        power.value = { ...power.value, pending: false, pending_action: null, deadline: null, remaining_seconds: 0 }
      }
      toast.info(data.message || '已取消自动收尾动作')
    } else if (message.type === 'power_executed') {
      const data = message.data as PowerEventPayload
      if (power.value) {
        power.value = { ...power.value, pending: false, pending_action: null, deadline: null, remaining_seconds: 0 }
      }
      if (data.success === false) toast.error(data.message || '执行收尾动作失败')
    }
  }

  async function fetchAll() {
    const version = ++listVersion
    const items = await downloadApi.list()
    if (version === listVersion) applySnapshot(items)
  }

  async function refreshPower() {
    try {
      const version = ++powerVersion
      const status = await downloadApi.power()
      if (version === powerVersion) power.value = status
    } catch {
      /* 状态接口非关键，失败时静默 */
    }
  }

  async function cancelPower(): Promise<PowerCancelResult> {
    const current = session
    const result = await downloadApi.cancelPower()
    if (current !== session) return result
    powerVersion++
    if (result.success) {
      if (power.value) {
        power.value = { ...power.value, pending: false, pending_action: null, deadline: null, remaining_seconds: 0 }
      }
      toast.success(result.message || '已取消')
    } else {
      toast.info(result.message || '当前没有待执行的收尾动作')
    }
    return result
  }

  function startPolling() {
    if (pollTimer !== null) return
    pollTimer = window.setInterval(() => {
      fetchAll().catch(() => undefined)
    }, 5000)
  }

  function stopPolling() {
    if (pollTimer !== null) {
      window.clearInterval(pollTimer)
      pollTimer = null
    }
  }

  function scheduleReconnect() {
    if (reconnectTimer !== null) return
    reconnectTimer = window.setTimeout(() => {
      reconnectTimer = null
      connect()
    }, 3000)
  }

  function connect() {
    if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) return
    const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws'
    try {
      socket = new WebSocket(`${protocol}://${window.location.host}/api/downloads/ws`)
    } catch {
      startPolling()
      scheduleReconnect()
      return
    }
    socket.onopen = () => {
      connected.value = true
      stopPolling()
    }
    socket.onmessage = (event) => {
      try {
        handleMessage(JSON.parse(event.data) as WsMessage)
      } catch {
        /* 忽略无法解析的消息 */
      }
    }
    socket.onclose = () => {
      connected.value = false
      socket = null
      startPolling()
      scheduleReconnect()
    }
    socket.onerror = () => {
      socket?.close()
    }
  }

  /** 断开连接并清空内存状态（退出登录 / 重新登录前调用） */
  function disconnect() {
    selected.value = []
    playback.value = null
    session++
    listVersion++
    powerVersion++
    stopPolling()
    if (reconnectTimer !== null) {
      window.clearTimeout(reconnectTimer)
      reconnectTimer = null
    }
    if (socket) {
      socket.onopen = null
      socket.onmessage = null
      socket.onclose = null
      socket.onerror = null
      try {
        socket.close()
      } catch {
        /* ignore */
      }
      socket = null
    }
    connected.value = false
    loaded.value = false
    records.value = Object.create(null)
    power.value = null
  }

  async function init() {
    const current = session
    try {
      await Promise.all([fetchAll(), refreshPower()])
    } catch {
      /* 后端不可达时静默，稍后由轮询 / WS 补齐 */
    }
    if (current === session) connect()
  }

  async function startDownload(videoId: string, quality?: string, force = false): Promise<DownloadRecord> {
    const current = session
    const record = await downloadApi.start(videoId, quality, force)
    if (current !== session || connected.value) return record
    listVersion++
    records.value[record.video_id] = record
    return record
  }

  /** 批量创建任务（如整个系列） */
  async function startBatch(videoIds: string[], quality?: string): Promise<DownloadRecord[]> {
    const current = session
    const items = await downloadApi.startBatch(videoIds, quality)
    if (current !== session || connected.value) return items
    listVersion++
    for (const item of items) records.value[item.video_id] = item
    return items
  }

  /** 批量操作：全部暂停 / 全部继续 / 清理已完成 */
  async function batch(action: DownloadBatchAction): Promise<DownloadBatchResult> {
    const current = session
    const result = await downloadApi.batch(action)
    if (current !== session) return result
    await fetchAll().catch(() => undefined)
    return result
  }

  async function act(videoId: string, action: DownloadActionName): Promise<ActionResult> {
    const current = session
    const result = await downloadApi.action(videoId, action)
    if (current !== session || connected.value) return result
    listVersion++
    if (result.record) {
      records.value[result.record.video_id] = result.record
    } else if (action === 'delete' && result.success) {
      delete records.value[videoId]
    }
    return result
  }

  /** 调整排队/暂停任务的队列顺序（对应下载页拖动排序） */
  async function reorder(videoIds: string[]): Promise<DownloadReorderResult> {
    const current = session
    const result = await downloadApi.reorder(videoIds)
    if (current !== session || connected.value) return result
    listVersion++
    if (result.success && result.records.length) applySnapshot(result.records)
    else if (result.success) await fetchAll().catch(() => undefined)
    return result
  }

  function ensureLoaded() {
    if (!loaded.value) fetchAll().catch(() => undefined)
  }

  return {
    records,
    selected,
    playback,
    startQueue,
    submitting,
    connected,
    loaded,
    power,
    powerPending,
    list,
    counts,
    activeCount,
    totalSpeed,
    init,
    disconnect,
    fetchAll,
    refreshPower,
    cancelPower,
    ensureLoaded,
    startDownload,
    startBatch,
    batch,
    reorder,
    act,
  }
})
