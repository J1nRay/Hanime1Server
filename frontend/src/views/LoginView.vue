<script setup lang="ts">
import { ref } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { getApiErrorMessage } from '@/api/http'
import AppIcon from '@/components/AppIcon.vue'
import LanguageSwitcher from '@/components/LanguageSwitcher.vue'

const emit = defineEmits<{ success: [] }>()
const auth = useAuthStore()

const password = ref('')
const show = ref(false)
const loading = ref(false)
const error = ref('')

async function submit() {
  if (loading.value) return
  const value = password.value
  if (!value) {
    error.value = '请输入访问密码'
    return
  }
  loading.value = true
  error.value = ''
  try {
    await auth.login(value)
    password.value = ''
    emit('success')
  } catch (e) {
    error.value = getApiErrorMessage(e, '登录失败，请重试')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login">
    <div class="login__glow" aria-hidden="true"></div>

    <div class="login__lang"><LanguageSwitcher /></div>

    <form class="login__card card" @submit.prevent="submit">
      <div class="login__brand">
        <img class="login__mark" src="/favicon.svg?v=2" width="38" height="38" alt="" />
        <span class="login__name">Hanime<span>1</span>Server</span>
      </div>

      <span class="login__eyebrow">PROTECTED</span>
      <h1>需要访问密码</h1>
      <p class="login__desc">该服务已启用访问保护。输入访问密码后即可继续浏览、播放与下载。</p>

      <label class="field login__field">
        <span class="field__label">访问密码</span>
        <div class="login__input-wrap">
          <AppIcon name="lock" :size="17" />
          <input
            v-model="password"
            class="input login__input"
            :type="show ? 'text' : 'password'"
            placeholder="请输入访问密码"
            autocomplete="current-password"
            autofocus
          />
          <button type="button" class="login__eye" :aria-label="show ? '隐藏密码' : '显示密码'" :title="show ? '隐藏密码' : '显示密码'" @click="show = !show">
            <AppIcon :name="show ? 'eye-off' : 'eye'" :size="17" />
          </button>
        </div>
      </label>

      <p v-if="error" class="login__error" role="alert">
        <AppIcon name="alert-circle" :size="15" /><span>{{ error }}</span>
      </p>

      <button type="submit" class="btn btn--primary btn--block login__submit" :disabled="loading">
        <span v-if="loading" class="spinner" style="width: 16px; height: 16px"></span>
        <AppIcon v-else name="lock-open" :size="16" />解锁进入
      </button>

      <p class="login__hint">
        访问密码通过 <code>.env</code> 中的 <code>ACCESS_PASSWORD</code> 配置；登录状态会在当前设备保持 30 天。
      </p>
    </form>
  </div>
</template>

<style scoped>
.login {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  padding: 28px 16px;
  overflow: hidden;
}

.login__lang {
  position: absolute;
  top: 18px;
  right: 20px;
  z-index: 2;
}

.login__glow {
  position: absolute;
  inset: 0;
  background: radial-gradient(620px 380px at 22% 18%, var(--accent-soft), transparent 65%),
    radial-gradient(560px 360px at 82% 82%, rgba(255, 180, 84, 0.14), transparent 65%);
  pointer-events: none;
}

.login__card {
  position: relative;
  z-index: 1;
  width: min(430px, 100%);
  padding: 34px 32px 28px;
  border-radius: 24px;
  box-shadow: var(--shadow-pop);
}

.login__brand {
  display: flex;
  align-items: center;
  gap: 10px;
}

.login__mark {
  flex: none;
  border-radius: 12px;
  box-shadow: 0 8px 22px -8px var(--accent-glow);
}

.login__name {
  font-size: 18px;
  font-weight: 800;
  letter-spacing: -0.02em;
}

.login__name span {
  color: var(--accent);
  margin: 0 1px;
}

.login__eyebrow {
  display: block;
  margin-top: 26px;
  color: var(--accent);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.18em;
}

.login__card h1 {
  margin-top: 6px;
  font-size: 25px;
  font-weight: 800;
  letter-spacing: -0.01em;
}

.login__desc {
  margin-top: 8px;
  color: var(--text-muted);
  font-size: 14px;
  line-height: 1.7;
}

.login__field {
  margin-top: 22px;
}

.login__input-wrap {
  position: relative;
  display: flex;
  align-items: center;
}

.login__input-wrap > :deep(.app-icon) {
  position: absolute;
  left: 14px;
  color: var(--text-faint);
  pointer-events: none;
}

.login__input {
  height: 46px;
  padding-left: 41px;
  padding-right: 46px;
  font-size: 15px;
}

.login__eye {
  position: absolute;
  right: 7px;
  top: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border: none;
  border-radius: 50%;
  background: transparent;
  color: var(--text-faint);
  cursor: pointer;
  transform: translateY(-50%);
  transition: color var(--transition-fast), background-color var(--transition-fast);
}

.login__eye:hover {
  color: var(--text);
  background: var(--surface-3);
}

.login__error {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin-top: 12px;
  padding: 9px 12px;
  border-radius: 10px;
  background: var(--danger-soft);
  color: var(--danger);
  font-size: 13px;
  line-height: 1.5;
}

.login__error :deep(.app-icon) {
  margin-top: 2px;
}

.login__submit {
  height: 46px;
  margin-top: 18px;
  font-size: 15px;
}

.login__hint {
  margin-top: 16px;
  color: var(--text-faint);
  font-size: 12px;
  line-height: 1.75;
}

.login__hint code {
  padding: 1px 6px;
  border-radius: 6px;
  background: var(--surface-2);
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 11px;
}

@media (max-width: 440px) {
  .login__card {
    padding: 26px 20px 22px;
  }
}
</style>
