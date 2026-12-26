/* 外部播放器命令、协议链接与 .m3u 列表生成（纯函数，便于测试与复用） */

export type CommandPlayer = 'mpv' | 'vlc' | 'potplayer'

export const MIN_EXTERNAL_SEEK = 3

export const POTPLAYER_DEFAULT_EXE = 'C:\\Program Files\\DAUM\\PotPlayer\\PotPlayerMini64.exe'

function pad(n: number, width = 2): string {
  return String(Math.max(0, Math.floor(n))).padStart(width, '0')
}

/** 将秒数格式化为 PotPlayer /seek 需要的 HH:MM:SS.mmm（可超过 24 小时）。 */
export function formatSeekClock(seconds: number): string {
  const safe = Number.isFinite(seconds) && seconds > 0 ? seconds : 0
  const whole = Math.floor(safe)
  const ms = Math.round((safe - whole) * 1000)
  const normalizedWhole = ms >= 1000 ? whole + 1 : whole
  const normalizedMs = ms >= 1000 ? 0 : ms
  const h = Math.floor(normalizedWhole / 3600)
  const m = Math.floor((normalizedWhole % 3600) / 60)
  const s = normalizedWhole % 60
  return `${pad(h)}:${pad(m)}:${pad(s)}.${pad(normalizedMs, 3)}`
}

function quoteCmd(value: string): string {
  // Windows 与常见 shell 下统一用双引号包裹路径/URL，去除可能破坏引号的字符
  return `"${value.replace(/["\r\n]/g, '')}"`
}

export function buildPlayerCommand(
  player: CommandPlayer,
  absoluteUrl: string,
  startSeconds = 0,
  potPlayerExe = POTPLAYER_DEFAULT_EXE,
): string {
  const url = quoteCmd(absoluteUrl)
  const seek = Number.isFinite(startSeconds) && startSeconds >= MIN_EXTERNAL_SEEK ? startSeconds : 0
  if (player === 'mpv') {
    return seek > 0 ? `mpv --start=${seek.toFixed(1)} ${url}` : `mpv ${url}`
  }
  if (player === 'vlc') {
    return seek > 0 ? `vlc --start-time=${Math.floor(seek)} ${url}` : `vlc ${url}`
  }
  return seek > 0
    ? `${quoteCmd(potPlayerExe)} ${url} /seek=${formatSeekClock(seek)}`
    : `${quoteCmd(potPlayerExe)} ${url}`
}

export function buildProtocolUrl(player: 'potplayer' | 'vlc', absoluteUrl: string): string {
  return `${player}://${absoluteUrl}`
}

/** 生成标准 M3U 播放列表；VLC 额外支持 EXTINF 后的 EXT start-time 标签。 */
export function buildM3uContent(
  title: string,
  qualityLabelText: string,
  absoluteUrl: string,
  startSeconds = 0,
): string {
  const cleanTitle = (title || 'Hanime1Server').replace(/[\r\n,]+/g, ' ').trim() || 'Hanime1Server'
  const infoTitle = qualityLabelText ? `${cleanTitle} (${qualityLabelText})` : cleanTitle
  const lines = ['#EXTM3U', `#EXTINF:-1,${infoTitle}`]
  if (Number.isFinite(startSeconds) && startSeconds >= MIN_EXTERNAL_SEEK) {
    lines.push(`#EXTVLCOPT:start-time=${Math.floor(startSeconds)}`)
  }
  lines.push(absoluteUrl, '')
  return lines.join('\n')
}

export function safeM3uFileName(title: string, quality: string): string {
  const clean = (title || 'video')
    .replace(/[\\/:*?"<>|\x00-\x1f]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 50) || 'video'
  const suffix = quality && quality !== '本地文件' ? `-${quality}` : quality === '本地文件' ? '-local' : ''
  return `${clean}${suffix}.m3u`
}
