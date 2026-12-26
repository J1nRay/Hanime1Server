<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import type { Banner } from '@/types'
import AppIcon from './AppIcon.vue'
import SmartImage from './SmartImage.vue'

const props = defineProps<{ banners: Banner[]; loading?: boolean }>()
const router = useRouter()

const active = ref(0)
const keyword = ref('')
let timer: number | null = null
const paused = ref(false)

function stopTimer() {
  if (timer !== null) {
    window.clearInterval(timer)
    timer = null
  }
}

function next() {
  if (!props.banners.length) return
  active.value = (active.value + 1) % props.banners.length
}

function startTimer() {
  stopTimer()
  if (props.banners.length > 1) {
    timer = window.setInterval(() => {
      if (!paused.value) next()
    }, 6500)
  }
}

function go(index: number) {
  active.value = index
  startTimer()
}

watch(
  () => props.banners,
  () => {
    active.value = 0
    startTimer()
  },
)

onMounted(startTimer)
onBeforeUnmount(stopTimer)

function submitSearch() {
  const q = keyword.value.trim()
  router.push({ path: '/search', query: q ? { q } : {} })
}
</script>

<template>
  <section
    class="hero"
    :class="{ 'hero--brand': !loading && !banners.length, 'hero--featured': !loading && banners.length }"
    @mouseenter="paused = true"
    @mouseleave="paused = false"
  >
    <!-- 加载骨架 -->
    <div v-if="loading" class="hero__skeleton">
      <div class="skeleton" style="width: 120px; height: 26px; border-radius: 999px"></div>
      <div class="skeleton" style="width: min(560px, 82%); height: 46px; margin-top: 18px"></div>
      <div class="skeleton" style="width: min(420px, 62%); height: 18px; margin-top: 14px"></div>
      <div class="skeleton" style="width: 260px; height: 44px; margin-top: 26px; border-radius: 999px"></div>
    </div>

    <!-- 推荐轮播 -->
    <template v-else-if="banners.length">
      <SmartImage class="hero__backdrop" :src="banners[active]?.cover_url" aria-hidden="true" eager />
      <div class="hero__shade"></div>
      <div
        v-for="(banner, index) in banners"
        :key="`${banner.video_id}-${index}`"
        class="hero__slide"
        :aria-hidden="index !== active"
        :class="{ 'is-active': index === active }"
      >
        <SmartImage :src="banner.cover_url" :alt="banner.title" eager />
      </div>

      <transition name="hero-content" mode="out-in">
        <div :key="active" class="hero__content">
          <span class="hero__kicker"><i></i>今日精选</span>
          <h1>{{ banners[active]?.title || '精选推荐' }}</h1>
          <p v-if="banners[active]?.description">{{ banners[active]?.description }}</p>
          <div class="hero__actions">
            <router-link :to="`/video/${banners[active]?.video_id}`" class="btn btn--primary hero__cta">
              <AppIcon name="play" :size="17" />立即观看
            </router-link>
            <router-link to="/releases" class="btn hero__ghost">
              看看新番<AppIcon name="arrow-right" :size="16" />
            </router-link>
          </div>
        </div>
      </transition>

      <div v-if="banners.length > 1" class="hero__dots">
        <button
          v-for="(banner, index) in banners"
          :key="index"
          type="button"
          :class="{ 'is-active': index === active }"
          :aria-label="`切换到第 ${index + 1} 张推荐`"
          @click="go(index)"
        ></button>
      </div>
    </template>

    <!-- 无推荐数据时的品牌头图 + 搜索 -->
    <div v-else class="hero__brand">
      <span class="hero__kicker"><i></i>Hanime1Server</span>
      <h1>今晚，想看点什么？</h1>
      <p>浏览推荐、按标签与类型筛选，或者直接搜索你感兴趣的作品。</p>
      <form class="hero__search" role="search" @submit.prevent="submitSearch">
        <AppIcon name="search" :size="18" />
        <input v-model="keyword" type="search" placeholder="搜索作品、社团、标签…" aria-label="搜索" />
        <button class="btn btn--primary btn--sm" type="submit">搜索</button>
      </form>
    </div>
  </section>
</template>

<style scoped>
.hero {
  position: relative;
  height: clamp(300px, 28.5vw, 504px);
  margin-bottom: 34px;
  border-radius: 26px;
  overflow: hidden;
  background: var(--surface);
  box-shadow: var(--shadow-card);
  isolation: isolate;
}

.hero--featured {
  display: grid;
  grid-template-columns: minmax(0, 0.95fr) minmax(0, 1.05fr);
  align-items: center;
  gap: clamp(32px, 5vw, 96px);
  height: auto;
  min-height: 300px;
  padding: clamp(24px, 2vw, 36px) max(4%, (100% - 1560px) / 2);
  background: #181421;
}

