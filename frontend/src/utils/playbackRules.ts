/* 片头 / 片尾跳过规则：本机 localStorage 持久化，支持「本片」与「本系列」记忆与继承。 */

export type SkipScope = 'video' | 'series'

export interface SkipRule {
  /** 片头结束位置（秒），0 表示未设置 */
  introEnd: number
  /** 片尾提前量（距结束的秒数），0 表示未设置 */
  outroOffset: number
  /** 自动跳过片头 */
  autoIntro: boolean
  /** 自动跳过片尾 */
  autoOutro: boolean
  updatedAt: string
}

export type SkipInput = Omit<SkipRule, 'updatedAt'>

export type SkipSource = 'video' | 'series' | 'none'

export interface ResolvedSkipRule {
  rule: SkipRule | null
  source: SkipSource
}

export const SKIP_RULES_STORAGE_KEY = 'h1:skip_rules_v1'

export function videoSkipKey(videoId: string): string {
  return `video:${(videoId || 'unknown').trim()}`
}

export function seriesSkipKey(seriesTitle: string): string {
  const title = (seriesTitle || '').replace(/\s+/g, ' ').trim().slice(0, 80)
  return title ? `series:${title}` : ''
}

export function normalizeSkipInput(input: SkipInput): SkipInput {
  const cleanSec = (value: number) => {
    const num = Number(value)
    if (!Number.isFinite(num) || num < 2) return 0
    return Math.min(3600, Math.round(num))
  }
  return {
    introEnd: cleanSec(input.introEnd),
    outroOffset: cleanSec(input.outroOffset),
    autoIntro: Boolean(input.autoIntro),
    autoOutro: Boolean(input.autoOutro),
  }
}

function readMap(): Record<string, SkipRule> {
  try {
    const raw = localStorage.getItem(SKIP_RULES_STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {}
    return parsed as Record<string, SkipRule>
  } catch {
    return {}
  }
}

function writeMap(map: Record<string, SkipRule>): boolean {
  try {
    localStorage.setItem(SKIP_RULES_STORAGE_KEY, JSON.stringify(map))
    return true
  } catch {
    return false
  }
}

/** 读取生效规则：本片规则优先，其次为本系列规则 */
export function resolveSkipRule(videoId: string, seriesTitle: string): ResolvedSkipRule {
  const map = readMap()
  const vKey = videoSkipKey(videoId)
  const sKey = seriesSkipKey(seriesTitle)
  if (map[vKey]) return { rule: map[vKey], source: 'video' }
  if (sKey && map[sKey]) return { rule: map[sKey], source: 'series' }
  return { rule: null, source: 'none' }
}

export function readSkipRuleForScope(scope: SkipScope, videoId: string, seriesTitle: string): SkipRule | null {
  const map = readMap()
  const key = scope === 'series' ? seriesSkipKey(seriesTitle) : videoSkipKey(videoId)
  return key && map[key] ? map[key] : null
}

export function saveSkipRule(
  scope: SkipScope,
  videoId: string,
  seriesTitle: string,
  input: SkipInput,
): SkipRule | null {
  const key = scope === 'series' ? seriesSkipKey(seriesTitle) : videoSkipKey(videoId)
  if (!key) return null
  const normalized = normalizeSkipInput(input)
  const rule: SkipRule = { ...normalized, updatedAt: new Date().toISOString() }
  const map = readMap()
  // 两个阈值都为 0 且未启用时不保存空规则
  if (!normalized.introEnd && !normalized.outroOffset && !normalized.autoIntro && !normalized.autoOutro) {
    delete map[key]
  } else {
    map[key] = rule
  }
  return writeMap(map) ? rule : null
}

export function deleteSkipRule(scope: SkipScope, videoId: string, seriesTitle: string): boolean {
  const key = scope === 'series' ? seriesSkipKey(seriesTitle) : videoSkipKey(videoId)
  if (!key) return false
  return removeSkipRules([key])
}

export function listSkipRules() {
  return Object.entries(readMap())
    .filter(([key, value]) => /^(video|series):.+/.test(key) && value && typeof value === 'object')
    .map(([key, rule]) => ({ key, ...normalizeSkipInput(rule) }))
}

export function removeSkipRules(keys: string[]): boolean {
  const map = readMap()
  for (const key of keys) {
    if (/^(video|series):.+/.test(key)) delete map[key]
  }
  return writeMap(map)
}
