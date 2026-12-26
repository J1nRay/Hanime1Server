<script setup lang="ts">
const props = withDefaults(defineProps<{ modelValue: boolean; label?: string; description?: string; disabled?: boolean }>(), {
  label: '',
  description: '',
  disabled: false,
})

const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

function toggle() {
  if (props.disabled) return
  emit('update:modelValue', !props.modelValue)
}
</script>

<template>
  <label class="toggle" :class="{ 'is-disabled': disabled }">
    <button
      type="button"
      role="switch"
      class="toggle__switch"
      :class="{ 'is-on': modelValue }"
      :aria-checked="modelValue"
      :disabled="disabled"
      @click="toggle"
    >
      <span class="toggle__thumb"></span>
    </button>
    <span v-if="label || description" class="toggle__text">
      <span v-if="label" class="toggle__label">{{ label }}</span>
      <span v-if="description" class="toggle__desc">{{ description }}</span>
    </span>
  </label>
</template>

<style scoped>
.toggle {
  display: flex;
  width: 100%;
  align-items: flex-start;
  gap: 12px;
  cursor: pointer;
  user-select: none;
}

.toggle.is-disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.toggle__switch {
  position: relative;
  flex: none;
  width: 44px;
  height: 26px;
  margin-top: 1px;
  padding: 0;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-pill);
  background: var(--surface-3);
  cursor: pointer;
  transition: background-color var(--transition-base), border-color var(--transition-base);
}

.toggle__switch.is-on {
  background: linear-gradient(135deg, var(--accent), var(--accent-strong));
  border-color: transparent;
}

.toggle__thumb {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #fff;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.3);
  transition: transform var(--transition-base);
}

.toggle__switch.is-on .toggle__thumb {
  transform: translateX(18px);
}

.toggle__text {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.toggle__label {
  font-size: 14px;
  font-weight: 600;
  color: var(--text);
  line-height: 1.5;
}

.toggle__desc {
  font-size: 12px;
  line-height: 1.55;
  color: var(--text-faint);
}
</style>
