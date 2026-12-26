/* 站内搜索状态 <-> 路由 query <-> 上游原始查询串 之间的转换 */

import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import type { SearchOptions } from '@/types'
import legacyTagValues from './legacyTagValues.json'

// 旧服务没有 durations 字段，误把简体显示名当成 value。快照仅用于该版本，升级后始终使用表单原值。
export function prepareTagAliases(options: SearchOptions): Map<string, string> {
  const aliases = new Map<string, string>()
  const values = new Set<string>()
  for (const group of options.tags) {
    for (const item of group.items) {
      if (!options.durations && Object.hasOwn(legacyTagValues, item.value)) {
        item.value = legacyTagValues[item.value as keyof typeof legacyTagValues]
      }
      values.add(item.value)
      const existing = aliases.get(item.label)
      aliases.set(item.label, existing && existing !== item.value ? item.label : item.value)
    }
  }
  for (const value of values) aliases.delete(value)
  return aliases
}

export interface SearchState {
  q: string
  genre: string
  duration: string
  date: string
  type: string
  tags: string[]
  sort: string
  year: number | null
  month: number | null
  broad: boolean
  page: number
}

export function emptySearchState(): SearchState {
  return { q: '', genre: '', duration: '', date: '', type: '', tags: [], sort: '', year: null, month: null, broad: false, page: 1 }
}

function first(value: unknown): string {
  if (Array.isArray(value)) return value.length ? String(value[0]) : ''
  return value === undefined || value === null ? '' : String(value)
}

function toInt(value: unknown): number | null {
  const text = first(value)
  if (!text) return null
  const number = Number(text)
  return Number.isFinite(number) ? Math.trunc(number) : null
}

/** 把路由 query 解析成规范的搜索状态 */
export function parseSearchRoute(query: LocationQuery): SearchState {
  const state = emptySearchState()
  state.q = first(query.q ?? query.query).trim()
  state.duration = first(query.duration).trim()
  state.date = first(query.date).trim()
  state.type = first(query.type).trim()
  state.genre = first(query.genre).trim()
  state.sort = first(query.sort).trim()
  state.broad = ['1', 'true', 'on'].includes(first(query.broad))
  const year = toInt(query.year)
  const month = toInt(query.month)
  state.year = year && year >= 1970 ? year : null
  state.month = month && month >= 1 && month <= 12 ? month : null
  state.page = Math.max(1, toInt(query.page) || 1)

  const tags = Object.entries(query)
    .filter(([name]) => /^tags(?:\[\d*\])?$/.test(name))
    .flatMap(([, value]) => Array.isArray(value) ? value : [value])
    .map(value => value?.trim()).filter((value): value is string => Boolean(value))
  state.tags = [...new Set(tags)]
  return state
}

/** 把搜索状态序列化为路由 query（省略默认值，保持 URL 简洁） */
export function buildSearchQuery(state: SearchState): LocationQueryRaw {
  const query: LocationQueryRaw = {}
  if (state.q) query.q = state.q
  if (state.duration) query.duration = state.duration
  if (state.date) query.date = state.date
  if (state.type) query.type = state.type
  if (state.genre) query.genre = state.genre
  if (state.tags.length) query.tags = state.tags
  if (state.sort) query.sort = state.sort
  if (state.year) query.year = String(state.year)
  if (state.month) query.month = String(state.month)
  if (state.broad) query.broad = '1'
  if (state.page > 1) query.page = String(state.page)
  return query
}

/**
 * 把站点链接中的原始查询串（例如 "genre=裏番&sort=最新上傳"、"tags%5B%5D=巨乳"）
 * 映射为站内搜索路由的 query（键名与取值均保持站点原始值，以便直接回传给上游）。
 */
export function siteQueryToRoute(raw: string): LocationQueryRaw {
  const params = new URLSearchParams(raw)
  const query: LocationQuery = Object.create(null)
  for (const key of params.keys()) query[key] = params.getAll(key)
  return buildSearchQuery(parseSearchRoute(query))
}

/** 搜索状态转成后端 /api/videos/search 的查询参数 */
export function stateToApiParams(state: SearchState) {
  return {
    query: state.q || undefined,
    genre: state.genre || undefined,
    type: state.type || undefined,
    date: state.date || undefined,
    duration: state.duration || undefined,
    tags: state.tags.length ? state.tags : undefined,
    sort: state.sort || undefined,
    year: state.year ?? undefined,
    month: state.month ?? undefined,
    broad: state.broad || undefined,
    page: state.page,
  }
}


/** 新番页的 all 仅用于站内路由。原站以空类型查询全部。 */
export function releaseParams(query: LocationQuery, today: Date) {
  const state = parseSearchRoute(query)
  const year = today.getFullYear()
  const month = today.getMonth() + 1
  const valid = state.year && state.year >= 2000 && state.month &&
    (state.year < year || (state.year === year && state.month <= month))
  return {
    year: valid ? state.year! : year,
    month: valid ? state.month! : month,
    genre: state.genre === 'all' ? '' : state.genre || '裏番',
    sort: '最新上市',
    page: Math.min(1000, state.page),
  }
}
