<script setup lang="ts">
import { confirmAction } from '@/components/ConfirmDialog.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { SPEED_STEPS } from '@/utils/remote'
import Plyr from 'plyr'
import 'plyr/dist/plyr.css'
import type { VideoStream } from '@/types'
import { formatClock, qualityLabel } from '@/utils/format'
import {
  cycleSubtitleId,
  parseSubtitleText,
  type SubtitleCue,
  type SubtitleFormat,
} from '@/utils/subtitle'
import {
  deleteSkipRule,
  listSkipRules,
  removeSkipRules,
  resolveSkipRule,
  saveSkipRule,
  type SkipRule,
  type SkipScope,
  type SkipSource,
} from '@/utils/playbackRules'
import {
  LOOP_MODE_OPTIONS,
  loopModeIcon,
  loopModeLabel,
  seekStep,
  type LoopMode,
  type QueueDisplayEntry,
} from '@/utils/autoplay'
import { useToast } from '@/stores/toast'
import AppIcon from './AppIcon.vue'
import SmartImage from './SmartImage.vue'

/**
 * 播放器组件：
 * - Plyr 控件 + 清晰度切换（保留播放进度）+ 记住清晰度 / 音量 / 倍速
 * - 清晰度加载失败自动降级到下一档；全部失败时展示重试浮层
 * - 外挂字幕：本地 SRT / VTT / ASS / SSA 多文件加载 + 字幕链接加载 + 字号 / 颜色 / 底色 / 位置样式记忆
 * - 片头 / 片尾跳过：本片或本系列规则记忆、自动跳过、手动跳过、重看片头
 * - 键盘快捷键全套 + 快捷键帮助弹窗（Plyr 自带键盘处理关闭，统一由这里接管避免重复触发）
 */
const props = withDefaults(
  defineProps<{
    streams: VideoStream[]
    defaultQuality?: string
    poster?: string
    title?: string
    resumeTime?: number
    videoId?: string
    seriesTitle?: string
    hasPrev?: boolean
    hasNext?: boolean
    temporaryQueue?: boolean
    queueTitle?: string
    queuePosition?: string
    autoplayEnabled?: boolean
    loopMode?: LoopMode
    skipWatched?: boolean
    queueEntries?: QueueDisplayEntry[]
  }>(),
  {
    defaultQuality: '',
    poster: '',
    title: '',
    resumeTime: 0,
    videoId: '',
    seriesTitle: '',
    hasPrev: false,
    hasNext: false,
    queueTitle: '',
    queuePosition: '',
    autoplayEnabled: true,
    loopMode: 'sequential',
    skipWatched: false,
    queueEntries: () => [],
  },
)

const emit = defineEmits<{
  progress: [payload: { position: number; duration: number }]
  ended: []
  resumed: [position: number]
  fallback: [payload: { from: string; to: string }]
  prev: []
  next: []
  'update:autoplay': [value: boolean]
  'update:loopMode': [value: LoopMode]
  'update:skipWatched': [value: boolean]
  'select-queue': [videoId: string]
}>()

const toast = useToast()

const PREF_QUALITY = 'h1:quality'
const PREF_VOLUME = 'h1:volume'
const PREF_SEEK = 'h1:seek_seconds'
const PREF_SPEED = 'h1:speed'
const SUB_STYLE_KEY = 'h1:subtitle_style_v1'
const MAX_SUB_FILE_BYTES = 8 * 1024 * 1024
const MAX_SUB_FILES_PER_BATCH = 20

function readPref(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function writePref(key: string, value: string) {
  try {
    localStorage.setItem(key, value)
  } catch {
    /* 隐私模式等场景写入失败时忽略 */
  }
}

function initialQuality(): string {
  const preferred = readPref(PREF_QUALITY)
  if (preferred && props.streams.some((stream) => stream.quality === preferred)) return preferred
  return props.defaultQuality || props.streams[0]?.quality || ''
}

const videoEl = ref<HTMLVideoElement | null>(null)
const plyrContainer = ref<HTMLElement | null>(null)
const dockEl = ref<HTMLElement | null>(null)
const isCompact = ref(false)
const isFullscreen = ref(false)
const quality = ref(initialQuality())
const failed = ref(false)
const failedMessage = ref('')

let plyr: Plyr | null = null
let pendingResume: number | null = props.resumeTime > 0 ? props.resumeTime : null
let resumeChecked = false
let lastEmitAt = 0
let compactMedia: MediaQueryList | null = null

const currentStream = computed(
  () => props.streams.find((stream) => stream.quality === quality.value) || props.streams[0] || null,
)

const PLYR_I18N = {
  restart: '重播',
  rewind: '后退 {seektime} 秒',
  play: '播放',
  fastForward: '快进 {seektime} 秒',
  seek: '跳转',
  played: '已播放',
  buffered: '已缓冲',
  currentTime: '当前时间',
  duration: '总时长',
  volume: '音量',
  mute: '静音',
  unmute: '取消静音',
  enableCaptions: '开启字幕',
  disableCaptions: '关闭字幕',
  enterFullscreen: '全屏',
  exitFullscreen: '退出全屏',
  frameTitle: '播放器：{title}',
  captions: '字幕',
  settings: '设置',
  speed: '倍速',
  normal: '正常',
  quality: '清晰度',
  loop: '循环播放',
  start: '开始',
  end: '结束',
  all: '全部',
  reset: '重置',
  disabled: '关闭',
  enabled: '开启',
  advertisement: '广告',
}

/* ------------------------------- 内联提示（全屏内可见） ------------------------------- */
const noticeText = ref('')
let noticeTimer: number | null = null

function showNotice(text: string) {
  noticeText.value = text
  if (noticeTimer !== null) window.clearTimeout(noticeTimer)
  noticeTimer = window.setTimeout(() => {
    noticeText.value = ''
  }, 2200)
}

/* ------------------------------- 外挂字幕与样式 ------------------------------- */
type SubtitleSize = 'small' | 'normal' | 'large' | 'xlarge'
type SubtitleBg = 'none' | 'soft' | 'solid'

interface SubtitleStyle {
  size: SubtitleSize
  color: string
  background: SubtitleBg
  bottomOffset: number
  outline: boolean
}

interface LoadedSubtitle {
  id: string
  name: string
  format: SubtitleFormat
  cues: SubtitleCue[]
  origin: 'local' | 'url'
}

const SIZE_OPTIONS: Array<{ value: SubtitleSize; label: string; css: string }> = [
  { value: 'small', label: '小', css: 'clamp(12px, 1.2vw, 17px)' },
  { value: 'normal', label: '标准', css: 'clamp(15px, 1.6vw, 23px)' },
  { value: 'large', label: '大', css: 'clamp(19px, 2.1vw, 30px)' },
  { value: 'xlarge', label: '特大', css: 'clamp(22px, 2.6vw, 38px)' },
]
const COLOR_OPTIONS = [
  { value: '#ffffff', label: '白色' },
  { value: '#ffe45e', label: '黄色' },
  { value: '#6ee7ff', label: '青色' },
  { value: '#7ef29a', label: '绿色' },
  { value: '#ff9ecb', label: '粉色' },
]
const BG_OPTIONS: Array<{ value: SubtitleBg; label: string }> = [
  { value: 'none', label: '无底色' },
  { value: 'soft', label: '半透明底' },
  { value: 'solid', label: '深色底' },
]
const BG_COLOR: Record<SubtitleBg, string> = {
  none: 'transparent',
  soft: 'rgba(0, 0, 0, 0.46)',
  solid: 'rgba(0, 0, 0, 0.88)',
}
const OUTLINE_SHADOW =
  '-1px -1px 0 rgba(0,0,0,0.88), 1px -1px 0 rgba(0,0,0,0.88), -1px 1px 0 rgba(0,0,0,0.88), 1px 1px 0 rgba(0,0,0,0.88), 0 2px 8px rgba(0,0,0,0.7)'

function loadSubStyle(): SubtitleStyle {
  const fallback: SubtitleStyle = {
    size: 'normal',
    color: '#ffffff',
    background: 'soft',
    bottomOffset: 14,
    outline: true,
  }
  const raw = readPref(SUB_STYLE_KEY)
  if (!raw) return fallback
  try {
    const data = JSON.parse(raw)
    if (!data || typeof data !== 'object') return fallback
    const size = SIZE_OPTIONS.some((item) => item.value === data.size) ? data.size : fallback.size
    const color = COLOR_OPTIONS.some((item) => item.value === data.color) ? data.color : fallback.color
    const background = BG_OPTIONS.some((item) => item.value === data.background)
      ? data.background
      : fallback.background
    const offsetRaw = Number(data.bottomOffset)
    const bottomOffset = Number.isFinite(offsetRaw)
      ? Math.min(220, Math.max(0, Math.round(offsetRaw)))
      : fallback.bottomOffset
    const outline = typeof data.outline === 'boolean' ? data.outline : fallback.outline
    return { size, color, background, bottomOffset, outline }
  } catch {
    return fallback
  }
}

const subStyle = reactive<SubtitleStyle>(loadSubStyle())
watch(
  subStyle,
  (value) => writePref(SUB_STYLE_KEY, JSON.stringify(value)),
  { deep: true },
)

const subtitles = ref<LoadedSubtitle[]>([])
const activeSubtitleId = ref('')
const activeCueText = ref('')
const subPanelOpen = ref(false)
const subUrl = ref('')
const subBusy = ref(false)
const subUrlBusy = ref(false)
const subBoxRef = ref<HTMLElement | null>(null)
const subFileInput = ref<HTMLInputElement | null>(null)
let subSeq = 0
let subUid = 1

const activeSubtitle = computed(
  () => subtitles.value.find((item) => item.id === activeSubtitleId.value) || null,
)

const subtitleLayerStyle = computed(() => ({ bottom: `${52 + subStyle.bottomOffset}px` }))
const subtitleCueStyle = computed(() => {
  const size = SIZE_OPTIONS.find((item) => item.value === subStyle.size) || SIZE_OPTIONS[1]
  return {
    color: subStyle.color,
    fontSize: size.css,
    backgroundColor: BG_COLOR[subStyle.background],
    padding: subStyle.background === 'none' ? '2px 4px' : '4px 12px',
    borderRadius: subStyle.background === 'none' ? '0px' : '8px',
    textShadow: subStyle.outline ? OUTLINE_SHADOW : 'none',
  }
})

function syncSubtitleCue() {
  const video = videoEl.value
  const sub = activeSubtitle.value
  if (!video || !sub || failed.value) {
    if (activeCueText.value) activeCueText.value = ''
    return
  }
  const t = video.currentTime
  const cues = sub.cues
  let lo = 0
  let hi = cues.length - 1
  let found = -1
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    if (cues[mid].start <= t) {
      found = mid
      lo = mid + 1
    } else {
      hi = mid - 1
    }
  }
  const matches: string[] = []
  if (found >= 0) {
    for (let i = found; i >= 0 && i >= found - 8; i -= 1) {
      const cue = cues[i]
      if (cue.end <= t) continue
      matches.unshift(cue.text)
    }
  }
  const text = matches.join('\n')
  if (text !== activeCueText.value) activeCueText.value = text
}

