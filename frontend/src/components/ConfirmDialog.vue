<script lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'

const message = ref('')
let answer: ((confirmed: boolean) => void) | undefined

export function confirmAction(text: string): Promise<boolean> {
  if (answer || !text) return Promise.resolve(false)
  return new Promise(resolve => {
    answer = resolve
    message.value = text
  })
}
</script>

<script setup lang="ts">
import { useRoute } from 'vue-router'
import AppIcon from './AppIcon.vue'

const dialog = ref<HTMLDialogElement>()
const route = useRoute()
function finish(ok: boolean) {
  dialog.value?.close()
  answer?.(ok)
  answer = undefined
  message.value = ''
}
watch(message, text => {
  if (text) dialog.value?.showModal()
}, { flush: 'post' })
watch(() => route.fullPath, () => finish(false))
onBeforeUnmount(() => finish(false))
</script>

<template>
  <dialog ref="dialog" aria-labelledby="confirm-title" aria-describedby="confirm-text"
    @cancel.prevent="finish(false)" @keydown.stop>
    <h2 id="confirm-title"><AppIcon name="alert-circle" :size="22" />确认操作</h2>
    <p id="confirm-text">{{ message }}</p>
    <footer>
      <button type="button" class="btn btn--ghost" autofocus @click="finish(false)">取消</button>
      <button type="button" class="btn btn--primary" @click="finish(true)">确认</button>
    </footer>
  </dialog>
</template>

<style scoped>
dialog {
  width: min(425px, 92vw); padding: 24px; color: var(--text); background: var(--surface);
  border: 1px solid var(--border-strong); border-radius: 20px; box-shadow: var(--shadow-pop);
}
dialog::backdrop { background: #07070ec2; backdrop-filter: blur(5px); }
h2, footer { display: flex; align-items: center; gap: 10px; font-size: 18px; }
h2 :deep(svg) { color: var(--warning); }
p { margin: 16px 0 24px; color: var(--text-muted); font-size: 14px; white-space: pre-line; overflow-wrap: anywhere; }
footer { justify-content: flex-end; }
footer button { min-width: 88px; }
</style>
