<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch, watchEffect } from 'vue'
import type { VideoItem } from '@/types'
import AppIcon from './AppIcon.vue'
import SmartImage from './SmartImage.vue'

const props = defineProps<{ videos: VideoItem[]; title: string }>()
const covers = computed(() => props.videos.filter(item => item.cover_url))
const cursor = ref(0)
const index = computed(() => {
  const n = covers.value.length
  return n ? ((cursor.value % n) + n) % n : 0
})
const current = computed(() => covers.value[index.value])
const rail = ref<HTMLElement>()
const width = ref(0)
const height = ref(0)
const ratio = ref(16 / 9)
const count = computed(() => Math.min(covers.value.length, 8,
  Math.max(1, Math.round((width.value + 12) / (height.value * ratio.value + 12))),
))

// 两侧各留一张，循环到首尾时沿用原来的节点和滑动方向。
const slots = computed(() => {
  const n = covers.value.length
  if (n <= 1) return current.value ? [{ key: 0, pos: 0, item: current.value }] : []
  return Array.from({ length: count.value + 2 }, (_, i) => {
    const pos = i - 1
    return { key: cursor.value + pos, pos, item: covers.value[(index.value + pos + n) % n] }
  })
})
watch(covers, (items, previous) => {
  cursor.value = 0
  if (items[0]?.cover_url !== previous[0]?.cover_url) ratio.value = 16 / 9
})

function sizeCovers(event: Event) {
  const img = event.target
  if (img instanceof HTMLImageElement && img.closest('.lead') && img.naturalHeight) {
    ratio.value = img.naturalWidth / img.naturalHeight
  }
}

const paused = ref(window.matchMedia('(prefers-reduced-motion: reduce)').matches)
const hovered = ref(false)
const focused = ref(false)
const visible = ref(false)
const pageVisible = ref(!document.hidden)
function visibilityChanged() {
  pageVisible.value = !document.hidden
}
const resize = new ResizeObserver(([entry]) => {
  width.value = entry.contentRect.width
  height.value = entry.contentRect.height
})
const viewport = new IntersectionObserver(([entry]) => { visible.value = entry.isIntersecting })
onMounted(() => {
  document.addEventListener('visibilitychange', visibilityChanged)
  resize.observe(rail.value!)
  viewport.observe(rail.value!)
})
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', visibilityChanged)
  resize.disconnect()
  viewport.disconnect()
})

watchEffect(onCleanup => {
  if (covers.value.length < 2 || paused.value || hovered.value || focused.value || !visible.value || !pageVisible.value) return
  const next = cursor.value + 1
  const timer = window.setTimeout(() => { cursor.value = next }, 2000)
  onCleanup(() => window.clearTimeout(timer))
})
</script>

<template>
  <header class="showcase" :aria-label="title"
    @pointerenter="hovered = $event.pointerType !== 'touch'" @pointerleave="hovered = false"
    @focusin="focused = ($event.target as HTMLElement).matches(':focus-visible')" @focusout="focused = false">
    <Transition name="dissolve">
      <div v-if="current" :key="current.video_id" class="wash" aria-hidden="true">
        <SmartImage :src="current.cover_url" eager />
        <SmartImage v-if="count > 1" :src="slots[count].item.cover_url" eager />
      </div>
    </Transition>
    <div class="intro">
      <div class="eyebrow"><slot /></div>
      <h1 :title="title">{{ title }}</h1>
      <router-link v-if="current" class="name" :to="'/video/' + current.video_id" :title="current.title">
        {{ current.title }}
      </router-link>
      <div v-if="covers.length > 1" class="controls">
        <button type="button" aria-label="上一部" @click="cursor--"><AppIcon name="chevron-left" :size="16" /></button>
        <button type="button" :aria-label="paused ? '继续轮播' : '暂停轮播'" :title="paused ? '继续轮播' : '暂停轮播'"
          @click="paused = !paused"><AppIcon :name="paused ? 'play' : 'pause'" :size="14" /></button>
        <button type="button" aria-label="下一部" @click="cursor++"><AppIcon name="chevron-right" :size="16" /></button>
        <span>{{ index + 1 }} / {{ covers.length }}</span>
      </div>
    </div>
    <div ref="rail" class="rail" @load.capture="sizeCovers">
      <div v-if="count" class="strip" :style="{ '--count': count, '--ratio': ratio }">
        <div v-for="{ key, pos, item } in slots" :key="key" class="slide" :class="{ lead: pos === 0 }"
          :style="{ '--pos': pos }" :inert="pos < 0 || pos >= count">
          <router-link :to="'/video/' + item.video_id" :title="item.title">
            <SmartImage :src="item.cover_url" :alt="item.title" eager />
          </router-link>
        </div>
      </div>
    </div>
  </header>
