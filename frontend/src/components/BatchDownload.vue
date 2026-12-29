<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useDownloadsStore } from '@/stores/downloads'
import { useToast } from '@/stores/toast'
import { getApiErrorMessage } from '@/api/http'
import AppIcon from './AppIcon.vue'

const router = useRouter()
const route = useRoute()
const store = useDownloadsStore()
const toast = useToast()
const quality = ref('')
// 允许跨页勾选，但切换栏目或筛选后不要误下载已隐藏的作品。
watch(() => {
  const { page, ...filters } = route.query
  return route.path + JSON.stringify(filters)
}, () => { store.selected = [] })

async function submit() {
  const ids = store.selected.map(item => item.video_id)
  if (!ids.length || store.submitting) return
  store.submitting = true
  try {
    // 单批接口上限 100，失败时保留尚未提交的勾选。
    for (let i = 0; i < ids.length; i += 100) {
      const records = await store.startBatch(ids.slice(i, i + 100), quality.value || undefined)
      const submitted = new Set(records.map(item => item.video_id))
      store.selected = store.selected.filter(item => !submitted.has(item.video_id))
    }
    toast.success('已提交下载任务，重复任务自动合并')
  } catch (e) {
    toast.error(getApiErrorMessage(e, '批量下载失败'))
  } finally {
    store.submitting = false
  }
}
</script>

<template>
  <aside v-if="store.selected.length" class="batch card" aria-label="批量播放或下载">
    <span aria-live="polite">已选 {{ store.selected.length }}</span>
    <button class="btn btn--soft btn--sm" :disabled="store.submitting"
      @click="router.push(store.startQueue(store.selected, store.selected[0].video_id))">
      <AppIcon name="play" :size="16" />按勾选顺序播放
    </button>
    <select v-model="quality" class="select" aria-label="下载清晰度" :disabled="store.submitting">
      <option value="">默认画质</option>
      <option v-for="q in ['1080p', '720p', '480p']" :key="q">{{ q }}</option>
    </select>
    <button class="btn btn--primary btn--sm" :disabled="store.submitting" @click="submit">
      <AppIcon name="download" :size="16" />批量下载
    </button>
    <button class="clear" aria-label="取消选择" title="取消选择" :disabled="store.submitting" @click="store.selected = []">
      <AppIcon name="x" :size="18" />
    </button>
  </aside>
</template>

<style scoped>
.batch { display: flex; align-items: center; justify-content: center; gap: 12px; position: fixed; z-index: 49; bottom: 24px; left: 50%; transform: translateX(-50%); border-radius: 18px; padding: 10px 14px; box-shadow: var(--shadow-pop); font-size: 14px; white-space: nowrap; }
.select { width: auto; font-size: 13px; height: 36px; }
.clear { display: grid; place-items: center; color: var(--text-muted); border: 0; width: 30px; height: 34px; background: transparent; cursor: pointer; }
.clear:hover { color: var(--accent); }
@media (max-width: 860px) {
  .batch { bottom: calc(var(--tabbar-height) + env(safe-area-inset-bottom) + 8px); gap: 6px; padding: 8px; font-size: 12px; max-width: 96vw; flex-wrap: wrap; width: max-content; }
  .select { max-width: 95px; padding-left: 7px; }
}
</style>
