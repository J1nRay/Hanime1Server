<script setup lang="ts">
import { useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'

const router = useRouter()
</script>

<template>
  <div class="page not-found">
    <div class="container not-found__inner">
      <div class="not-found__code" aria-hidden="true">404</div>
      <h1>页面走丢了</h1>
      <p>你访问的页面不存在，或者链接已经失效。</p>
      <div class="not-found__actions">
        <router-link to="/" class="btn btn--primary"><AppIcon name="home" :size="16" />返回首页</router-link>
        <button type="button" class="btn btn--ghost" @click="router.back()">返回上一页</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.not-found {
  display: flex;
  align-items: center;
  min-height: 56vh;
}

.not-found__inner {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 10px;
}

.not-found__code {
  font-size: clamp(88px, 16vw, 150px);
  font-weight: 900;
  line-height: 1;
  letter-spacing: -0.04em;
  background: linear-gradient(135deg, var(--accent), var(--accent-2));
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
  filter: drop-shadow(0 16px 30px var(--accent-glow));
}

.not-found h1 {
  font-size: 24px;
  font-weight: 800;
}

.not-found p {
  color: var(--text-muted);
  font-size: 14px;
}

.not-found__actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px;
  margin-top: 14px;
}
</style>
