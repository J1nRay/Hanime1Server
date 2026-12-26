/* 展示格式化工具 */

export function formatViews(count: number | null | undefined): string {
  const value = Number(count) || 0
  if (value >= 100_000_000) return `${trimZero((value / 100_000_000).toFixed(1))}亿`
  if (value >= 10_000) return `${trimZero((value / 10_000).toFixed(1))}万`
  return value.toLocaleString('zh-CN')
}

function trimZero(text: string): string {
  return text.replace(/\.0$/, '')
}

export function formatBytes(bytes: number | null | undefined, digits = 1): string {
  const value = Number(bytes) || 0
  if (value < 1024) return `${value} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let size = value / 1024
  let index = 0
  while (size >= 1024 && index < units.length - 1) {
    size /= 1024
    index += 1
  }
  return `${size.toFixed(size >= 100 ? 0 : digits)} ${units[index]}`
}

export function formatSpeed(bytesPerSecond: number | null | undefined): string {
  return `${formatBytes(bytesPerSecond, 1)}/s`
}

export function formatEta(remainingBytes: number, speed: number): string {
  if (!speed || speed <= 0 || remainingBytes <= 0) return '--'
  const seconds = Math.ceil(remainingBytes / speed)
  if (seconds < 60) return `${seconds} 秒`
  if (seconds < 3600) return `${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒`
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  return `${hours} 小时 ${minutes} 分`
}

export function formatClock(seconds: number | null | undefined): string {
  const total = Math.max(0, Math.floor(Number(seconds) || 0))
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  const mm = String(m).padStart(2, '0')
  const ss = String(s).padStart(2, '0')
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`
}

export function parseDurationText(text: string | null | undefined): number {
  if (!text) return 0
  const parts = text.split(':').map((part) => Number(part))
  if (parts.some((part) => Number.isNaN(part))) return 0
  if (parts.length === 2) return parts[0] * 60 + parts[1]
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2]
  return 0
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '--'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const diff = Date.now() - date.getTime()
  if (diff < 60_000) return '刚刚'
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)} 分钟前`
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)} 小时前`
  if (diff < 7 * 86_400_000) return `${Math.floor(diff / 86_400_000)} 天前`
  return formatDateTime(iso).slice(0, 10)
}

export function qualityLabel(quality: string | null | undefined): string {
  const value = (quality || '').trim()
  if (!value || value === 'unknown') return '默认'
  return /^\d+$/.test(value) ? `${value}P` : value.toUpperCase()
}

export function qualityRank(quality: string): number {
  const match = /(\d+)/.exec(quality || '')
  return match ? Number(match[1]) : 0
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max)
}
