/* 外挂字幕解析：支持 SRT、WebVTT（.vtt）、ASS / SSA。
 * 输出纯文本时间轴，由播放器以文本插值方式渲染（不拼接 HTML）。
 */

export interface SubtitleCue {
  id: string
  start: number // 秒
  end: number // 秒
  text: string
}

export type SubtitleFormat = 'SRT' | 'VTT' | 'ASS'

export interface ParsedSubtitle {
  format: SubtitleFormat
  cues: SubtitleCue[]
}

const MAX_CUES = 50_000
const MAX_CUE_CHARS = 2_000

/** 支持 00:01:02.345 / 00:01:02,345 / 01:02.50（ASS 厘秒） / 12.5 等时间写法 */
export function parseTimestampSeconds(raw: string): number | null {
  const text = raw.trim()
  if (!text) return null
  const match = /^(?:(\d{1,4}):)?(\d{1,3}):(\d{1,2})(?:[.,](\d{1,3}))?$/.exec(text)
  if (match) {
    const hours = match[1] ? Number(match[1]) : 0
    const minutes = Number(match[2])
    const seconds = Number(match[3])
    const ms = match[4] ? Number(match[4].padEnd(3, '0').slice(0, 3)) : 0
    if (minutes >= 60 || seconds >= 60) return null
    return hours * 3600 + minutes * 60 + seconds + ms / 1000
  }
  if (/^\d+(?:\.\d+)?$/.test(text)) {
    const value = Number(text)
    return Number.isFinite(value) ? value : null
  }
  return null
}

function unescapeEntities(text: string): string {
  return text
    .replace(/&nbsp;/gi, ' ')
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&quot;/gi, '"')
    .replace(/&#0?39;|&apos;/gi, "'")
    .replace(/&amp;/gi, '&')
}

export function cleanSubtitleText(raw: string, assMode = false): string {
  let text = raw.replace(/\r/g, '')
  if (assMode) {
    // ASS 覆盖标签 {\\pos(...)}、{\\b1} 等，以及 ASS 换行/空格转义
    text = text.replace(/\{[^}]*\}/g, '')
    text = text.replace(/\\N/gi, '\n').replace(/\\h/g, ' ')
  }
  // 去掉 WebVTT / SRT 内联标签（<c>、<i>、<font ...> 等），最终只用纯文本渲染
  text = text.replace(/<[^>\n]+>/g, '')
  text = unescapeEntities(text)
  text = text
    .split('\n')
    .map((line) => line.replace(/[ \t]+$/g, ''))
    .join('\n')
    .trim()
  return text.slice(0, MAX_CUE_CHARS)
}

/** 按前 n-1 个逗号切分（最后一列 Text 里的逗号保留） */
function splitAssFields(body: string, fieldCount: number): string[] {
  const parts: string[] = []
  let start = 0
  const splits = Math.max(0, fieldCount - 1)
  for (let i = 0; i < body.length && parts.length < splits; i += 1) {
    if (body[i] === ',') {
      parts.push(body.slice(start, i))
      start = i + 1
    }
  }
  parts.push(body.slice(start))
  return parts
}