.hero .hero__backdrop,
.hero__shade {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

.hero .hero__backdrop {
  z-index: -2;
  background: transparent;
}

.hero__backdrop :deep(img) {
  object-fit: cover;
  filter: blur(34px) saturate(1.25);
  transform: scale(1.16);
}

.hero__backdrop :deep(.smart-image__placeholder) { display: none; }

.hero__shade {
  z-index: -1;
  background: var(--hero-overlay);
}

.hero__slide {
  grid-area: 1 / 2;
  width: 100%;
  aspect-ratio: 16 / 9;
  opacity: 0;
  transition: opacity 0.6s ease;
}

.hero__slide.is-active { opacity: 1; }

.hero__slide .smart-image {
  border-radius: clamp(14px, 1.2vw, 20px);
  background: #0c091548;
  box-shadow: 0 14px 38px #06031245;
  outline: 1px solid #ffffff26;
  outline-offset: -1px;
}

.hero__content {
  grid-area: 1 / 1;
  min-width: 0;
  color: #fff;
}

.hero__kicker {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 14px;
  color: #ffd7a3;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.16em;
  text-transform: uppercase;
}

.hero__kicker i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 0 4px rgba(255, 77, 109, 0.25);
}

.hero h1 {
  font-size: clamp(24px, 2.65vw, 44px);
  text-wrap: balance;
  overflow-wrap: anywhere;
  font-weight: 800;
  line-height: 1.16;
  letter-spacing: -0.01em;
  text-shadow: 0 4px 26px rgba(0, 0, 0, 0.45);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.hero p {
  max-width: 560px;
  margin-top: 12px;
  color: rgba(255, 255, 255, 0.8);
  font-size: 15px;
  line-height: 1.65;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.hero__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 22px;
}

.hero__cta {
  height: 44px;
  padding: 0 24px;
  font-size: 15px;
}

.hero__ghost {
  height: 44px;
  padding: 0 20px;
  background: rgba(255, 255, 255, 0.14);
  border-color: rgba(255, 255, 255, 0.22);
  color: #fff;
  backdrop-filter: blur(8px);
}

.hero__ghost:hover {
  background: rgba(255, 255, 255, 0.24);
}

.hero__dots {
  position: absolute;
  left: 50%;
  transform: translateX(-50%);
  bottom: 10px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.hero__dots button {
  width: 8px;
  height: 8px;
  padding: 0;
  border: none;
  border-radius: var(--radius-pill);
  background: rgba(255, 255, 255, 0.4);
  cursor: pointer;
  transition: width var(--transition-base), background-color var(--transition-base);
}

.hero__dots button.is-active {
  width: 28px;
  background: #fff;
}

/* 骨架 */
.hero__skeleton {
  position: absolute;
  left: clamp(22px, 4vw, 46px);
  right: clamp(22px, 4vw, 46px);
  bottom: clamp(26px, 5vw, 52px);
}

/* 品牌头图 */
.hero--brand {
  background: radial-gradient(900px 420px at 88% 0%, rgba(255, 180, 84, 0.35), transparent 60%),
    radial-gradient(760px 480px at 8% 100%, rgba(255, 77, 109, 0.5), transparent 62%),
    linear-gradient(135deg, #1a1220 0%, #120d16 45%, #0d0b12 100%);
}

.hero__brand {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: clamp(24px, 4.5vw, 54px);
  color: #fff;
}

.hero__brand p {
  max-width: 520px;
}

.hero__search {
  display: flex;
  align-items: center;
  gap: 10px;
  width: min(520px, 100%);
  margin-top: 26px;
  padding: 7px 7px 7px 18px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: var(--radius-pill);
  background: rgba(255, 255, 255, 0.08);
  color: rgba(255, 255, 255, 0.7);
  backdrop-filter: blur(10px);
  transition: border-color var(--transition-fast), box-shadow var(--transition-fast), background-color var(--transition-fast);
}

.hero__search:focus-within {
  box-shadow: var(--field-focus);
  border-color: var(--accent);
  background: rgba(255, 255, 255, 0.12);
}

.hero__search input {
  caret-color: var(--accent);
  flex: 1;
  min-width: 0;
  height: 36px;
  border: none;
  outline: none;
  background: transparent;
  color: #fff;
  font-family: inherit;
  font-size: 15px;
}

.hero__search input::placeholder {
  color: rgba(255, 255, 255, 0.48);
}

.hero__search .btn {
  height: 36px;
  padding: 0 18px;
}

.hero-content-enter-active,
.hero-content-leave-active {
  transition: opacity 0.35s ease, transform 0.35s var(--ease-out);
}

.hero-content-enter-from {
  opacity: 0;
  transform: translateY(12px);
}

.hero-content-leave-to {
  opacity: 0;
  transform: translateY(-6px);
}

@media (max-width: 760px) {
  .hero {
    height: 380px;
    border-radius: 20px;
    margin-bottom: 24px;
  }
  .hero.hero--featured {
    grid-template-columns: minmax(0, 1fr);
    gap: 18px;
    height: auto;
    padding: 12px 12px 24px;
  }
  .hero__shade {
    background: linear-gradient(180deg, #0f0c1d40, #100c1bbd 52%, #100c1be6);
  }
  .hero__slide {
    grid-area: 1 / 1;
    max-width: 520px;
    justify-self: center;
  }
  .hero__content {
    grid-area: 2 / 1;
    padding: 0 6px;
  }
  .hero__kicker { margin-bottom: 10px; }
  .hero__actions { margin-top: 16px; gap: 8px; }
  .hero__actions .btn { padding-inline: 14px; font-size: 14px; }
  .hero p {
    font-size: 13px;
  }
  .hero__brand {
    padding: 22px 18px;
  }
  .hero__search {
    margin-top: 20px;
    padding-left: 14px;
  }
}
</style>
