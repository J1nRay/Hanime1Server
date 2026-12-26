<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref } from 'vue'
import AppIcon from './AppIcon.vue'

defineProps<{ label: string; icon?: string }>()
const root = ref<HTMLElement>()
const trigger = ref<HTMLButtonElement>()
const panel = ref<HTMLElement>()
const open = ref(false)

function outside(event: Event) {
  if (!root.value?.contains(event.target as Node)) close()
}
function close(restore = false) {
  open.value = false
  document.removeEventListener('pointerdown', outside)
  document.removeEventListener('focusin', outside)
  if (restore) trigger.value?.focus()
}
async function show() {
  open.value = true
  document.addEventListener('pointerdown', outside)
  document.addEventListener('focusin', outside)
  await nextTick()
  const target = panel.value?.querySelector<HTMLElement>('[aria-pressed="true"], .is-active')
    ?? panel.value?.querySelector<HTMLElement>('button, a')
  target?.focus()
}
function move(step: number) {
  const choices = Array.from(panel.value?.querySelectorAll<HTMLElement>('button, a') || [])
  const i = choices.indexOf(document.activeElement as HTMLElement)
  choices[(i + step + choices.length) % choices.length]?.focus()
}
onBeforeUnmount(() => close())
</script>

<template>
  <div ref="root" class="header-menu" @keydown.stop>
    <button type="button" ref="trigger" class="trigger" :aria-label="label" :title="label" :aria-expanded="open"
      @click="open ? close() : show()" @keydown.down.prevent="show" @keydown.esc="close(true)">
      <AppIcon v-if="icon" :name="icon" :size="16" />
      <slot name="label" />
      <AppIcon class="arrow" name="chevron-down" :size="13" />
    </button>
    <div v-if="open" ref="panel" class="menu card" @click="close(true)"
      @keydown.esc="close(true)" @keydown.down.prevent="move(1)" @keydown.up.prevent="move(-1)">
      <slot />
    </div>
  </div>
</template>

<style scoped>
.header-menu { position: relative; flex: none; }
.trigger, .menu :deep(:is(button, a)) {
  display: flex; align-items: center; gap: 8px; background: transparent; color: var(--text-muted);
  border: 0; font-weight: 600; cursor: pointer; white-space: nowrap;
}
.trigger { height: 38px; padding: 0 12px; font-size: 13px; border-radius: 22px; }
.lang-switch .trigger { background: var(--surface); border: 1px solid var(--border); font-size: 12px; }
.trigger:hover, .trigger[aria-expanded="true"], .current .trigger { color: var(--accent); background: var(--accent-soft); }
.arrow { transition: transform var(--transition-fast); }
[aria-expanded="true"] .arrow { transform: rotate(180deg); }
.menu {
  position: absolute; z-index: 3; inset: calc(100% + 10px) 0 auto auto;
  padding: 6px; width: max-content; min-width: 172px; max-width: min(260px, 80vw);
  max-height: min(420px, 70dvh); overflow: auto; background: var(--surface);
  box-shadow: var(--shadow-pop); border-radius: 16px; border: 1px solid var(--border-strong);
}
.menu :deep(:is(button, a)) {
  justify-content: space-between; width: 100%; min-height: 40px; padding: 8px 12px;
  border-radius: 10px; font-size: 14px; white-space: normal; overflow-wrap: anywhere;
}
.menu :deep(:is(button, a):hover) { background: var(--surface-2); color: var(--text); }
.menu :deep([aria-pressed=true]), .menu :deep(a.is-active) { background: var(--accent-soft); color: var(--accent); }
@media (max-width: 860px) {
  .trigger { padding: 0 9px; gap: 4px; }
  .menu { max-width: 60vw; }
  .channels .menu { right: -90px; }
}
@media (max-width: 540px) {
  .trigger { width: 36px; justify-content: center; }
  .arrow, .trigger :deep(span) { display: none; }
}
</style>
