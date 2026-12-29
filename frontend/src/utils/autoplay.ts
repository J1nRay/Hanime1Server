/* 连播与播放队列：偏好持久化、已看完判定与队列导航纯函数 */

import type { DownloadRecord, VideoDetail, VideoItem } from '@/types'

export function seekStep(value: unknown): number {
  const n = Number(value)
  return Number.isInteger(n) && n >= 1 && n <= 600 ? n : 5
}

export function localItem(record: DownloadRecord): VideoItem {
  return {
    video_id: record.video_id, title: record.title || record.filename || record.video_id,
    cover_url: record.cover_url, duration: '', view_count: 0, like_rate: '', studio: null,
  }
}

export function localDetail(record: DownloadRecord): VideoDetail {
  return {
    ...localItem(record), series_title: record.series_title, default_quality: '本地',
    streams: [], series_videos: [], related_videos: [], tags: [], video_type: null,
    subtitle: '', description: '', upload_date: '',
  }
}

export type LoopMode = 'sequential' | 'loop-all' | 'loop-one' | 'shuffle'

export interface AutoplayPrefs {
  /** 播完后是否自动倒计时连播（关闭时仍展示可手动播放的下一部卡片） */
  autoplay: boolean
  loopMode: LoopMode
  /** 自动连播与「播放全部」是否跳过已看完作品（手动切集始终不跳过） */
  skipWatched: boolean
}

export const AUTOPLAY_STORAGE_KEY = 'h1:autoplay_prefs_v1'

export const DEFAULT_AUTOPLAY_PREFS: AutoplayPrefs = {
  autoplay: true,
  loopMode: 'sequential',
  skipWatched: false,
}

export const LOOP_MODE_OPTIONS: Array<{
  value: LoopMode
  label: string
  desc: string
  icon: string
}> = [
  { value: 'sequential', label: '顺序播放', desc: '按顺序播放，最后一部结束后停止', icon: 'playlist' },
  { value: 'loop-all', label: '列表循环', desc: '播完最后一部后回到开头继续', icon: 'repeat' },
  { value: 'loop-one', label: '单集循环', desc: '当前作品结束后立即重播本片', icon: 'repeat-one' },
  { value: 'shuffle', label: '随机连播', desc: '每次随机挑选下一部作品播放', icon: 'shuffle' },
]

export function normalizeLoopMode(value: unknown): LoopMode {
  return value === 'sequential' || value === 'loop-all' || value === 'loop-one' || value === 'shuffle'
    ? value
    : 'sequential'
}

export function loopModeLabel(mode: LoopMode): string {
  return LOOP_MODE_OPTIONS.find((item) => item.value === mode)?.label || '顺序播放'
}

export function loopModeIcon(mode: LoopMode): string {
  return LOOP_MODE_OPTIONS.find((item) => item.value === mode)?.icon || 'playlist'
}

export function loadAutoplayPrefs(): AutoplayPrefs {
  try {
    const raw = localStorage.getItem(AUTOPLAY_STORAGE_KEY)
    if (!raw) return { ...DEFAULT_AUTOPLAY_PREFS }
    const data = JSON.parse(raw) as Partial<AutoplayPrefs> | null
    if (!data || typeof data !== 'object') return { ...DEFAULT_AUTOPLAY_PREFS }
    return {
      autoplay: typeof data.autoplay === 'boolean' ? data.autoplay : DEFAULT_AUTOPLAY_PREFS.autoplay,
      loopMode: normalizeLoopMode(data.loopMode),
      skipWatched:
        typeof data.skipWatched === 'boolean' ? data.skipWatched : DEFAULT_AUTOPLAY_PREFS.skipWatched,
    }
  } catch {
    return { ...DEFAULT_AUTOPLAY_PREFS }
  }
}

export function saveAutoplayPrefs(prefs: AutoplayPrefs): void {
  try {
    localStorage.setItem(AUTOPLAY_STORAGE_KEY, JSON.stringify(prefs))
  } catch {
    /* 隐私模式等写入失败时仅保留内存态 */
  }
}

export interface WatchProgressLike {
  position: number
  duration: number
  finished: boolean
}

