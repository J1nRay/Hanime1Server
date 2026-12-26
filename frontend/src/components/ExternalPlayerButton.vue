<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { mediaApi } from '@/api'
import { getApiErrorMessage } from '@/api/http'
import type { ExternalPlayInfo } from '@/types'
import { formatClock, qualityLabel } from '@/utils/format'
import {
  buildM3uContent,
  buildPlayerCommand,
  buildProtocolUrl,
  safeM3uFileName,
  type CommandPlayer,
} from '@/utils/externalPlayer'
import { useToast } from '@/stores/toast'
import AppIcon from './AppIcon.vue'

/**
 * 外部播放器调用面板：
 * - PotPlayer / VLC 协议一键调起（临时 <a> 触发，失败不会把当前页面导航走）
 * - 下载 .m3u 播放列表（双击用系统默认播放器打开，无需协议注册）
 * - MPV / VLC / PotPlayer 命令行（支持从当前进度起播）与播放地址复制
 * - 播放地址由后端签发 6 小时资源级签名，启用访问密码时外部播放器无 Cookie 也可播放
 */
const props = withDefaults(
  defineProps<{
    videoId: string
    title: string
    qualities?: string[]
    currentQuality?: string
    defaultQuality?: string
    position?: number
    getPosition?: () => number
    isLocal?: boolean
  }>(),
  { qualities: () => [], currentQuality: '', defaultQuality: '', position: 0, getPosition: undefined, isLocal: false },
)

const toast = useToast()

const open = ref(false)
const boxRef = ref<HTMLElement | null>(null)
const quality = ref('')
const startMode = ref<'current' | 'zero'>('current')
const snapshotPos = ref(0)
const cmdTab = ref<CommandPlayer>('mpv')
const busy = ref(false)

const info = ref<ExternalPlayInfo | null>(null)
let cachedKey = ''
let fetchedAt = 0

const startSeconds = computed(() =>
  startMode.value === 'current' && snapshotPos.value >= 3 ? snapshotPos.value : 0,
)

function originForExternal(): string {
  return window.location.origin.replace(/^http:\/\/0\.0\.0\.0(?=[:/]|$)/i, 'http://127.0.0.1')
}

const absoluteUrl = computed(() =>
  info.value ? `${originForExternal()}${info.value.stream_path}` : '',
)

const currentCommand = computed(() =>
  absoluteUrl.value ? buildPlayerCommand(cmdTab.value, absoluteUrl.value, startSeconds.value) : '',
)

