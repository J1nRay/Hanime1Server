<script setup lang="ts">
import AppIcon from './AppIcon.vue'

withDefaults(
  defineProps<{
    icon?: string
    title: string
    description?: string
    actionText?: string
    to?: string
  }>(),
  { icon: 'film', description: '', actionText: '', to: '' },
)

defineEmits<{ action: [] }>()
</script>

<template>
  <div class="empty">
    <div class="empty__icon"><AppIcon :name="icon" :size="30" :stroke-width="1.6" /></div>
    <h3 class="empty__title">{{ title }}</h3>
    <p v-if="description" class="empty__desc">{{ description }}</p>
    <router-link v-if="to && actionText" :to="to" class="btn btn--primary">{{ actionText }}</router-link>
    <button v-else-if="actionText" type="button" class="btn btn--ghost" @click="$emit('action')">{{ actionText }}</button>
    <slot />
  </div>
</template>

<style scoped>
.empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 56px 20px;
  text-align: center;
}

.empty__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 72px;
  height: 72px;
  margin-bottom: 6px;
  border-radius: 24px;
  background: var(--surface-2);
  border: 1px solid var(--border);
  color: var(--text-faint);
}

.empty__title {
  font-size: 17px;
  font-weight: 700;
}

.empty__desc {
  max-width: 420px;
  color: var(--text-muted);
  font-size: 14px;
  line-height: 1.65;
}

.empty :deep(.btn) {
  margin-top: 10px;
}
</style>
