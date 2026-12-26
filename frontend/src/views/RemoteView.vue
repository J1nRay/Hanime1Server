<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import { formatClock } from '@/utils/format'
import { remoteSocket, SPEED_STEPS, type Action, type Playback } from '@/utils/remote'

let ticket = location.hash.slice(1)
history.replaceState(null, '', location.pathname)
document.title = '手机遥控 · Hanime1Server'
const state = ref<Playback>()
const status = ref('正在连接…')
const seek = ref<number>()
const volume = ref<number>()
let ws: WebSocket | undefined
let retry: number | undefined
let attempts = 0

function close() {
  window.clearTimeout(retry)
  ws?.close(4000)
  ws = undefined
  state.value = undefined
  ticket = ''
  status.value = '遥控已结束，请在桌面端重新扫码'
}

function connect() {
  if (!/^[\w-]{32}$/.test(ticket)) return close()
  const current = remoteSocket('control')
  ws = current
  current.onopen = () => {
    if (current === ws) current.send(ticket)
  }
  current.onmessage = ({ data }) => {
    if (current !== ws) return
    const msg = JSON.parse(data)
    if (msg.type === 'paired') {
      ticket = msg.token
      status.value = '已连接桌面播放器'
      attempts = 0
    } else if (msg.type === 'state') {
      if (state.value?.video !== msg.video) seek.value = volume.value = undefined
      state.value = msg
    }
  }
  current.onclose = ({ code }) => {
    if (current !== ws) return
    if (code === 1008 || code === 4001 || ++attempts > 10) return close()
    state.value = undefined
    status.value = '正在重连…'
    retry = window.setTimeout(connect, Math.min(5000, 1000 * attempts))
  }
}

function send(type: Action, value?: number) {
  if (state.value?.video && ws?.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type, value, video: state.value.video }))
  }
}

function commit(type: 'seek' | 'volume') {
  const draft = type === 'seek' ? seek : volume
  if (draft.value !== undefined) send(type, draft.value)
  draft.value = undefined
}

connect()
onBeforeUnmount(close)
</script>

<template>
  <main>
    <header><img src="/favicon.svg?v=2" width="32" height="32" alt="Hanime1Server" /><strong>手机遥控</strong>
      <button v-if="state" class="btn btn--ghost btn--sm" @click="close">断开遥控</button>
    </header>
    <p role="status" :class="{ online: state }">{{ status }}</p>
    <section v-if="state?.video" class="card">
      <h1 data-no-i18n>{{ state.title }}</h1>
      <p v-if="state.blocked" class="warning">请先在桌面端点击播放</p>
      <input
        type="range" aria-label="播放进度" :max="state.duration" :disabled="!state.duration"
        :value="seek ?? state.position" step="0.1"
        @input="seek = ($event.target as HTMLInputElement).valueAsNumber"
        @change="commit('seek')" @pointercancel="seek = undefined"
      />
      <div class="times"><span>{{ formatClock(seek ?? state.position) }}</span>{{ formatClock(state.duration) }}</div>
      <div class="transport">
        <button aria-label="上一部" :disabled="!state.prev" @click="send('prev')"><AppIcon name="skip-back" :size="26" /></button>
        <button class="main" :aria-label="state.paused ? '播放' : '暂停'" @click="send(state.paused ? 'play' : 'pause')">
          <AppIcon :name="state.paused ? 'play' : 'pause'" :size="36" />
        </button>
        <button aria-label="下一部" :disabled="!state.next" @click="send('next')"><AppIcon name="skip-forward" :size="26" /></button>
      </div>
      <div class="sound">
        <button class="btn btn--ghost" :aria-pressed="state.muted" @click="send('mute')">{{ state.muted ? '取消静音' : '静音' }}</button>
        <input type="range" aria-label="音量" max="1" step="0.01" :value="volume ?? state.volume"
          @input="volume = ($event.target as HTMLInputElement).valueAsNumber"
          @change="commit('volume')" @pointercancel="volume = undefined" />
        <output>{{ Math.round((volume ?? state.volume) * 100) }}%</output>
      </div>
      <label>倍速
        <select class="input" :value="state.rate" @change="send('rate', Number(($event.target as HTMLSelectElement).value))">
          <option v-for="rate in SPEED_STEPS" :key="rate" :value="rate">{{ rate }}×</option>
        </select>
      </label>
    </section>
    <p v-else-if="state">等待桌面播放器就绪…</p>
  </main>
</template>

<style scoped>
main { width: min(100%, 480px); margin: auto; padding: max(24px, env(safe-area-inset-top)) 18px; }
header, .times, .transport, .sound, label { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
header strong { margin-right: auto; }
p { margin: 24px 0; color: var(--text-muted); font-size: 14px; }
.online { color: var(--success); }
.online::before { content: '●'; margin-right: 8px; }
.warning { color: var(--warning); }
section { padding: clamp(16px, 5vw, 28px); }
h1 { font-size: 20px; line-height: 1.5; margin-bottom: 18px; overflow-wrap: anywhere; }
.times, output { color: var(--text-muted); font: 13px var(--font-mono); }
output { width: 5ch; text-align: right; }
input { width: 100%; min-width: 0; height: 44px; accent-color: var(--accent); }
.transport { margin: 26px 0; justify-content: space-evenly; }
.transport button { border: none; color: var(--text); cursor: pointer; display: grid; place-items: center; border-radius: 50%; background: var(--surface-3); width: 54px; height: 54px; }
.transport button.main { background: var(--accent); color: white; width: 76px; height: 76px; }
button:disabled { opacity: .32; }
button:active { transform: scale(.94); }
.sound button { min-height: 44px; padding: 0 10px; }
label { border-top: 1px solid var(--border); padding-top: 18px; margin-top: 20px; }
select { width: 50%; min-height: 44px; }
</style>