const expiresClockText = computed(() => {
  if (!info.value) return ''
  const d = new Date(info.value.expires_at * 1000)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`
})

const livePos = computed(() => props.position || 0)

function defaultQualityFor(): string {
  const cur = props.currentQuality
  if (cur && props.qualities.includes(cur)) return cur
  if (props.defaultQuality && props.qualities.includes(props.defaultQuality)) return props.defaultQuality
  return props.qualities[0] || ''
}

function currentLivePosition(): number {
  const raw = props.getPosition ? props.getPosition() : props.position || 0
  return Number.isFinite(raw) && raw > 0 ? raw : 0
}

function resetSnapshot() {
  snapshotPos.value = currentLivePosition()
  startMode.value = snapshotPos.value >= 3 ? 'current' : 'zero'
}

async function ensureInfo(force = false): Promise<ExternalPlayInfo | null> {
  const source = props.isLocal ? 'local' : 'online'
  const key = `${source}:${source === 'local' ? '' : quality.value}`
  const now = Date.now()
  if (
    !force &&
    info.value &&
    cachedKey === key &&
    now - fetchedAt < 5 * 60 * 1000 &&
    info.value.expires_at * 1000 - now > 10 * 60 * 1000
  ) {
    return info.value
  }
  busy.value = true
  try {
    const data = await mediaApi.externalPlay({
      video_id: props.videoId,
      source,
      quality: source === 'online' ? quality.value || undefined : undefined,
    })
    info.value = data
    cachedKey = key
    fetchedAt = Date.now()
    return data
  } catch (e) {
    toast.error(getApiErrorMessage(e, '获取外部播放地址失败'))
    return null
  } finally {
    busy.value = false
  }
}

function toggleOpen(force?: boolean) {
  const next = force ?? !open.value
  open.value = next
  if (next) {
    quality.value = defaultQualityFor()
    resetSnapshot()
    void ensureInfo()
  }
}

function chooseQuality(q: string) {
  if (quality.value === q) return
  quality.value = q
  void ensureInfo(true)
}

function chooseCurrentStart() {
  snapshotPos.value = currentLivePosition()
  startMode.value = snapshotPos.value >= 3 ? 'current' : 'zero'
  if (startMode.value === 'zero') {
    toast.info('当前进度不足 3 秒，将从片头开始播放')
  }
}

function triggerProtocol(target: string, player: 'potplayer' | 'vlc') {
  const anchor = document.createElement('a')
  anchor.setAttribute('href', target)
  anchor.style.display = 'none'
  anchor.rel = 'noopener'
  anchor.addEventListener('click', (e) => e.stopPropagation(), { once: true })
  document.body.appendChild(anchor)
  anchor.click()
  window.setTimeout(() => anchor.remove(), 0)
  if (player === 'potplayer') {
    toast.info('已尝试调起 PotPlayer；首次使用请允许浏览器打开外部应用，无反应时可下载 .m3u')
  } else {
    toast.info('已尝试调起 VLC（需系统已注册 vlc:// 协议）；无反应请改用「下载 .m3u 列表」')
  }
}

function launchProtocol(player: 'potplayer' | 'vlc') {
  // 面板打开时已预取签名地址：命中缓存则在点击手势内同步触发协议，避免被浏览器拦截
  const source = props.isLocal ? 'local' : 'online'
  const expectedKey = `${source}:${source === 'local' ? '' : quality.value}`
  if (info.value && cachedKey === expectedKey && absoluteUrl.value) {
    triggerProtocol(buildProtocolUrl(player, absoluteUrl.value), player)
    return
  }
  void ensureInfo().then((data) => {
    if (data) triggerProtocol(buildProtocolUrl(player, absoluteUrl.value), player)
  })
}

async function copyText(text: string, okMessage: string) {
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    toast.success(okMessage)
    return
  } catch {
    /* 非 HTTPS 或权限受限时回退 execCommand */
  }
  try {
    const ta = document.createElement('textarea')
    ta.value = text
    ta.style.position = 'fixed'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.select()
    const ok = document.execCommand('copy')
    ta.remove()
    if (ok) toast.success(okMessage)
    else toast.error('复制失败，请选中命令手动复制')
  } catch {
    toast.error('复制失败，请选中命令手动复制')
  }
}

async function copyAddress() {
  if (!(await ensureInfo())) return
  await copyText(absoluteUrl.value, '外部播放地址已复制（带签名，可直接粘贴到播放器）')
}

async function copyCommand() {
  if (!(await ensureInfo())) return
  await copyText(currentCommand.value, '启动命令已复制，可粘贴到终端或「运行」窗口执行')
}

async function downloadM3u() {
  const data = await ensureInfo()
  if (!data) return
  const content = buildM3uContent(
    props.title,
    qualityLabel(data.quality),
    absoluteUrl.value,
    startSeconds.value,
  )
  const blob = new Blob([content], { type: 'audio/x-mpegurl;charset=utf-8' })
  const objectUrl = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = objectUrl
  anchor.download = safeM3uFileName(props.title, data.quality)
  anchor.style.display = 'none'
  anchor.addEventListener('click', (e) => e.stopPropagation(), { once: true })
  document.body.appendChild(anchor)
  anchor.click()
  window.setTimeout(() => anchor.remove(), 0)
  // 延迟回收 Blob URL，避免浏览器尚未开始下载就被释放
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 15000)
  toast.success('已导出 .m3u 播放列表，双击文件即可用默认播放器打开')
}

function onDocClick(event: MouseEvent) {
  if (!open.value) return
  const box = boxRef.value
  if (box && !box.contains(event.target as Node)) open.value = false
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && open.value) open.value = false
}

watch(
  () => props.videoId,
  () => {
    open.value = false
    info.value = null
    cachedKey = ''
  },
)

onMounted(() => {
  document.addEventListener('click', onDocClick)
  document.addEventListener('keydown', onKeydown)
})
onBeforeUnmount(() => {
  document.removeEventListener('click', onDocClick)
  document.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <div ref="boxRef" class="external-box">
    <button
      type="button"
      class="btn btn--soft"
      :class="{ 'is-active': open }"
      title="在 PotPlayer / VLC / MPV 等本地播放器中播放（支持续播与免登录签名地址）"
      aria-label="外部播放器"
      :aria-expanded="open"
      @click.stop="toggleOpen()"
    >
      <AppIcon name="external" :size="15" />外部播放<AppIcon name="chevron-down" :size="14" />
    </button>

    <transition name="fade">
      <div v-if="open" class="external-menu card" role="dialog" aria-label="外部播放器设置" @click.stop>
        <div class="external-menu__head">
          <strong><AppIcon name="external" :size="16" />外部播放器播放</strong>
          <button
            type="button"
            class="btn btn--ghost btn--icon btn--sm"
            aria-label="关闭外部播放面板"
            @click="toggleOpen(false)"
          >
            <AppIcon name="x" :size="14" />
          </button>
        </div>

        <div v-if="!isLocal && qualities.length > 1" class="external-row">
          <span class="external-label">清晰度</span>
          <div class="external-chips">
            <button
              v-for="q in qualities"
              :key="q"
              type="button"
              class="external-chip"
              :class="{ 'is-active': quality === q }"
              @click="chooseQuality(q)"
            >
              {{ qualityLabel(q) }}
            </button>
          </div>
        </div>

        <div class="external-row">
          <span class="external-label">起播位置</span>
          <div class="external-chips">
            <button
              type="button"
              class="external-chip"
              :class="{ 'is-active': startMode === 'current' }"
              :disabled="snapshotPos < 3 && livePos < 3"
              title="从当前播放进度开始（不足 3 秒时从头播放）"
              @click="chooseCurrentStart"
            >
              从当前进度（{{ formatClock(startMode === 'current' ? startSeconds : snapshotPos || livePos) }}）
            </button>
            <button
              type="button"
              class="external-chip"
              :class="{ 'is-active': startMode === 'zero' }"
              @click="startMode = 'zero'"
            >
              从头播放
            </button>
          </div>
          <p class="external-hint">命令行与 VLC 的 .m3u 列表会带入起播时间；协议调起由播放器自身处理进度。</p>
        </div>

        <div class="external-launch">
          <button type="button" class="btn btn--primary" :disabled="busy" @click="launchProtocol('potplayer')">
            <AppIcon name="play" :size="14" />用 PotPlayer 打开
          </button>
          <button type="button" class="btn btn--ghost" :disabled="busy" @click="launchProtocol('vlc')">
            <AppIcon name="play" :size="14" />用 VLC 打开
          </button>
        </div>

        <div class="external-secondary">
          <button type="button" class="btn btn--soft btn--sm" :disabled="busy" @click="downloadM3u">
            <AppIcon name="download" :size="14" />下载 .m3u 列表
          </button>
          <button type="button" class="btn btn--ghost btn--sm" :disabled="busy" @click="copyAddress">
            <AppIcon name="link" :size="14" />复制播放地址
          </button>
        </div>

        <div class="external-cmd-box">
          <div class="external-cmd-head">
            <div class="external-cmd-tabs">
              <button
                v-for="tab in ([{ key: 'mpv', label: 'MPV' }, { key: 'vlc', label: 'VLC 命令行' }, { key: 'potplayer', label: 'PotPlayer 命令行' }] as const)"
                :key="tab.key"
                type="button"
                class="external-tab"
                :class="{ 'is-active': cmdTab === tab.key }"
                @click="cmdTab = tab.key"
              >
                {{ tab.label }}
              </button>
            </div>
            <button type="button" class="btn btn--ghost btn--sm" :disabled="busy || !currentCommand" @click="copyCommand">
              <AppIcon name="copy" :size="13" />复制命令
            </button>
          </div>
          <code class="external-cmd" :class="{ 'is-loading': busy && !currentCommand }">{{
            currentCommand || (busy ? '正在生成带签名的播放地址…' : '暂无可用播放地址')
          }}</code>
        </div>

        <div class="external-foot">
          <p v-if="info" class="external-expire">
            签名有效期至 {{ expiresClockText }}（默认 6 小时）
            <template v-if="info.auth_protected">· 已附免登录签名，外部播放器无需 Cookie</template>
          </p>
          <p class="external-hint">
            首次点击协议调起时，浏览器会弹出「是否打开外部应用」确认框。若 VLC 点击无反应（默认可能未注册 vlc:// 协议），推荐下载 .m3u 后双击播放，或复制对应命令行运行。若 PotPlayer 报「文件不存在」（地址变成 http//），是 Chrome 130+ 协议兼容问题，更新 PotPlayer 或改用 .m3u 即可。
          </p>
        </div>
      </div>
    </transition>
  </div>
</template>

<style scoped>
.external-box {
  position: relative;
}

.external-box > .btn.is-active {
  border-color: var(--accent);
  color: var(--accent);
  background: var(--accent-soft);
}

.external-menu {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 45;
  display: flex;
  flex-direction: column;
  gap: 12px;
  width: min(460px, calc(100vw - 24px));
  padding: 16px;
  border-radius: 16px;
  background: var(--surface);
  box-shadow: var(--shadow-pop);
  border-color: var(--border-strong);
  color: var(--text);
  text-align: left;
}

.external-menu__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.external-menu__head strong {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 14.5px;
}

.external-menu__head strong .app-icon {
  color: var(--accent);
}

.external-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.external-label {
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
}

.external-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.external-chip {
  height: 28px;
  padding: 0 11px;
  border: 1px solid var(--border);
  border-radius: var(--radius-pill);
  background: var(--control-bg);
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: border-color var(--transition-fast), color var(--transition-fast), background-color var(--transition-fast);
}

.external-chip:hover:not(:disabled) {
  border-color: var(--border-strong);
  color: var(--text);
}

.external-chip.is-active {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
}

.external-chip:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.external-launch {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.external-launch .btn {
  justify-content: center;
}

.external-secondary {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.external-secondary .btn {
  justify-content: center;
}

.external-cmd-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--surface-2);
}

.external-cmd-head {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.external-cmd-head .btn {
  flex: none;
  white-space: nowrap;
}

.external-cmd-tabs {
  display: flex;
  flex-wrap: nowrap;
  min-width: 0;
  gap: 2px;
}

.external-tab {
  flex: none;
  white-space: nowrap;
  height: 26px;
  padding: 0 7px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--text-muted);
  font-family: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.external-tab.is-active {
  background: var(--surface);
  color: var(--accent);
  box-shadow: var(--shadow-card);
}

.external-cmd {
  display: block;
  max-height: 86px;
  overflow-y: auto;
  color: var(--text);
  font-family: ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', monospace;
  font-size: 11.5px;
  line-height: 1.5;
  word-break: break-all;
  white-space: pre-wrap;
  user-select: all;
}

.external-cmd.is-loading {
  color: var(--text-faint);
}

.external-foot {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.external-expire {
  color: var(--text-muted);
  font-size: 11.5px;
  font-weight: 600;
}

.external-hint {
  color: var(--text-faint);
  font-size: 11px;
  line-height: 1.55;
}

@media (max-width: 760px) {
  .external-menu {
    position: fixed;
    top: 76px;
    left: 50%;
    right: auto;
    width: calc(100vw - 24px);
    max-height: calc(100dvh - 150px);
    overflow-y: auto;
    transform: translateX(-50%);
  }
}
</style>
