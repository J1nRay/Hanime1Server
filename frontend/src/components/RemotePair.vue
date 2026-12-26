<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import QrcodeVue from 'qrcode.vue'
import AppIcon from './AppIcon.vue'
import { pairingOrigins, remoteSocket, type Playback } from '@/utils/remote'

const props = defineProps<{
  media?: HTMLVideoElement | null
  video: string
  title: string
  prev: boolean
  next: boolean
  blocked: boolean
}>()
const emit = defineEmits<{ step: [direction: 1 | -1]; play: []; seek: [seconds: number] }>()
const panel = ref<HTMLDialogElement>()
const status = ref('')
const failed = ref(false)
const token = ref('')
const origins = ref<string[]>([])
const origin = ref('')
const seconds = ref(0)
const paired = ref(false)
const reconnecting = computed(() => !paired.value && !token.value && seconds.value > 0)
const link = computed(() => origin.value + '/remote#' + token.value)
let socket: WebSocket | undefined
let timer: number | undefined
let deadline = 0
let lastSent = 0
let previous = ''

function publish(force = false) {
  if (!socket || socket.readyState !== WebSocket.OPEN || socket.bufferedAmount > 8192) return
  const now = Date.now()
  if (!paired.value && deadline) {
    seconds.value = Math.max(0, Math.ceil((deadline - now) / 1000))
    if (!seconds.value) return stop('配对已过期，请重新扫码')
  }
  const v = props.media
  const state: Playback = {
    type: 'state', video: v ? props.video : '', title: Array.from(props.title).slice(0, 256).join(''),
    duration: v && Number.isFinite(v.duration) ? v.duration : 0,
    position: v?.currentTime || 0, paused: v?.paused ?? true, rate: v?.playbackRate || 1,
    volume: v?.volume ?? 1, muted: v?.muted ?? false, prev: props.prev, next: props.next,
    blocked: props.blocked,
  }
  const data = JSON.stringify(state)
  if (!force && (!paired.value || previous === data) && now - lastSent < 15000) return
  socket.send(data)
  previous = data
  lastSent = now
}

watch(() => props.media, (media, _, cleanup) => {
  const update = () => publish()
  const events = ['play', 'pause', 'seeked', 'volumechange', 'ratechange', 'loadedmetadata']
  events.forEach((name) => media?.addEventListener(name, update))
  cleanup(() => events.forEach((name) => media?.removeEventListener(name, update)))
  publish()
})

function stop(reason = '') {
  window.clearInterval(timer)
  socket?.close()
  socket = undefined
  token.value = ''
  paired.value = false
  deadline = 0
  seconds.value = 0
  status.value = reason
  failed.value = !!reason
  if (!reason) panel.value?.close()
}

function start() {
  stop('正在连接…')
  failed.value = false
  const ws = remoteSocket('host')
  socket = ws
  ws.onclose = () => {
    if (socket === ws) stop('连接已断开，请重新配对')
  }
  ws.onmessage = ({ data }) => {
    if (socket !== ws) return
    const msg = JSON.parse(data)
    if (msg.type === 'pair') {
      origins.value = pairingOrigins(location.origin, msg.ips)
      origin.value = origins.value[0]
      token.value = msg.token
      status.value = '使用手机相机扫码'
      deadline = Date.now() + msg.ttl * 1000
      publish(true)
      timer = window.setInterval(publish, 500)
    } else if (msg.type === 'connected') {
      paired.value = true
      token.value = ''
      status.value = '手机已连接'
      panel.value?.close()
      publish(true)
    } else if (msg.type === 'ended') {
      stop()
    } else if (msg.type === 'disconnected') {
      paired.value = false
      seconds.value = 60
      deadline = Date.now() + 60000
      status.value = '等待手机重连'
    } else {
      const v = props.media
      if (!paired.value || !v || msg.video !== props.video) return
      switch (msg.type) {
        case 'prev': if (props.prev) emit('step', -1); break
        case 'next': if (props.next) emit('step', 1); break
        case 'pause': v.pause(); break
        case 'play': emit('play'); break
        case 'seek': emit('seek', msg.value); break
        case 'mute': v.muted = !v.muted; break
        case 'volume': v.volume = msg.value; v.muted = false; break
        case 'rate': v.playbackRate = msg.value; break
      }
      publish(true)
    }
  }
}

function openPanel() {
  panel.value?.showModal()
  if (!socket) start()
}
onBeforeUnmount(() => stop())
</script>

<template>
  <button type="button" class="btn btn--ghost btn--sm pair-button" @click="openPanel">
    <AppIcon name="phone" :size="16" />{{ paired || reconnecting ? status : '手机遥控' }}
  </button>
  <dialog ref="panel" aria-labelledby="pair-title" @keydown.stop @cancel.prevent="paired || reconnecting ? panel?.close() : stop()">
    <header>
      <strong id="pair-title">手机遥控</strong>
      <button class="btn btn--ghost btn--sm" aria-label="关闭" @click="paired || reconnecting ? panel?.close() : stop()">
        <AppIcon name="x" :size="16" />
      </button>
    </header>
    <p role="status">{{ status }}</p>
    <template v-if="token">
      <QrcodeVue class="code" :value="link" :size="204" render-as="svg" level="M" />
      <select v-if="origins.length > 1" v-model="origin" class="input" aria-label="连接地址">
        <option v-for="url in origins" :key="url" :value="url">{{ url }}</option>
      </select>
      <code v-else>{{ origin }}</code>
      <p>请连接同一可信局域网，确认服务监听局域网地址且端口可达。localhost 仅本机可用。</p>
      <small>一次性二维码，请勿分享</small> · {{ seconds }}s
    </template>
    <template v-else-if="paired">
      <p>切集保持连接，离开详情页将结束遥控。</p>
      <button class="btn btn--primary" @click="stop()">断开遥控</button>
    </template>
    <template v-else-if="reconnecting">
      <p>{{ seconds }}s</p>
      <button class="btn btn--ghost" @click="stop()">断开遥控</button>
      <button class="btn btn--primary" @click="start">重新配对</button>
    </template>
    <button v-else-if="failed" class="btn btn--primary" @click="start">重新配对</button>
  </dialog>
</template>

<style scoped>
.pair-button { margin-left: auto; }
dialog {
  margin: auto; width: min(360px, 92vw); padding: 20px; background: var(--surface);
  color: var(--text); border: 1px solid var(--border-strong); border-radius: var(--radius-lg);
  text-align: center; box-shadow: var(--shadow-pop); overflow-wrap: anywhere;
}
dialog::backdrop { background: #040409b8; }
header { display: flex; justify-content: space-between; align-items: center; }
p { color: var(--text-muted); margin: 14px 0; font-size: 14px; }
.code { display: block; margin: 16px auto; border: 20px solid white; box-sizing: content-box; max-width: calc(100% - 40px); height: auto; }
</style>