function parseAss(text: string): SubtitleCue[] {
  const lines = text.split('\n')
  let inEvents = false
  let indices = { start: 1, end: 2, text: 9, total: 10 }
  const cues: SubtitleCue[] = []

  for (const rawLine of lines) {
    const line = rawLine.trim()
    if (!line) continue
    if (line.startsWith('[') && line.endsWith(']')) {
      inEvents = line.toLowerCase() === '[events]'
      continue
    }
    if (!inEvents || line.startsWith(';')) continue
    if (/^format:/i.test(line)) {
      const names = line
        .slice(line.indexOf(':') + 1)
        .split(',')
        .map((item) => item.trim().toLowerCase())
      const startIdx = names.indexOf('start')
      const endIdx = names.indexOf('end')
      const textIdx = names.indexOf('text')
      if (startIdx >= 0 && endIdx >= 0 && textIdx >= 0) {
        // Text 位于最后时才能安全按“剩余全部”处理；非标准位置退回普通逗号切分
        if (textIdx === names.length - 1) {
          indices = { start: startIdx, end: endIdx, text: textIdx, total: names.length }
        }
      }
      continue
    }
    if (!/^dialogue:/i.test(line)) continue
    const body = line.slice(line.indexOf(':') + 1)
    const parts = splitAssFields(body, indices.total)
    const start = parseTimestampSeconds(parts[indices.start] || '')
    const end = parseTimestampSeconds(parts[indices.end] || '')
    const cueText = cleanSubtitleText(parts[indices.text] || '', true)
    if (start === null || end === null || end <= start || !cueText) continue
    cues.push({ id: `ass-${cues.length}`, start, end, text: cueText })
    if (cues.length >= MAX_CUES) break
  }
  return cues
}

function parseSrtOrVtt(text: string): SubtitleCue[] {
  const blocks = text.split(/\n[ \t]*\n/)
  const cues: SubtitleCue[] = []

  for (const block of blocks) {
    const lines = block
      .replace(/^\n+|\n+$/g, '')
      .split('\n')
      .filter((line) => line.trim() !== '')
    if (!lines.length) continue
    if (/^(NOTE|STYLE|REGION)\b/i.test(lines[0])) continue
    const timingIdx = lines.findIndex((line) => line.includes('-->'))
    if (timingIdx < 0) continue
    const timing = lines[timingIdx]
    const arrow = timing.indexOf('-->')
    const start = parseTimestampSeconds(timing.slice(0, arrow))
    const endToken = timing
      .slice(arrow + 3)
      .trim()
      .split(/\s+/)[0]
    const end = parseTimestampSeconds(endToken || '')
    const cueText = cleanSubtitleText(lines.slice(timingIdx + 1).join('\n'))
    if (start === null || end === null || end <= start || !cueText) continue
    cues.push({ id: `cue-${cues.length}`, start, end, text: cueText })
    if (cues.length >= MAX_CUES) break
  }
  return cues
}

export function detectSubtitleFormat(filename: string, text = ''): SubtitleFormat {
  const ext = (filename.split('.').pop() || '').toLowerCase()
  if (ext === 'ass' || ext === 'ssa') return 'ASS'
  if (ext === 'vtt') return 'VTT'
  if (ext === 'srt') return 'SRT'
  if (/^\s*\uFEFF?\[Script Info\]/i.test(text) || /\[Events\][\s\S]*Dialogue:/i.test(text)) return 'ASS'
  if (/^\uFEFF?\s*WEBVTT\b/i.test(text)) return 'VTT'
  return 'SRT'
}

export function parseSubtitleText(rawText: string, filename = ''): ParsedSubtitle {
  const text = rawText.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n')
  const format = detectSubtitleFormat(filename, text)
  const rawCues = format === 'ASS' ? parseAss(text) : parseSrtOrVtt(text)
  // 按开始时间排序（同开始时间保持原顺序）
  const cues = rawCues
    .map((cue, index) => ({ ...cue, _order: index }))
    .sort((a, b) => a.start - b.start || a._order - b._order)
    .map(({ _order, ...cue }) => ({ ...cue, id: cue.id || `cue-${_order}` }))
  if (!cues.length) {
    throw new Error('未识别到有效字幕内容，请确认文件包含时间轴（支持 SRT / VTT / ASS / SSA）')
  }
  return { format, cues }
}

/** 在「关闭 → 第 1 个字幕 → … → 最后一个 → 关闭」之间循环 */
export function cycleSubtitleId(currentId: string, ids: string[]): string {
  if (!ids.length) return ''
  if (!currentId) return ids[0]
  const index = ids.indexOf(currentId)
  if (index < 0 || index >= ids.length - 1) return ''
  return ids[index + 1]
}
