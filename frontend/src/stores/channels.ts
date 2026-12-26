import { ref } from 'vue'
import { defineStore } from 'pinia'
import { siteQueryToRoute } from '@/utils/siteQuery'

export interface Channel { key: string; title: string; query: string }

const storageKey = 'h1:channels:v2'
export const defaults: Channel[] = [
  { key: 'latest', title: '里番', query: 'genre=裏番' },
  { key: 'short_anime', title: '泡面番', query: 'genre=泡麵番&sort=最新上傳' },
  { key: 'mmd', title: 'MMD', query: 'genre=MMD&sort=最新上傳' },
  { key: 'ai_generated', title: 'AI生成', query: 'genre=AI生成&sort=最新上傳' },
  { key: 'releases', title: '新番', query: 'tab=releases' },
  { key: 'preview', title: '新番预告', query: 'genre=新番預告' },
]
const titles = new Map([['裏番', '里番'], ['泡麵番', '泡面番'], ['新番預告', '新番预告'],
  ['最新上傳', '最新上传'], ['他們在看', '他们在看'], ['2D動畫', '2D动画'], ['3D動畫', '3D动画'], ['AI生成', 'AI生成']])
export function genreTitle(genre: string) {
  return titles.get(genre) || genre
}

export function channelLink(query: string) {
  if (query === 'tab=releases') return { path: '/releases', query: {} }
  if (query === 'tab=history') return { path: '/library', query: { tab: 'history' } }
  return { path: '/search', query: siteQueryToRoute(query) }
}

export function channelOf({ key, title, query }: Channel): Channel {
  const genre = new URLSearchParams(query).get('genre')
  const preset = genre && defaults.find(c => new URLSearchParams(c.query).get('genre') === genre)
  if (preset) return { ...preset, query }
  return { key: key.startsWith('section_') ? 'query:' + query : key, title: genre ? titles.get(genre) || title : title, query }
}

function readChannels(): Channel[] {
  try {
    const saved = localStorage.getItem(storageKey)
    const data = JSON.parse(saved ?? localStorage.getItem('h1:channels:v1') ?? 'null')
    if (Array.isArray(data) && data.every(c => c && [c.key, c.title, c.query].every(v => typeof v === 'string' && v))) {
      const items = data.map(channelOf)
      // 新番原本是常驻入口，升级后保留用户之前的固定项和取消操作。
      if (!saved && items.length === 1 && items[0].key === 'latest') return [...defaults]
      if (!saved) items.push(...defaults.filter(c => c.key === 'releases'))
      return items
    }
  } catch { /* 存储不可用时使用默认栏目 */ }
  return [...defaults]
}

export const useChannels = defineStore('channels', () => {
  const pins = ref(readChannels())
  function save(items: Channel[]) {
    pins.value = items
    try { localStorage.setItem(storageKey, JSON.stringify(items)) } catch { /* 本次会话有效 */ }
  }
  function toggle(item: Channel) {
    const rest = pins.value.filter(c => c.key !== item.key)
    if (rest.length !== pins.value.length) save(rest)
    else save([...rest, item])
  }
  function refresh(items: Channel[]) {
    const current = new Map(items.filter(c => c.query).map(channelOf).map(c => [c.key, c]))
    const updated = pins.value.map(c => current.get(c.key) || c)
    if (JSON.stringify(updated) !== JSON.stringify(pins.value)) save(updated)
  }
  function move(from: number, to: number) {
    const items = [...pins.value]
    if (!items[from] || !items[to] || from === to) return
    items.splice(to, 0, ...items.splice(from, 1))
    save(items)
  }
  return { pins, toggle, refresh, move, reset: () => save([...defaults]) }
})