/** 播放器内队列预览所需的展示条目 */
export interface QueueDisplayEntry {
  video_id: string
  title: string
  cover_url: string
  duration: string
  watched: boolean
  percent: number
}

/** 判定是否已看完：后端 finished 标记，或进度达 92% 以上（长视频另兼容距结尾 8 秒内）。 */
export function isWatchFinished(progress: Partial<WatchProgressLike> | null | undefined): boolean {
  if (!progress) return false
  if (progress.finished) return true
  const pos = Number(progress.position) || 0
  const dur = Number(progress.duration) || 0
  if (dur <= 0 || pos <= 0) return false
  return pos / dur >= 0.92 || (dur >= 30 && pos >= dur - 8)
}

/** 观看进度百分比（0~100 整数，已看完返回 100）。 */
export function watchPercent(progress: Partial<WatchProgressLike> | null | undefined): number {
  if (isWatchFinished(progress)) return 100
  if (!progress) return 0
  const pos = Number(progress.position) || 0
  const dur = Number(progress.duration) || 0
  if (pos <= 0 || dur <= 0) return 0
  return Math.min(99, Math.max(0, Math.round((pos / dur) * 100)))
}

export interface NextPick<T> {
  item: T
  index: number
  /** 本次自动连播因「跳过已看完」而略过的条目数 */
  skippedWatched: number
}

export interface PickNextOptions {
  loopMode: LoopMode
  skipWatched: boolean
  /** 手动切集（上一部/下一部按钮、N/P 键）：不跳过已看完，loop-one 也不拦截 */
  manual?: boolean
  isWatched: (videoId: string) => boolean
  /** 测试时可注入确定性随机数 */
  random?: () => number
}

/**
 * 计算队列中的下一部 / 上一部。
 * - 手动切集遵循边界（loop-all 时首尾相接），不跳过已看完条目
 * - 自动连播（direction=1 且 manual=false）遵循 skipWatched，跳过所有候选后返回 null
 * - loop-one 只作用于自动连播；手动切集时按顺序/循环规则处理
 * - shuffle 仅在自动或手动「下一部」时随机，「上一部」退化为按顺序向前
 */
export function pickNextItem<T extends { video_id: string }>(
  items: T[],
  currentVideoId: string,
  direction: 1 | -1,
  options: PickNextOptions,
): NextPick<T> | null {
  const n = items.length
  if (!n) return null

  const manual = Boolean(options.manual)
  const effectiveSkip = !manual && options.skipWatched
  const canWrap = options.loopMode === 'loop-all'
  const random = options.random || Math.random

  if (options.loopMode === 'shuffle' && direction === 1) {
    const pool: number[] = []
    for (let i = 0; i < n; i += 1) {
      const item = items[i]
      if (item.video_id === currentVideoId) continue
      if (effectiveSkip && options.isWatched(item.video_id)) continue
      pool.push(i)
    }
    if (!pool.length) return null
    const ratio = Math.min(0.999999, Math.max(0, random()))
    const index = pool[Math.floor(ratio * pool.length)]
    return { item: items[index], index, skippedWatched: 0 }
  }

  const currentIndex = items.findIndex((item) => item.video_id === currentVideoId)
  const start = currentIndex >= 0 ? currentIndex : direction > 0 ? -1 : n
  let skippedWatched = 0

  for (let step = 1; step <= n; step += 1) {
    let index = start + direction * step
    if (canWrap) {
      index = ((index % n) + n) % n
    } else if (index < 0 || index >= n) {
      break
    }
    const candidate = items[index]
    if (effectiveSkip && options.isWatched(candidate.video_id)) {
      skippedWatched += 1
      continue
    }
    return { item: candidate, index, skippedWatched }
  }
  return null
}

/** 找到第一个未看完条目的下标；全部看完或无条目时返回 -1。 */
export function findFirstUnwatchedIndex<T extends { video_id: string }>(
  items: T[],
  isWatched: (videoId: string) => boolean,
): number {
  for (let i = 0; i < items.length; i += 1) {
    if (!isWatched(items[i].video_id)) return i
  }
  return -1
}