function selectSubtitle(id: string, notify = true) {
  activeSubtitleId.value = id
  syncSubtitleCue()
  if (!notify) return
  const sub = activeSubtitle.value
  if (!sub) {
    showNotice('字幕已关闭')
  } else {
    const index = subtitles.value.findIndex((item) => item.id === sub.id)
    showNotice(`字幕：${sub.name}（${index + 1}/${subtitles.value.length}）`)
  }
}

function mergeLoadedSubs(items: LoadedSubtitle[]) {
  const next = [...subtitles.value]
  for (const item of items) {
    const existing = next.findIndex((s) => s.name === item.name && s.origin === item.origin)
    if (existing >= 0) next.splice(existing, 1, item)
    else next.push(item)
  }
  subtitles.value = next
  selectedSubs.value = []
  if (items[0]) selectSubtitle(items[0].id, false)
}

function triggerSubFileInput() {
  subFileInput.value?.click()
}

async function onSubFilesSelected(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files || []).slice(0, MAX_SUB_FILES_PER_BATCH)
  input.value = ''
  if (!files.length || subBusy.value) return
  subBusy.value = true
  const currentSeq = subSeq
  const loaded: LoadedSubtitle[] = []
  for (const file of files) {
    if (file.size > MAX_SUB_FILE_BYTES) {
      toast.error(`${file.name}：字幕文件过大（上限 8 MB）`)
      continue
    }
    try {
      const text = await file.text()
      const parsed = parseSubtitleText(text, file.name)
      loaded.push({
        id: `sub-${Date.now()}-${subUid++}`,
        name: file.name.replace(/\.(srt|vtt|ass|ssa|txt)$/i, ''),
        format: parsed.format,
        cues: parsed.cues,
        origin: 'local',
      })
    } catch (e) {
      toast.error(`${file.name}：${(e as Error).message || '字幕解析失败'}`)
    }
  }
  subBusy.value = false
  if (currentSeq !== subSeq || !loaded.length) return
  mergeLoadedSubs(loaded)
  showNotice(`已加载 ${loaded.length} 个字幕`)
}

async function loadSubtitleFromUrl() {
  if (subUrlBusy.value) return
  const url = subUrl.value.trim()
  if (!url) {
    toast.error('请填写字幕文件链接')
    return
  }
  if (!/^https?:\/\//i.test(url) && !url.startsWith('/')) {
    toast.error('字幕链接需以 http://、https:// 或 / 开头')
    return
  }
  subUrlBusy.value = true
  const currentSeq = subSeq
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), 15000)
  try {
    const resp = await fetch(url, { signal: controller.signal, credentials: 'omit' })
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
    const text = await resp.text()
    if (currentSeq !== subSeq) return
    const rawName = url.split('?')[0].split('/').pop() || 'subtitles.srt'
    let name = rawName
    try {
      name = decodeURIComponent(rawName)
    } catch {
      /* 保留原始名称 */
    }
    const displayName = name.replace(/\.(srt|vtt|ass|ssa|txt)$/i, '')
    const parsed = parseSubtitleText(text, name)
    mergeLoadedSubs([
      {
        id: `sub-${Date.now()}-${subUid++}`,
        name: displayName || 'URL 字幕',
        format: parsed.format,
        cues: parsed.cues,
        origin: 'url',
      },
    ])
    subUrl.value = ''
    showNotice(`已加载字幕：${displayName}`)
  } catch (e) {
    if (currentSeq !== subSeq) return
    const isTimeout = (e as Error).name === 'AbortError'
    const detail = (e as Error).message || String(e)
    toast.error(
      isTimeout
        ? '字幕链接加载超时（15 秒），请检查地址或改用本地文件'
        : `字幕链接加载失败（跨域受限时请下载后用本地文件加载）：${detail}`,
    )
  } finally {
    window.clearTimeout(timer)
    if (currentSeq === subSeq) subUrlBusy.value = false
  }
}

const selectedSubs = ref<string[]>([])

function removeSubtitles(ids: string[]) {
  subtitles.value = subtitles.value.filter((item) => !ids.includes(item.id))
  selectedSubs.value = selectedSubs.value.filter((id) => !ids.includes(id))
  if (ids.includes(activeSubtitleId.value)) {
    activeSubtitleId.value = ''
    showNotice('字幕已关闭')
  }
  syncSubtitleCue()
}

function cycleSubtitles() {
  const ids = subtitles.value.map((item) => item.id)
  if (!ids.length) {
    subPanelOpen.value = true
    skipPanelOpen.value = false
    toast.info('尚未加载字幕，请在字幕面板中选择本地字幕文件')
    return
  }
  selectSubtitle(cycleSubtitleId(activeSubtitleId.value, ids), true)
}

/* ------------------------------- 片头 / 片尾跳过 ------------------------------- */
const skipPanelOpen = ref(false)
const skipBoxRef = ref<HTMLElement | null>(null)
const skipRule = ref<SkipRule | null>(null)
const skipSource = ref<SkipSource>('none')
const skipForm = reactive({
  scope: 'video' as SkipScope,
  introEnd: 90,
  outroOffset: 60,
  autoIntro: true,
  autoOutro: true,
})
const introHandled = ref(false)
const outroHandled = ref(false)
const currentPosition = ref(0)
const currentDuration = ref(0)

const INTRO_PRESETS = [30, 60, 90, 120]
const OUTRO_PRESETS = [30, 60, 90]

const effectiveVideoKey = computed(() => (props.videoId || props.title || 'unknown').trim())
const hasSeries = computed(() => Boolean(props.seriesTitle.trim()))

const skipRuleActive = computed(() =>
  Boolean(skipRule.value && (skipRule.value.introEnd >= 2 || skipRule.value.outroOffset >= 2)),
)

const skipRuleStatusText = computed(() => {
  const rule = skipRule.value
  if (!rule) return '尚未设置跳过规则'
  const scopeText =
    skipSource.value === 'series' ? '继承自本系列' : skipSource.value === 'video' ? '本片自定义' : '尚未设置'
  const parts: string[] = []
  if (rule.introEnd >= 2) parts.push(`片头 ${rule.introEnd}s（${rule.autoIntro ? '自动' : '手动'}）`)
  if (rule.outroOffset >= 2) parts.push(`片尾提前 ${rule.outroOffset}s（${rule.autoOutro ? '自动' : '手动'}）`)
  return `${scopeText}：${parts.length ? parts.join('，') : '规则已保存（未设时长）'}`
})

const showManualSkipIntro = computed(() => {
  const rule = skipRule.value
  if (!rule || rule.introEnd < 2 || rule.autoIntro || !currentDuration.value) return false
  const limit = Math.min(rule.introEnd, Math.max(0, currentDuration.value - 1))
  return currentPosition.value < limit - 0.5
})

const showManualSkipOutro = computed(() => {
  const rule = skipRule.value
  if (!rule || rule.outroOffset < 2 || rule.autoOutro || !currentDuration.value || outroHandled.value) return false
  const remaining = currentDuration.value - currentPosition.value
  return remaining <= rule.outroOffset && remaining > 1 && currentPosition.value > currentDuration.value * 0.2
})

function refreshSkipRule() {
  const resolved = resolveSkipRule(effectiveVideoKey.value, props.seriesTitle)
  skipRule.value = resolved.rule
  skipSource.value = resolved.source
}

function syncSkipFormFromRule() {
  const rule = skipRule.value
  skipForm.scope = skipSource.value === 'series' ? 'series' : 'video'
  skipForm.introEnd = rule ? rule.introEnd : 90
  skipForm.outroOffset = rule ? rule.outroOffset : 60
  skipForm.autoIntro = rule ? rule.autoIntro : true
  skipForm.autoOutro = rule ? rule.autoOutro : true
}

function saveSkip() {
  const scope = skipForm.scope
  if (scope === 'series' && !hasSeries.value) {
    toast.error('当前作品没有系列信息，无法按系列保存')
    return
  }
  const scopeLabel = scope === 'series' ? '本系列' : '本片'
  const saved = saveSkipRule(scope, effectiveVideoKey.value, props.seriesTitle, {
    introEnd: skipForm.introEnd,
    outroOffset: skipForm.outroOffset,
    autoIntro: skipForm.autoIntro,
    autoOutro: skipForm.autoOutro,
  })
  if (!saved) {
    toast.error('跳过规则保存失败，请检查浏览器存储权限')
    return
  }
  introHandled.value = false
  outroHandled.value = false
  refreshSkipRule()
  skipPanelOpen.value = false
  toast.success(`跳过规则已保存（${scopeLabel}）`)
  showNotice('片头片尾跳过规则已生效')
}

function clearSkipScope() {
  const scope = skipForm.scope
  if (!deleteSkipRule(scope, effectiveVideoKey.value, props.seriesTitle)) {
    toast.error('跳过规则保存失败，请检查浏览器存储权限')
    return
  }
  savedRules.value = listSkipRules()
  selectedRules.value = []
  introHandled.value = false
  outroHandled.value = false
  refreshSkipRule()
  syncSkipFormFromRule()
  toast.info(`已清除${scope === 'series' ? '本系列' : '本片'}跳过规则`)
}

const savedRules = ref<ReturnType<typeof listSkipRules>>([])
const selectedRules = ref<string[]>([])

async function deleteSelectedRules() {
  if (!selectedRules.value.length || !(await confirmAction('确定删除所选跳过规则？'))) return
  if (!removeSkipRules(selectedRules.value)) {
    toast.error('跳过规则保存失败，请检查浏览器存储权限')
    return
  }
  savedRules.value = listSkipRules()
  selectedRules.value = []
  introHandled.value = false
  outroHandled.value = false
  refreshSkipRule()
  syncSkipFormFromRule()
}

function useCurrentAsIntro() {
  const video = videoEl.value
  if (!video) return
  const seconds = Math.round(video.currentTime)
  if (seconds < 2) {
    toast.info('请先播放到片头结束位置再点「取当前进度」，或直接输入秒数')
    return
  }
  skipForm.introEnd = seconds
  skipForm.autoIntro = true
  toast.info(`片头结束位置已设为 ${formatClock(seconds)}，点「保存规则」生效`)
}

