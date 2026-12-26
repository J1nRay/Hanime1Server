<script setup lang="ts">
import AppIcon from './AppIcon.vue'

withDefaults(
  defineProps<{
    title?: string
    message: string
    retryText?: string
    hint?: string
  }>(),
  { title: '加载失败', retryText: '重新加载', hint: '' },
)

defineEmits<{ retry: [] }>()
</script>

<template>
  <div class="error-state">
    <div class="error-state__icon"><AppIcon name="alert-circle" :size="28" /></div>
    <h3>{{ title }}</h3>
    <p class="error-state__message">{{ message }}</p>
    <p v-if="hint" class="error-state__hint">{{ hint }}</p>
    <div class="error-state__actions">
      <button type="button" class="btn btn--primary" @click="$emit('retry')">
        <AppIcon name="refresh" :size="16" />{{ retryText }}
      </button>
      <router-link to="/settings" class="btn btn--ghost">检查网络与上游设置</router-link>
      <slot />
    </div>
  </div>
</template>

<style scoped>
.error-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 52px 20px;
  text-align: center;
}

.error-state__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 68px;
  height: 68px;
  border-radius: 50%;
  background: var(--danger-soft);
  color: var(--danger);
}

.error-state h3 {
  font-size: 17px;
  font-weight: 700;
}

.error-state__message {
  max-width: 560px;
  color: var(--text-muted);
  font-size: 14px;
  line-height: 1.7;
  word-break: break-word;
}

.error-state__hint {
  max-width: 520px;
  color: var(--text-faint);
  font-size: 13px;
}

.error-state__actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px;
  margin-top: 10px;
}
</style>