</template>

<style scoped>
.showcase {
  position: relative;
  isolation: isolate;
  display: grid;
  grid-template-columns: minmax(220px, 27%) minmax(0, 1fr);
  gap: 3%;
  align-items: center;
  height: clamp(196px, 15vw, 258px);
  padding-inline: clamp(24px, 3vw, 60px);
  overflow: hidden;
  border-radius: var(--radius-xl);
  background: linear-gradient(115deg, #251627, #61324f 48%, #282042);
  color: #fff;
}
.wash {
  position: absolute;
  inset: -15% -5%;
  z-index: -2;
  display: flex;
  filter: blur(30px) saturate(1.65);
  pointer-events: none;
}
.wash .smart-image { background: transparent; }
.wash :deep(img) { object-fit: cover; }
.wash :deep(.smart-image__placeholder) { display: none; }
.wash .smart-image + .smart-image {
  position: absolute;
  right: 0;
  width: 66%;
  mask-image: linear-gradient(90deg, transparent, black 80%);
}
.dissolve-enter-active, .dissolve-leave-active { transition: opacity .9s ease; }
.dissolve-enter-from, .dissolve-leave-to { opacity: 0; }
.showcase::before {
  content: '';
  position: absolute;
  inset: 0;
  z-index: -1;
  background: linear-gradient(100deg, #100b1bed, #100c1ca8 27%, #110c2020 66%),
    linear-gradient(0deg, #0d071f80, transparent 70%);
  box-shadow: inset 0 0 0 1px #ffffff17;
  border-radius: inherit;
}
.intro { min-width: 0; }
.eyebrow, .controls { display: flex; align-items: center; gap: 8px; }
.eyebrow :slotted(span) { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.eyebrow { font-size: 13px; font-weight: 700; color: #ffdaaa; }
h1, .name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
h1 { font-size: clamp(26px, 2.4vw, 42px); line-height: 1.25; margin: 6px 0; }
.name { display: block; color: #ffffffd9; font-size: 14px; }
.name:hover { text-decoration: underline; }
.controls { margin-top: 14px; }
.controls span { font-size: 12px; color: #ffffffcf; margin-left: 4px; font-variant-numeric: tabular-nums; }
.controls button {
  display: grid; place-items: center; width: 32px; height: 32px; padding: 0;
  color: white; background: #ffffff16; border: 1px solid #ffffff38; border-radius: 50%; cursor: pointer;
}
.controls button:hover { background: #ffffff38; }
.rail { height: 80%; container-type: size; overflow: clip; overflow-clip-margin: 12px; }
.strip {
  position: relative;
  height: 100%;
  width: min(100%, calc((100cqh * var(--ratio) + 12px) * var(--count) - 12px));
  margin-inline: auto;
}
.slide {
  position: absolute; inset: 0 auto 0 0;
  width: calc((100% + 12px) / var(--count) - 12px);
  transform: translateX(calc((100% + 12px) * var(--pos)));
  display: grid; grid-template-columns: minmax(0, 1fr); align-items: center;
  transition: transform .65s var(--ease-out), opacity .5s;
}
.slide[inert] { opacity: 0; pointer-events: none; }
.slide a {
  display: block;
  width: 100%;
  aspect-ratio: var(--ratio);
  border-radius: clamp(9px, 1vw, 16px);
  box-shadow: 0 8px 24px #08021866;
  transition: transform var(--transition-base), box-shadow var(--transition-base);
}
.slide .smart-image { border-radius: inherit; background: #120e1e80; }
.lead a { box-shadow: 0 0 0 2px #ffffffc9, 0 9px 24px #08021888; }
.slide a:is(:hover, :focus-visible) { transform: translateY(-5px); }
@media (max-width: 760px) {
  .showcase { grid-template-columns: 50% 47%; height: 164px; padding-inline: 16px; border-radius: 18px; }
  .eyebrow, .name { font-size: 12px; }
  .controls { gap: 5px; margin-top: 10px; }
  .controls span { margin: 0; white-space: nowrap; font-size: 11px; }
  .showcase::before { background: linear-gradient(90deg, #110c1ef0, #110c1eb8 48%, #110c1e33); }
}
@media (max-width: 430px) {
  .eyebrow { font-size: 11px; gap: 5px; }
  h1 { font-size: 6vw; }
}
@media (max-width: 370px) {
  .controls span { display: none; }
}
</style>