function useCurrentAsOutro() {
  const video = videoEl.value
  if (!video || !Number.isFinite(video.duration) || video.duration <= 0) {
    toast.info('视频时长尚未加载，请稍后重试')
    return
  }
  const remaining = Math.round(video.duration - video.currentTime)
  if (remaining < 2) {
    toast.info('当前已在视频结尾附近，无法设置片尾剩余秒数')
    return
  }
  skipForm.outroOffset = remaining
  skipForm.autoOutro = true
  toast.info(`片尾提前量已设为 ${remaining} 秒，点「保存规则」生效`)
}

function skipIntroNow() {
  const rule = skipRule.value
  if (!rule || rule.introEnd < 2) return
  const duration = currentDuration.value || videoEl.value?.duration || 0
  const target = Math.min(rule.introEnd, Math.max(0, duration - 0.5))
  introHandled.value = true
  seekTo(target)
  play()
  showNotice(`已跳过片头 → ${formatClock(target)}`)
}

function skipOutroNow() {
  const video = videoEl.value
  if (!video || !Number.isFinite(video.duration)) return
  outroHandled.value = true
  video.currentTime = Math.max(0, video.duration - 0.04)
  currentPosition.value = video.currentTime
  showNotice('已跳过片尾，即将播放结束')
}

function replayIntro() {
  introHandled.value = true
  outroHandled.value = false
  seekTo(0)
  play()
  skipPanelOpen.value = false
  showNotice('重看片头（本次播放不再自动跳过片头）')
}

function checkSkipRules() {
  const video = videoEl.value
  if (!video || video.paused || video.ended || video.seeking) return
  const rule = skipRule.value
  if (!rule) return
  const duration = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 0
  if (!duration) return
  const pos = video.currentTime

  if (rule.autoIntro && rule.introEnd >= 2 && !introHandled.value) {
    const target = Math.min(rule.introEnd, Math.max(0, duration - 0.5))
    if (target >= 2 && pos < target - 0.2) {
      introHandled.value = true
      video.currentTime = target
      currentPosition.value = target
      syncSubtitleCue()
      emit('progress', { position: target, duration })
      showNotice(`已自动跳过片头 → ${formatClock(target)}`)
    } else if (pos >= target - 0.2) {
      introHandled.value = true
    }
  }

  if (rule.autoOutro && rule.outroOffset >= 2 && !outroHandled.value && duration >= 5) {
    const remaining = duration - pos
    if (remaining <= rule.outroOffset && remaining > 0.5) {
      outroHandled.value = true
      showNotice('已自动跳过片尾')
      video.currentTime = Math.max(0, duration - 0.05)
    }
  }
}

/* ------------------------------- 连播设置与队列面板 ------------------------------- */
const queuePanelOpen = ref(false)
const queueBoxRef = ref<HTMLElement | null>(null)
const queueListRef = ref<HTMLElement | null>(null)

const currentLoopDesc = computed(() => {
  if (!props.autoplayEnabled) return '自动连播已关闭：播完后停留在当前页，可手动点击播放下一部'
  return LOOP_MODE_OPTIONS.find((item) => item.value === props.loopMode)?.desc || ''
})

async function scrollCurrentQueueIntoView() {
  await nextTick()
  const box = queueListRef.value
  const active = box?.querySelector<HTMLElement>('.player-queue-item.is-current')
  active?.scrollIntoView({ block: 'nearest' })
}

function toggleQueuePanel(force?: boolean) {
  const next = force ?? !queuePanelOpen.value
  if (next) {
    subPanelOpen.value = false
    skipPanelOpen.value = false
    showShortcuts.value = false
  }
  queuePanelOpen.value = next
  if (next) void scrollCurrentQueueIntoView()
}

function goPrev() {
  if (props.hasPrev) emit('prev')
  else showNotice('已是第一部')
}

function goNext() {
  if (props.hasNext) emit('next')
  else showNotice('已是最后一部')
}

function onQueueAutoplayChange(event: Event) {
  emit('update:autoplay', (event.target as HTMLInputElement).checked)
}

function onQueueSkipWatchedChange(event: Event) {
  emit('update:skipWatched', (event.target as HTMLInputElement).checked)
}

function selectQueueEntry(id: string) {
  queuePanelOpen.value = false
  if (id && id !== props.videoId) emit('select-queue', id)
  else if (id === props.videoId) showNotice('当前正在播放这部作品')
}

/* ------------------------------- 面板与快捷键 ------------------------------- */
const showShortcuts = ref(false)
const shortcutCloseRef = ref<HTMLButtonElement | null>(null)

const hasOpenPanel = computed(() => subPanelOpen.value || skipPanelOpen.value || queuePanelOpen.value)

const popoverTarget = computed<HTMLElement | string>(() => {
  if (isFullscreen.value && plyrContainer.value) return plyrContainer.value
  if (isCompact.value && dockEl.value) return dockEl.value
  return plyrContainer.value || 'body'
})
const popoverDocked = computed(() => !isFullscreen.value && isCompact.value)
const modalTarget = computed<HTMLElement | string>(() =>
  isFullscreen.value && plyrContainer.value ? plyrContainer.value : 'body',
)
const modalInline = computed(() => isFullscreen.value)

const seekSeconds = ref(seekStep(readPref(PREF_SEEK)))

function changeSeekStep(event: Event) {
  const field = event.target as HTMLInputElement
  if (field.validity.valid) {
    seekSeconds.value = seekStep(field.valueAsNumber)
    writePref(PREF_SEEK, String(seekSeconds.value))
  }
  field.value = String(seekSeconds.value)
}

const shortcutGroups = computed(() => [
  {
    title: '播放与切集',
    items: [
      { keys: ['Space', 'K'], label: '播放 / 暂停' },
      { keys: ['J', '←'], label: `快退 ${seekSeconds.value} 秒` },
      { keys: ['L', '→'], label: `快进 ${seekSeconds.value} 秒` },
      { keys: ['0', '…', '9'], label: '跳转到 0%–90% 进度' },
      { keys: [',', '.'], label: '前后微调 0.1 秒（精细定位）' },
      { keys: ['M'], label: '静音 / 取消静音' },
      { keys: ['↑', '↓'], label: '音量减小 / 增大 5%' },
      { keys: ['F'], label: '进入 / 退出全屏' },
      { keys: ['N'], label: '下一集 / 下一部（不跳过已看完）' },
      { keys: ['P'], label: '上一集 / 上一部' },
    ],
  },
  {
    title: '字幕、跳过与连播',
    items: [
      { keys: ['C'], label: '循环切换字幕（关闭 / 各字幕轨）' },
      { keys: ['S'], label: '打开 / 关闭字幕面板' },
      { keys: ['[', ']'], label: '降低 / 提高倍速（也支持 - / =）' },
      { keys: ['I'], label: '步长与片头片尾跳过' },
      { keys: ['U'], label: '打开连播设置与播放队列' },
      { keys: ['?', 'H'], label: '打开 / 关闭快捷键说明' },
      { keys: ['Esc'], label: '关闭面板或快捷键说明' },
    ],
  },
])

function closePanels() {
  subPanelOpen.value = false
  skipPanelOpen.value = false
  queuePanelOpen.value = false
}

function toggleSubPanel(force?: boolean) {
  const next = force ?? !subPanelOpen.value
  if (next) {
    skipPanelOpen.value = false
    queuePanelOpen.value = false
  }
  subPanelOpen.value = next
}

function toggleSkipPanel(force?: boolean) {
  const next = force ?? !skipPanelOpen.value
  if (next) {
    if (!skipPanelOpen.value) {
      savedRules.value = listSkipRules()
      selectedRules.value = []
      refreshSkipRule()
      syncSkipFormFromRule()
    }
    subPanelOpen.value = false
    queuePanelOpen.value = false
  }
  skipPanelOpen.value = next
}

async function toggleShortcuts(force?: boolean) {
  const next = force ?? !showShortcuts.value
  if (next) closePanels()
  showShortcuts.value = next
  if (next) {
    await nextTick()
    shortcutCloseRef.value?.focus()
  }
}

type PanelName = 'subtitle' | 'skip' | 'queue' | 'shortcuts'

function openPanel(panel: PanelName) {
  if (panel === 'subtitle') toggleSubPanel(true)
  else if (panel === 'skip') toggleSkipPanel(true)
  else if (panel === 'queue') toggleQueuePanel(true)
  else void toggleShortcuts(true)
}

function togglePanel(panel: PanelName) {
  if (panel === 'subtitle') toggleSubPanel()
  else if (panel === 'skip') toggleSkipPanel()
  else if (panel === 'queue') toggleQueuePanel()
  else void toggleShortcuts()
}


function stepSpeed(direction: 1 | -1) {
  const video = videoEl.value
  if (!video) return
  const current = video.playbackRate || 1
  let index = 0
  let best = Infinity
  SPEED_STEPS.forEach((speed, i) => {
    const diff = Math.abs(speed - current)
    if (diff < best) {
      best = diff
      index = i
    }
  })
  const next = SPEED_STEPS[Math.min(SPEED_STEPS.length - 1, Math.max(0, index + direction))]
  try {
    video.playbackRate = next
  } catch {
    /* ignore */
  }
  showNotice(`倍速 ${next}x`)
}

function changeVolume(delta: number) {
  const video = videoEl.value
  if (!video) return
  video.muted = false
  video.volume = Math.min(1, Math.max(0, Math.round((video.volume + delta) * 100) / 100))
  showNotice(`音量 ${Math.round(video.volume * 100)}%`)
}

function toggleMute() {
  const video = videoEl.value
  if (!video) return
  video.muted = !video.muted
  showNotice(video.muted ? '已静音' : '已取消静音')
}

function seekBy(delta: number, silent = false) {
  const video = videoEl.value
  if (!video) return
  const duration = Number.isFinite(video.duration) ? video.duration : Infinity
  const next = Math.min(Math.max(0, video.currentTime + delta), duration)
  video.currentTime = next
  currentPosition.value = next
  syncSubtitleCue()
  emit('progress', { position: next, duration: Number.isFinite(duration) ? duration : 0 })
  if (!silent) showNotice(`${delta > 0 ? '快进' : '快退'} ${Math.abs(delta)} 秒`)
}

function jumpPercent(fraction: number) {
  const video = videoEl.value
  if (!video || !Number.isFinite(video.duration)) return
  video.currentTime = video.duration * fraction
  currentPosition.value = video.currentTime
  syncSubtitleCue()
  emit('progress', { position: video.currentTime, duration: video.duration })
  showNotice(`跳转到 ${Math.round(fraction * 100)}%`)
}

function togglePlayPause() {
  const video = videoEl.value
  if (!video) return
  if (video.paused || video.ended) play()
  else video.pause()
}

