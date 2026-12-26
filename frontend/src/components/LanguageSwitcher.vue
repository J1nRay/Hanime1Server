<script setup lang="ts">
import { locale, setLocale, LOCALE_OPTIONS } from '@/i18n'
import AppIcon from './AppIcon.vue'
import HeaderMenu from './HeaderMenu.vue'
</script>

<template>
  <HeaderMenu class="lang-switch" data-no-i18n label="Language" icon="languages">
    <template #label><span>{{ LOCALE_OPTIONS.find(option => option.value === locale)?.label }}</span></template>
    <button v-for="option in LOCALE_OPTIONS" :key="option.value" type="button"
      :lang="option.value" :aria-pressed="locale === option.value" @click="setLocale(option.value)">
      {{ option.label }}
      <AppIcon v-if="locale === option.value" name="check" :size="16" />
    </button>
  </HeaderMenu>
</template>
