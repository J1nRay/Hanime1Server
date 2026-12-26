<script setup lang="ts">
withDefaults(defineProps<{ count?: number }>(), { count: 12 })
</script>

<template>
  <div class="video-grid" aria-hidden="true">
    <div v-for="index in count" :key="index" class="loading-grid__card">
      <div class="skeleton loading-grid__thumb"></div>
      <div class="skeleton" style="width: 92%; height: 14px; margin-top: 12px"></div>
      <div class="skeleton" style="width: 58%; height: 14px; margin-top: 8px"></div>
      <div class="skeleton" style="width: 40%; height: 11px; margin-top: 10px"></div>
    </div>
  </div>
</template>

<style scoped>
.loading-grid__thumb {
  aspect-ratio: 16 / 9;
  border-radius: 12px;
}
</style>
