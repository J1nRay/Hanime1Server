<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AppIcon from './AppIcon.vue'

/**
 * 智能图片：优先走后端图片代理（本地磁盘缓存、规避防盗链），
 * 代理失败时回退直连原图，仍失败则显示占位图。
 */
const props = withDefaults(
  defineProps<{ src?: string | null; alt?: string; eager?: boolean; icon?: string }>(),
  { src: '', alt: '', eager: false, icon: 'film' },
)

const stage = ref<0 | 1 | 2>(0) // 0=代理 1=直连 2=失败
const loaded = ref(false)
const shape = ref('')

function onLoad(event: Event) {
  const img = event.target as HTMLImageElement
  const ratio = img.naturalWidth / img.naturalHeight
  shape.value = ratio < 0.88 ? 'portrait' : ratio < 1.18 ? 'square' : ratio < 1.55 ? 'classic' : ''
  loaded.value = true
}

watch(
  () => props.src,
  () => {
    shape.value = ''
    stage.value = 0
    loaded.value = false
  },
)

const currentSrc = computed(() => {
  const src = props.src || ''
  if (!src) return ''
  if (stage.value === 0) return `/api/media/image?url=${encodeURIComponent(src)}`
  if (stage.value === 1) return src
  return ''
})

function onError() {
  if (stage.value === 0) {
    stage.value = 1
  } else {
    stage.value = 2
  }
  loaded.value = false
}
</script>

<template>
  <div class="smart-image" :data-shape="shape || undefined" :class="{ 'is-loaded': loaded, avatar: icon === 'user' }">
    <img
      v-if="currentSrc"
      :src="currentSrc"
      :alt="alt"
      :loading="eager ? 'eager' : 'lazy'"
      decoding="async"
      draggable="false"
      @load="onLoad"
      @error="onError"
    />
    <div v-if="!loaded" class="smart-image__placeholder">
      <AppIcon :name="icon" :size="24" />
    </div>
  </div>
</template>

<style scoped>
.smart-image {
  position: relative;
  width: 100%;
  height: 100%;
  overflow: hidden;
  background: var(--surface-2);
}

.smart-image img {
  width: 100%;
  height: 100%;
  display: block;
  object-fit: contain;
  opacity: 0;
  transition: opacity 0.45s var(--ease-out), transform 0.5s var(--ease-out);
}

.smart-image.avatar img { object-fit: cover; }

.smart-image.is-loaded img {
  opacity: 1;
}

.smart-image__placeholder {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text-faint);
  background: linear-gradient(135deg, var(--surface-2), var(--surface-3));
}
</style>