function toggleFullscreen() {
  try {
    if (plyr) plyr.fullscreen.toggle()
  } catch {
    /* 部分环境不支持全屏 API 时静默 */
  }
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!target || !(target instanceof HTMLElement)) return false
  if (target.isContentEditable || target.closest('[contenteditable="true"]')) return true
  const tag = target.tagName
  if (tag === 'TEXTAREA' || tag === 'SELECT') return true
  if (tag === 'INPUT') {
    const type = (target as HTMLInputElement).type.toLowerCase()
    return !['checkbox', 'radio', 'button', 'range', 'submit'].includes(type)
  }
  return false
}

function onKeydown(event: KeyboardEvent) {
  if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return
  if (event.key !== 'Escape' && isEditableTarget(event.target)) return
  if (event.key === ' ' && event.target instanceof Element && event.target.closest('button, a, input')) return

  const key = event.key
  const lower = key.toLowerCase()

  if (showShortcuts.value) {
    if (key === 'Escape' || lower === 'h' || key === '?') {
      event.preventDefault()
      void toggleShortcuts(false)
    }
    return
  }

  if (key === 'Escape') {
    if (hasOpenPanel.value) {
      event.preventDefault()
      closePanels()
    } else if (isFullscreen.value) {
      plyr?.fullscreen.exit()
    }
    return
  }

  const video = videoEl.value
  if (!video) return

  if (key === ' ' || lower === 'k') {
    event.preventDefault()
    togglePlayPause()
  } else if (lower === 'j' || key === 'ArrowLeft') {
    event.preventDefault()
    seekBy(-seekSeconds.value)
  } else if (lower === 'l' || key === 'ArrowRight') {
    event.preventDefault()
    seekBy(seekSeconds.value)
  } else if (key === ',' || key === '.') {
    event.preventDefault()
    seekBy(key === '.' ? 0.1 : -0.1, true)
  } else if (/^[0-9]$/.test(key)) {
    event.preventDefault()
    jumpPercent(Number(key) / 10)
  } else if (lower === 'm') {
    event.preventDefault()
    toggleMute()
  } else if (key === 'ArrowUp') {
    event.preventDefault()
    changeVolume(0.05)
  } else if (key === 'ArrowDown') {
    event.preventDefault()
    changeVolume(-0.05)
  } else if (lower === 'f') {
    event.preventDefault()
    toggleFullscreen()
  } else if (lower === 'c') {
    event.preventDefault()
    cycleSubtitles()
  } else if (lower === 's') {
    event.preventDefault()
    toggleSubPanel()
  } else if (lower === 'i') {
    event.preventDefault()
    toggleSkipPanel()
  } else if (key === '[' || key === '-' || lower === '【') {
    event.preventDefault()
    stepSpeed(-1)
  } else if (key === ']' || key === '=' || key === '+' || lower === '】') {
    event.preventDefault()
    stepSpeed(1)
  } else if (key === '?' || lower === 'h') {
    event.preventDefault()
    void toggleShortcuts()
  } else if (lower === 'n') {
    event.preventDefault()
    goNext()
  } else if (lower === 'p') {
    event.preventDefault()
    goPrev()
  } else if (lower === 'u') {
    event.preventDefault()
    toggleQueuePanel()
  }
}

function onDocumentClick(event: MouseEvent) {
  const target = event.target as Node
  if (subPanelOpen.value) {
    const box = subBoxRef.value
    if (box && !box.contains(target)) subPanelOpen.value = false
  }
  if (skipPanelOpen.value) {
    const box = skipBoxRef.value
    if (box && !box.contains(target)) skipPanelOpen.value = false
  }
  if (queuePanelOpen.value) {
    const box = queueBoxRef.value
    if (box && !box.contains(target)) queuePanelOpen.value = false
  }
}

/* ------------------------------- 基础媒体事件 ------------------------------- */
function applyPrefs(video: HTMLVideoElement) {
  const volumeRaw = readPref(PREF_VOLUME)
  if (volumeRaw !== null) {
    const volume = Number(volumeRaw)
    if (Number.isFinite(volume)) video.volume = Math.min(1, Math.max(0, volume))
  }
  const speedRaw = readPref(PREF_SPEED)
  if (speedRaw !== null) {
    const speed = Number(speedRaw)
    if (Number.isFinite(speed) && speed >= 0.5 && speed <= 3) {
      try {
        video.playbackRate = speed
      } catch {
        /* ignore */
      }
    }
  }
}

function handleLoadedMetadata() {
  const video = videoEl.value
  if (!video) return
  currentDuration.value = Number.isFinite(video.duration) ? video.duration : 0
  currentPosition.value = video.currentTime || 0
  if (!resumeChecked) {
    resumeChecked = true
    const target = pendingResume
    pendingResume = null
    if (target && target >= 5) {
      const duration = video.duration
      if (Number.isFinite(duration) && duration > 0 && target < duration - 5) {
        try {
          video.currentTime = target
          emit('resumed', target)
        } catch {
          /* 个别浏览器在元数据未就绪时不允许设置进度，忽略即可 */
        }
      }
    }
  }
  syncSubtitleCue()
}

function handleTimeUpdate() {
  const video = videoEl.value
  if (!video) return
  currentPosition.value = video.currentTime || 0
  currentDuration.value = Number.isFinite(video.duration) ? video.duration : 0
  syncSubtitleCue()
  checkSkipRules()
  // 忽略未播放且仍在 0 秒处的初始 timeupdate，避免打开页面就把「已看完」重置成未看
  if (video.paused && video.currentTime <= 0.01) return
  const now = Date.now()
  if (now - lastEmitAt < 1000) return
  lastEmitAt = now
  emit('progress', { position: video.currentTime, duration: currentDuration.value })
}

function handleSeeked() {
  const video = videoEl.value
  if (!video) return
  currentPosition.value = video.currentTime || 0
  syncSubtitleCue()
}

function handleEnded() {
  const video = videoEl.value
  if (!video) return
  emit('progress', { position: video.duration || 0, duration: video.duration || 0 })
  emit('ended')
}

function handlePlaying() {
  failed.value = false
}

function handleVolumeChange() {
  const video = videoEl.value
  if (video) writePref(PREF_VOLUME, video.volume.toFixed(2))
}

function handleRateChange() {
  const video = videoEl.value
  if (video) writePref(PREF_SPEED, String(video.playbackRate))
}

function handleError() {
  const video = videoEl.value
  if (!video || !video.getAttribute('src')) return
  // 按清晰度从高到低的顺序自动降级到下一档
  const index = props.streams.findIndex((stream) => stream.quality === quality.value)
  const next = index >= 0 ? props.streams[index + 1] : undefined
  if (next) {
    const from = quality.value
    emit('fallback', { from, to: next.quality })
    switchQuality(next.quality, false)
    return
  }
  failed.value = true
  failedMessage.value = '视频源加载失败，可能是该清晰度暂不可用或网络中断。'
}

onMounted(() => {
  dockEl.value = document.getElementById('player-panel-dock')
  compactMedia = window.matchMedia('(max-width: 760px)')
  isCompact.value = compactMedia.matches
  compactMedia.addEventListener('change', onCompactChange)
  refreshSkipRule()

  const video = videoEl.value
  if (!video) return
  video.src = currentStream.value?.play_url || ''
  video.addEventListener('loadedmetadata', handleLoadedMetadata)
  video.addEventListener('timeupdate', handleTimeUpdate)
  video.addEventListener('seeked', handleSeeked)
  video.addEventListener('ended', handleEnded)
  video.addEventListener('playing', handlePlaying)
  video.addEventListener('volumechange', handleVolumeChange)
  video.addEventListener('ratechange', handleRateChange)
  video.addEventListener('error', handleError)

  plyr = new Plyr(video, {
    iconUrl: new URL('../../node_modules/plyr/dist/plyr.svg', import.meta.url).href,
    controls: ['play-large', 'play', 'progress', 'current-time', 'duration', 'mute', 'volume', 'settings', 'fullscreen'],
    settings: ['speed'],
    seekTime: seekSeconds.value,
    fullscreen: { container: '.video-stage' },
    speed: { selected: 1, options: SPEED_STEPS },
    keyboard: { focused: false, global: false },
    tooltips: { controls: true, seek: true },
    i18n: PLYR_I18N,
  })
  plyrContainer.value = plyr.elements.container || null
  isFullscreen.value = plyr.fullscreen.active
  plyr.on('enterfullscreen', () => {
    isFullscreen.value = true
  })
  plyr.on('exitfullscreen', () => {
    isFullscreen.value = false
  })
  applyPrefs(video)

  window.addEventListener('keydown', onKeydown)
  document.addEventListener('click', onDocumentClick)
})

function onCompactChange(event: MediaQueryListEvent) {
  isCompact.value = event.matches
}

onBeforeUnmount(() => {
  subSeq += 1
  window.removeEventListener('keydown', onKeydown)
  document.removeEventListener('click', onDocumentClick)
  compactMedia?.removeEventListener('change', onCompactChange)
  compactMedia = null
  if (noticeTimer !== null) window.clearTimeout(noticeTimer)
  const video = videoEl.value
  if (video) {
    video.removeEventListener('loadedmetadata', handleLoadedMetadata)
    video.removeEventListener('timeupdate', handleTimeUpdate)
    video.removeEventListener('seeked', handleSeeked)
    video.removeEventListener('ended', handleEnded)
    video.removeEventListener('playing', handlePlaying)
    video.removeEventListener('volumechange', handleVolumeChange)
    video.removeEventListener('ratechange', handleRateChange)
    video.removeEventListener('error', handleError)
    video.pause()
    video.removeAttribute('src')
    video.load()
  }
  plyr?.destroy()
  plyr = null
  plyrContainer.value = null
})

watch(
  () => [props.videoId, props.seriesTitle],
  () => {
    subSeq += 1
    subtitles.value = []
    activeSubtitleId.value = ''
    activeCueText.value = ''
    subUrl.value = ''
    closePanels()
    showShortcuts.value = false
    introHandled.value = false
    outroHandled.value = false
    refreshSkipRule()
  },
)

function switchQuality(next: string, persist = true) {
  const video = videoEl.value
  if (!video || next === quality.value) return
  const stream = props.streams.find((item) => item.quality === next)
  if (!stream) return
  const position = Number.isFinite(video.currentTime) ? video.currentTime : 0
  const wasPlaying = !video.paused && !video.ended
  quality.value = next
  failed.value = false
  if (persist) writePref(PREF_QUALITY, next)
  resumeChecked = true // 切换清晰度不再触发续播逻辑
  video.src = stream.play_url
  video.load()
  const restore = () => {
    video.removeEventListener('loadedmetadata', restore)
    if (position > 0 && Number.isFinite(video.duration)) {
      video.currentTime = Math.min(position, Math.max(video.duration - 0.5, 0))
    }
    if (wasPlaying) video.play().catch(() => undefined)
    syncSubtitleCue()
  }
  video.addEventListener('loadedmetadata', restore)
}

