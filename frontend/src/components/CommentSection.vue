<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { videoApi } from '@/api'
import { getApiErrorMessage, isAbortError } from '@/api/http'
import type { CommentReply, VideoComment } from '@/types'
import AppIcon from './AppIcon.vue'
import SmartImage from './SmartImage.vue'

const props = defineProps<{ videoId: string }>()

const comments = ref<VideoComment[]>([])
const loading = ref(false)
const loaded = ref(false)
const error = ref('')
const replies = reactive<Record<string, CommentReply[]>>({})
const repliesLoading = reactive<Record<string, boolean>>({})
const repliesError = reactive<Record<string, string>>({})
const expanded = reactive<Record<string, boolean>>({})

let controller: AbortController | null = null
let seq = 0

async function load() {
  controller?.abort()
  controller = new AbortController()
  const current = ++seq
  loading.value = true
  error.value = ''
  try {
    const data = await videoApi.comments(props.videoId, controller.signal)
    if (current !== seq) return
    comments.value = data
    loaded.value = true
  } catch (e) {
    if (isAbortError(e) || current !== seq) return
    error.value = getApiErrorMessage(e, '评论加载失败')
  } finally {
    if (current === seq) loading.value = false
  }
}

watch(
  () => props.videoId,
  () => {
    comments.value = []
    loaded.value = false
    for (const key of Object.keys(expanded)) delete expanded[key]
    void load()
  },
  { immediate: true },
)

onBeforeUnmount(() => controller?.abort())

async function toggleReplies(comment: VideoComment) {
  const id = comment.comment_id
  if (!id) return
  if (expanded[id]) {
    expanded[id] = false
    return
  }
  expanded[id] = true
  if (replies[id]) return
  repliesLoading[id] = true
  repliesError[id] = ''
  try {
    replies[id] = await videoApi.replies(id)
  } catch (e) {
    repliesError[id] = getApiErrorMessage(e, '回复加载失败')
  } finally {
    repliesLoading[id] = false
  }
}

function retryReplies(comment: VideoComment) {
  const id = comment.comment_id
  if (!id) return
  delete replies[id]
  expanded[id] = false
  void toggleReplies(comment)
}

function initial(name: string) {
  return (name || '?').trim().slice(0, 1).toUpperCase()
}
</script>

<template>
  <section class="comments card">
    <div class="comments__head">
      <h2>
        评论
        <span v-if="loaded" class="badge">{{ comments.length }}</span>
      </h2>
      <button type="button" class="btn btn--ghost btn--sm" :disabled="loading" @click="load">
        <AppIcon name="refresh" :size="14" />刷新
      </button>
    </div>

    <!-- 加载中 -->
    <div v-if="loading" class="comments__skeleton">
      <div v-for="index in 3" :key="index" class="comments__skeleton-row">
        <div class="skeleton" style="width: 40px; height: 40px; border-radius: 50%; flex: none"></div>
        <div style="flex: 1">
          <div class="skeleton" style="width: 130px; height: 13px"></div>
          <div class="skeleton" style="width: 88%; height: 13px; margin-top: 10px"></div>
          <div class="skeleton" style="width: 56%; height: 13px; margin-top: 8px"></div>
        </div>
      </div>
    </div>

    <!-- 加载失败 -->
    <div v-else-if="error" class="comments__error">
      <AppIcon name="alert-circle" :size="18" />
      <span>{{ error }}</span>
      <button type="button" class="btn btn--ghost btn--xs" @click="load">重试</button>
    </div>

    <!-- 空状态 -->
    <p v-else-if="loaded && comments.length === 0" class="comments__empty">还没有评论，来抢个沙发吧～</p>

    <!-- 评论列表 -->
    <ul v-else class="comment-list">
      <li v-for="(comment, index) in comments" :key="`${comment.comment_id}-${index}`" class="comment">
        <div class="comment__avatar">
          <SmartImage v-if="comment.user_avatar" :src="comment.user_avatar" :alt="comment.username" icon="user" />
          <span v-else class="comment__initial">{{ initial(comment.username) }}</span>
        </div>

        <div class="comment__main">
          <div class="comment__meta">
            <span class="comment__name">{{ comment.username || '匿名用户' }}</span>
            <span v-if="comment.comment_time" class="comment__time">{{ comment.comment_time }}</span>
          </div>
          <p class="comment__content">{{ comment.comment_content }}</p>

          <div class="comment__actions">
            <span class="comment__likes"><AppIcon name="thumbs-up" :size="14" />{{ comment.like_count }}</span>
            <button
              v-if="comment.comment_id && comment.reply_count > 0"
              type="button"
              class="comment__replies-btn"
              @click="toggleReplies(comment)"
            >
              <AppIcon name="reply" :size="13" />
              {{ expanded[comment.comment_id] ? '收起回复' : `查看 ${comment.reply_count} 条回复` }}
              <AppIcon :name="expanded[comment.comment_id] ? 'chevron-up' : 'chevron-down'" :size="13" />
            </button>
          </div>

          <div v-if="expanded[comment.comment_id]" class="reply-box">
            <div v-if="repliesLoading[comment.comment_id]" class="reply-box__state">
              <span class="spinner" style="width: 14px; height: 14px"></span>正在加载回复…
            </div>
            <div v-else-if="repliesError[comment.comment_id]" class="reply-box__state reply-box__state--error">
              <span>{{ repliesError[comment.comment_id] }}</span>
              <button type="button" class="btn btn--ghost btn--xs" @click="retryReplies(comment)">重试</button>
            </div>
            <p v-else-if="!(replies[comment.comment_id] || []).length" class="reply-box__state">暂无回复</p>
            <ul v-else class="reply-list">
              <li v-for="(reply, rIndex) in replies[comment.comment_id]" :key="rIndex" class="reply">
                <div class="reply__avatar">
                  <SmartImage v-if="reply.user_avatar" :src="reply.user_avatar" :alt="reply.username" icon="user" />
                  <span v-else class="comment__initial comment__initial--sm">{{ initial(reply.username) }}</span>
                </div>
                <div class="reply__main">
                  <div class="comment__meta">
                    <span class="comment__name">{{ reply.username || '匿名用户' }}</span>
                    <span v-if="reply.reply_time" class="comment__time">{{ reply.reply_time }}</span>
                  </div>
                  <p class="comment__content">{{ reply.reply_content }}</p>
                  <span class="comment__likes"><AppIcon name="thumbs-up" :size="13" />{{ reply.like_count }}</span>
                </div>
              </li>
            </ul>
          </div>
        </div>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.comments {
  margin-top: 30px;
  padding: 22px 24px;
}

