<script setup lang="ts">
import ChannelOrder from '@/components/ChannelOrder.vue'
import { confirmAction } from '@/components/ConfirmDialog.vue'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { backupApi, localDesktop, maintenanceApi, scheduleApi, settingsApi, systemApi } from '@/api'
import { ApiError, getApiErrorMessage } from '@/api/http'
import type {
  AppSettings,
  BackupArchive,
  BackupCounts,
  BackupImportResult,
  BackupInfo,
  ClearCacheResult,
  FetchMode,
  MaintenanceAction,
  MaintenanceCleanupResult,
  MaintenanceReport,
  MaintenanceSample,
  PostDownloadAction,
  ScheduleAction,
  ScheduledJob,
  ScheduleRun,
  ScheduleRunSummary,
  ScheduleTrigger,
  SpeedScheduleWindow,
  SystemStats,
  TestResult,
  WebhookEvent,
  WebhookFormat,
} from '@/types'
import { LOCALE_OPTIONS, locale, setLocale, translate, type Locale } from '@/i18n'
import {
  initDesktopNotify,
  notifyEnabled,
  notifyPermission,
  notifySupported,
  requestNotifyPermission,
  setNotifyEnabled,
} from '@/stores/desktopNotify'
import { formatBytes, formatDateTime, relativeTime } from '@/utils/format'
import { useToast } from '@/stores/toast'
import { useAuthStore } from '@/stores/auth'
import { useDownloadsStore } from '@/stores/downloads'
import { useUpdates } from '@/stores/updates'
import { usePwaStore } from '@/stores/pwa'
import AppIcon from '@/components/AppIcon.vue'
import FormToggle from '@/components/FormToggle.vue'
import ErrorState from '@/components/ErrorState.vue'

const toast = useToast()
const auth = useAuthStore()
const downloads = useDownloadsStore()
const pwa = usePwaStore()
const updates = useUpdates()
const loggingOut = ref(false)

function defaultForm(): AppSettings {
  return {
    app_name: '',
    app_version: '',
    base_url: 'https://hanime1.me',
    fetch_mode: 'auto',
    effective_mode: 'direct',
    use_proxy: false,
    proxy_url: '',
    use_download_proxy: false,
    download_proxy_url: '',
    cf_bypass_url: '',
    cf_keepalive_enabled: true,
    cf_keepalive_interval: 600,
    max_concurrent_downloads: 3,
    download_speed_limit_kb: 0,
    speed_schedule_enabled: false,
    speed_schedule: [],
    effective_speed_limit_kb: 0,
    download_segments: 4,
    auto_group_by_series: true,
    default_quality: '1080p',
    post_download_action: 'none',
    post_download_delay_seconds: 60,
    webhook_enabled: false,
    webhook_url: '',
    webhook_format: 'generic',
    webhook_events: ['completed', 'failed', 'all_completed', 'schedule_failed'],
    data_dir: '',
    download_dir: '',
    db_path: '',
    cache_dir: '',
    media_allowed_hosts: [],
    log_level: 'INFO',
    auth_enabled: false,
  }
}

const editable: Record<string, (keyof AppSettings)[]> = {
  upstream: ['base_url', 'fetch_mode', 'cf_bypass_url', 'cf_keepalive_enabled', 'cf_keepalive_interval'],
  proxy: ['use_proxy', 'proxy_url', 'use_download_proxy', 'download_proxy_url'],
  download: [
    'download_dir', 'max_concurrent_downloads', 'download_speed_limit_kb', 'speed_schedule_enabled',
    'speed_schedule', 'download_segments', 'auto_group_by_series', 'default_quality',
  ],
  notify: [
    'post_download_action', 'post_download_delay_seconds', 'webhook_enabled', 'webhook_url',
    'webhook_format', 'webhook_events',
  ],
  storage: ['log_level'],
}

const downloadLimits = {
  max_concurrent_downloads: { min: 1, max: 16 },
  download_speed_limit_kb: { min: 0, max: 10_000_000 },
  download_segments: { min: 1, max: 8 },
}

const fetchModes: Array<{ value: FetchMode; label: string; hint: string }> = [
  { value: 'auto', label: '自动（推荐）', hint: '配置了 CF Bypass 服务地址时走 Bypass 服务，否则使用直连。' },
  { value: 'direct', label: '直连 / 代理', hint: '使用本机网络或下方 HTTP 代理直接访问上游站点；被 Cloudflare 拦截时可尝试安装 curl_cffi 自动指纹回退。' },
  { value: 'bypass', label: 'CF Bypass 服务', hint: '所有页面抓取都经由外部过盾服务转发，适合上游触发 Cloudflare 验证的环境。' },
]

const current = ref<AppSettings | null>(null)
const form = reactive<AppSettings>(defaultForm())

const loading = ref(true)
const loadError = ref('')
const saving = ref(false)

const testingUpstream = ref(false)
const upstreamResult = ref<TestResult | null>(null)
const testingProxy = ref(false)
const proxyResult = ref<TestResult | null>(null)

const clearing = ref(false)
const cacheResult = ref<ClearCacheResult | null>(null)
const stats = ref<SystemStats | null>(null)

function cloneSettings(data: AppSettings): AppSettings {
  return { ...data, speed_schedule: (data.speed_schedule || []).map((item) => ({ ...item })) }
}

function applyLoaded(data: AppSettings) {
  current.value = data
  Object.assign(form, cloneSettings(data))
}

/* ------------------------------- 限速时段编辑 ------------------------------- */
function clockMinutes(value: string) {
  const [hour, minute] = String(value || '').split(':').map(Number)
  return (Number.isFinite(hour) ? hour : 0) * 60 + (Number.isFinite(minute) ? minute : 0)
}

function scheduleSpans(item: SpeedScheduleWindow): Array<[number, number]> {
  const start = clockMinutes(item.start)
  const end = clockMinutes(item.end)
  return start < end ? [[start, end]] : [[start, 1440], [0, end]]
}

function scheduleOverlap(a: SpeedScheduleWindow, b: SpeedScheduleWindow) {
  return scheduleSpans(a).some(([s1, e1]) =>
    scheduleSpans(b).some(([s2, e2]) => s1 < e2 && s2 < e1),
  )
}

function scheduleError(): string {
  const list = form.speed_schedule || []
  for (let i = 0; i < list.length; i += 1) {
    const item = list[i]
    if (!item.start || !item.end) return `第 ${i + 1} 条时段未填写完整`
    if (item.start === item.end) return `第 ${i + 1} 条时段的开始与结束时间不能相同`
    if (!Number.isInteger(item.limit_kb) || item.limit_kb < 0 || item.limit_kb > downloadLimits.download_speed_limit_kb.max) return `第 ${i + 1} 条时段的限速值无效`
    for (let j = i + 1; j < list.length; j += 1) {
      const other = list[j]
      if (other.start && other.end && other.start !== other.end && scheduleOverlap(item, other)) {
        return `限速时段「${item.start}–${item.end}」与「${other.start}–${other.end}」时间重叠`
      }
    }
  }
  return ''
}

const scheduleValidation = computed(() => scheduleError())

function addScheduleWindow() {
  if (form.speed_schedule.length >= 12) return
  const presets: SpeedScheduleWindow[] = [
    { start: '22:00', end: '08:00', limit_kb: 256 },
    { start: '08:00', end: '12:00', limit_kb: 512 },
    { start: '12:00', end: '18:00', limit_kb: 512 },
    { start: '18:00', end: '22:00', limit_kb: 512 },
  ]
  const candidate =
    presets.find(
      (preset) =>
        !form.speed_schedule.some(
          (item) => item.start && item.end && item.start !== item.end && scheduleOverlap(preset, item),
        ),
    ) || { start: '00:00', end: '01:00', limit_kb: 256 }
  form.speed_schedule = [...form.speed_schedule, { ...candidate }]
}

function removeScheduleWindow(index: number) {
  form.speed_schedule = form.speed_schedule.filter((_, i) => i !== index)
}

const speedStatusText = computed(() => {
  const info = stats.value?.speed_limit
  if (!info) return ''
  if (info.active_window) {
    const range = `${info.active_window.start}–${info.active_window.end}`
    return info.effective_kb > 0
      ? `命中时段 ${range}，当前限速 ${info.effective_kb} KB/s`
      : `命中时段 ${range}，不限速`
  }
  return info.effective_kb > 0 ? `未命中时段，当前限速 ${info.effective_kb} KB/s` : '未命中时段，当前不限速'
})

const serverTimeText = computed(() =>
  stats.value?.speed_limit?.server_time ? `服务器时间 ${stats.value.speed_limit.server_time}` : '',
)

function changeLocale(value: Locale) {
  setLocale(value)
}

/* ------------------------------- 通知与收尾 ------------------------------- */
initDesktopNotify()
const notifyPermissionText = computed(() => {
  if (!notifySupported.value) return '当前浏览器不支持系统通知'
  if (notifyPermission.value === 'granted') return '已授权，标签页在后台时弹出系统通知'
  if (notifyPermission.value === 'denied') return '已被浏览器拒绝，请在站点设置中允许通知后重试'
  return '尚未授权，开启开关时会请求通知权限'
})
const requestingPermission = ref(false)

const desktopNotifyEnabled = computed({
  get: () => notifyEnabled.value,
  set: (value: boolean) => {
    void (async () => {
      const ok = await setNotifyEnabled(value)
      if (!value) {
        toast.info('已关闭桌面通知')
      } else if (ok) {
        toast.success('已开启桌面通知')
      } else if (!notifySupported.value) {
        toast.error('当前浏览器不支持系统通知')
      } else {
        toast.error('未获得通知权限，请在浏览器站点设置中允许通知')
      }
    })()
  },
})

async function grantNotifyPermission() {
  if (requestingPermission.value) return
  requestingPermission.value = true
  try {
    const result = await requestNotifyPermission()
    if (result === 'granted') {
      await setNotifyEnabled(true)
      toast.success('已获得通知权限并开启桌面通知')
    } else if (result === 'denied') {
      toast.error('通知权限被拒绝，请在浏览器站点设置中允许通知')
    } else {
      toast.info('未获得通知权限')
    }
  } finally {
    requestingPermission.value = false
  }
}

const webhookEventOptions: Array<{ value: WebhookEvent; label: string }> = [
  { value: 'completed', label: '任务完成' },
  { value: 'failed', label: '任务失败' },
  { value: 'all_completed', label: '全部完成' },
  { value: 'schedule_failed', label: '计划失败告警' },
]

const webhookFormatOptions: Array<{ value: WebhookFormat; label: string; hint: string }> = [
  {
    value: 'generic',
    label: '通用 JSON',
    hint: 'POST 完整 JSON 载荷（event / title / message / 视频信息 / timestamp），适合自建网关、n8n、Node-RED 等。',
  },
  {
    value: 'dingtalk',
    label: '钉钉机器人',
    hint: 'POST {"msgtype":"text","text":{"content":"标题\\n内容"}}；若机器人开启关键词校验，请把关键词设为 Hanime1Server。',
  },
  {
    value: 'wecom',
    label: '企业微信机器人',
    hint: '与钉钉相同的 text 格式；机器人可设置关键词 Hanime1Server 或关闭校验。',
  },
  {
    value: 'feishu',
    label: '飞书机器人',
    hint: 'POST {"msg_type":"text","content":{"text":"标题\\n内容"}}；同样支持关键词校验。',
  },
]

function toggleWebhookEvent(event: WebhookEvent) {
  const current = form.webhook_events || []
  form.webhook_events = current.includes(event) ? current.filter((item) => item !== event) : [...current, event]
}

const postActionOptions: Array<{ value: PostDownloadAction; label: string }> = [
  { value: 'none', label: '不执行' },
  { value: 'sleep', label: '休眠' },
  { value: 'shutdown', label: '关机' },
]

const testingWebhook = ref(false)
const webhookResult = ref<TestResult | null>(null)

async function runTestWebhook() {
  if (testingWebhook.value) return
  const url = form.webhook_url.trim()
  if (!url) {
    toast.error('请先填写 Webhook 地址')
    return
  }
  if (!/^https?:\/\//i.test(url)) {
    toast.error('Webhook 地址必须以 http:// 或 https:// 开头')
    return
  }
  testingWebhook.value = true
  webhookResult.value = null
  try {
    webhookResult.value = await settingsApi.testWebhook(url)
  } catch (e) {
    webhookResult.value = { success: false, latency_ms: 0, message: getApiErrorMessage(e, 'Webhook 测试失败') }
  } finally {
    testingWebhook.value = false
  }
}

const changes = computed(() => {
  const values: Record<string, unknown> = {}
  const counts: Record<string, number> = {}
  if (current.value) {
    for (const [group, keys] of Object.entries(editable)) {
      for (const key of keys) {
        if (JSON.stringify(form[key]) === JSON.stringify(current.value[key])) continue
        values[key] = form[key]
        counts[group] = (counts[group] || 0) + 1
      }
    }
  }
  return { values, counts, total: Object.keys(values).length }
})

const picking = ref(false)
const folderError = ref('')
const picker = new AbortController()
watch(() => form.download_dir, () => { folderError.value = '' })
onBeforeUnmount(() => picker.abort())

async function pickDirectory() {
  if (picking.value || saving.value) return
  picking.value = true
  folderError.value = ''
  try {
    const { path } = await settingsApi.pickDirectory(picker.signal)
    if (path && !picker.signal.aborted) form.download_dir = path
  } catch (e) {
    if (!picker.signal.aborted) folderError.value = getApiErrorMessage(e)
  } finally {
    picking.value = false
  }
}

function confirmDiscard() {
  return !changes.value.total || confirmAction('还有未保存的设置，确定放弃这些修改吗？')
}
onBeforeRouteLeave(confirmDiscard)

function beforeUnload(event: BeforeUnloadEvent) {
  event.preventDefault()
  event.returnValue = true
}
function saveShortcut(event: KeyboardEvent) {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's' && !event.altKey && !event.shiftKey) {
    event.preventDefault()
    if (!event.repeat && !document.querySelector('dialog[open]')) void save()
  }
}
watch(() => changes.value.total > 0, (dirty, _, onCleanup) => {
  if (!dirty) return
  window.addEventListener('beforeunload', beforeUnload)
  window.addEventListener('keydown', saveShortcut)
  onCleanup(() => {
    window.removeEventListener('beforeunload', beforeUnload)
    window.removeEventListener('keydown', saveShortcut)
  })
})