function retry() {
  const video = videoEl.value
  const stream = currentStream.value
  if (!video || !stream) return
  const position = Number.isFinite(video.currentTime) ? video.currentTime : 0
  failed.value = false
  failedMessage.value = ''
  video.src = stream.play_url
  video.load()
  const restore = () => {
    video.removeEventListener('loadedmetadata', restore)
    if (position > 0 && Number.isFinite(video.duration)) {
      video.currentTime = Math.min(position, Math.max(video.duration - 0.5, 0))
    }
    video.play().catch(() => undefined)
  }
  video.addEventListener('loadedmetadata', restore)
}

function seekTo(seconds: number) {
  const video = videoEl.value
  if (!video) return
  const target = Math.max(0, seconds)
  if (Number.isFinite(video.duration)) {
    video.currentTime = Math.min(target, video.duration)
  } else {
    video.currentTime = target
  }
  currentPosition.value = video.currentTime
  syncSubtitleCue()
}

function play() {
  videoEl.value?.play().catch(() => undefined)
}

function notify(text: string) {
  showNotice(text)
}

function getCurrentTime(): number {
  const video = videoEl.value
  return video && Number.isFinite(video.currentTime) ? video.currentTime : 0
}

defineExpose({
  videoEl,
  switchQuality,
  seekTo,
  play,
  retry,
  notify,
  getCurrentTime,
  openPanel,
  togglePanel,
  quality,
})
</script>