.comments__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}

.comments__head h2 {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 18px;
  font-weight: 800;
}

.comments__head h2::before {
  content: '';
  width: 4px;
  height: 17px;
  border-radius: 4px;
  background: linear-gradient(180deg, var(--accent), var(--accent-2));
}

.comments__skeleton {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.comments__skeleton-row {
  display: flex;
  gap: 12px;
}

.comments__error {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-radius: var(--radius-md);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: 14px;
}

.comments__error span {
  flex: 1;
}

.comments__empty {
  padding: 26px 0 12px;
  text-align: center;
  color: var(--text-faint);
  font-size: 14px;
}

.comment-list {
  display: flex;
  flex-direction: column;
}

.comment {
  display: flex;
  gap: 12px;
  padding: 16px 0;
  border-top: 1px solid var(--border);
}

.comment:first-child {
  border-top: none;
  padding-top: 4px;
}

.comment__avatar,
.reply__avatar {
  flex: none;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  overflow: hidden;
  background: var(--surface-3);
}

.reply__avatar {
  width: 28px;
  height: 28px;
}

.comment__avatar :deep(.smart-image),
.reply__avatar :deep(.smart-image) {
  border-radius: 50%;
}

.comment__avatar :deep(.smart-image__placeholder),
.reply__avatar :deep(.smart-image__placeholder) {
  background: var(--surface-3);
}

.comment__initial {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 15px;
  font-weight: 700;
}

.comment__initial--sm {
  font-size: 12px;
}

.comment__main {
  flex: 1;
  min-width: 0;
}

.comment__meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  line-height: 1.4;
}

.comment__name {
  font-size: 13px;
  font-weight: 700;
  color: var(--text);
}

.comment__time {
  font-size: 12px;
  color: var(--text-faint);
}

.comment__content {
  margin-top: 6px;
  color: var(--text-muted);
  font-size: 14px;
  line-height: 1.75;
  white-space: pre-line;
  word-break: break-word;
}

.comment__actions {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 8px;
  color: var(--text-faint);
  font-size: 12px;
}

.comment__likes {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-variant-numeric: tabular-nums;
}

.comment__replies-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 4px;
  border: none;
  background: transparent;
  color: var(--accent);
  font-family: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  border-radius: 6px;
  transition: background-color var(--transition-fast);
}

.comment__replies-btn:hover {
  background: var(--accent-soft);
}

.reply-box {
  margin-top: 10px;
  padding: 4px 14px;
  border-left: 2px solid var(--border-strong);
  border-radius: 0 10px 10px 0;
  background: var(--surface-2);
}

.reply-box__state {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 0;
  color: var(--text-faint);
  font-size: 13px;
}

.reply-box__state--error {
  color: var(--danger);
}

.reply-list {
  display: flex;
  flex-direction: column;
}

.reply {
  display: flex;
  gap: 10px;
  padding: 10px 0;
  border-top: 1px solid var(--border);
}

.reply:first-child {
  border-top: none;
}

.reply .comment__content {
  margin-top: 4px;
  font-size: 13px;
}

.reply__main {
  flex: 1;
  min-width: 0;
}

@media (max-width: 760px) {
  .comments {
    padding: 16px;
    margin-top: 22px;
  }
  .comment__avatar {
    width: 34px;
    height: 34px;
  }
}
</style>
