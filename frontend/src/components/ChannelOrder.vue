<script setup lang="ts">
import { computed, ref } from 'vue'
import { defaults, useChannels } from '@/stores/channels'
import AppIcon from './AppIcon.vue'

const channels = useChannels()
const drag = ref(-1)
const available = computed(() => defaults.filter(d => !channels.pins.some(c => c.key === d.key)))
</script>

<template>
  <ol class="order">
    <li v-for="(item, i) in channels.pins" :key="item.key" draggable="true"
      :class="{ moving: drag === i }" @dragstart="drag = i" @dragend="drag = -1"
      @dragover.prevent @drop.prevent="channels.move(drag, i); drag = -1">
      <AppIcon name="grip" :size="17" /><strong>{{ item.title }}</strong>
      <button type="button" aria-label="上移" :disabled="!i" @click="channels.move(i, i - 1)"><AppIcon name="chevron-up" /></button>
      <button type="button" aria-label="下移" :disabled="i === channels.pins.length - 1" @click="channels.move(i, i + 1)"><AppIcon name="chevron-down" /></button>
      <button type="button" aria-label="从顶栏移除" @click="channels.toggle(item)"><AppIcon name="x" /></button>
    </li>
  </ol>
  <div class="actions">
    <button v-for="item in available" :key="item.key" class="btn btn--ghost btn--sm" @click="channels.toggle(item)">
      <AppIcon name="plus" :size="14" />{{ item.title }}
    </button>
    <button class="btn btn--ghost btn--sm" @click="channels.reset()">恢复默认栏目</button>
  </div>
</template>

<style scoped>
.order { display: grid; gap: 6px; padding: 0; margin: 0; }
li, .actions { display: flex; gap: 6px; align-items: center; }
li { padding: 6px 10px; background: var(--surface-2); border-radius: 12px; cursor: grab; color: var(--text-muted); }
li.moving { opacity: .5; }
strong { flex: 1; color: var(--text); font-size: 14px; overflow-wrap: anywhere; }
li button { border: 0; border-radius: 9px; background: transparent; color: inherit; display: grid; place-items: center; width: 34px; height: 34px; cursor: pointer; }
li button:hover { color: var(--accent); background: var(--accent-soft); }
li button:disabled { opacity: .3; cursor: default; }
.actions { flex-wrap: wrap; margin-top: 16px; }
</style>