const effectiveLabel = computed(() => (current.value?.effective_mode === 'bypass' ? 'CF Bypass 服务' : '直连 / 代理'))

const uptimeText = computed(() => {
  const seconds = stats.value?.uptime_seconds || 0
  if (!seconds) return '--'
  if (seconds < 60) return `${seconds} 秒`
  if (seconds < 3600) return `${Math.floor(seconds / 60)} 分钟`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} 小时 ${Math.floor((seconds % 3600) / 60)} 分`
  return `${Math.floor(seconds / 86400)} 天 ${Math.floor((seconds % 86400) / 3600)} 小时`
})

const imageCacheText = computed(() => {
  const info = stats.value?.image_cache
  if (!info) return '--'
  return `${info.count} 个文件 · ${formatBytes(info.size_bytes)}`
})

const storageText = computed(() => {
  const storage = stats.value?.storage
  if (!storage) return '--'
  return `${storage.downloads_file_count} 个文件 · ${formatBytes(storage.downloads_size_bytes)}`
})

const diskFreeText = computed(() => (stats.value ? formatBytes(stats.value.storage.disk_free_bytes) : '--'))

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    applyLoaded(await settingsApi.get())
    void refreshStats()
    void refreshBackupInfo()
    void refreshMaintenance()
    void refreshSchedules()
  } catch (e) {
    loadError.value = getApiErrorMessage(e, '设置加载失败')
  } finally {
    loading.value = false
  }
}

async function refreshStats() {
  try {
    stats.value = await systemApi.stats()
  } catch {
    /* 统计信息非关键 */
  }
}

onMounted(load)

async function save() {
  if (!current.value || saving.value || picking.value || importing.value || !changes.value.total) return
  const payload = { ...changes.value.values }

  if (payload.cf_keepalive_interval !== undefined) {
    payload.cf_keepalive_interval = Math.min(86400, Math.max(60, Number(payload.cf_keepalive_interval) || 600))
  }
  for (const [key, { min, max }] of Object.entries(downloadLimits)) {
    const value = payload[key]
    if (value === undefined || (typeof value === 'number' && Number.isInteger(value) && value >= min && value <= max)) continue
    await selectCategory('download')
    document.getElementById(key)?.focus()
    toast.error('请按提示填写范围内的整数')
    return
  }
  if (payload.speed_schedule !== undefined) {
    const message = scheduleValidation.value
    if (message) {
      selectCategory('download')
      toast.error(message)
      return
    }
  }
  if (payload.post_download_delay_seconds !== undefined) {
    payload.post_download_delay_seconds = Math.min(
      3600,
      Math.max(0, Number(payload.post_download_delay_seconds) || 0),
    )
  }
  if (payload.webhook_url !== undefined) payload.webhook_url = form.webhook_url.trim()
  if ((payload.webhook_enabled || payload.webhook_url !== undefined) && form.webhook_enabled && !form.webhook_url.trim()) {
    selectCategory('notify')
    toast.error('启用 Webhook 前请先填写 Webhook 地址')
    return
  }
  if (payload.webhook_url && !/^https?:\/\//i.test(String(payload.webhook_url))) {
    selectCategory('notify')
    toast.error('Webhook 地址必须以 http:// 或 https:// 开头')
    return
  }
  if (
    payload.post_download_action &&
    payload.post_download_action !== 'none' &&
    current.value.post_download_action !== payload.post_download_action
  ) {
    const label = payload.post_download_action === 'shutdown' ? '关机' : '休眠'
    const confirmed = await confirmAction(
      `确定启用「全部下载完成后自动${label}」吗？\n倒计时期间可在任意页面顶部横幅取消；倒计时结束时会立即调用系统${label}命令。`,
    )
    if (!confirmed) return
  }

  saving.value = true
  try {
    const res = await settingsApi.update(payload as Partial<AppSettings>)
    applyLoaded(res.settings)
    upstreamResult.value = null
    proxyResult.value = null
    webhookResult.value = null
    toast.success(res.message || '配置已保存并生效')
    void refreshStats()
  } catch (e) {
    if (payload.download_dir !== undefined && e instanceof ApiError && e.status === 400 && /目录|路径/.test(e.message)) {
      await selectCategory('download')
      folderError.value = e.message
    } else {
      toast.error(getApiErrorMessage(e, '保存失败'))
    }
  } finally {
    saving.value = false
  }
}

function reset() {
  if (!current.value) return
  Object.assign(form, cloneSettings(current.value))
  toast.info('已还原为已保存的配置')
}

async function runTestUpstream() {
  if (testingUpstream.value) return
  testingUpstream.value = true
  upstreamResult.value = null
  try {
    upstreamResult.value = await settingsApi.testUpstream()
  } catch (e) {
    upstreamResult.value = { success: false, latency_ms: 0, message: getApiErrorMessage(e) }
  } finally {
    testingUpstream.value = false
  }
}

async function runTestProxy() {
  if (testingProxy.value) return
  testingProxy.value = true
  proxyResult.value = null
  try {
    proxyResult.value = await settingsApi.testProxy(form.proxy_url || undefined)
  } catch (e) {
    proxyResult.value = { success: false, latency_ms: 0, message: getApiErrorMessage(e) }
  } finally {
    testingProxy.value = false
  }
}

async function logout() {
  if (loggingOut.value || !(await confirmDiscard())) return
  loggingOut.value = true
  downloads.disconnect()
  try {
    await auth.logout()
  } catch {
    /* 即使请求失败也由 auth store 切回登录页 */
  } finally {
    loggingOut.value = false
  }
}

async function installApp() {
  const accepted = await pwa.install()
  if (accepted) toast.success('已开始安装 Hanime1Server')
  else toast.info('已取消安装，或浏览器未完成安装')
}

async function clearCache() {
  if (clearing.value) return
  clearing.value = true
  cacheResult.value = null
  try {
    cacheResult.value = await settingsApi.clearCache()
    toast.success(cacheResult.value.message)
    void refreshStats()
  } catch (e) {
    toast.error(getApiErrorMessage(e, '清理缓存失败'))
  } finally {
    clearing.value = false
  }
}

/* ------------------------------- 备份与迁移 ------------------------------- */
const MAX_BACKUP_BYTES = 8 * 1024 * 1024

interface PickedBackup {
  name: string
  size: number
  backup: Record<string, unknown>
  counts: BackupCounts
  hasSettings: boolean
}

const backupInfo = ref<BackupInfo | null>(null)
const exportingBackup = ref(false)
const exportingDatabase = ref(false)
const includeSettingsOnExport = ref(true)
const importFileInput = ref<HTMLInputElement | null>(null)
const pickedBackup = ref<PickedBackup | null>(null)
const importMode = ref<'merge' | 'replace'>('merge')
const importSettings = ref(false)
const importing = ref(false)
const lastImportResult = ref<BackupImportResult | null>(null)

const lastExportText = computed(() => {
  const value = backupInfo.value?.last_export_at
  if (!value) return '暂无记录'
  return `${formatDateTime(value)} · ${relativeTime(value)}`
})

const lastImportText = computed(() => {
  const value = backupInfo.value?.last_import_at
  if (!value) return '暂无记录'
  return `${formatDateTime(value)} · ${relativeTime(value)}`
})

async function refreshBackupInfo() {
  try {
    backupInfo.value = await backupApi.info()
  } catch {
    /* 备份概览非关键，失败时保持占位 */
  }
}

function triggerDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.style.display = 'none'
  document.body.appendChild(link)
  link.click()
  link.remove()
  // 延迟回收：大文件（如数据库快照）下载可能耗时较久，过早 revoke 会导致浏览器取消下载
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
}

async function exportBackup() {
  if (exportingBackup.value) return
  exportingBackup.value = true
  try {
    const includeSettings = includeSettingsOnExport.value
    const { blob, filename } = await backupApi.download('export', includeSettings)
    triggerDownload(blob, filename)
    toast.success(includeSettings ? '已导出备份（包含设置）' : '已导出备份（不含设置）')
    void refreshBackupInfo()
  } catch (e) {
    toast.error(getApiErrorMessage(e, '导出备份失败'))
  } finally {
    exportingBackup.value = false
  }
}

async function exportDatabase() {
  if (exportingDatabase.value) return
  exportingDatabase.value = true
  try {
    const { blob, filename } = await backupApi.download('database')
    triggerDownload(blob, filename)
    toast.success('已下载数据库快照')
  } catch (e) {
    toast.error(getApiErrorMessage(e, '下载数据库快照失败'))
  } finally {
    exportingDatabase.value = false
  }
}

function pickImportFile() {
  importFileInput.value?.click()
}

function cancelImport() {
  pickedBackup.value = null
  importSettings.value = false
  importMode.value = 'merge'
}

async function onImportFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  lastImportResult.value = null
  if (file.size > MAX_BACKUP_BYTES) {
    toast.error('备份文件过大（上限 8 MB）')
    return
  }
  try {
    const text = await file.text()
    let parsed: unknown
    try {
      parsed = JSON.parse(text)
    } catch {
      throw new Error('文件不是有效的 JSON')
    }
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      throw new Error('备份文件格式不正确')
    }
    const backup = parsed as Record<string, any>
    if (typeof backup.app === 'string' && backup.app && backup.app !== 'Hanime1Server') {
      throw new Error('这不是 Hanime1Server 导出的备份文件')
    }
    if (backup.version !== undefined && Number(backup.version) !== 1) {
      throw new Error(`不支持的备份版本：${backup.version}`)
    }
    const data = backup.data
    if (!data || typeof data !== 'object' || Array.isArray(data)) {
      throw new Error('备份文件缺少 data 字段')
    }
    const listOf = (key: string) => (Array.isArray(data[key]) ? data[key] : [])
    const playlists = listOf('playlists')
    const counts: BackupCounts = {
      favorites: listOf('favorites').length,
      watch_later: listOf('watch_later').length,
      history: listOf('history').length,
      playlists: playlists.length,
      playlist_items: playlists.reduce(
        (sum: number, item: any) => sum + (Array.isArray(item?.items) ? item.items.length : 0),
        0,
      ),
    }
    const hasSettings = Boolean(
      data.settings && typeof data.settings === 'object' && !Array.isArray(data.settings) && Object.keys(data.settings).length,
    )
    pickedBackup.value = { name: file.name, size: file.size, backup, counts, hasSettings }
    importMode.value = 'merge'
    importSettings.value = hasSettings
    toast.info(`已读取备份：${file.name}`)
  } catch (e) {
    pickedBackup.value = null
    toast.error(getApiErrorMessage(e, '读取备份文件失败'))
  }
}

async function confirmImport() {
  const picked = pickedBackup.value
  if (!picked || importing.value) return
  if (importSettings.value && picked.hasSettings && !(await confirmDiscard())) return
  const mode = importMode.value
  const counts = picked.counts
  const summary = `收藏 ${counts.favorites} 条、稍后观看 ${counts.watch_later} 条、观看历史 ${counts.history} 条、播放列表 ${counts.playlists} 个（共 ${counts.playlist_items} 部作品）`
  const message =
    mode === 'replace'
      ? `确定以覆盖方式导入备份吗？\n将先清空当前收藏、稍后观看、观看历史与播放列表，再写入备份内容：${summary}。此操作不可撤销。`
      : `确定以合并方式导入备份吗？\n将只补充当前不存在的条目（已有记录保持不变）：${summary}。`
  if (!(await confirmAction(message))) return
  importing.value = true
  try {
    const result = await backupApi.importBackup({
      mode,
      import_settings: importSettings.value && picked.hasSettings,
      backup: picked.backup,
    })
    lastImportResult.value = result
    cancelImport()
    toast.success(result.message || '备份导入完成')
    void refreshBackupInfo()
    if (result.settings_applied) void load()
  } catch (e) {
    toast.error(getApiErrorMessage(e, '备份导入失败'))
  } finally {
    importing.value = false
  }
}

/* ------------------------------- 数据体检与清理 ------------------------------- */
interface HealthItem {
  key: MaintenanceAction
  label: string
  desc: string
  icon: string
  count: number
  badge: string
  stateClass: string
  badgeClass: string
  sampleText: string
}

const maintenanceReport = ref<MaintenanceReport | null>(null)
const maintenanceChecking = ref(false)
const maintenanceCleaning = ref(false)
const maintenanceResult = ref<MaintenanceCleanupResult | null>(null)
const maintenanceError = ref('')

async function refreshMaintenance() {
  if (maintenanceChecking.value) return
  maintenanceChecking.value = true
  maintenanceError.value = ''
  try {
    maintenanceReport.value = await maintenanceApi.report()
  } catch (e) {
    maintenanceError.value = getApiErrorMessage(e, '数据体检失败')
  } finally {
    maintenanceChecking.value = false
  }
}

const lastCleanupText = computed(() => {
  const value = maintenanceReport.value?.last_cleanup_at
  if (!value) return '暂无记录'
  return `${formatDateTime(value)} · ${relativeTime(value)}`
})

function sampleText(items: MaintenanceSample[] | undefined, total: number): string {
  if (!items || !items.length) return ''
  const names = items.slice(0, 3).map((item) => item.name)
  return `例：${names.join('、')}${total > names.length ? '…' : ''}`
}

const healthItems = computed<HealthItem[]>(() => {
  const report = maintenanceReport.value
  if (!report) return []
  const c = report.counts
  const s = report.samples
  const build = (
    key: MaintenanceAction,
    label: string,
    desc: string,
    icon: string,
    count: number,
    unit: string,
    samples?: MaintenanceSample[],
    bytes = 0,
    tone: 'danger' | 'warning' = 'danger',
  ): HealthItem => ({
    key,
    label,
    desc,
    icon,
    count,
    badge: !count ? '无异常' : bytes > 0 ? `${count} ${unit} · ${formatBytes(bytes)}` : `${count} ${unit}`,
    stateClass: count ? 'is-warn' : 'is-ok',
    badgeClass: count ? (tone === 'warning' ? 'badge--warning' : 'badge--danger') : 'badge--success',
    sampleText: count ? sampleText(samples, count) : '',
  })
  return [
    build(
      'missing_download_records',
      '失效下载记录',
      '已完成但本地文件已不存在的任务记录（只删数据库记录，不会删除任何文件）',
      'download',
      c.missing_download_records,
      '条',
      s.missing_downloads,
    ),
    build(
      'temp_files',
      '临时残留文件',
      '下载目录中的 .tmp / .part / .crdownload 残留文件',
      'trash',
      c.temp_files,
      '个',
      s.temp_files,
      c.temp_bytes,
    ),
    build(
      'orphan_files',
      '未关联文件',
      '下载目录中不被任何下载任务引用的文件（可能包含手动放入的视频，需单独确认清理）',
      'folder',
      c.orphan_files,
      '个',
      s.orphan_files,
      c.orphan_bytes,
    ),
    build(
      'orphan_playlist_items',
      '孤儿合集条目',
      '所属合集已被删除的播放列表条目',
      'playlist',
      c.orphan_playlist_items,
      '条',
    ),
    build(
      'broken_records',
      '损坏的资料库记录',
      '快照无法解析或视频 ID 不匹配的收藏 / 历史 / 合集条目',
      'alert-circle',
      c.broken_records,
      '条',
      s.broken_records,
    ),
    build(
      'unused_image_cache',
      '未引用的图片缓存',
      '资料库与合集不再引用的缓存封面，清理后下次浏览会重新缓存',
      'hard-drive',
      c.unused_image_cache,
      '个',
      s.unused_images,
      c.unused_image_bytes,
      'warning',
    ),
  ]
})

const safeCleanupCount = computed(() => {
  const c = maintenanceReport.value?.counts
  if (!c) return 0
  return (
    c.missing_download_records +
    c.temp_files +
    c.orphan_playlist_items +
    c.broken_records +
    c.unused_image_cache
  )
})
const orphanCount = computed(() => maintenanceReport.value?.counts.orphan_files || 0)
const orphanBytes = computed(() => maintenanceReport.value?.counts.orphan_bytes || 0)

const SAFE_CLEANUP_ACTIONS: MaintenanceAction[] = [
  'missing_download_records',
  'temp_files',
  'unused_image_cache',
  'orphan_playlist_items',
  'broken_records',
]

async function runMaintenanceCleanup(actions: MaintenanceAction[]) {
  if (maintenanceCleaning.value) return
  maintenanceCleaning.value = true
  maintenanceResult.value = null
  try {
    const res = await maintenanceApi.cleanup(actions)
    maintenanceResult.value = res
    maintenanceReport.value = res.report
    toast.success(res.message || '清理完成')
    void refreshStats()
  } catch (e) {
    toast.error(getApiErrorMessage(e, '清理失败'))
  } finally {
    maintenanceCleaning.value = false
  }
}

function cleanupSafe() {
  if (!safeCleanupCount.value) return
  void runMaintenanceCleanup(SAFE_CLEANUP_ACTIONS)
}

async function cleanupOrphans() {
  const c = maintenanceReport.value?.counts
  if (!c || !c.orphan_files) return
  const confirmed = await confirmAction(
    `确定删除下载目录中 ${c.orphan_files} 个未关联文件吗（共 ${formatBytes(c.orphan_bytes)}）？\n这些文件不被任何下载任务引用，可能包含你手动放入的视频，删除后不可恢复。`,
  )
  if (!confirmed) return
  void runMaintenanceCleanup(['orphan_files'])
}

/* ------------------------------- 定时计划任务 ------------------------------- */
const ACTION_LABELS: Record<ScheduleAction, string> = {
  backup: '备份',
  health_cleanup: '体检清理',
  cache_cleanup: '缓存清理',
}
const ACTION_HINTS: Record<ScheduleAction, string> = {
  backup: '生成 JSON 备份并保存到 data/backups，按「保留份数」自动清理旧备份，同时刷新最近导出时间。',
  health_cleanup: '执行数据体检并自动清理安全项（失效记录、临时残留、未引用图片缓存、孤儿合集条目、损坏记录）；不会删除未关联文件或已下载视频。',
  cache_cleanup: '清理视频内存缓存与全部图片缓存（之后浏览会重新缓存）。',
}
const ACTION_DEFAULT_NAMES: Record<ScheduleAction, string> = {
  backup: '自动备份',
  health_cleanup: '体检并清理',
  cache_cleanup: '清理缓存',
}
const scheduleActionOptions: Array<{ value: ScheduleAction; label: string }> = [
  { value: 'backup', label: '备份' },
  { value: 'health_cleanup', label: '体检清理' },
  { value: 'cache_cleanup', label: '缓存清理' },
]

const scheduleJobs = ref<ScheduledJob[]>([])
const scheduleArchives = ref<BackupArchive[]>([])
const scheduleFormOpen = ref(false)
const scheduleCreating = ref(false)
const scheduleBusyId = ref<number | null>(null)
const archiveBusy = ref('')

type RunFilter = 'all' | 'failed' | 'success'
const RUN_PAGE_SIZE = 20
const RUN_FILTERS: Array<{ value: RunFilter; label: string }> = [
  { value: 'all', label: '全部' },
  { value: 'failed', label: '仅失败' },
  { value: 'success', label: '成功' },
]
const scheduleRuns = ref<ScheduleRun[]>([])
const scheduleRunSummary = ref<ScheduleRunSummary>({
  total: 0,
  success: 0,
  failed: 0,
  last_failure_at: '',
})
const scheduleRunFilter = ref<RunFilter>('all')
const scheduleRunTotal = ref(0)
const scheduleRunsLoading = ref(false)
const scheduleRunsHasMore = ref(false)
const clearingRuns = ref(false)
let runsSeq = 0
const scheduleForm = reactive({
  name: '',
  action: 'backup' as ScheduleAction,
  trigger: 'daily' as ScheduleTrigger,
  time: '03:30',
  interval_minutes: 360,
  backup_keep: 7,
  backup_include_settings: true,
})

const scheduleDefaultName = computed(() => ACTION_DEFAULT_NAMES[scheduleForm.action])
const scheduleActionHint = computed(() => ACTION_HINTS[scheduleForm.action])

function resetScheduleForm() {
  scheduleForm.name = ''
  scheduleForm.action = 'backup'
  scheduleForm.trigger = 'daily'
  scheduleForm.time = '03:30'
  scheduleForm.interval_minutes = 360
  scheduleForm.backup_keep = 7
  scheduleForm.backup_include_settings = true
}

function openScheduleForm() {
  resetScheduleForm()
  scheduleFormOpen.value = true
}

function closeScheduleForm() {
  scheduleFormOpen.value = false
  resetScheduleForm()
}

async function refreshSchedules() {
  try {
    const [jobs, archives] = await Promise.all([scheduleApi.list(), scheduleApi.archives()])
    scheduleJobs.value = jobs
    scheduleArchives.value = archives
  } catch {
    /* 计划任务列表非关键，失败时保留现有数据 */
  }
  void loadRuns(true)
}

async function loadRuns(reset = true) {
  const current = ++runsSeq
  scheduleRunsLoading.value = true
  try {
    const res = await scheduleApi.runs({
      status: scheduleRunFilter.value === 'all' ? undefined : scheduleRunFilter.value,
      limit: RUN_PAGE_SIZE,
      offset: reset ? 0 : scheduleRuns.value.length,
    })
    if (current !== runsSeq) return
    scheduleRunSummary.value = res.summary
    scheduleRunTotal.value = res.total
    scheduleRuns.value = reset ? res.items : [...scheduleRuns.value, ...res.items]
    scheduleRunsHasMore.value = scheduleRuns.value.length < res.total
  } catch {
    /* 执行历史非关键，失败时保留现有数据 */
  } finally {
    if (current === runsSeq) scheduleRunsLoading.value = false
  }
}

function setRunFilter(value: RunFilter) {
  if (scheduleRunFilter.value === value) return
  scheduleRunFilter.value = value
  scheduleRuns.value = []
  scheduleRunsHasMore.value = false
  void loadRuns(true)
}

function loadMoreRuns() {
  if (scheduleRunsLoading.value || !scheduleRunsHasMore.value) return
  void loadRuns(false)
}

async function clearRunHistory() {
  const summary = scheduleRunSummary.value
  if (clearingRuns.value || !summary.total) return
  const failedNote = summary.failed ? `其中包含 ${summary.failed} 条失败记录。\n` : ''
  const confirmed = await confirmAction(
    `确定清空全部 ${summary.total} 条计划任务执行历史吗？\n${failedNote}计划任务本身与已生成的备份归档不受影响，此操作不可撤销。`,
  )
  if (!confirmed) return
  clearingRuns.value = true
  try {
    const res = await scheduleApi.clearRuns()
    runsSeq += 1
    scheduleRuns.value = []
    scheduleRunTotal.value = 0
    scheduleRunsHasMore.value = false
    scheduleRunSummary.value = { total: 0, success: 0, failed: 0, last_failure_at: '' }
    toast.success(`已清空 ${res.removed} 条执行历史`)
  } catch (e) {
    toast.error(getApiErrorMessage(e, '清空执行历史失败'))
  } finally {
    clearingRuns.value = false
  }
}

function runActionLabel(action: string): string {
  return ACTION_LABELS[action as ScheduleAction] || action || '任务'
}

function formatDurationMs(ms: number): string {
  const value = Math.max(0, Number(ms) || 0)
  if (value < 1000) return `${Math.round(value)} ms`
  return `${(value / 1000).toFixed(value < 10000 ? 1 : 0)} s`
}

const runSummaryText = computed(() => {
  const summary = scheduleRunSummary.value
  if (!summary.total) return '暂无执行记录'
  return `共 ${summary.total} 次 · 成功 ${summary.success} · 失败 ${summary.failed}`
})

function replaceJob(job: ScheduledJob) {
  scheduleJobs.value = scheduleJobs.value.map((item) => (item.id === job.id ? job : item))
}

async function createSchedule() {
  if (scheduleCreating.value) return
  if (scheduleForm.trigger === 'daily' && !/^([01]\d|2[0-3]):[0-5]\d$/.test(scheduleForm.time)) {
    toast.error('请填写有效的每日时间（HH:MM）')
    return
  }
  const interval = Math.round(Number(scheduleForm.interval_minutes))
  if (scheduleForm.trigger === 'interval' && (!Number.isFinite(interval) || interval < 15 || interval > 10080)) {
    toast.error('间隔需在 15 ~ 10080 分钟之间')
    return
  }
  const keep = Math.round(Number(scheduleForm.backup_keep))
  if (scheduleForm.action === 'backup' && (!Number.isFinite(keep) || keep < 1 || keep > 30)) {
    toast.error('保留份数需在 1 ~ 30 之间')
    return
  }
  scheduleCreating.value = true
  try {
    const job = await scheduleApi.create({
      name: scheduleForm.name.trim() || scheduleDefaultName.value,
      action: scheduleForm.action,
      trigger: scheduleForm.trigger,
      time: scheduleForm.time,
      interval_minutes: Number.isFinite(interval) && interval >= 15 && interval <= 10080 ? interval : 360,
      enabled: true,
      backup_keep: Number.isFinite(keep) && keep >= 1 && keep <= 30 ? keep : 7,
      backup_include_settings: scheduleForm.backup_include_settings,
    })
    scheduleJobs.value = [...scheduleJobs.value, job]
    scheduleFormOpen.value = false
    resetScheduleForm()
    toast.success(`已创建计划任务「${job.name}」`)
  } catch (e) {
    toast.error(getApiErrorMessage(e, '创建计划任务失败'))
  } finally {
    scheduleCreating.value = false
  }
}

async function toggleSchedule(job: ScheduledJob) {
  if (scheduleBusyId.value !== null) return
  scheduleBusyId.value = job.id
  try {
    const updated = await scheduleApi.update(job.id, { enabled: !job.enabled })
    replaceJob(updated)
    toast.info(updated.enabled ? `已启用「${updated.name}」` : `已暂停「${updated.name}」`)
  } catch (e) {
    toast.error(getApiErrorMessage(e, '更新计划任务失败'))
  } finally {
    scheduleBusyId.value = null
  }
}

async function runSchedule(job: ScheduledJob) {
  if (scheduleBusyId.value !== null) return
  scheduleBusyId.value = job.id
  try {
    const res = await scheduleApi.run(job.id)
    replaceJob(res.job)
    if (res.success) toast.success(res.message || '执行完成')
    else if (res.run?.alert_sent) toast.error(`${res.message || '执行失败'}（已发送失败告警）`)
    else toast.error(res.message || '执行失败')
    void refreshSchedules()
    void refreshStats()
    void refreshBackupInfo()
    void refreshMaintenance()
  } catch (e) {
    toast.error(getApiErrorMessage(e, '执行计划任务失败'))
  } finally {
    scheduleBusyId.value = null
  }
}

async function deleteSchedule(job: ScheduledJob) {
  if (scheduleBusyId.value !== null) return
  if (!(await confirmAction(`确定删除计划任务「${job.name}」吗？\n已生成的备份归档不会被删除。`))) return
  scheduleBusyId.value = job.id
  try {
    await scheduleApi.remove(job.id)
    scheduleJobs.value = scheduleJobs.value.filter((item) => item.id !== job.id)
    toast.info('已删除计划任务')
  } catch (e) {
    toast.error(getApiErrorMessage(e, '删除计划任务失败'))
  } finally {
    scheduleBusyId.value = null
  }
}

async function downloadArchive(item: BackupArchive) {
  if (archiveBusy.value) return
  archiveBusy.value = item.name
  try {
    const { blob, filename } = await scheduleApi.downloadArchive(item.name)
    triggerDownload(blob, filename)
    toast.success('已下载备份归档')
  } catch (e) {
    toast.error(getApiErrorMessage(e, '下载备份归档失败'))
  } finally {
    archiveBusy.value = ''
  }
}

async function removeArchive(item: BackupArchive) {
  if (archiveBusy.value) return
  if (!(await confirmAction(`确定删除备份归档「${item.name}」吗？此操作不可恢复。`))) return
  archiveBusy.value = item.name
  try {
    await scheduleApi.deleteArchive(item.name)
    scheduleArchives.value = scheduleArchives.value.filter((entry) => entry.name !== item.name)
    toast.info('已删除备份归档')
  } catch (e) {
    toast.error(getApiErrorMessage(e, '删除备份归档失败'))
  } finally {
    archiveBusy.value = ''
  }
}

function scheduleSummary(job: ScheduledJob): string {
  if (job.trigger === 'daily') return `每天 ${job.time}`
  const minutes = job.interval_minutes
  if (minutes % 60 === 0) return `每 ${minutes / 60} 小时`
  return `每 ${minutes} 分钟`
}

const archivesSummary = computed(() => {
  if (!scheduleArchives.value.length) return '暂无归档备份'
  const total = scheduleArchives.value.reduce((sum, item) => sum + (item.size_bytes || 0), 0)
  return `已归档 ${scheduleArchives.value.length} 份 · ${formatBytes(total)}`
})

const categories = [
  { id: 'upstream', label: '上游访问', icon: 'tv', keywords: '站点 抓取 模式 CF 保活 bypass cookie' },
  { id: 'proxy', label: '网络代理', icon: 'zap', keywords: '网络 地址 测试 proxy' },
  { id: 'download', label: '下载设置', icon: 'download', keywords: '下载地址 保存路径 下载目录 选择文件夹 速度 限速 时段 并发 分段 清晰度 归档 folder directory quality speed' },
  { id: 'notify', label: '通知与收尾', icon: 'bell', keywords: '桌面 消息 Webhook 电源 关机 休眠 power' },
  { id: 'storage', label: '路径与维护', icon: 'hard-drive', keywords: '目录 缓存 清理 空间 cache' },
  { id: 'backup', label: '备份与迁移', icon: 'archive', keywords: '数据库 导入 导出 快照 JSON sqlite' },
  { id: 'health', label: '数据体检与清理', icon: 'activity', keywords: '文件 记录 扫描 孤儿' },
  { id: 'schedule', label: '定时计划任务', icon: 'calendar', keywords: '备份 归档 执行 历史 告警 每日 间隔' },
  { id: 'security', label: '访问保护', icon: 'lock', keywords: '密码 登录 退出 password' },
  { id: 'channels', label: '顶栏栏目', icon: 'channels', keywords: '固定 排序 拖动 导航 新番 顶栏' },
  { id: 'language', label: '界面语言', icon: 'languages', keywords: '繁体 简体 English' },
  { id: 'install', label: '安装与更新', icon: 'download', keywords: '离线 PWA 自动 检查 版本 更新 GitHub update' },
]
const route = useRoute()
const router = useRouter()
const category = computed(() => categories.find(item => '#' + item.id === route.hash)?.id ?? 'upstream')
const filter = ref('')
const matches = computed(() => categories.filter(item =>
  [item.label, translate(item.label), item.id, item.keywords, translate(item.keywords)].join(' ').toLowerCase().includes(filter.value.trim().toLowerCase()),
))
async function selectCategory(id: string) {
  await router.replace({ path: route.path, query: route.query, hash: '#' + id })
  filter.value = ''
  window.scrollTo({ top: 0, behavior: 'instant' })
}
</script>

<template>
  <div class="page settings-page">
    <div class="container">
      <header class="settings-head">
        <span class="eyebrow">SETTINGS</span>
        <h1>系统设置</h1>
        <p>配置上游访问方式、网络代理与下载策略。保存后立即热生效，并写入 .env 持久化。</p>
      </header>

      <div v-if="loading" class="settings-skeleton">
        <div v-for="index in 3" :key="index" class="skeleton settings-skeleton__card"></div>
      </div>

      <ErrorState v-else-if="loadError" title="设置加载失败" :message="loadError" @retry="load" />

      <div v-else class="settings-layout">
        <nav class="settings-nav card" aria-label="设置分类">
          <div class="settings-filter search-field">
            <AppIcon name="search" :size="16" />
            <input v-model="filter" type="search" placeholder="查找设置" aria-label="查找设置"
              @keydown.enter.prevent="matches[0] && selectCategory(matches[0].id)" @keydown.esc="filter = ''" />
          </div>
          <div class="category-list">
            <button v-for="item in matches" :key="item.id" type="button" :aria-current="category === item.id ? 'page' : undefined"
              @click="selectCategory(item.id)">
              <AppIcon :name="item.icon" :size="17" />{{ item.label }}
              <span v-if="changes.counts[item.id]" class="badge badge--warning" title="未保存">{{ changes.counts[item.id] }}</span>
            </button>
            <p v-if="!matches.length">无匹配设置</p>
          </div>
          <select class="select mobile-category" aria-label="设置分类" :value="category"
            @change="selectCategory(($event.target as HTMLSelectElement).value)">
            <option v-for="item in categories" :key="item.id" :value="item.id" data-no-i18n>
              {{ translate(item.label) }}{{ changes.counts[item.id] ? ' • ' + changes.counts[item.id] : '' }}
            </option>
          </select>
        </nav>
        <div class="settings-main" :inert="saving || (importing && importSettings)">
          <!-- 上游访问 -->
          <section v-show="category === 'upstream'" class="card settings-card">
            <header class="settings-card__head">
              <span class="settings-card__icon settings-card__icon--accent"><AppIcon name="tv" :size="18" /></span>
              <div>
                <h2>上游访问</h2>
                <p>决定如何访问上游站点。当前生效方式：<strong>{{ effectiveLabel }}</strong></p>
              </div>
            </header>

            <div class="settings-grid">
              <label class="field settings-grid__full">
                <span class="field__label">站点地址</span>
                <input v-model.trim="form.base_url" class="input" type="url" placeholder="https://hanime1.me" spellcheck="false" />
                <span class="field__hint">一般无需修改。修改后所有抓取与播放代理都会指向新地址。</span>
              </label>

              <div class="field settings-grid__full">
                <span class="field__label">抓取模式</span>
                <div class="segmented">
                  <button
                    v-for="option in fetchModes"
                    :key="option.value"
                    type="button"
                    class="segmented__item"
                    :aria-pressed="form.fetch_mode === option.value"
                    @click="form.fetch_mode = option.value"
                  >
                    {{ option.label }}
                  </button>
                </div>
                <span class="field__hint">{{ fetchModes.find((option) => option.value === form.fetch_mode)?.hint }}</span>
              </div>

              <label class="field settings-grid__full">
                <span class="field__label">CF Bypass 服务地址</span>
                <input
                  v-model.trim="form.cf_bypass_url"
                  class="input"
                  type="url"
                  placeholder="http://cf-bypass:8000 或 http://127.0.0.1:8000"
                  spellcheck="false"
                />
                <span class="field__hint">配合 cloudflarebypassforscraping 等过盾服务使用。Bypass 模式下必填；自动模式下留空表示直连。</span>
              </label>

              <div class="field settings-grid__full">
                <FormToggle
                  v-model="form.cf_keepalive_enabled"
                  label="过盾凭证保活"
                  description="定期访问首页，让 Bypass 服务的浏览器会话保持活跃，避免凭证过期导致首次请求很慢"
                />
              </div>

              <label class="field">
                <span class="field__label">保活周期（秒）</span>
                <input v-model.number="form.cf_keepalive_interval" class="input" type="number" min="60" step="30" :disabled="!form.cf_keepalive_enabled" />
                <span class="field__hint">最小 60 秒，默认 600 秒</span>
              </label>
            </div>

            <div class="settings-test">
              <button type="button" class="btn btn--ghost btn--sm" :disabled="testingUpstream" @click="runTestUpstream">
                <span v-if="testingUpstream" class="spinner" style="width: 14px; height: 14px"></span>
                <AppIcon v-else name="zap" :size="15" />测试上游连通性
              </button>
              <p v-if="upstreamResult" class="test-result" :class="upstreamResult.success ? 'is-ok' : 'is-bad'">
                <AppIcon :name="upstreamResult.success ? 'check' : 'alert-circle'" :size="15" />
                <span>{{ upstreamResult.message }}</span>
              </p>
            </div>
          </section>

          <!-- 网络代理 -->
          <section v-show="category === 'proxy'" class="card settings-card">
            <header class="settings-card__head">
              <span class="settings-card__icon settings-card__icon--info"><AppIcon name="zap" :size="18" /></span>
              <div>
                <h2>网络代理</h2>
                <p>元数据抓取（浏览、搜索、播放转发）与下载可以分别配置代理。</p>
              </div>
            </header>

            <div class="settings-grid">
              <div class="field settings-grid__full">
                <FormToggle
                  v-model="form.use_proxy"
                  label="抓取与播放代理"
                  description="启用后，页面抓取、搜索、视频播放转发都会通过下方代理访问上游"
                />
              </div>
              <label class="field settings-grid__full">
                <span class="field__label">代理地址</span>
                <input
                  v-model.trim="form.proxy_url"
                  class="input"
                  type="text"
                  placeholder="http://127.0.0.1:7890 或 socks5://127.0.0.1:1080"
                  :disabled="!form.use_proxy"
                  spellcheck="false"
                />
                <span class="field__hint">支持 http://、https://、socks5:// 协议；填写后建议点击下方按钮测试。</span>
              </label>

              <div class="field settings-grid__full">
                <FormToggle
                  v-model="form.use_download_proxy"
                  label="下载使用独立代理"
                  description="视频下载默认直连（通常速度更快）；需要时可为下载单独指定代理，填写 HTTP(S) 代理地址"
                />
              </div>
              <label class="field settings-grid__full">
                <span class="field__label">下载代理地址</span>
                <input
                  v-model.trim="form.download_proxy_url"
                  class="input"
                  type="text"
                  placeholder="http://127.0.0.1:7890"
                  :disabled="!form.use_download_proxy"
                  spellcheck="false"
                />
                <span class="field__hint">仅支持 HTTP(S) 代理；新配置对之后开始或恢复的下载任务生效。</span>
              </label>
            </div>

            <div class="settings-test">
              <button type="button" class="btn btn--ghost btn--sm" :disabled="testingProxy || !form.proxy_url" @click="runTestProxy">
                <span v-if="testingProxy" class="spinner" style="width: 14px; height: 14px"></span>
                <AppIcon v-else name="zap" :size="15" />测试代理连通性
              </button>
              <p v-if="proxyResult" class="test-result" :class="proxyResult.success ? 'is-ok' : 'is-bad'">
                <AppIcon :name="proxyResult.success ? 'check' : 'alert-circle'" :size="15" />
                <span>{{ proxyResult.message }}</span>
              </p>
              <span v-if="!form.proxy_url" class="field__hint">填写代理地址后可测试连通性</span>
            </div>
          </section>

          <!-- 下载设置 -->
          <section v-show="category === 'download'" class="card settings-card">
            <header class="settings-card__head">
              <span class="settings-card__icon settings-card__icon--success"><AppIcon name="download" :size="18" /></span>
              <div>
                <h2>下载设置</h2>
                <p>控制并发任务数、多连接分段、限速与清晰度偏好。</p>
              </div>
            </header>

            <div class="folder-field field">
              <label for="download-dir" class="field__label">下载目录</label>
              <div class="folder-input">
                <input id="download-dir" v-model.trim="form.download_dir" class="input" data-no-i18n
                  spellcheck="false" autocomplete="off" :title="form.download_dir" aria-describedby="folder-hint"
                  :aria-invalid="!!folderError" :placeholder="current?.default_download_dir"
                  :readonly="!localDesktop" :disabled="!current?.default_download_dir || picking || saving" />
                <template v-if="localDesktop && current?.default_download_dir">
                  <button v-if="current.folder_picker_available" type="button" class="btn btn--soft"
                    :disabled="picking || saving" :aria-busy="picking" @click="pickDirectory">
                    <span v-if="picking" class="spinner"></span>
                    <AppIcon v-else name="folder" :size="17" />{{ picking ? '等待选择…' : '选择文件夹' }}
                  </button>
                  <button type="button" class="btn btn--ghost"
                    :disabled="picking || saving || form.download_dir === current.default_download_dir"
                    @click="form.download_dir = current.default_download_dir">恢复默认</button>
                </template>
              </div>
              <span id="folder-hint" class="field__hint">
                <span v-if="folderError" class="folder-error" role="alert">{{ folderError }}</span>
                <template v-else-if="!current?.default_download_dir">请重启后端以启用下载目录功能</template>
                <template v-else-if="!localDesktop">请在服务器本机通过 localhost 打开页面后操作</template>
                <template v-else-if="current.folder_picker_available === undefined">重启后端即可选择文件夹，当前仍可手动输入路径。</template>
                <template v-else-if="current.folder_picker_available">选择空文件夹，或输入新目录的绝对路径。保存后仅影响新任务。</template>
                <template v-else>请手动输入新目录或空目录的绝对路径。保存后仅影响新任务。</template>
              </span>
            </div>
            <div class="settings-grid">
              <label class="field">
                <span class="field__label">最大同时下载数</span>
                <input id="max_concurrent_downloads" v-model.number="form.max_concurrent_downloads" class="input"
                  type="number" required v-bind="downloadLimits.max_concurrent_downloads" />
                <span class="field__hint">1 ~ 16，超出的任务会排队等待</span>
              </label>

              <label class="field">
                <span class="field__label">全局限速（KB/s）</span>
                <input id="download_speed_limit_kb" v-model.number="form.download_speed_limit_kb" class="input"
                  type="number" required v-bind="downloadLimits.download_speed_limit_kb" />
                <span class="field__hint">0 表示不限速，最高 10,000,000 KB/s，所有任务共享。</span>
              </label>

              <div class="field settings-grid__full">
                <FormToggle
                  v-model="form.speed_schedule_enabled"
                  label="按时段自动限速"
                  description="开启后按本地时间匹配下方时段：命中时段使用该时段的限速，其余时间使用上方全局限速；支持跨午夜时段（如 22:00–08:00）"
                />
                <div v-if="form.speed_schedule_enabled || scheduleValidation" class="schedule">
                  <div class="schedule__head">
                    <span class="field__label">限速时段（本地时间）</span>
                    <button
                      type="button"
                      class="btn btn--ghost btn--sm"
                      :disabled="form.speed_schedule.length >= 12"
                      @click="addScheduleWindow"
                    >
                      <AppIcon name="plus" :size="14" />添加时段
                    </button>
                  </div>
                  <p v-if="!form.speed_schedule.length" class="schedule__empty">
                    还没有时段，未命中任何时段时使用全局限速。
                  </p>
                  <div v-for="(entry, index) in form.speed_schedule" :key="index" class="schedule__row">
                    <input
                      v-model="entry.start"
                      class="input schedule__time"
                      type="time"
                      step="60"
                      aria-label="开始时间"
                    />
                    <span class="schedule__sep">至</span>
                    <input
                      v-model="entry.end"
                      class="input schedule__time"
                      type="time"
                      step="60"
                      aria-label="结束时间"
                    />
                    <input
                      v-model.number="entry.limit_kb"
                      class="input schedule__limit"
                      type="number"
                      v-bind="downloadLimits.download_speed_limit_kb"
                      required
                      aria-label="时段限速（KB/s）"
                    />
                    <span class="schedule__unit">KB/s</span>
                    <button
                      type="button"
                      class="btn btn--danger btn--sm btn--icon"
                      title="移除时段"
                      aria-label="移除时段"
                      @click="removeScheduleWindow(index)"
                    >
                      <AppIcon name="trash" :size="14" />
                    </button>
                  </div>
                  <p v-if="scheduleValidation" class="schedule__error">
                    <AppIcon name="alert-circle" :size="14" /><span>{{ scheduleValidation }}</span>
                  </p>
                  <p v-else-if="speedStatusText" class="schedule__status">
                    <AppIcon name="zap" :size="13" />
                    <span>{{ speedStatusText }}</span>
                    <span v-if="serverTimeText" class="schedule__clock"> · {{ serverTimeText }}</span>
                  </p>
                </div>
              </div>

              <label class="field">
                <span class="field__label">单文件分段数</span>
                <input id="download_segments" v-model.number="form.download_segments" class="input"
                  type="number" required v-bind="downloadLimits.download_segments" />
                <span class="field__hint">1 至 8 段。支持分段且不小于 16 MB 的文件可并行下载。</span>
              </label>

              <label class="field">
                <span class="field__label">默认下载清晰度</span>
                <select v-model="form.default_quality" class="select">
                  <option value="1080p">1080P（优先最高）</option>
                  <option value="720p">720P</option>
                  <option value="480p">480P</option>
                </select>
                <span class="field__hint">请求的清晰度不存在时自动取最高可用清晰度</span>
              </label>

              <div class="field settings-grid__full">
                <FormToggle
                  v-model="form.auto_group_by_series"
                  label="按系列归档"
                  description="系列作品保存在下载目录下的同名子文件夹中，其余作品直接保存在下载目录。"
                />
              </div>
            </div>
          </section>

          <!-- 通知与收尾 -->
          <section v-show="category === 'notify'" class="card settings-card">
            <header class="settings-card__head">
              <span class="settings-card__icon settings-card__icon--warning"><AppIcon name="bell" :size="18" /></span>
              <div>
                <h2>通知与收尾</h2>
                <p>下载完成 / 失败时提醒你；全部任务完成后可自动休眠或关机（倒计时期间可取消）。</p>
              </div>
            </header>

            <div class="settings-grid">
              <div class="field settings-grid__full">
                <FormToggle
                  v-model="desktopNotifyEnabled"
                  label="浏览器桌面通知"
                  description="开启后，标签页在后台或窗口未聚焦时，下载完成 / 失败 / 全部完成会弹出系统通知（需要浏览器授权，且仅在 localhost 或 HTTPS 下可用）"
                />
                <div class="notify-permission">
                  <span
                    class="badge"
                    :class="notifyPermission === 'granted' ? 'badge--success' : notifyPermission === 'denied' ? 'badge--danger' : 'badge--info'"
                  >
                    {{ notifyPermissionText }}
                  </span>
                  <button
                    v-if="notifySupported && notifyPermission !== 'granted'"
                    type="button"
                    class="btn btn--ghost btn--sm"
                    :disabled="requestingPermission"
                    @click="grantNotifyPermission"
                  >
                    <span v-if="requestingPermission" class="spinner" style="width: 13px; height: 13px"></span>
                    <AppIcon v-else name="bell" :size="14" />获取通知权限
                  </button>
                </div>
              </div>

              <div class="field settings-grid__full">
                <FormToggle
                  v-model="form.webhook_enabled"
                  label="Webhook 通知"
                  description="下载完成 / 失败 / 全部完成时向自定义地址发送 POST 请求，可接入钉钉、企业微信、飞书机器人或自建推送网关"
                />
                <div v-if="form.webhook_enabled || form.webhook_url" class="webhook">
                  <label class="field">
                    <span class="field__label">Webhook 地址</span>
                    <input
                      v-model.trim="form.webhook_url"
                      class="input"
                      type="url"
                      placeholder="https://example.com/webhook"
                      spellcheck="false"
                    />
                  </label>
                  <div class="field">
                    <span class="field__label">消息格式</span>
                    <div class="segmented">
                      <button
                        v-for="option in webhookFormatOptions"
                        :key="option.value"
                        type="button"
                        class="segmented__item"
                        :aria-pressed="form.webhook_format === option.value"
                        @click="form.webhook_format = option.value"
                      >
                        {{ option.label }}
                      </button>
                    </div>
                    <span class="field__hint">
                      {{ webhookFormatOptions.find((item) => item.value === form.webhook_format)?.hint }}
                    </span>
                  </div>
                  <div class="field">
                    <span class="field__label">推送事件</span>
                    <div class="webhook__events">
                      <button
                        v-for="option in webhookEventOptions"
                        :key="option.value"
                        type="button"
                        class="chip chip--sm"
                        :aria-pressed="form.webhook_events.includes(option.value)"
                        :class="{ 'is-active': form.webhook_events.includes(option.value) }"
                        @click="toggleWebhookEvent(option.value)"
                      >
                        <AppIcon v-if="form.webhook_events.includes(option.value)" name="check" :size="12" />{{ option.label }}
                      </button>
                    </div>
                  </div>
                  <div class="settings-test settings-test--webhook">
                    <button
                      type="button"
                      class="btn btn--ghost btn--sm"
                      :disabled="testingWebhook || !form.webhook_url"
                      @click="runTestWebhook"
                    >
                      <span v-if="testingWebhook" class="spinner" style="width: 14px; height: 14px"></span>
                      <AppIcon v-else name="zap" :size="15" />测试 Webhook
                    </button>
                    <span v-if="!form.webhook_url" class="field__hint">填写地址后可发送测试通知</span>
                    <p v-if="webhookResult" class="test-result" :class="webhookResult.success ? 'is-ok' : 'is-bad'">
                      <AppIcon :name="webhookResult.success ? 'check' : 'alert-circle'" :size="15" />
                      <span>{{ webhookResult.message }}</span>
                    </p>
                  </div>
                </div>
              </div>

              <div class="field settings-grid__full">
                <span class="field__label">全部下载完成后</span>
                <div class="segmented">
                  <button
                    v-for="option in postActionOptions"
                    :key="option.value"
                    type="button"
                    class="segmented__item"
                    :aria-pressed="form.post_download_action === option.value"
                    @click="form.post_download_action = option.value"
                  >
                    {{ option.label }}
                  </button>
                </div>
                <div v-if="form.post_download_action !== 'none'" class="post-delay">
                  <label class="field post-delay__field">
                    <span class="field__label">执行前倒计时（秒）</span>
                    <input
                      v-model.number="form.post_download_delay_seconds"
                      class="input"
                      type="number"
                      min="0"
                      max="3600"
                      step="5"
                    />
                  </label>
                  <p class="post-delay__hint">
                    所有下载任务都成功完成后开始倒计时，期间任意页面顶部会显示横幅并可一键取消；倒计时结束将调用系统命令执行所选动作（Windows / Linux / macOS 各自适配）。仅在可信环境开启；可在 .env 设置 POWER_ACTION_DRY_RUN=true 先试跑验证。
                  </p>
                </div>
              </div>
            </div>
          </section>

          <!-- 路径与维护 -->
          <section v-show="category === 'storage'" class="card settings-card">
            <header class="settings-card__head">
              <span class="settings-card__icon settings-card__icon--warning"><AppIcon name="hard-drive" :size="18" /></span>
              <div>
                <h2>路径与维护</h2>
                <p>数据目录由 .env 中的 DATA_DIR / DOWNLOAD_DIR 决定；以下为当前运行值。</p>
              </div>
            </header>

            <dl class="path-list">
              <div class="path-row">
                <dt>下载目录</dt>
                <dd data-no-i18n>{{ current?.download_dir || '--' }}</dd>
                <button type="button" class="btn btn--ghost btn--xs" @click="selectCategory('download')">
                  <AppIcon name="settings" :size="14" />下载设置
                </button>
              </div>
              <div class="path-row">
                <dt>数据目录</dt>
                <dd><span data-no-i18n>{{ current?.data_dir || '--' }}</span></dd>
              </div>
              <div class="path-row">
                <dt>SQLite 数据库</dt>
                <dd><span data-no-i18n>{{ current?.db_path || '--' }}</span></dd>
              </div>
              <div class="path-row">
                <dt>图片缓存</dt>
                <dd><span data-no-i18n>{{ current?.cache_dir || '--' }}</span> <span class="path-row__note">（{{ imageCacheText }}）</span></dd>
              </div>
              <div class="path-row">
                <dt>下载占用</dt>
                <dd>{{ storageText }} <span class="path-row__note">（磁盘剩余 {{ diskFreeText }} · 已用 {{ stats?.storage.disk_used_percent ?? '--' }}%）</span></dd>
              </div>
            </dl>

            <div class="settings-test settings-test--wrap">
              <button type="button" class="btn btn--ghost btn--sm" :disabled="clearing" @click="clearCache">
                <span v-if="clearing" class="spinner" style="width: 14px; height: 14px"></span>
                <AppIcon v-else name="trash" :size="15" />清理内存与图片缓存
              </button>
              <a class="btn btn--ghost btn--sm" href="/api/docs" target="_blank" rel="noopener">
                <AppIcon name="external" :size="15" />API 文档
              </a>
              <span v-if="cacheResult" class="test-result is-ok">
                <AppIcon name="check" :size="15" /><span>{{ cacheResult.message }}</span>
              </span>
            </div>

            <p class="settings-about">
              {{ current?.app_name }} v{{ current?.app_version }} · 已运行 {{ uptimeText }} · 抓取模式 {{ effectiveLabel }}
            </p>
          </section>

          <!-- 备份与迁移 -->
          <section v-show="category === 'backup'" class="card settings-card">
            <header class="settings-card__head">
              <span class="settings-card__icon settings-card__icon--accent"><AppIcon name="archive" :size="18" /></span>
              <div>
                <h2>备份与迁移</h2>
                <p>导出收藏库、稍后观看、观看历史与播放列表（可选包含设置），换机或重建容器后可一键恢复。</p>
              </div>
            </header>

            <div class="backup-stats">
              <div class="backup-stat">
                <AppIcon name="heart" :size="15" />
                <span class="backup-stat__num">{{ backupInfo?.counts.favorites ?? '--' }}</span>
                <span class="backup-stat__label">收藏</span>
              </div>
              <div class="backup-stat">
                <AppIcon name="bookmark" :size="15" />
                <span class="backup-stat__num">{{ backupInfo?.counts.watch_later ?? '--' }}</span>
                <span class="backup-stat__label">稍后观看</span>
              </div>
              <div class="backup-stat">
                <AppIcon name="clock" :size="15" />
                <span class="backup-stat__num">{{ backupInfo?.counts.history ?? '--' }}</span>
                <span class="backup-stat__label">观看历史</span>
              </div>
              <div class="backup-stat">
                <AppIcon name="playlist" :size="15" />
                <span class="backup-stat__num">{{ backupInfo?.counts.playlists ?? '--' }}</span>
                <span class="backup-stat__label">播放列表</span>
              </div>
            </div>

            <dl class="path-list backup-meta">
              <div class="path-row">
                <dt>上次导出</dt>
                <dd>{{ lastExportText }}</dd>
              </div>
              <div class="path-row">
                <dt>上次导入</dt>
                <dd>{{ lastImportText }}</dd>
              </div>
              <div class="path-row">
                <dt>数据库文件</dt>
                <dd>
                  <span data-no-i18n>{{ backupInfo?.db_path || '--' }}</span>
                  <span class="path-row__note">· {{ formatBytes(backupInfo?.db_size_bytes || 0) }}</span>
                </dd>
              </div>
            </dl>

            <div class="backup-option">
              <FormToggle
                v-model="includeSettingsOnExport"
                label="导出时包含设置"
                description="包含站点地址、抓取模式、代理、限速时段、Webhook 等；不包含访问密码与目录路径。"
              />
            </div>

            <div class="backup-actions">
              <button type="button" class="btn btn--primary btn--sm" :disabled="exportingBackup" @click="exportBackup">
                <span v-if="exportingBackup" class="spinner" style="width: 14px; height: 14px"></span>
                <AppIcon v-else name="download" :size="15" />导出备份（JSON）
              </button>
              <button type="button" class="btn btn--ghost btn--sm" :disabled="exportingDatabase" @click="exportDatabase">
                <span v-if="exportingDatabase" class="spinner" style="width: 14px; height: 14px"></span>
                <AppIcon v-else name="database" :size="15" />下载数据库快照（.sqlite3）
              </button>
              <button type="button" class="btn btn--ghost btn--sm" :disabled="importing" @click="pickImportFile">
                <AppIcon name="upload" :size="15" />选择备份文件导入
              </button>
              <input
                ref="importFileInput"
                class="backup-file"
                type="file"
                accept=".json,application/json"
                @change="onImportFileChange"
              />
            </div>

            <div v-if="pickedBackup" class="backup-import">
              <div class="backup-import__head">
                <div class="backup-import__file">
                  <strong>{{ pickedBackup.name }}</strong>
                  <span class="badge">{{ formatBytes(pickedBackup.size) }}</span>
                </div>
                <button
                  type="button"
                  class="btn btn--ghost btn--sm btn--icon"
                  title="取消导入"
                  aria-label="取消导入"
                  :disabled="importing"
                  @click="cancelImport"
                >
                  <AppIcon name="x" :size="15" />
                </button>
              </div>

              <p class="backup-import__summary">
                备份内容：收藏 {{ pickedBackup.counts.favorites }} 条 · 稍后观看
                {{ pickedBackup.counts.watch_later }} 条 · 观看历史 {{ pickedBackup.counts.history }} 条 · 播放列表
                {{ pickedBackup.counts.playlists }} 个（{{ pickedBackup.counts.playlist_items }} 部作品）
              </p>

              <div class="backup-import__row">
                <span class="field__label">导入方式</span>
                <div class="segmented">
                  <button
                    type="button"
                    class="segmented__item"
                    :aria-pressed="importMode === 'merge'"
                    @click="importMode = 'merge'"
                  >
                    合并（推荐）
                  </button>
                  <button
                    type="button"
                    class="segmented__item"
                    :aria-pressed="importMode === 'replace'"
                    @click="importMode = 'replace'"
                  >
                    覆盖当前数据
                  </button>
                </div>
              </div>

              <p class="backup-import__hint">
                <template v-if="importMode === 'replace'">
                  覆盖模式会先清空当前收藏、稍后观看、观看历史与播放列表，再写入备份内容；下载任务与本地视频文件不受影响。
                </template>
                <template v-else>
                  合并模式只补充当前不存在的条目，已有收藏、进度与合集保持不变；同名合集会把缺少的作品追加到末尾。
                </template>
              </p>

              <label v-if="pickedBackup.hasSettings" class="backup-import__check">
                <input v-model="importSettings" type="checkbox" />
                <span>同时导入备份中的设置（站点地址、代理、限速时段、Webhook 等，不含访问密码）</span>
              </label>
              <p v-else class="backup-import__hint">该备份未包含设置，仅导入资料库与播放列表。</p>

              <div class="backup-import__actions">
                <button type="button" class="btn btn--primary btn--sm" :disabled="importing" @click="confirmImport">
                  <span v-if="importing" class="spinner" style="width: 14px; height: 14px"></span>
                  <AppIcon v-else name="check" :size="15" />开始{{ importMode === 'replace' ? '覆盖' : '合并' }}导入
                </button>
                <button type="button" class="btn btn--ghost btn--sm" :disabled="importing" @click="cancelImport">
                  取消
                </button>
              </div>
            </div>

            <div v-if="lastImportResult" class="backup-result">
              <AppIcon name="check" :size="15" />
              <span>{{ lastImportResult.message }}</span>
            </div>

            <p class="backup-foot">
              备份 JSON 只包含收藏、稍后观看、观看历史、播放列表与可选设置，不包含下载任务记录与已下载的视频文件；迁移后请手动复制
              <code>downloads/</code> 目录。数据库快照适合整机迁移或高级排错。
            </p>
          </section>

          <!-- 数据体检与清理 -->
          <section v-show="category === 'health'" class="card settings-card">
            <header class="settings-card__head">
              <span class="settings-card__icon settings-card__icon--success"><AppIcon name="activity" :size="18" /></span>
              <div>
                <h2>数据体检与清理</h2>
                <p>检查失效下载记录、临时残留、未关联文件与缓存占用；安全清理不会触碰正在下载的任务与已下载的视频。</p>
              </div>
            </header>

            <div
              v-if="maintenanceReport"
              class="check-banner"
              :class="maintenanceReport.healthy ? 'is-ok' : 'is-warn'"
            >
              <span class="check-banner__icon">
                <AppIcon :name="maintenanceReport.healthy ? 'check' : 'alert-circle'" :size="18" />
              </span>
              <div class="check-banner__body">
                <strong v-if="maintenanceReport.healthy">数据健康：未发现需要处理的问题</strong>
                <strong v-else>发现 {{ maintenanceReport.issue_count }} 项需要处理</strong>
                <span class="check-banner__meta">
                  <span>可释放约 {{ formatBytes(maintenanceReport.reclaimable_bytes) }}</span>
                  <span>· 上次清理 {{ lastCleanupText }}</span>
                </span>
              </div>
              <button
                type="button"
                class="btn btn--ghost btn--sm"
                :disabled="maintenanceChecking || maintenanceCleaning"
                @click="refreshMaintenance"
              >
                <span v-if="maintenanceChecking" class="spinner" style="width: 14px; height: 14px"></span>
                <AppIcon v-else name="refresh" :size="15" />重新体检
              </button>
            </div>
            <div v-else class="check-banner" :class="{ 'is-warn': maintenanceError }">
              <span class="check-banner__icon">
                <AppIcon :name="maintenanceError ? 'alert-circle' : 'activity'" :size="18" />
              </span>
              <div class="check-banner__body">
                <strong>{{ maintenanceError || '正在体检...' }}</strong>
              </div>
              <button type="button" class="btn btn--ghost btn--sm" :disabled="maintenanceChecking" @click="refreshMaintenance">
                <span v-if="maintenanceChecking" class="spinner" style="width: 14px; height: 14px"></span>
                <AppIcon v-else name="refresh" :size="15" />开始体检
              </button>
            </div>

            <div v-if="healthItems.length" class="health-grid">
              <div v-for="item in healthItems" :key="item.key" class="health-item" :class="item.stateClass">
                <div class="health-item__top">
                  <span class="health-item__label">
                    <AppIcon :name="item.icon" :size="15" />{{ item.label }}
                  </span>
                  <span class="badge" :class="item.badgeClass">{{ item.badge }}</span>
                </div>
                <p class="health-item__desc">{{ item.desc }}</p>
                <p v-if="item.sampleText" class="health-item__samples">{{ item.sampleText }}</p>
              </div>
            </div>

            <div v-if="maintenanceReport" class="health-actions">
              <button
                type="button"
                class="btn btn--primary btn--sm"
                :disabled="maintenanceCleaning || maintenanceChecking || !safeCleanupCount"
                @click="cleanupSafe"
              >
                <span v-if="maintenanceCleaning" class="spinner" style="width: 14px; height: 14px"></span>
                <AppIcon v-else name="zap" :size="15" />一键清理安全项
                <span v-if="safeCleanupCount" class="health-btn__count">{{ safeCleanupCount }}</span>
              </button>
              <button
                v-if="orphanCount"
                type="button"
                class="btn btn--danger btn--sm"
                :disabled="maintenanceCleaning || maintenanceChecking"
                @click="cleanupOrphans"
              >
                <AppIcon name="trash" :size="15" />清理未关联文件（{{ formatBytes(orphanBytes) }}）
              </button>
              <span class="health-overview">
                <span>
                  下载目录 {{ maintenanceReport.counts.download_files }} 个文件 ·
                  {{ formatBytes(maintenanceReport.counts.download_dir_bytes) }}
                </span>
                <span>
                  · 图片缓存 {{ maintenanceReport.counts.image_cache_files }} 个 ·
                  {{ formatBytes(maintenanceReport.counts.image_cache_bytes) }}
                </span>
                <span>· 数据库 {{ formatBytes(maintenanceReport.counts.db_size_bytes) }}</span>
              </span>
            </div>

            <div v-if="maintenanceResult" class="backup-result health-result">
              <AppIcon name="check" :size="15" /><span>{{ maintenanceResult.message }}</span>
            </div>

            <p class="backup-foot">
              体检只读取目录与数据库；安全项清理只删临时文件、未被引用的图片缓存、失效记录与损坏条目，不会删除已下载的视频。未关联文件可能包含手动放入的视频，删除前请确认。
            </p>
          </section>

          <!-- 定时计划任务 -->
          <section v-show="category === 'schedule'" class="card settings-card">
            <header class="settings-card__head">
              <span class="settings-card__icon settings-card__icon--info"><AppIcon name="calendar" :size="18" /></span>
              <div>
                <h2>定时计划任务</h2>
                <p>按服务器本地时间自动执行备份、体检清理与缓存清理；关闭面板后依然按计划运行，服务重启后恢复。</p>
              </div>
              <button type="button" class="btn btn--primary btn--sm schedule-new-btn" @click="openScheduleForm">
                <AppIcon name="plus" :size="15" />新建计划
              </button>
            </header>

            <div v-if="scheduleFormOpen" class="schedule-form">
              <div class="settings-grid">
                <label class="field">
                  <span class="field__label">任务名称</span>
                  <input
                    v-model="scheduleForm.name"
                    class="input"
                    type="text"
                    maxlength="40"
                    :placeholder="scheduleDefaultName"
                  />
                </label>
                <div class="field">
                  <span class="field__label">执行动作</span>
                  <div class="segmented">
                    <button
                      v-for="option in scheduleActionOptions"
                      :key="option.value"
                      type="button"
                      class="segmented__item"
                      :aria-pressed="scheduleForm.action === option.value"
                      @click="scheduleForm.action = option.value"
                    >
                      {{ option.label }}
                    </button>
                  </div>
                  <span class="field__hint">{{ scheduleActionHint }}</span>
                </div>
                <div class="field">
                  <span class="field__label">触发方式</span>
                  <div class="segmented">
                    <button
                      type="button"
                      class="segmented__item"
                      :aria-pressed="scheduleForm.trigger === 'daily'"
                      @click="scheduleForm.trigger = 'daily'"
                    >
                      每天定时
                    </button>
                    <button
                      type="button"
                      class="segmented__item"
                      :aria-pressed="scheduleForm.trigger === 'interval'"
                      @click="scheduleForm.trigger = 'interval'"
                    >
                      固定间隔
                    </button>
                  </div>
                </div>
                <label v-if="scheduleForm.trigger === 'daily'" class="field">
                  <span class="field__label">每日时间（服务器本地时间）</span>
                  <input v-model="scheduleForm.time" class="input" type="time" />
                </label>
                <label v-else class="field">
                  <span class="field__label">间隔分钟数（15 ~ 10080）</span>
                  <input
                    v-model.number="scheduleForm.interval_minutes"
                    class="input"
                    type="number"
                    min="15"
                    max="10080"
                    step="15"
                  />
                  <span class="field__hint">例如 360 = 每 6 小时，1440 = 每天一次</span>
                </label>
                <template v-if="scheduleForm.action === 'backup'">
                  <label class="field">
                    <span class="field__label">保留最近备份份数（1 ~ 30）</span>
                    <input
                      v-model.number="scheduleForm.backup_keep"
                      class="input"
                      type="number"
                      min="1"
                      max="30"
                      step="1"
                    />
                  </label>
                  <div class="field">
                    <span class="field__label">备份内容</span>
                    <FormToggle
                      v-model="scheduleForm.backup_include_settings"
                      label="包含设置"
                      description="含站点、代理、限速、Webhook 等；不含访问密码与路径。"
                    />
                  </div>
                </template>
              </div>
              <div class="schedule-form__actions">
                <button type="button" class="btn btn--primary btn--sm" :disabled="scheduleCreating" @click="createSchedule">
                  <span v-if="scheduleCreating" class="spinner" style="width: 14px; height: 14px"></span>
                  <AppIcon v-else name="check" :size="15" />创建计划
                </button>
                <button type="button" class="btn btn--ghost btn--sm" :disabled="scheduleCreating" @click="closeScheduleForm">
                  取消
                </button>
              </div>
            </div>

            <div v-if="scheduleJobs.length" class="schedule-jobs">
              <div
                v-for="job in scheduleJobs"
                :key="job.id"
                class="schedule-job"
                :class="{ 'is-off': !job.enabled }"
              >
                <div class="schedule-job__main">
                  <div class="schedule-job__title">
                    <strong>{{ job.name }}</strong>
                    <span class="badge badge--accent">{{ ACTION_LABELS[job.action] }}</span>
                    <span class="badge">{{ scheduleSummary(job) }}</span>
                    <span v-if="job.action === 'backup'" class="badge">
                      保留 {{ job.backup_keep }} 份 · {{ job.backup_include_settings ? '含设置' : '不含设置' }}
                    </span>
                  </div>
                  <div class="schedule-job__meta">
                    <span>下次运行：{{ job.next_run_at ? formatDateTime(job.next_run_at) : '--' }}</span>
                    <span v-if="job.last_run_at">
                      · 上次运行 {{ formatDateTime(job.last_run_at) }} · {{ relativeTime(job.last_run_at) }}
                    </span>
                    <span v-else>· 尚未运行</span>
                    <span v-if="job.last_status === 'success'" class="badge badge--success">成功</span>
                    <span v-else-if="job.last_status === 'failed'" class="badge badge--danger">失败</span>
                    <span v-else class="badge">未运行</span>
                  </div>
                  <p v-if="job.last_message" class="schedule-job__message" :title="job.last_message">{{ job.last_message }}</p>
                </div>
                <div class="schedule-job__actions">
                  <div class="schedule-job__switch">
                    <FormToggle
                      :model-value="job.enabled"
                      :disabled="scheduleBusyId === job.id"
                      @update:model-value="toggleSchedule(job)"
                    />
                  </div>
                  <button
                    type="button"
                    class="btn btn--ghost btn--sm"
                    :disabled="scheduleBusyId === job.id"
                    @click="runSchedule(job)"
                  >
                    <span v-if="scheduleBusyId === job.id" class="spinner" style="width: 14px; height: 14px"></span>
                    <AppIcon v-else name="zap" :size="14" />立即执行
                  </button>
                  <button
                    type="button"
                    class="btn btn--ghost btn--sm btn--icon"
                    title="删除任务"
                    aria-label="删除任务"
                    :disabled="scheduleBusyId === job.id"
                    @click="deleteSchedule(job)"
                  >
                    <AppIcon name="trash" :size="15" />
                  </button>
                </div>
              </div>
            </div>
            <div v-else-if="!scheduleFormOpen" class="schedule-empty">
              <AppIcon name="calendar" :size="18" />
              <span>还没有计划任务。点「新建计划」安排定期备份、体检清理或缓存清理。</span>
            </div>

            <div class="schedule-archive">
              <div class="schedule-archive__head">
                <h3><AppIcon name="archive" :size="15" />本地备份归档</h3>
                <span class="schedule-archive__meta">{{ archivesSummary }}</span>
              </div>
              <ul v-if="scheduleArchives.length" class="schedule-archive__list">
                <li v-for="item in scheduleArchives" :key="item.name" class="schedule-archive__item">
                  <div class="schedule-archive__file">
                    <AppIcon name="archive" :size="14" />
                    <span class="schedule-archive__name">{{ item.name }}</span>
                    <span class="schedule-archive__info">
                      {{ formatBytes(item.size_bytes) }} · {{ formatDateTime(item.created_at) }} ·
                      {{ relativeTime(item.created_at) }}
                    </span>
                  </div>
                  <div class="schedule-archive__actions">
                    <button
                      type="button"
                      class="btn btn--ghost btn--sm"
                      :disabled="archiveBusy === item.name"
                      @click="downloadArchive(item)"
                    >
                      <span v-if="archiveBusy === item.name" class="spinner" style="width: 14px; height: 14px"></span>
                      <AppIcon v-else name="download" :size="14" />下载
                    </button>
                    <button
                      type="button"
                      class="btn btn--ghost btn--sm btn--icon"
                      title="删除归档"
                      aria-label="删除归档"
                      :disabled="archiveBusy === item.name"
                      @click="removeArchive(item)"
                    >
                      <AppIcon name="trash" :size="15" />
                    </button>
                  </div>
                </li>
              </ul>
              <p v-else class="schedule-empty schedule-empty--inline">
                暂无归档备份；创建「备份」计划并执行后，备份会保存在服务器的 data/backups 目录。
              </p>
            </div>

            <div class="schedule-runs">
              <div class="schedule-runs__head">
                <div class="schedule-runs__title">
                  <h3><AppIcon name="clock" :size="15" />执行历史</h3>
                  <span class="schedule-archive__meta">{{ runSummaryText }}</span>
                </div>
                <div class="schedule-runs__tools">
                  <div class="schedule-runs__filters" role="group" aria-label="执行历史筛选">
                    <button
                      v-for="option in RUN_FILTERS"
                      :key="option.value"
                      type="button"
                      class="chip chip--sm"
                      :aria-pressed="scheduleRunFilter === option.value"
                      :class="{ 'is-active': scheduleRunFilter === option.value }"
                      @click="setRunFilter(option.value)"
                    >
                      {{ option.label }}
                    </button>
                  </div>
                  <button
                    type="button"
                    class="btn btn--ghost btn--sm btn--icon"
                    title="刷新执行历史"
                    aria-label="刷新执行历史"
                    :disabled="scheduleRunsLoading"
                    @click="loadRuns(true)"
                  >
                    <span v-if="scheduleRunsLoading" class="spinner" style="width: 14px; height: 14px"></span>
                    <AppIcon v-else name="refresh" :size="14" />
                  </button>
                  <button
                    v-if="scheduleRunSummary.total"
                    type="button"
                    class="btn btn--ghost btn--sm"
                    :disabled="clearingRuns"
                    @click="clearRunHistory"
                  >
                    <span v-if="clearingRuns" class="spinner" style="width: 14px; height: 14px"></span>
                    <AppIcon v-else name="trash" :size="14" />清空历史
                  </button>
                </div>
              </div>

              <ul v-if="scheduleRuns.length" class="schedule-runs__list">
                <li
                  v-for="run in scheduleRuns"
                  :key="run.id"
                  class="schedule-run"
                  :class="{ 'is-failed': run.status === 'failed' }"
                >
                  <span class="schedule-run__icon" :class="run.status === 'failed' ? 'is-failed' : 'is-ok'">
                    <AppIcon :name="run.status === 'failed' ? 'alert-circle' : 'check'" :size="15" />
                  </span>
                  <div class="schedule-run__main">
                    <div class="schedule-run__title">
                      <strong>{{ run.job_name || '#' + run.job_id }}</strong>
                      <span class="badge badge--accent">{{ runActionLabel(run.action) }}</span>
                      <span class="badge">{{ run.source === 'schedule' ? '定时' : '手动' }}</span>
                      <span class="badge" :class="run.status === 'failed' ? 'badge--danger' : 'badge--success'">
                        {{ run.status === 'failed' ? '失败' : '成功' }}
                      </span>
                      <span
                        v-if="run.status === 'failed'"
                        class="badge"
                        :class="run.alert_sent ? 'badge--success' : 'badge--warning'"
                        :title="run.alert_detail"
                      >
                        <AppIcon :name="run.alert_sent ? 'bell' : 'alert-circle'" :size="11" />{{
                          run.alert_sent ? '已告警' : '未告警'
                        }}
                      </span>
                    </div>
                    <p class="schedule-run__message" :title="run.message">{{ run.message }}</p>
                    <div class="schedule-run__meta">
                      <span>{{ formatDateTime(run.started_at) }} · {{ relativeTime(run.started_at) }}</span>
                      <span>耗时 {{ formatDurationMs(run.duration_ms) }}</span>
                      <span
                        v-if="run.status === 'failed' && !run.alert_sent && run.alert_detail"
                        class="schedule-run__alert"
                      >
                        告警未发送：{{ run.alert_detail }}
                      </span>
                    </div>
                  </div>
                </li>
              </ul>
              <div v-else-if="scheduleRunsLoading" class="schedule-empty schedule-empty--inline">
                <span class="spinner" style="width: 14px; height: 14px"></span>正在加载执行历史...
              </div>
              <p v-else class="schedule-empty schedule-empty--inline">
                {{
                  scheduleRunFilter === 'all'
                    ? '还没有执行记录。点「立即执行」或等待计划到期后，这里会记录每次结果与失败告警。'
                    : '该筛选下暂无执行记录。'
                }}
              </p>

              <div v-if="scheduleRunsHasMore" class="schedule-runs__more">
                <button
                  type="button"
                  class="btn btn--ghost btn--sm"
                  :disabled="scheduleRunsLoading"
                  @click="loadMoreRuns"
                >
                  <span v-if="scheduleRunsLoading" class="spinner" style="width: 14px; height: 14px"></span>
                  <AppIcon v-else name="chevron-down" :size="14" />加载更多（已显示 {{ scheduleRuns.length }} / {{ scheduleRunTotal }}）
                </button>
              </div>

              <p class="backup-foot schedule-runs__foot">
                每次手动或定时执行都会记录结果、耗时与失败告警状态；删除任务不会删除历史，历史仅保留最近 500 条。失败时若已启用
                Webhook 并勾选「计划失败告警」，会自动推送告警。
              </p>
            </div>

            <p class="backup-foot">
              计划在服务端调度（服务器本地时间），每 15 秒检查一次到期任务；服务重启后按持久化计划继续运行，停机期间错过的任务只会补跑一次。「体检清理」只执行安全项，不会删除未关联文件或已下载视频。
            </p>
          </section>

          <!-- 访问保护 -->
          <section v-show="category === 'security'" class="card settings-card">
            <header class="settings-card__head">
              <span class="settings-card__icon settings-card__icon--info"><AppIcon name="lock" :size="18" /></span>
              <div>
                <h2>访问保护</h2>
                <p>为面板增加访问密码，适合部署在公网或多人共用的 NAS 上。</p>
              </div>
            </header>

            <div class="auth-box">
              <div class="auth-box__status">
                <span v-if="auth.enabled" class="badge badge--success"><AppIcon name="check" :size="12" />已启用 · 当前会话已验证</span>
                <span v-else class="badge"><AppIcon name="info" :size="12" />未启用</span>
                <p v-if="auth.enabled">
                  访问页面、调用接口、播放与下载都需要先验证访问密码，登录状态保持 30 天。退出后需要重新输入密码；修改
                  <code>ACCESS_PASSWORD</code> 后旧登录会自动失效。
                </p>
                <p v-else>
                  在项目根目录的 <code>.env</code> 中设置 <code>ACCESS_PASSWORD=你的密码</code> 并重启服务即可启用（Docker 部署请在 compose 或根目录 .env 中配置）。
                </p>
              </div>
              <button
                v-if="auth.enabled && auth.authenticated"
                type="button"
                class="btn btn--ghost btn--sm"
                :disabled="loggingOut"
                @click="logout"
              >
                <AppIcon name="logout" :size="15" />退出登录
              </button>
            </div>
          </section>

          <section v-show="category === 'channels'" class="card settings-card">
            <header class="settings-card__head">
              <span class="settings-card__icon"><AppIcon name="channels" :size="18" /></span>
              <div>
                <h2>顶栏栏目</h2>
                <p>拖动或用箭头调整顺序，修改自动保存在本浏览器。更多栏目可从首页固定。</p>
              </div>
            </header>
            <ChannelOrder />
          </section>
          <!-- 界面语言 -->
          <section v-show="category === 'language'" class="card settings-card">
            <header class="settings-card__head">
              <span class="settings-card__icon settings-card__icon--accent"><AppIcon name="languages" :size="18" /></span>
              <div>
                <h2>界面语言</h2>
                <p>切换界面显示语言，偏好保存在本机浏览器。</p>
              </div>
            </header>
            <div class="segmented" data-no-i18n>
              <button
                v-for="option in LOCALE_OPTIONS"
                :key="option.value"
                type="button"
                class="segmented__item"
                :aria-pressed="locale === option.value"
                @click="changeLocale(option.value)"
              >
                {{ option.label }}
              </button>
            </div>
          </section>

          <section v-show="category === 'install'" class="card settings-card">
            <header class="settings-card__head">
              <span class="settings-card__icon"><AppIcon name="refresh" :size="18" /></span>
              <div><h2>安装与更新</h2><p>Hanime1Server v{{ updates.version }}</p></div>
            </header>
            <FormToggle :model-value="updates.state.enabled" @update:model-value="updates.toggle"
              label="自动检查更新" description="本设备每天检查一次 GitHub 正式版，仅提示，不自动安装。修改立即生效。" />
            <div class="auth-box">
              <div class="auth-box__status" aria-live="polite">
                <span v-if="updates.busy">正在检查更新…</span>
                <a v-else-if="updates.available" class="badge badge--accent" :href="updates.link" target="_blank" rel="noopener noreferrer">
                  <span>发现新版本</span> {{ updates.state.tag }} ↗
                </a>
                <span v-else-if="updates.state.tag">已是最新版本</span>
                <span v-else-if="updates.state.checked">检查失败，请稍后重试</span>
                <p v-if="updates.state.checked"><span>上次检查</span> · {{ new Date(updates.state.checked).toLocaleString() }}</p>
              </div>
              <button class="btn btn--ghost btn--sm" :disabled="updates.busy" @click="updates.check(true)">检查更新</button>
            </div>
          </section>

          <!-- PWA 安装 -->
          <section v-show="category === 'install'" class="card settings-card">
            <header class="settings-card__head">
              <span class="settings-card__icon settings-card__icon--warning"><AppIcon name="download" :size="18" /></span>
              <div>
                <h2>安装为应用（PWA）</h2>
                <p>把面板安装到桌面或手机主屏幕，以独立窗口运行，并缓存界面外壳让下次打开更快。</p>
              </div>
            </header>

            <div class="auth-box">
              <div class="auth-box__status">
                <span v-if="pwa.installed" class="badge badge--success"><AppIcon name="check" :size="12" />已在本机以应用方式运行</span>
                <span v-else-if="pwa.canInstall" class="badge badge--accent"><AppIcon name="zap" :size="12" />当前浏览器支持一键安装</span>
                <span v-else class="badge"><AppIcon name="info" :size="12" />可通过浏览器菜单手动安装</span>
                <p>
                  桌面 Chrome / Edge 可点击地址栏右侧的安装图标；手机浏览器在菜单里选择「添加到主屏幕 / 安装应用」。离线时仍可打开界面外壳，但接口、视频流与下载数据始终直连服务端、<strong>不会被缓存</strong>。
                </p>
              </div>
              <button v-if="pwa.canInstall" type="button" class="btn btn--primary btn--sm" @click="installApp">
                <AppIcon name="download" :size="15" />安装到本机
              </button>
            </div>
          </section>
          <aside v-if="changes.total" class="settings-aside card">
            <p class="settings-aside__state" role="status"><i></i>有 {{ changes.total }} 项修改尚未保存</p>
            <button type="button" class="btn btn--primary btn--sm" :disabled="saving || picking" @click="save"
              aria-keyshortcuts="Control+s Meta+s">
              <span v-if="saving" class="spinner"></span>
              <AppIcon v-else name="check" :size="16" />保存并生效
            </button>
            <button type="button" class="btn btn--ghost btn--sm" :disabled="saving || picking" @click="reset">
              <AppIcon name="refresh" :size="15" />还原修改
            </button>
          </aside>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.folder-field { margin-bottom: 20px; }
.folder-input { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.folder-input input { flex: 1; min-width: 0; }
.folder-input .btn { border-radius: var(--radius-md); height: 42px; padding-inline: 14px; }
.folder-input input[aria-invalid="true"], .settings-card .input:required:invalid {
  border-color: var(--danger);
  box-shadow: 0 0 0 3px var(--danger-soft);
}
.settings-card .input:required:invalid + .field__hint { color: var(--danger); }
.folder-error { color: var(--danger); }
.settings-main :is(input, select, button, a) {
  scroll-margin-block: calc(var(--header-height) + 84px) 160px;
}
.settings-card__head > div { flex: 1; min-width: min(170px, 100%); overflow-wrap: anywhere; }
.eyebrow {
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.18em;
  color: var(--accent);
}

.settings-head {
  margin-bottom: 20px;
}

.settings-head h1 {
  margin-top: 4px;
  font-size: clamp(24px, 3vw, 30px);
  font-weight: 800;
  letter-spacing: -0.01em;
}

.settings-head p {
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 14px;
}

.settings-skeleton {
  display: grid;
  gap: 16px;
}

.settings-skeleton__card {
  height: 260px;
  border-radius: 20px;
}

.settings-layout {
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr);
  gap: 20px;
  align-items: start;
}

.settings-main {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.settings-card {
  padding: 22px 24px;
  border-radius: 20px;
}

.settings-card__head {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 18px;
}

.settings-card__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border-radius: 12px;
  flex: none;
}

.settings-card__icon--accent {
  background: var(--accent-soft);
  color: var(--accent);
}
.settings-card__icon--info {
  background: var(--info-soft);
  color: var(--info);
}
.settings-card__icon--success {
  background: var(--success-soft);
  color: var(--success);
}
.settings-card__icon--warning {
  background: var(--warning-soft);
  color: var(--warning);
}

.settings-card__head h2 {
  font-size: 17px;
  font-weight: 800;
  line-height: 1.4;
}

.settings-card__head p {
  margin-top: 2px;
  color: var(--text-muted);
  font-size: 13px;
  line-height: 1.6;
}

.settings-card__head strong {
  margin-inline-start: .25em;
  color: var(--accent);
}

.settings-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px 18px;
}

.settings-grid__full {
  grid-column: 1 / -1;
}

.segmented {
  display: inline-flex;
  align-self: flex-start;
  flex-wrap: wrap;
  gap: 4px;
  max-width: 100%;
  padding: 4px;
  border: 1px solid var(--border);
  border-radius: 14px;
  background: var(--control-bg);
}

.segmented__item {
  flex: 1 0 auto;
  max-width: 100%;
  min-height: 34px;
  padding: 6px 14px;
  border: none;
  border-radius: 10px;
  background: transparent;
  color: var(--text-muted);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color var(--transition-fast), color var(--transition-fast), box-shadow var(--transition-fast);
}

.segmented__item:hover {
  background: var(--surface-hover);
  color: var(--text);
}

.segmented__item[aria-pressed="true"] {
  background: linear-gradient(135deg, var(--accent), var(--accent-strong));
  color: #fff;
  box-shadow: 0 6px 16px -8px var(--accent-glow);
}

.settings-test {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px dashed var(--border);
}

.test-result {
  display: inline-flex;
  align-items: flex-start;
  gap: 6px;
  padding: 6px 12px;
  border-radius: 10px;
  font-size: 13px;
  line-height: 1.55;
  word-break: break-word;
}

.test-result.is-ok {
  background: var(--success-soft);
  color: var(--success);
}

.test-result.is-bad {
  background: var(--danger-soft);
  color: var(--danger);
}

.test-result :deep(.app-icon) {
  margin-top: 2px;
}

.path-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
}

.path-row {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  padding: 9px 0;
  border-bottom: 1px solid var(--border);
  font-size: 13px;
}

.path-row:last-child {
  border-bottom: none;
}

.path-row dt {
  flex: none;
  width: 120px;
  color: var(--text-faint);
  font-weight: 600;
}

.path-row dd {
  flex: 1;
  min-width: 200px;
  margin: 0;
  color: var(--text);
  word-break: break-all;
  font-family: var(--font-mono);
  font-size: 12.5px;
  line-height: 1.65;
}

.path-row__note {
  color: var(--text-faint);
  font-family: var(--font-sans);
}

.settings-about {
  margin-top: 14px;
  color: var(--text-faint);
  font-size: 12px;
}

.settings-nav, .settings-aside {
  position: sticky;
  z-index: 5;
  padding: 12px;
  background: var(--surface);
  border-radius: 18px;
}
.settings-nav {
  top: calc(var(--header-height) + 14px);
  max-height: calc(100dvh - var(--header-height) - 32px);
  display: flex;
  flex-direction: column;
}
.settings-filter { flex: none; height: 40px; border-radius: 12px; margin-bottom: 10px; }
.category-list .badge { margin-left: auto; }
.category-list { display: grid; gap: 3px; overflow-y: auto; margin: -4px; padding: 4px; }
.category-list button, .category-list p {
  display: flex; align-items: center; gap: 11px; border: 0; background: none;
  padding: 10px 12px; border-radius: 11px; color: var(--text-muted); font-size: 14px; font-weight: 600; text-align: left;
}
.category-list button { cursor: pointer; }
.category-list button:hover { background: var(--surface-2); color: var(--text); }
.category-list button[aria-current] { background: var(--accent-soft); color: var(--accent); }
.mobile-category { display: none; }
.settings-aside {
  bottom: 16px;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  padding: 12px 18px;
  background: var(--glass);
  backdrop-filter: blur(24px);
  border-color: var(--border-strong);
  box-shadow: var(--shadow-pop);
}
.settings-aside__state {
  margin-right: auto;
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
  font-weight: 600;
}
.settings-aside__state i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--warning);
  box-shadow: 0 0 0 4px var(--warning-soft);
}

.auth-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}

/* ------------------------------- 通知与收尾 ------------------------------- */
.notify-permission {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
}

.webhook {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 10px;
  padding: 12px 14px;
  border: 1px dashed var(--border);
  border-radius: 14px;
  background: var(--surface-2);
}

.webhook__events {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.webhook .chip--sm {
  height: 30px;
  padding: 0 11px;
  font-size: 12px;
}

.settings-test--webhook {
  margin-top: 0;
  padding-top: 12px;
}

.post-delay {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px;
  margin-top: 10px;
  padding: 12px 14px;
  border: 1px dashed var(--border);
  border-radius: 14px;
  background: var(--surface-2);
}

.post-delay__field {
  flex: 0 0 190px;
}

.post-delay__hint {
  flex: 1 1 240px;
  color: var(--text-muted);
  font-size: 12.5px;
  line-height: 1.7;
}

/* ------------------------------- 限速时段 ------------------------------- */
.schedule {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding: 12px 14px;
  border: 1px dashed var(--border);
  border-radius: 14px;
  background: var(--surface-2);
}

.schedule__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.schedule__empty {
  color: var(--text-faint);
  font-size: 12.5px;
  line-height: 1.6;
}

.schedule__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.schedule__row .input {
  height: 36px;
  padding: 0 10px;
  font-size: 13px;
}

.schedule__time {
  width: 112px;
}

.schedule__limit {
  width: 104px;
}

.schedule__sep,
.schedule__unit {
  color: var(--text-faint);
  font-size: 12px;
}

.schedule__error,
.schedule__status {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  font-size: 12px;
  line-height: 1.55;
}

.schedule__error {
  color: var(--danger);
}

.schedule__status {
  color: var(--accent);
  font-weight: 600;
}

.schedule__clock {
  color: var(--text-faint);
  font-weight: 500;
}

.auth-box__status {
  flex: 1;
  min-width: 240px;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.auth-box__status p {
  color: var(--text-muted);
  font-size: 13px;
  line-height: 1.75;
}

.auth-box__status code {
  padding: 1px 6px;
  border-radius: 6px;
  background: var(--surface-2);
  color: var(--text);
  font-family: var(--font-mono);
  font-size: 12px;
}

/* ------------------------------- 备份与迁移 ------------------------------- */
.backup-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}

.backup-stat {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 14px;
  background: var(--surface-2);
  color: var(--accent);
}

.backup-stat__num {
  color: var(--text);
  font-size: 20px;
  font-weight: 800;
  line-height: 1.1;
}

.backup-stat__label {
  width: 100%;
  color: var(--text-faint);
  font-size: 12px;
  font-weight: 600;
}

.backup-meta {
  margin-bottom: 14px;
}

.backup-option {
  padding: 12px 14px;
  border: 1px dashed var(--border);
  border-radius: 14px;
  background: var(--surface-2);
}

.backup-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
}

.backup-file {
  display: none;
}

.backup-import {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 14px;
  padding: 14px;
  border: 1px solid var(--border);
  border-left: 3px solid var(--accent);
  border-radius: 14px;
  background: var(--surface-2);
}

.backup-import__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.backup-import__file {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
  font-size: 13.5px;
}

.backup-import__file strong {
  overflow-wrap: anywhere;
}

.backup-import__summary {
  color: var(--text-muted);
  font-size: 12.5px;
  line-height: 1.65;
}

.backup-import__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.backup-import__hint {
  color: var(--text-faint);
  font-size: 12.5px;
  line-height: 1.7;
}

.backup-import__check {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  color: var(--text-muted);
  font-size: 12.5px;
  line-height: 1.65;
  cursor: pointer;
}

.backup-import__check input {
  margin-top: 3px;
  accent-color: var(--accent);
}

.backup-import__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.backup-result {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 12px;
  background: var(--success-soft);
  color: var(--success);
  font-size: 13px;
  font-weight: 600;
  line-height: 1.6;
}

.backup-foot {
  margin-top: 14px;
  color: var(--text-faint);
  font-size: 12px;
  line-height: 1.75;
}

.backup-foot code {
  padding: 1px 5px;
  border-radius: 6px;
  background: var(--surface-2);
  font-family: var(--font-mono);
  font-size: 11.5px;
}

/* ------------------------------- 数据体检与清理 ------------------------------- */
.check-banner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 12px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 14px;
  background: var(--surface-2);
}

.check-banner.is-ok {
  border-color: transparent;
  background: var(--success-soft);
  color: var(--success);
}

.check-banner.is-warn {
  border-color: transparent;
  background: var(--warning-soft);
  color: var(--warning);
}

.check-banner__icon {
  display: inline-flex;
  flex: none;
}

.check-banner__body {
  display: flex;
  flex: 1;
  min-width: 180px;
  flex-direction: column;
  gap: 2px;
}

.check-banner__body strong {
  font-size: 13.5px;
  font-weight: 800;
  line-height: 1.45;
}

.check-banner__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 6px;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.5;
}

.check-banner .btn {
  flex: none;
}

.health-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 14px;
}

.health-item {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 6px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 14px;
  background: var(--surface-2);
}

.health-item.is-warn {
  border-left: 3px solid var(--warning);
}

.health-item__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.health-item__label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  font-size: 13px;
  font-weight: 700;
}

.health-item__label .app-icon {
  flex: none;
  color: var(--text-faint);
}

.health-item.is-ok .health-item__label .app-icon {
  color: var(--success);
}

.health-item.is-warn .health-item__label .app-icon {
  color: var(--warning);
}

.health-item__desc {
  color: var(--text-faint);
  font-size: 12px;
  line-height: 1.65;
}

.health-item__samples {
  color: var(--text-faint);
  font-size: 11.5px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.health-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
}

.health-btn__count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.22);
  font-size: 11px;
  font-weight: 800;
}

.health-overview {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 6px;
  color: var(--text-faint);
  font-size: 12px;
  line-height: 1.6;
}

/* ------------------------------- 定时计划任务 ------------------------------- */
.schedule-new-btn {
  flex: none;
  margin-left: auto;
}

.schedule-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 14px;
  padding: 14px;
  border: 1px dashed var(--accent);
  border-radius: 14px;
  background: var(--surface-2);
}

.schedule-form .field__hint {
  line-height: 1.65;
}

.schedule-form__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.schedule-jobs {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.schedule-job {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 14px;
  background: var(--surface-2);
}

.schedule-job.is-off {
  opacity: 0.68;
}

.schedule-job__main {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 6px;
}

.schedule-job__title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.schedule-job__title strong {
  font-size: 13.5px;
  font-weight: 800;
  overflow-wrap: anywhere;
}

.schedule-job__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.6;
}

.schedule-job__message {
  display: -webkit-box;
  overflow: hidden;
  color: var(--text-faint);
  font-size: 12px;
  line-height: 1.65;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.schedule-job__actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 6px;
}

.schedule-job__switch {
  display: flex;
  width: 44px;
  flex: none;
}

.schedule-empty {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 14px;
  border: 1px dashed var(--border);
  border-radius: 14px;
  background: var(--surface-2);
  color: var(--text-faint);
  font-size: 12.5px;
  line-height: 1.65;
}

.schedule-empty--inline {
  margin-top: 8px;
  padding: 10px 12px;
}

.schedule-archive {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px dashed var(--border);
}

.schedule-archive__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px 12px;
}

.schedule-archive__head h3 {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13.5px;
  font-weight: 800;
}

.schedule-archive__meta {
  color: var(--text-faint);
  font-size: 12px;
}

.schedule-archive__list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 10px;
  list-style: none;
  padding: 0;
}

.schedule-archive__item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--surface-2);
}

.schedule-archive__file {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 6px;
  min-width: 0;
  color: var(--text-muted);
}

.schedule-archive__name {
  color: var(--text);
  font-family: var(--font-mono);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.schedule-archive__info {
  color: var(--text-faint);
  font-size: 11.5px;
}

.schedule-archive__actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 4px;
}

/* 执行历史 */
.schedule-runs {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px dashed var(--border);
}

.schedule-runs__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
}

.schedule-runs__title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 10px;
}

.schedule-runs__title h3 {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13.5px;
  font-weight: 800;
}

.schedule-runs__tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.schedule-runs__filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}

.schedule-runs__filters .chip--sm {
  height: 28px;
  padding: 0 10px;
  font-size: 12px;
}

.schedule-runs__list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 10px;
  padding: 0;
  list-style: none;
}

.schedule-run {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--surface-2);
}

.schedule-run.is-failed {
  border-left: 3px solid var(--danger);
}

.schedule-run__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  flex: none;
  margin-top: 1px;
  border-radius: 50%;
  background: var(--surface-3);
}

.schedule-run__icon.is-ok {
  background: var(--success-soft);
  color: var(--success);
}

.schedule-run__icon.is-failed {
  background: var(--danger-soft);
  color: var(--danger);
}

.schedule-run__main {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 4px;
}

.schedule-run__title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 6px;
}

.schedule-run__title strong {
  font-size: 13px;
  font-weight: 800;
  overflow-wrap: anywhere;
}

.schedule-run__message {
  display: -webkit-box;
  overflow: hidden;
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.65;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
}

.schedule-run__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px 10px;
  color: var(--text-faint);
  font-size: 11.5px;
  line-height: 1.6;
}

.schedule-run__alert {
  color: var(--warning);
  overflow-wrap: anywhere;
}

.schedule-runs__more {
  display: flex;
  justify-content: center;
  margin-top: 10px;
}

.schedule-runs__foot {
  margin-top: 12px;
}

@media (max-width: 980px) {
  .settings-layout {
    grid-template-columns: minmax(0, 1fr);
  }
  .settings-nav { top: var(--header-height); padding: 8px; }
  .mobile-category { display: flex; }
  .settings-filter, .category-list { display: none; }
  .settings-aside { padding: 10px 12px; }
  .settings-layout { gap: 10px; }
  .settings-aside__state { font-size: 12px; }
}
@media (max-width: 520px) {
  .settings-aside__state { width: 100%; }
  .settings-head p { display: none; }
  .notify-permission .badge, .backup-actions .btn {
    max-width: 100%;
    height: auto;
    white-space: normal;
    padding-block: 7px;
    line-height: 1.45;
    border-radius: 12px;
  }
  .settings-aside .btn { flex: 1; height: 38px; padding-inline: 8px; }
  .schedule__row { display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); }
  .schedule__row .input { width: 100%; padding-inline: 6px; }
  .schedule__row .btn { justify-self: end; }
  .schedule__row + .schedule__row { border-top: 1px solid var(--border); padding-top: 10px; }
}

@media (max-width: 760px) {
  .settings-aside { bottom: calc(var(--tabbar-height) + env(safe-area-inset-bottom, 0px) + 10px); }
  .folder-input input { flex: 1 0 100%; }
  .folder-input .btn { flex: 1; font-size: 13px; padding-inline: 8px; }
  .settings-card {
    padding: 16px;
  }
  .settings-grid {
    grid-template-columns: 1fr;
  }
  .path-row dt {
    width: 100%;
  }
  .path-row dd {
    min-width: 0;
  }
  .backup-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .health-grid {
    grid-template-columns: 1fr;
  }
  .health-overview {
    width: 100%;
  }
  .settings-card__head {
    flex-wrap: wrap;
  }
  .schedule-new-btn {
    margin-left: 0;
  }
  .schedule-job {
    flex-wrap: wrap;
  }
  .schedule-job__actions {
    width: 100%;
    justify-content: flex-end;
  }
  .schedule-archive__item {
    flex-wrap: wrap;
  }
  .schedule-runs__tools {
    width: 100%;
  }
  .schedule-runs__filters {
    flex: 1;
  }
}
</style>
