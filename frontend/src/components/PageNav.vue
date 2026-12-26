<script setup lang="ts">
import { computed } from 'vue'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ current: number; total: number }>()
defineEmits<{ page: [value: number] }>()
const pageWindow = computed<number[]>(() => {
  const total = props.total
  const page = props.current
  if (total <= 1) return []
  const pages = new Set<number>([1, total, page, page - 1, page + 1])
  if (page <= 3) [2, 3, 4].forEach((p) => pages.add(p))
  if (page >= total - 2) [total - 1, total - 2, total - 3].forEach((p) => pages.add(p))
  return Array.from(pages)
    .filter((p) => p >= 1 && p <= total)
    .sort((a, b) => a - b)
})
</script>

<template>
  <nav v-if="total > 1" class="pagination" aria-label="分页">
    <button type="button" class="btn btn--ghost btn--sm" :disabled="current <= 1" @click="$emit('page', current - 1)">
      <AppIcon name="chevron-left" :size="15" />上一页
    </button>

    <template v-for="(page, index) in pageWindow" :key="page">
      <span v-if="index > 0 && page - pageWindow[index - 1] > 1" class="pagination__gap">…</span>
      <button
        type="button"
        class="pagination__page"
        :class="{ 'is-active': page === current }"
        :aria-current="page === current ? 'page' : undefined"
        @click="$emit('page', page)"
      >
        {{ page }}
      </button>
    </template>

    <button type="button" class="btn btn--ghost btn--sm" :disabled="current >= total" @click="$emit('page', current + 1)">
      下一页<AppIcon name="chevron-right" :size="15" />
    </button>
  </nav>
</template>

<style scoped>
.pagination {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 6px;
  margin-top: 34px;
}

.pagination__page {
  min-width: 36px;
  height: 36px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--surface);
  color: var(--text-muted);
  font-family: inherit;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: all var(--transition-fast);
}

.pagination__page:hover {
  color: var(--text);
  border-color: var(--border-strong);
  background: var(--surface-2);
}

.pagination__page.is-active {
  background: var(--accent);
  border-color: var(--accent);
  color: #fff;
}

.pagination__gap {
  padding: 0 2px;
  color: var(--text-faint);
}

@media (max-width: 540px) {
  .pagination { gap: 4px; }
  .pagination__page { min-width: 30px; padding-inline: 5px; }
  .pagination .btn { font-size: 0; gap: 0; width: 32px; padding: 0; }
}
</style>
