<script setup lang="ts">
import { useToast } from '@/stores/toast'
import AppIcon from './AppIcon.vue'

const { items, dismiss } = useToast()
const ICON_MAP = { success: 'check', error: 'alert-circle', info: 'info' } as const
</script>

<template>
  <div class="toast-host" role="status" aria-live="polite">
    <transition-group name="toast">
      <div v-for="item in items" :key="item.id" class="toast" :class="`toast--${item.type}`" @click="dismiss(item.id)">
        <span class="toast__icon"><AppIcon :name="ICON_MAP[item.type]" :size="16" :stroke-width="2.2" /></span>
        <span class="toast__message">{{ item.message }}</span>
      </div>
    </transition-group>
  </div>
</template>

<style scoped>
.toast-host {
  position: fixed;
  left: 50%;
  bottom: 30px;
  z-index: 200;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  width: max-content;
  max-width: min(92vw, 520px);
  transform: translateX(-50%);
  pointer-events: none;
}

/* 为底部的保存栏与批量下载操作留出空间。 */
:global(.app-shell:has(.settings-aside, .batch) .toast-host) { margin-bottom: 68px; }

.toast {
  max-width: 100%;
  overflow-wrap: anywhere;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 18px 11px 12px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-pill);
  background: var(--surface);
  color: var(--text);
  font-size: 14px;
  font-weight: 500;
  line-height: 1.4;
  box-shadow: var(--shadow-pop);
  cursor: pointer;
  pointer-events: auto;
}

.toast__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  flex: none;
}

.toast--success .toast__icon {
  background: var(--success-soft);
  color: var(--success);
}
.toast--error .toast__icon {
  background: var(--danger-soft);
  color: var(--danger);
}
.toast--info .toast__icon {
  background: var(--info-soft);
  color: var(--info);
}

.toast-enter-active,
.toast-leave-active {
  transition: opacity 0.2s ease, transform 0.25s var(--ease-out);
}
.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translateY(12px) scale(0.96);
}

@media (max-width: 520px) {
  :global(.app-shell:has(.settings-aside, .batch) .toast-host) { margin-bottom: 96px; }
}

@media (max-width: 760px) {
  .toast-host {
    bottom: calc(var(--tabbar-height) + 16px + env(safe-area-inset-bottom, 0px));
  }
}
</style>
