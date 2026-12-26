export const SPEED_STEPS = [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 3]

export interface Playback {
  type: 'state'
  video: string
  title: string
  position: number
  duration: number
  volume: number
  muted: boolean
  rate: number
  paused: boolean
  prev: boolean
  next: boolean
  blocked: boolean
}

export type Action = 'prev' | 'next' | 'play' | 'pause' | 'seek' | 'rate' | 'volume' | 'mute'

export function remoteSocket(role: 'host' | 'control') {
  const scheme = location.protocol === 'https:' ? 'wss:' : 'ws:'
  return new WebSocket(scheme + '//' + location.host + '/api/remote/' + role)
}

export function pairingOrigins(origin: string, ips: string[]) {
  const url = new URL(origin)
  if (!['localhost', '127.0.0.1', '0.0.0.0', '[::1]'].includes(url.hostname)) return [origin]
  return [...ips.map((ip) => {
    const lan = new URL(origin)
    lan.hostname = ip
    return lan.origin
  }), origin]
}