<template>
  <div class="player-shell">
    <video
      ref="videoEl"
      class="player-video"
      :poster="poster || undefined"
      playsinline
      controls
      preload="metadata"
    ></video>

    <!-- 全屏可见的播放器内覆盖层：清晰度、工具按钮、字幕画面、跳过按钮、内联提示 -->
    <Teleport :to="plyrContainer || 'body'" :disabled="!plyrContainer">
      <template v-if="!failed">
        <div v-if="streams.length > 1" class="player-quality">
          <button
            v-for="stream in streams"
            :key="stream.quality"
            type="button"
            class="player-quality__btn"
            :class="{ 'is-active': stream.quality === quality }"
            @click="switchQuality(stream.quality)"
          >
            {{ qualityLabel(stream.quality) }}
          </button>
        </div>
        <div class="player-tools">
          <div class="player-tool-box">
            <button
              type="button"
              class="player-tool-btn"
              :class="{ 'is-active': subPanelOpen || Boolean(activeSubtitleId) }"
              title="字幕与样式（快捷键 S）"
              @click.stop="toggleSubPanel()"
            >
              <AppIcon name="subtitles" :size="15" />
              <span class="player-tool-btn__text">字幕</span>
              <i v-if="activeSubtitleId" class="player-tool-dot" aria-hidden="true"></i>
            </button>
          </div>
          <div class="player-tool-box">
            <button
              type="button"
              class="player-tool-btn"
              :class="{ 'is-active': skipPanelOpen || skipRuleActive }"
              title="步长与片头片尾跳过（快捷键 I）"
              @click.stop="toggleSkipPanel()"
            >
              <AppIcon name="skip-forward" :size="15" />
              <span class="player-tool-btn__text">跳过</span>
              <i v-if="skipRuleActive" class="player-tool-dot" aria-hidden="true"></i>
            </button>
          </div>
          <div class="player-tool-box">
            <button
              type="button"
              class="player-tool-btn"
              :class="{ 'is-active': queuePanelOpen || loopMode !== 'sequential' || !autoplayEnabled }"
              title="连播设置与播放队列（快捷键 U）"
              aria-label="连播设置与播放队列"
              @click.stop="toggleQueuePanel()"
            >
              <AppIcon :name="autoplayEnabled ? loopModeIcon(loopMode) : 'pause'" :size="15" />
              <span class="player-tool-btn__text">连播</span>
              <i v-if="loopMode !== 'sequential' || skipWatched" class="player-tool-dot" aria-hidden="true"></i>
            </button>
          </div>
          <button
            type="button"
            class="player-tool-btn player-tool-btn--icon"
            title="键盘快捷键（? 或 H）"
            aria-label="键盘快捷键"
            @click.stop="void toggleShortcuts()"
          >
            <AppIcon name="keyboard" :size="15" />
          </button>
        </div>

        <button
          v-if="hasPrev"
          type="button"
          class="player-side-nav player-side-nav--prev"
          title="上一部（快捷键 P）"
          aria-label="上一部"
          @click.stop="goPrev"
        >
          <AppIcon name="skip-back" :size="19" />
        </button>
        <button
          v-if="hasNext"
          type="button"
          class="player-side-nav player-side-nav--next"
          title="下一部（快捷键 N）"
          aria-label="下一部"
          @click.stop="goNext"
        >
          <AppIcon name="skip-forward" :size="19" />
        </button>

        <div v-if="activeCueText && activeSubtitleId" class="player-sub-layer" :style="subtitleLayerStyle">
          <div class="player-sub-cue" :style="subtitleCueStyle">{{ activeCueText }}</div>
        </div>

        <button
          v-if="showManualSkipIntro"
          type="button"
          class="player-skip-pill player-skip-pill--intro"
          @click.stop="skipIntroNow"
        >
          <AppIcon name="skip-forward" :size="14" />跳过片头
        </button>
        <button
          v-if="showManualSkipOutro"
          type="button"
          class="player-skip-pill player-skip-pill--outro"
          @click.stop="skipOutroNow"
        >
          <AppIcon name="skip-forward" :size="14" />跳过片尾
        </button>

        <transition name="fade">
          <div v-if="noticeText" class="player-inline-notice" role="status">{{ noticeText }}</div>
        </transition>
      </template>
    </Teleport>

    <!-- 面板：桌面全屏内 / 桌面悬浮在播放器内 / 窄屏放入页面停靠区 -->
    <Teleport :to="popoverTarget" :disabled="!popoverTarget">
      <div
        v-if="subPanelOpen && !failed"
        ref="subBoxRef"
        class="player-popover"
        :class="popoverDocked ? 'is-docked' : 'is-overlay'"
        role="dialog"
        aria-label="字幕与样式设置"
        @click.stop
      >
        <div class="player-popover__head">
          <strong><AppIcon name="subtitles" :size="15" />字幕与样式</strong>
          <button type="button" class="player-popover__close" aria-label="关闭字幕面板" @click="toggleSubPanel(false)">
            <AppIcon name="x" :size="15" />
          </button>
        </div>

        <div v-if="subtitles.length > 1" class="player-popover__row">
          <button class="player-chip" @click="selectedSubs = subtitles.map((s) => s.id)">全选字幕</button>
          <button class="player-chip" :disabled="!selectedSubs.length" @click="removeSubtitles(selectedSubs)">
            移除所选字幕 ({{ selectedSubs.length }})
          </button>
        </div>
        <div class="player-sub-list">
          <button
            type="button"
            class="player-sub-item"
            :class="{ 'is-active': !activeSubtitleId }"
            @click="selectSubtitle('', true)"
          >
            <AppIcon :name="!activeSubtitleId ? 'check' : 'eye-off'" :size="14" />
            <span class="player-sub-item__name">关闭字幕</span>
          </button>
          <div v-for="item in subtitles" :key="item.id" class="player-sub-item-wrap">
            <input v-if="subtitles.length > 1" v-model="selectedSubs" type="checkbox" :value="item.id" :aria-label="item.name" @keydown.stop />
            <button
              type="button"
              class="player-sub-item"
              :class="{ 'is-active': item.id === activeSubtitleId }"
              :title="item.name"
              @click="selectSubtitle(item.id, true)"
            >
              <AppIcon :name="item.id === activeSubtitleId ? 'check' : 'subtitles'" :size="14" />
              <span class="player-sub-item__name">{{ item.name }}</span>
              <span class="player-sub-item__meta">{{ item.format }} · {{ item.cues.length }} 条</span>
            </button>
            <button
              type="button"
              class="player-sub-item-remove"
              :aria-label="'移除字幕 ' + item.name"
              :title="'移除字幕 ' + item.name"
              @click="removeSubtitles([item.id])"
            >
              <AppIcon name="x" :size="13" />
            </button>
          </div>
        </div>

        <input
          ref="subFileInput"
          class="player-sub-file-input"
          type="file"
          accept=".srt,.vtt,.ass,.ssa,.txt,text/vtt,application/x-subrip"
          multiple
          style="display: none"
          @change="onSubFilesSelected"
        />
        <div class="player-popover__row">
          <button type="button" class="btn btn--primary btn--sm" :disabled="subBusy" @click="triggerSubFileInput">
            <span v-if="subBusy" class="spinner" style="width: 14px; height: 14px"></span>
            <AppIcon v-else name="upload" :size="14" />加载本地字幕（可多选）
          </button>
          <span class="player-popover__hint">支持 SRT / VTT / ASS / SSA，单文件 ≤ 8MB，仅保留在本次页面会话</span>
        </div>
        <form class="player-sub-url" @submit.prevent="loadSubtitleFromUrl">
          <input
            v-model="subUrl"
            class="input player-sub-url__input"
            type="text"
            placeholder="或粘贴字幕链接（http/https，需支持跨域）"
            aria-label="字幕文件链接"
          />
          <button type="submit" class="btn btn--ghost btn--sm" :disabled="subUrlBusy || !subUrl.trim()">
            <span v-if="subUrlBusy" class="spinner" style="width: 13px; height: 13px"></span>
            <span v-else>加载</span>
          </button>
        </form>

        <div class="player-sub-style">
          <div class="player-sub-style__title">显示样式（自动记忆）</div>
          <div class="player-sub-style__row">
            <span class="player-sub-style__label">字号</span>
            <div class="player-sub-chips">
              <button
                v-for="item in SIZE_OPTIONS"
                :key="item.value"
                type="button"
                class="player-chip"
                :class="{ 'is-active': subStyle.size === item.value }"
                @click="subStyle.size = item.value"
              >
                {{ item.label }}
              </button>
            </div>
          </div>
          <div class="player-sub-style__row">
            <span class="player-sub-style__label">颜色</span>
            <div class="player-sub-colors">
              <button
                v-for="item in COLOR_OPTIONS"
                :key="item.value"
                type="button"
                class="player-color-dot"
                :class="{ 'is-active': subStyle.color === item.value }"
                :style="{ backgroundColor: item.value }"
                :title="item.label"
                :aria-label="'字幕颜色 ' + item.label"
                @click="subStyle.color = item.value"
              ></button>
            </div>
          </div>
          <div class="player-sub-style__row">
            <span class="player-sub-style__label">背景</span>
            <div class="player-sub-chips">
              <button
                v-for="item in BG_OPTIONS"
                :key="item.value"
                type="button"
                class="player-chip"
                :class="{ 'is-active': subStyle.background === item.value }"
                @click="subStyle.background = item.value"
              >
                {{ item.label }}
              </button>
            </div>
          </div>
          <div class="player-sub-style__row">
            <span class="player-sub-style__label">位置</span>
            <div class="player-sub-range">
              <input v-model.number="subStyle.bottomOffset" type="range" min="0" max="220" step="2" aria-label="字幕底部位置" />
              <span>{{ 52 + subStyle.bottomOffset }} px</span>
            </div>
          </div>
          <div class="player-sub-style__row">
            <span class="player-sub-style__label">描边</span>
            <label class="player-sub-check">
              <input v-model="subStyle.outline" type="checkbox" />
              <span>文字描边与阴影（无底色的字幕更清晰）</span>
            </label>
          </div>
          <div class="player-sub-preview">
            <span class="player-sub-style__label">预览</span>
            <div class="player-sub-preview__stage">
              <span :style="subtitleCueStyle">字幕样式预览 123</span>
            </div>
          </div>
        </div>

        <div class="player-popover__foot">
          <button type="button" class="btn btn--ghost btn--sm" @click="void toggleShortcuts(true)">
            <AppIcon name="keyboard" :size="14" />键盘快捷键
          </button>
          <span class="player-popover__hint">按 C 可快速循环切换字幕</span>
        </div>
      </div>

      <div
        v-if="skipPanelOpen && !failed"
        ref="skipBoxRef"
        class="player-popover"
        :class="popoverDocked ? 'is-docked' : 'is-overlay'"
        role="dialog"
        aria-label="片头片尾跳过设置"
        @click.stop
      >
        <div class="player-popover__head">
          <strong><AppIcon name="skip-forward" :size="15" />片头 / 片尾自动跳过</strong>
          <button type="button" class="player-popover__close" aria-label="关闭跳过设置" @click="toggleSkipPanel(false)">
            <AppIcon name="x" :size="15" />
          </button>
        </div>

        <label class="player-skip-field__top">
          <span>快进 / 快退步长</span>
          <span class="player-skip-number">
            <input class="input" :value="seekSeconds" type="number" min="1" max="600" step="1" required
              aria-label="快进 / 快退步长" @change="changeSeekStep" @keydown.enter="($event.target as HTMLInputElement).blur()" />
            <span>秒</span>
          </span>
        </label>
        <span class="player-popover__hint">方向键与 J / L · 1–600 秒，自动保存在本机</span>

        <p class="player-skip-status">{{ skipRuleStatusText }}</p>

        <div class="player-skip-field">
          <span class="player-popover__label">保存范围</span>
          <div class="player-sub-chips">
            <button
              type="button"
              class="player-chip"
              :class="{ 'is-active': skipForm.scope === 'video' }"
              @click="skipForm.scope = 'video'"
            >
              本片（仅当前作品）
            </button>
            <button
              type="button"
              class="player-chip"
              :class="{ 'is-active': skipForm.scope === 'series' }"
              :disabled="!hasSeries"
              :title="hasSeries ? '保存到系列：' + seriesTitle : '当前作品没有系列信息'"
              @click="skipForm.scope = 'series'"
            >
              本系列（同系列生效）
            </button>
          </div>
          <span v-if="hasSeries" class="player-popover__hint">系列名：{{ seriesTitle }}；本片单独设置的规则优先于系列规则</span>
          <span v-else class="player-popover__hint">当前作品未识别到系列信息，可保存到本片</span>
        </div>

        <div class="player-skip-field">
          <div class="player-skip-field__top">
            <label class="player-sub-check">
              <input v-model="skipForm.autoIntro" type="checkbox" />
              <span>自动跳过片头</span>
            </label>
            <div class="player-skip-number">
              <input v-model.number="skipForm.introEnd" class="input" type="number" min="0" max="3600" step="1" aria-label="片头结束秒数" />
              <span>秒处结束</span>
            </div>
          </div>
          <div class="player-skip-presets">
            <button type="button" class="player-chip" :class="{ 'is-active': skipForm.introEnd === 0 }" @click="skipForm.introEnd = 0">关闭</button>
            <button
              v-for="preset in INTRO_PRESETS"
              :key="preset"
              type="button"
              class="player-chip"
              :class="{ 'is-active': skipForm.introEnd === preset }"
              @click="skipForm.introEnd = preset"
            >
              {{ preset }}s
            </button>
            <button type="button" class="player-chip player-chip--action" @click="useCurrentAsIntro">取当前进度</button>
          </div>
        </div>

        <div class="player-skip-field">
          <div class="player-skip-field__top">
            <label class="player-sub-check">
              <input v-model="skipForm.autoOutro" type="checkbox" />
              <span>自动跳过片尾</span>
            </label>
            <div class="player-skip-number">
              <input v-model.number="skipForm.outroOffset" class="input" type="number" min="0" max="3600" step="1" aria-label="片尾提前秒数" />
              <span>秒前结束</span>
            </div>
          </div>
          <div class="player-skip-presets">
            <button type="button" class="player-chip" :class="{ 'is-active': skipForm.outroOffset === 0 }" @click="skipForm.outroOffset = 0">关闭</button>
            <button
              v-for="preset in OUTRO_PRESETS"
              :key="preset"
              type="button"
              class="player-chip"
              :class="{ 'is-active': skipForm.outroOffset === preset }"
              @click="skipForm.outroOffset = preset"
            >
              提前 {{ preset }}s
            </button>
            <button type="button" class="player-chip player-chip--action" @click="useCurrentAsOutro">取当前剩余</button>
          </div>
          <span class="player-popover__hint">0 表示关闭该端点的跳过；跳过片尾后直接进入结尾并衔接「下一集连播」</span>
        </div>

        <details v-if="savedRules.length" class="saved-rules" @keydown.stop>
          <summary>管理本机规则 ({{ savedRules.length }})</summary>
          <div class="player-sub-list">
            <label v-for="item in savedRules" :key="item.key">
              <input v-model="selectedRules" type="checkbox" :value="item.key" />
              {{ item.key.startsWith('series:') ? '系列' : '视频' }} · {{ item.key.slice(item.key.indexOf(':') + 1) }}
              · {{ item.introEnd }}s / {{ item.outroOffset }}s
            </label>
          </div>
          <button class="player-chip" @click="selectedRules = savedRules.map((r) => r.key)">全选规则</button>
          <button class="player-chip" :disabled="!selectedRules.length" @click="deleteSelectedRules">
            删除所选规则 ({{ selectedRules.length }})
          </button>
        </details>
        <div class="player-skip-actions">
          <button type="button" class="btn btn--primary btn--sm" @click="saveSkip">
            <AppIcon name="check" :size="14" />保存规则
          </button>
          <button type="button" class="btn btn--ghost btn--sm" @click="clearSkipScope">清除此范围</button>
          <button type="button" class="btn btn--ghost btn--sm" @click="replayIntro">
            <AppIcon name="refresh" :size="14" />重看片头
          </button>
        </div>
      </div>

      <div
        v-if="queuePanelOpen && !failed"
        ref="queueBoxRef"
        class="player-popover player-queue-popover"
        :class="popoverDocked ? 'is-docked' : 'is-overlay'"
        role="dialog"
        aria-label="连播与播放队列"
        @click.stop
      >
        <div class="player-popover__head">
          <strong><AppIcon name="playlist" :size="15" />连播与播放队列</strong>
          <button type="button" class="player-popover__close" aria-label="关闭连播面板" @click="toggleQueuePanel(false)">
            <AppIcon name="x" :size="15" />
          </button>
        </div>

        <div class="player-queue-settings">
          <label class="player-sub-check">
            <input type="checkbox" :checked="autoplayEnabled" @change="onQueueAutoplayChange" />
            <span>播完自动连播下一部</span>
          </label>

          <div class="player-queue-modes">
            <button
              v-for="opt in LOOP_MODE_OPTIONS"
              :key="opt.value"
              type="button"
              class="player-chip player-queue-mode"
              :class="{ 'is-active': loopMode === opt.value }"
              :title="opt.desc"
              @click="emit('update:loopMode', opt.value)"
            >
              <AppIcon :name="opt.icon" :size="13" />{{ opt.label }}
            </button>
          </div>
          <span class="player-popover__hint">{{ currentLoopDesc }}</span>

          <label class="player-sub-check" :class="{ 'is-muted': !autoplayEnabled }">
            <input type="checkbox" :checked="skipWatched" :disabled="!autoplayEnabled" @change="onQueueSkipWatchedChange" />
            <span>自动连播时跳过已看完的作品</span>
          </label>
          <span v-if="temporaryQueue" class="player-popover__hint">这些连播设置仅对本次队列生效</span>
          <span v-else class="player-popover__hint">手动切换上一部 / 下一部始终不跳过；当前偏好自动记忆在本机浏览器</span>
        </div>

        <div v-if="queueEntries.length" class="player-queue-section">
          <div class="player-queue-section__head">
            <span class="player-queue-section__title" :title="queueTitle">
              {{ queueTitle || '当前队列' }}
            </span>
            <span v-if="queuePosition" class="player-queue-section__pos">{{ queuePosition }}</span>
          </div>
          <div ref="queueListRef" class="player-queue-list">
            <button
              v-for="(item, idx) in queueEntries"
              :key="item.video_id"
              type="button"
              class="player-queue-item"
              :class="{ 'is-current': item.video_id === videoId }"
              :title="item.title || item.video_id"
              @click="selectQueueEntry(item.video_id)"
            >
              <span class="player-queue-item__idx">
                <AppIcon v-if="item.video_id === videoId" name="play" :size="11" />
                <template v-else>{{ idx + 1 }}</template>
              </span>
              <span class="player-queue-item__thumb">
                <SmartImage :src="item.cover_url" :alt="item.title" />
                <i v-if="item.percent > 0" class="player-queue-item__bar">
                  <b :style="{ width: item.percent + '%' }"></b>
                </i>
              </span>
              <span class="player-queue-item__body">
                <span class="player-queue-item__name">{{ item.title || item.video_id }}</span>
                <span class="player-queue-item__meta">
                  <em v-if="item.video_id === videoId" class="is-now">播放中</em>
                  <em v-else-if="item.watched" class="is-done">已看完</em>
                  <em v-else-if="item.percent > 0">已看 {{ item.percent }}%</em>
                  <span v-if="item.duration">{{ item.duration }}</span>
                </span>
              </span>
            </button>
          </div>
        </div>

        <div class="player-popover__foot">
          <span class="player-popover__hint">快捷键：P 上一部 · N 下一部 · U 本面板</span>
          <span v-if="!queueEntries.length" class="player-popover__hint">顺序 / 循环模式：{{ loopModeLabel(loopMode) }}</span>
        </div>
      </div>
    </Teleport>

    <!-- 快捷键说明弹窗：普通模式固定在视口，全屏时嵌入播放器 -->
    <Teleport :to="modalTarget" :disabled="!modalTarget">
      <transition name="fade">
        <div
          v-if="showShortcuts"
          class="player-modal-backdrop"
          :class="{ 'is-inline': modalInline }"
          role="presentation"
          @click.self="void toggleShortcuts(false)"
        >
          <div class="player-shortcuts card" role="dialog" aria-modal="true" aria-label="键盘快捷键">
            <header class="player-shortcuts__head">
              <div>
                <h3><AppIcon name="keyboard" :size="18" />键盘快捷键</h3>
                <p>按 ? 或 H 随时打开，Esc 关闭</p>
              </div>
              <button
                ref="shortcutCloseRef"
                type="button"
                class="btn btn--ghost btn--sm btn--icon"
                aria-label="关闭快捷键说明"
                @click="void toggleShortcuts(false)"
              >
                <AppIcon name="x" :size="16" />
              </button>
            </header>
            <div class="player-shortcuts__grid">
              <section v-for="group in shortcutGroups" :key="group.title" class="player-shortcuts__group">
                <h4>{{ group.title }}</h4>
                <ul>
                  <li v-for="item in group.items" :key="item.label" class="player-shortcut-row">
                    <span class="player-shortcut-row__label">{{ item.label }}</span>
                    <span class="player-shortcut-row__keys">
                      <kbd v-for="(k, idx) in item.keys" :key="idx" class="kbd">{{ k }}</kbd>
                    </span>
                  </li>
                </ul>
              </section>
            </div>
            <p class="player-shortcuts__note">
              焦点在输入框、文本域或下拉框时快捷键不会触发；Ctrl / Cmd / Alt 组合键保持浏览器默认行为。
            </p>
          </div>
        </div>
      </transition>
    </Teleport>

    <transition name="fade">
      <div v-if="failed" class="player-error" role="alert">
        <div class="player-error__box">
          <AppIcon name="alert-circle" :size="30" />
          <p class="player-error__title">播放失败</p>
          <p class="player-error__msg">{{ failedMessage }}</p>
          <button type="button" class="btn btn--primary btn--sm" @click="retry">
            <AppIcon name="refresh" :size="14" />重试播放
          </button>
        </div>
      </div>
    </transition>
  </div>
