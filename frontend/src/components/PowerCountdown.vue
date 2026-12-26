<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { getApiErrorMessage } from '@/api/http'
import { useDownloadsStore } from '@/stores/downloads'
import { useToast } from '@/stores/toast'
import AppIcon from './AppIcon.vue'

const store = useDownloadsStore()
const toast = useToast()
const now = ref(Date.now())
const cancelling = ref(false)
let timer: number | null = null

const pending = computed(() => store.powerPending)
const action = computed(() => store.power?.pending_action || 'shutdown')
const actionLabel = computed(() => (action.value === 'shutdown' ? '关机' : '休眠'))
const remaining = computed(() => {
  const deadline = store.power?.deadline
  if (deadline) {
    const ts = Date.parse(deadline)
    if (!Number.isNaN(ts)) return Math.max(0, Math.ceil((ts - now.value) / 1000))
  }
  return Math.max(0, store.power?.remaining_seconds || 0)
})

function startTimer() {
  stopTimer()
  now.value = Date.now()
  timer = window.setInterval(() => {
    now.value = Date.now()
  }, 500)
}

function stopTimer() {
  if (timer !== null) {
    window.clearInterval(timer)
    timer = null
  }
}

watch(
  pending,
  (value) => {
    if (value) startTimer()
    else stopTimer()
  },
  { immediate: true },
)

onBeforeUnmount(stopTimer)

async function cancel() {
  if (cancelling.value) return
  cancelling.value = true
  try {
    await store.cancelPower()
  } catch (e) {
    toast.error(getApiErrorMessage(e, '取消失败'))
  } finally {
    cancelling.value = false
  }
}
</script>

<template>
  <transition name="fade">
    <div v-if="pending" class="power-banner" role="alert">
      <div class="container power-banner__inner">
        <span class="power-banner__icon"><AppIcon name="power" :size="17" /></span>
        <p class="power-banner__text">
          <strong>全部下载完成</strong>
          <span>· {{ remaining }} 秒后自动{{ actionLabel }}</span>
        </p>
        <button type="button" class="btn btn--primary btn--sm" :disabled="cancelling" @click="cancel">
          <span v-if="cancelling" class="spinner" style="width: 13px; height: 13px"></span>
          <AppIcon v-else name="x" :size="14" />取消自动{{ actionLabel }}
        </button>
      </div>
    </div>
  </transition>
</template>

<style scoped>
.power-banner {
  position: relative;
  z-index: 45;
  border-bottom: 1px solid rgba(245, 158, 11, 0.35);
  background: linear-gradient(90deg, rgba(245, 158, 11, 0.18), rgba(239, 68, 68, 0.14));
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
}

.power-banner__inner {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  min-height: 52px;
  padding-top: 8px;
  padding-bottom: 8px;
}

.power-banner__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 10px;
  flex: none;
  background: var(--warning-soft);
  color: var(--warning);
}

.power-banner__text {
  flex: 1;
  min-width: 180px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 13.5px;
  line-height: 1.5;
  font-variant-numeric: tabular-nums;
}

.power-banner__text strong {
  color: var(--warning);
  font-weight: 800;
}

.power-banner__text span {
  color: var(--text);
  font-weight: 600;
}
</style>
