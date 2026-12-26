/* 搜索历史（localStorage，最多保留最近 10 条） */

const STORAGE_KEY = 'h1:search-history'
const MAX_ITEMS = 10

export function loadSearchHistory(): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]') as unknown
    if (!Array.isArray(raw)) return []
    return raw.filter((item): item is string => typeof item === 'string' && item.trim() !== '').slice(0, MAX_ITEMS)
  } catch {
    return []
  }
}

export function pushSearchHistory(term: string): string[] {
  const value = term.trim()
  const current = loadSearchHistory()
  if (!value) return current
  const next = [value, ...current.filter((item) => item !== value)].slice(0, MAX_ITEMS)
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
  } catch {
    /* 隐私模式等场景写入失败时忽略 */
  }
  return next
}

export function clearSearchHistory(): void {
  try {
    localStorage.removeItem(STORAGE_KEY)
  } catch {
    /* ignore */
  }
}