</template>

<style scoped>
.player-shell {
  position: relative;
  aspect-ratio: 16 / 9;
  width: 100%;
  max-height: var(--player-limit);
  border-radius: 18px;
  overflow: hidden;
  background: #000;
  box-shadow: var(--shadow-card);

  /* Plyr 主题变量 */
  --plyr-color-main: var(--accent);
  --plyr-video-background: #000;
  --plyr-video-control-color: #fff;
  --plyr-video-control-color-hover: #fff;
  --plyr-video-control-background-hover: var(--accent);
  --plyr-video-controls-background: linear-gradient(transparent, rgba(0, 0, 0, 0.8));
  --plyr-range-fill-background: var(--accent);
  --plyr-range-track-height: 5px;
  --plyr-range-thumb-height: 13px;
  --plyr-range-thumb-background: #fff;
  --plyr-range-thumb-shadow: 0 1px 6px rgba(0, 0, 0, 0.5);
  --plyr-badge-background: var(--accent);
  --plyr-menu-background: rgba(18, 18, 26, 0.96);
  --plyr-menu-color: #fff;
  --plyr-menu-arrow-color: #fff;
  --plyr-menu-back-border-color: rgba(255, 255, 255, 0.12);
  --plyr-tooltip-background: rgba(18, 18, 26, 0.96);
  --plyr-tooltip-color: #fff;
  --plyr-font-family: var(--font-sans);
  --plyr-font-size-small: 12px;
  --plyr-font-size-base: 14px;
}

.player-shell :deep(.plyr) {
  width: 100%;
  height: 100%;
}

.player-shell :deep(.plyr--hide-controls) { cursor: none; }

.player-shell :deep(.plyr--hide-controls :is(.player-tools, .player-side-nav, .player-quality):not(:focus-within)) {
  opacity: 0;
  pointer-events: none;
}

.player-shell :deep(.plyr__video-wrapper) {
  min-height: 0;
  height: 100%;
  background: #000;
}

.player-shell :deep(video) {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.player-shell :deep(.plyr__poster) {
  background-size: contain;
  background-color: #000;
}

.player-quality {
  position: absolute;
  top: 12px;
  right: 12px;
  z-index: 5;
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  max-width: 58%;
  gap: 6px;
}

.player-quality__btn {
  height: 28px;
  padding: 0 11px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: var(--radius-pill);
  background: rgba(10, 10, 16, 0.62);
  color: rgba(255, 255, 255, 0.86);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.02em;
  cursor: pointer;
  backdrop-filter: blur(8px);
  transition: background-color var(--transition-fast), color var(--transition-fast), border-color var(--transition-fast);
}

.player-quality__btn:hover {
  background: rgba(10, 10, 16, 0.85);
  color: #fff;
  border-color: rgba(255, 255, 255, 0.32);
}

.player-quality__btn.is-active {
  background: var(--accent);
  border-color: var(--accent);
  color: #fff;
}

/* 左上角工具按钮 */
.player-tools {
  position: absolute;
  top: 12px;
  left: 12px;
  z-index: 40;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.player-tool-box {
  display: flex;
}

.player-tool-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  height: 28px;
  padding: 0 10px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: var(--radius-pill);
  background: rgba(10, 10, 16, 0.62);
  color: rgba(255, 255, 255, 0.88);
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
  backdrop-filter: blur(8px);
  transition: background-color var(--transition-fast), border-color var(--transition-fast);
}

.player-tool-btn:hover {
  background: rgba(10, 10, 16, 0.88);
  color: #fff;
  border-color: rgba(255, 255, 255, 0.34);
}

.player-tool-btn.is-active {
  border-color: var(--accent);
  color: #fff;
}

.player-tool-btn--icon {
  width: 28px;
  padding: 0;
}

.player-tool-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #7ef29a;
  box-shadow: 0 0 6px rgba(126, 242, 154, 0.8);
}

/* 左右切集悬浮按钮（全屏内可见） */
.player-side-nav {
  position: absolute;
  top: 50%;
  z-index: 30;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 50%;
  background: rgba(10, 10, 16, 0.58);
  color: rgba(255, 255, 255, 0.94);
  cursor: pointer;
  opacity: 0.52;
  transform: translateY(-50%);
  backdrop-filter: blur(8px);
  transition: opacity var(--transition-fast), background-color var(--transition-fast), transform var(--transition-fast);
}

.player-side-nav--prev {
  left: 14px;
}

.player-side-nav--next {
  right: 14px;
}

.player-side-nav:hover {
  background: var(--accent);
  border-color: var(--accent);
  opacity: 1 !important;
  transform: translateY(-50%) scale(1.06);
}

.player-shell :deep(.plyr:hover .player-side-nav),
.player-side-nav:focus-visible {
  opacity: 0.95;
}

@media (max-width: 640px) {
  .player-side-nav {
    width: 32px;
    height: 32px;
  }
  .player-side-nav--prev {
    left: 8px;
  }
  .player-side-nav--next {
    right: 8px;
  }
}

/* 连播与队列面板 */
.player-queue-popover {
  width: min(380px, calc(100% - 24px));
}

.player-queue-popover.is-docked {
  width: 100%;
}

.player-queue-settings {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--pp-border);
}

.player-queue-settings .is-muted {
  opacity: 0.55;
}

.player-queue-modes {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 5px;
}

.player-queue-mode {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  padding: 0 6px;
  font-size: 11.5px;
  white-space: nowrap;
}

.player-queue-section {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.player-queue-section__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: var(--pp-muted);
  font-size: 11.5px;
}

.player-queue-section__title {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.player-queue-section__pos {
  flex: none;
  font-variant-numeric: tabular-nums;
  color: var(--pp-text);
  font-weight: 700;
}

.player-queue-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 214px;
  overflow-y: auto;
}

.player-queue-item {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 5px 6px;
  border: 1px solid transparent;
  border-radius: 9px;
  background: transparent;
  color: var(--pp-text);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--transition-fast), border-color var(--transition-fast);
}

.player-queue-item:hover {
  background: var(--pp-surface);
}

.player-queue-item.is-current {
  border-color: var(--accent);
  background: rgba(255, 107, 87, 0.12);
}

.player-queue-item__idx {
  flex: none;
  width: 20px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--pp-muted);
  font-size: 11px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.player-queue-item.is-current .player-queue-item__idx {
  color: var(--accent);
}

.player-queue-item__thumb {
  position: relative;
  flex: none;
  width: 58px;
  aspect-ratio: 16 / 9;
  border-radius: 5px;
  overflow: hidden;
  background: rgba(255, 255, 255, 0.08);
}

.player-queue-item__thumb :deep(.smart-image) {
  width: 100%;
  height: 100%;
  min-height: 0;
}

.player-queue-item__bar {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  height: 2px;
  background: rgba(255, 255, 255, 0.25);
}

.player-queue-item__bar b {
  display: block;
  height: 100%;
  background: var(--accent);
}

.player-queue-item__body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.player-queue-item__name {
  font-size: 12px;
  font-weight: 600;
  line-height: 1.35;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.player-queue-item__meta {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--pp-muted);
  font-size: 10.5px;
}

.player-queue-item__meta em {
  font-style: normal;
}

.player-queue-item__meta em.is-now {
  color: var(--accent);
  font-weight: 700;
}

.player-queue-item__meta em.is-done {
  color: #7ef29a;
}

/* 字幕画面覆盖层 */
.player-sub-layer {
  position: absolute;
  right: 16px;
  left: 16px;
  z-index: 20;
  display: flex;
  justify-content: center;
  text-align: center;
  pointer-events: none;
}

.player-sub-cue {
  display: inline-block;
  max-width: 92%;
  font-weight: 700;
  line-height: 1.42;
  letter-spacing: 0.02em;
  overflow-wrap: anywhere;
  white-space: pre-line;
}

