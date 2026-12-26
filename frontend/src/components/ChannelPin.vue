<script setup lang="ts">
import { computed } from 'vue'
import { channelOf, useChannels, type Channel } from '@/stores/channels'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ section: Channel }>()
const channels = useChannels()
const item = computed(() => channelOf(props.section))
const pinned = computed(() => channels.pins.some(c => c.key === item.value.key))
</script>

<template>
  <button v-if="section.query" type="button" :aria-pressed="pinned" :title="pinned ? '从顶栏移除' : '固定到顶栏'"
    :aria-label="pinned ? '从顶栏移除' : '固定到顶栏'" @click="channels.toggle(item)">
    <AppIcon name="pin" :size="15" /><span>{{ pinned ? '已固定' : '固定到顶栏' }}</span>
  </button>
</template>

<style scoped>
button {
  display: inline-flex; align-items: center; gap: 5px; font-size: 12px; cursor: pointer;
  color: var(--text-muted); background: var(--control-bg); border: 1px solid var(--border);
  border-radius: 20px; padding: 0 10px; height: 32px; white-space: nowrap; margin-right: auto;
}
button:hover, [aria-pressed=true] { color: var(--accent); background: var(--accent-soft); border-color: transparent; }
@media (max-width: 650px) { span { display: none; } button { padding: 0 8px; } }
</style>