/* 手动跳过按钮 */
.player-skip-pill {
  position: absolute;
  right: 12px;
  z-index: 35;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 32px;
  padding: 0 13px;
  border: 1px solid rgba(255, 255, 255, 0.24);
  border-radius: var(--radius-pill);
  background: rgba(12, 12, 20, 0.86);
  color: #fff;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
  backdrop-filter: blur(8px);
}

.player-skip-pill:hover {
  background: var(--accent);
  border-color: var(--accent);
}

.player-skip-pill--intro {
  top: 50px;
}

.player-skip-pill--outro {
  bottom: 64px;
  background: rgba(20, 20, 30, 0.92);
  border-color: var(--accent);
}

.player-inline-notice {
  position: absolute;
  top: 50px;
  left: 50%;
  z-index: 38;
  max-width: 76%;
  padding: 6px 13px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: var(--radius-pill);
  background: rgba(10, 10, 16, 0.86);
  color: #fff;
  font-size: 12px;
  font-weight: 700;
  text-align: center;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  transform: translateX(-50%);
  pointer-events: none;
}

/* 字幕与跳过面板（overlay 用于播放器内，docked 用于窄屏页面下方） */
.player-popover {
  --pp-bg: rgba(14, 14, 22, 0.96);
  --pp-text: #ffffff;
  --pp-muted: rgba(255, 255, 255, 0.68);
  --pp-border: rgba(255, 255, 255, 0.14);
  --pp-surface: rgba(255, 255, 255, 0.07);
  --pp-input-bg: rgba(0, 0, 0, 0.38);
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px;
  border: 1px solid var(--pp-border);
  border-radius: 14px;
  background: var(--pp-bg);
  color: var(--pp-text);
  font-size: 12.5px;
  text-align: left;
  box-shadow: 0 18px 50px rgba(0, 0, 0, 0.38);
}

.player-popover.is-overlay {
  position: absolute;
  top: 50px;
  left: 12px;
  z-index: 46;
  width: min(390px, calc(100% - 24px));
  max-height: calc(100% - 66px);
  overflow-y: auto;
  backdrop-filter: blur(12px);
}

.player-popover.is-docked {
  --pp-bg: var(--surface);
  --pp-text: var(--text);
  --pp-muted: var(--text-muted);
  --pp-border: var(--border);
  --pp-surface: var(--surface-2);
  --pp-input-bg: var(--control-bg);
  position: relative;
  width: 100%;
  max-height: none;
  margin: 10px 0 4px;
  color: var(--text);
  box-shadow: var(--shadow-card);
}

.player-popover__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.player-popover__head strong {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13.5px;
  font-weight: 800;
}

.player-popover__close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border: none;
  border-radius: 50%;
  background: var(--pp-surface);
  color: var(--pp-muted);
  cursor: pointer;
}

.player-popover__close:hover {
  color: var(--pp-text);
}

.player-popover__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
}

.player-popover__hint {
  color: var(--pp-muted);
  font-size: 11px;
  line-height: 1.55;
}

.player-popover__label {
  display: block;
  margin-bottom: 6px;
  color: var(--pp-muted);
  font-size: 12px;
  font-weight: 600;
}

.player-popover .btn--ghost {
  border-color: var(--pp-border);
  background: var(--pp-surface);
  color: var(--pp-text);
}

.player-popover .input {
  border-color: var(--pp-border);
  background: var(--pp-input-bg);
  color: var(--pp-text);
}

.player-sub-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 156px;
  overflow-y: auto;
}

.saved-rules { font-size: 13px; overflow-wrap: anywhere; }
.saved-rules summary, .saved-rules label { padding: 6px; cursor: pointer; }
.saved-rules button { margin: 8px 6px 0 0; }
.player-sub-item-wrap {
  position: relative;
  display: flex;
  align-items: center;
}

.player-sub-item {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 7px;
  min-width: 0;
  padding: 7px 30px 7px 9px;
  border: 1px solid transparent;
  border-radius: 9px;
  background: transparent;
  color: var(--pp-text);
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}

.player-sub-list > .player-sub-item {
  padding-right: 9px;
}

.player-sub-item:hover {
  background: var(--pp-surface);
}

.player-sub-item.is-active {
  border-color: var(--accent);
  background: var(--pp-surface);
}

.player-sub-item__name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.player-sub-item__meta {
  flex: none;
  color: var(--pp-muted);
  font-size: 10.5px;
}

.player-sub-item-remove {
  position: absolute;
  right: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border: none;
  border-radius: 50%;
  background: transparent;
  color: var(--pp-muted);
  cursor: pointer;
}

.player-sub-item-remove:hover {
  color: #ff6b6b;
}

.player-sub-url {
  display: flex;
  gap: 6px;
}

.player-sub-url__input {
  flex: 1;
  min-width: 0;
  height: 34px;
  font-size: 12px;
}

.player-sub-style {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px dashed var(--pp-border);
}

.player-sub-style__title {
  font-size: 12px;
  font-weight: 800;
}

.player-sub-style__row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.player-sub-style__label {
  flex: none;
  width: auto;
  min-width: 38px;
  white-space: nowrap;
  color: var(--pp-muted);
  font-size: 11.5px;
}

.player-sub-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
}

.player-chip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 26px;
  padding: 0 9px;
  border: 1px solid var(--pp-border);
  border-radius: var(--radius-pill);
  background: var(--pp-surface);
  color: var(--pp-text);
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
}

.player-chip:hover:not(:disabled) {
  border-color: var(--accent);
}

.player-chip.is-active {
  border-color: var(--accent);
  background: var(--accent);
  color: #fff;
}

.player-chip:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.player-chip--action {
  border-style: dashed;
  color: var(--accent);
}

.player-sub-colors {
  display: flex;
  align-items: center;
  gap: 8px;
}

.player-color-dot {
  width: 20px;
  height: 20px;
  border: 2px solid rgba(255, 255, 255, 0.3);
  border-radius: 50%;
  cursor: pointer;
}

.player-color-dot.is-active {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px rgba(255, 255, 255, 0.9), 0 0 0 4px var(--accent);
}

.player-sub-range {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 8px;
  color: var(--pp-muted);
  font-size: 11px;
}

.player-sub-range input {
  flex: 1;
  accent-color: var(--accent);
}

.player-sub-check {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--pp-text);
  font-size: 12px;
  cursor: pointer;
}

.player-sub-check input {
  accent-color: var(--accent);
}

.player-sub-preview {
  display: flex;
  align-items: center;
  gap: 10px;
}

.player-sub-preview__stage {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  min-height: 46px;
  padding: 8px;
  border-radius: 10px;
  background: linear-gradient(135deg, #28324a, #12151f);
  text-align: center;
}

.player-sub-preview__stage span {
  font-weight: 700;
  line-height: 1.4;
  white-space: pre-line;
}

.player-popover__foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
}

.player-skip-status {
  margin: 0;
  padding: 8px 10px;
  border-radius: 9px;
  background: var(--pp-surface);
  color: var(--pp-muted);
  font-size: 12px;
  line-height: 1.6;
}

.player-skip-field {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.player-skip-field__top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.player-skip-number {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--pp-muted);
  font-size: 11.5px;
}

.player-skip-number .input {
  width: 76px;
  height: 32px;
  padding: 0 8px;
  font-size: 12.5px;
}

.player-skip-presets {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.player-skip-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding-top: 4px;
}

/* 快捷键弹窗 */
.player-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1200;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  background: rgba(4, 4, 10, 0.68);
  backdrop-filter: blur(6px);
}

.player-modal-backdrop.is-inline {
  position: absolute;
  z-index: 60;
}

.player-shortcuts {
  width: min(780px, 100%);
  max-height: min(84vh, 640px);
  overflow-y: auto;
  padding: 22px 24px;
  background: var(--surface);
  color: var(--text);
  box-shadow: var(--shadow-pop);
}

.player-modal-backdrop.is-inline .player-shortcuts {
  max-height: 92%;
  padding: 14px 18px;
}

.player-shortcuts__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}

.player-shortcuts__head h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 18px;
  font-weight: 800;
}

.player-shortcuts__head p {
  margin-top: 4px;
  color: var(--text-muted);
  font-size: 12px;
}

.player-shortcuts__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.player-shortcuts__group {
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: 14px;
  background: var(--surface-2);
}

.player-shortcuts__group h4 {
  margin-bottom: 10px;
  font-size: 13px;
  font-weight: 800;
}

.player-shortcuts__group ul {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.player-shortcut-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.player-shortcut-row__label {
  color: var(--text-muted);
  font-size: 12.5px;
}

.player-shortcut-row__keys {
  display: inline-flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 4px;
}

.kbd {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 24px;
  height: 24px;
  padding: 0 7px;
  border: 1px solid var(--border-strong);
  border-bottom-width: 2px;
  border-radius: 6px;
  background: var(--surface);
  color: var(--text);
  font-family: var(--font-mono);
  font-size: 11.5px;
  font-weight: 700;
}

.player-shortcuts__note {
  margin-top: 14px;
  color: var(--text-faint);
  font-size: 12px;
  line-height: 1.65;
}

.player-error {
  position: absolute;
  inset: 0;
  z-index: 60;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  background: rgba(6, 6, 10, 0.8);
  color: #fff;
  backdrop-filter: blur(6px);
}

.player-error__box {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  max-width: 340px;
  text-align: center;
}

.player-error__title {
  font-size: 16px;
  font-weight: 700;
}

.player-error__msg {
  color: rgba(255, 255, 255, 0.72);
  font-size: 13px;
  line-height: 1.65;
}

.player-error__box .btn {
  margin-top: 6px;
}

@media (max-width: 760px) {
  .player-shell {
    border-radius: 14px;
  }
  .player-tools {
    top: 8px;
    left: 8px;
    gap: 4px;
  }
  .player-quality {
    top: 8px;
    right: 8px;
    max-width: 46%;
  }
  .player-tool-btn {
    height: 24px;
    padding: 0 7px;
    font-size: 11px;
  }
  .player-tool-btn--icon {
    width: 24px;
  }
  .player-quality__btn {
    height: 24px;
    padding: 0 8px;
    font-size: 11px;
  }
  .player-popover.is-overlay {
    top: 40px;
    left: 8px;
    width: calc(100% - 16px);
    max-height: calc(100% - 48px);
    padding: 10px;
    gap: 8px;
  }
  .player-shortcuts {
    padding: 16px;
  }
  .player-shortcuts__grid {
    grid-template-columns: 1fr;
    gap: 10px;
  }
  .player-sub-item {
    padding-top: 8px;
    padding-bottom: 8px;
  }
  .player-chip {
    height: 30px;
  }
}
</style>
